"""Listing 5.1 Matching a delivery note to an event type.

The runnable version is ../build/app/router/routing.py.
"""
from datetime import timedelta

from build_helpers import (Derived, Nothing, Retry, cache, embed, normalize)  # noqa: F401


THRESHOLD, MARGIN = 0.60, 0.05              # starting values      #A
def derive(event, table):
    note = event.delivery_note
    if not note:
        return Nothing(reason="no_note")
    if (hit := cache.get(normalize(note), table.version)):
        return hit
    vector = embed(note, timeout_s=0.25, retries=1,
                   deadline=event.polled_at + timedelta(seconds=1))   #B
    if vector is None:
        return Retry(topic="orders.notes.retry")                     #C
    best, second = table.nearest(vector, k=2)
    if best.score < THRESHOLD:
        return Nothing(reason="below_threshold")
    if best.score - second.score < MARGIN:
        return Derived("orders.note_needs_review", candidates=[best, second])
    return Derived(best.topic, type=best.id, score=best.score)       #D

# #A Taken from the semantic gateway. Feedback from readers adjusts them later.
# #B The deadline limits how long one event can hold up its partition. Two 250 ms
#    attempts fit inside it.
# #C Nobody is waiting for an answer, and a failure can be retried later. Orders is
#    unaffected.
# #D The router publishes a fact about the note. It never decides who reads it.
