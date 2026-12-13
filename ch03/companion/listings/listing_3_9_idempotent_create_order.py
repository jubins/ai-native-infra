"""Listing 3.9 Claiming the idempotency key in the same transaction as the order.

The chapter 3 build does not include a runnable version.
"""
from build_helpers import (created, db, error_response, from_request, replay,  # noqa: F401
                           serialize, sha256)


def create_order(request):
    key = request.headers["Idempotency-Key"]
    with db.transaction():
        claimed = db.insert_if_absent("idempotency", key=key,
                                      body_hash=sha256(request.body))    #A
        if not claimed:
            stored = db.get("idempotency", key)
            if stored.body_hash != sha256(request.body):
                return error_response(422, "IDEMPOTENCY_KEY_REUSED")  #B
            return replay(stored.response)                      #C
        order = db.insert("orders", from_request(request))
        db.update("idempotency", key, response=serialize(order))    #D
    return created(order)

# #A The insert either claims the key or reports it taken. A unique index makes this
#    safe under concurrency.
# #B The same key with a different body is a caller bug. It is rejected and never
#    treated as a replay.
# #C The stored response is returned as it was, with an Idempotent-Replay header
#    added.
# #D Key, order and response commit together. Keys expire after 24 hours.
