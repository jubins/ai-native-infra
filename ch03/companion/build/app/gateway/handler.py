"""Listing 3.1: the gateway handler that checks each request against the contract.

    def handle(request):
        contract = bundles.current().for_path(request.path)        #A
        errors   = contract.validate(request)                      #B
        if errors:
            return error_response(422, type = "validation_error",
                                  field = errors[0].field,
                                  hint  = errors[0].hint)          #C
        request = contract.apply_mapping(request)                  #D
        response = forward(request, contract.service)
        return contract.apply_mapping(response, reverse = True)    #E

There is no model client anywhere in the gateway package; tests/test_gateway.py
asserts that nothing here imports common.model.
"""
import time

from contracts.bundle import Message, bundles
from contracts.errors import error_response

from . import stats


def _error_message(status, body, version):
    return Message(status=status, body=body, rejected=True,
                   headers={"X-Contract-Version": str(version) if version else ""})


async def handle(request, forward, store=None):
    """`forward(request, service)` is the upstream call; it returns a Message."""
    started = time.perf_counter()
    bundle = (store or bundles).current()
    contract = bundle.for_path(request.path)                            # A: in memory
    errors = contract.validate(request)                                 # B: schema only
    if errors:
        first = errors[0]
        status, body = error_response(422, type="validation_error",     # C: one error shape
                                      error_code=first.error_code, message=first.message,
                                      field=first.field, hint=first.hint)
        stats.record_check((time.perf_counter() - started) * 1000, rejected=True)
        return _error_message(status, body, bundle.version)
    request = contract.apply_mapping(request)                           # D: by lookup
    check_ms = (time.perf_counter() - started) * 1000
    upstream_started = time.perf_counter()
    response = await forward(request, contract.service)
    upstream_ms = (time.perf_counter() - upstream_started) * 1000
    response.mappings = request.mappings
    response = contract.apply_mapping(response, reverse=True)           # E: old names back
    response.headers["X-Contract-Version"] = str(bundle.version) if bundle.version else ""
    stats.record_check(check_ms, rejected=False,
                       gateway_ms=(time.perf_counter() - started) * 1000 - upstream_ms)
    return response
