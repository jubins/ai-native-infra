"""A tiny threaded JSON HTTP server, enough for the build's internal APIs."""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse


def serve(port, routes):
    """routes: {(method, prefix): fn(path, query, body, headers) -> (status, dict)}"""

    class Handler(BaseHTTPRequestHandler):
        def _go(self, method):
            url = urlparse(self.path)
            length = int(self.headers.get("content-length") or 0)
            raw = self.rfile.read(length) if length else b""
            try:
                body = json.loads(raw) if raw else {}
            except json.JSONDecodeError:
                body = {}
            for (m, prefix), fn in routes.items():
                if m == method and url.path.startswith(prefix):
                    status, payload = fn(url.path, parse_qs(url.query), body, self.headers)
                    break
            else:
                status, payload = 404, {"error": "not found"}
            data = json.dumps(payload, default=str).encode()
            self.send_response(status)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            self._go("GET")

        def do_POST(self):
            self._go("POST")

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    server.daemon_threads = True
    server.serve_forever()
