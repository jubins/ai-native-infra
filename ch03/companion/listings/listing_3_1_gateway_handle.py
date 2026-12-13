"""Listing 3.1 A gateway handler that checks each request against the published contract.

The runnable version is ../build/app/gateway/handler.py.
"""
from build_helpers import (bundles, error_response, forward)  # noqa: F401


def handle(request):
    contract = bundles.current().for_path(request.path)        #A
    errors   = contract.validate(request)                      #B
    if errors:
        return error_response(422, type="validation_error",
                              field=errors[0].field,
                              hint=errors[0].hint)             #C
    request = contract.apply_mapping(request)                  #D
    response = forward(request, contract.service)
    return contract.apply_mapping(response, reverse=True)      #E

# #A The bundle is the published set of contracts, loaded into memory. Looking it up
#    costs no network call.
# #B Validation reads the schema only. It does NOT call a model.
# #C Every service now returns the same error format for bad input, because the
#    gateway writes it.
# #D Field mappings between versions come from the same bundle, so an old field name
#    is rewritten before the service sees it.
# #E The response passes back through the mapping, so an old client receives the field
#    names it expects.
