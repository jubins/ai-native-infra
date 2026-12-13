"""Contract bundles: the published set of contracts the gateway enforces.

A bundle is one row in contract_bundles. bundle_pointer names the version the
gateway serves, so moving that pointer back undoes a bad publish (section
3.4.3). The gateway compiles every contract in a bundle before it switches to
it; if anything fails to compile, it keeps the last good bundle.

Each contract in a bundle holds the source spec, the merged spec (source plus
the reviewed overlay) and any published mappings.
"""
import json
import threading
import time
from dataclasses import dataclass, field

from common import config, db
from common.logs import log

from . import validate as validation
from .mapping import Mapping


@dataclass
class Message:
    """A request or a response as the gateway handles it."""
    method: str = ""
    path: str = ""
    query: dict = field(default_factory=dict)      # name -> [values]
    body: object = None                            # parsed JSON, or None
    raw: bytes = b""
    status: int = 0
    headers: dict = field(default_factory=dict)
    mappings: list = field(default_factory=list)   # mappings applied on the way in
    rejected: bool = False                         # True when the gateway answered itself


class Contract:
    def __init__(self, service, prefix, merged, mappings=(), version=""):
        self.service = service
        self.prefix = prefix
        self.version = version
        self.merged = merged
        self.ops = validation.compile_contract(merged)
        self.mappings = [Mapping.from_dict(m) for m in mappings]

    def validate(self, request):
        """Check the request as the service will receive it: if a published
        mapping applies, the mapped copy is checked, so an old field name that
        the mapping covers is not rejected before #D can rewrite it."""
        raw = request.raw
        body = request.body
        for m in self.mappings:
            if m.matches_request(body):
                body = m.forward(body)
                raw = json.dumps(body).encode()
        return validation.validate(self.ops, request.method, request.path, request.query, raw)

    def apply_mapping(self, message, reverse=False):
        """Rename old fields on the way in; rename them back on the way out."""
        if not reverse:
            for m in self.mappings:
                if m.matches_request(message.body):
                    message.body = m.forward(message.body)
                    message.mappings.append(m)
            return message
        for m in reversed(message.mappings):
            message.body = m.reverse(message.body)
        return message


class PassThrough:
    """Used for a path with no published contract: no checks, no mappings."""

    def __init__(self, service):
        self.service = service
        self.version = None

    def validate(self, request):
        return []

    def apply_mapping(self, message, reverse=False):
        return message


class Bundle:
    def __init__(self, version, contracts):
        self.version = version
        self.contracts = {}
        for service, c in (contracts or {}).items():
            prefix = c.get("prefix", f"/{service}")
            self.contracts[prefix] = Contract(service, prefix, c["merged"], c.get("mappings", []),
                                              c.get("contract_version", ""))

    def for_path(self, path):
        for prefix, contract in self.contracts.items():
            if path == prefix or path.startswith(prefix + "/"):
                return contract
        service = next((p.strip("/") for p in config.ROUTES if path.startswith(p)), None)
        return PassThrough(service)


EMPTY = Bundle(None, {})


class BundleStore:
    """Holds the bundle in memory. bundles.current() never touches the network."""

    def __init__(self, loader=None):
        self._current = EMPTY
        self._loader = loader or load_published
        self._lock = threading.Lock()
        self.failed_version = None

    def current(self):
        return self._current

    def refresh(self):
        try:
            row = self._loader()
        except Exception as exc:
            log("WARN", "bundle store unreachable, keeping the last good bundle",
                version=self._current.version, error=type(exc).__name__)
            return
        if row is None or row["version"] == self._current.version:
            return
        if row["version"] == self.failed_version:
            return
        try:
            bundle = Bundle(row["version"], row["contracts"])
        except Exception as exc:
            self.failed_version = row["version"]
            log("ERROR", "bundle failed to load, keeping the last good bundle",
                failed=row["version"], serving=self._current.version, error=str(exc)[:200])
            return
        with self._lock:
            self._current = bundle
        self.failed_version = None
        log("INFO", "bundle loaded", version=bundle.version)

    def run_forever(self, every_s=None):
        def loop():
            while True:
                self.refresh()
                time.sleep(every_s or config.BUNDLE_REFRESH_S)
        threading.Thread(target=loop, daemon=True, name="bundle-refresh").start()


def load_published():
    """The bundle the pointer names, or None before the first publish."""
    return db.one("SELECT b.version, b.contracts FROM bundle_pointer p"
                  " JOIN contract_bundles b ON b.version = p.version")


# The bundle the process serves. `bundles.current().for_path(...)` in Listing 3.1.
bundles = BundleStore()
