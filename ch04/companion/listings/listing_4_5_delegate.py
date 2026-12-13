"""Listing 4.5 Delegating a task and handling every state.

The chapter 4 build does not include a runnable version.
"""
from build_helpers import (Escalate, a2a, ask_customer, backoff, now, order_message,  # noqa: F401
                           sleep, tasks)


def delegate(agent, order, deadline):
    task = a2a.send_message(agent, order_message(order),
                            return_immediately=True)            #A
    tasks.save(order.id, task.id)                               #B
    while now() < deadline:
        task = a2a.get_task(agent, task.id)
        if task.state == "COMPLETED":
            return task.artifacts
        if task.state == "INPUT_REQUIRED":
            answer = ask_customer(task.status.message)          #C
            a2a.send_message(agent, answer, task_id=task.id)
        elif task.state == "AUTH_REQUIRED":
            return Escalate("auth_required", task.id)
        elif task.state in ("FAILED", "REJECTED", "CANCELED"):
            return Escalate(task.state, task.id)                #D
        sleep(backoff())
    a2a.cancel_task(agent, task.id)                             #E
    return Escalate("deadline", task.id)

# #A The default is to block until the task ends. Returning at once keeps a long
#    shipment from holding a connection open.
# #B The task ID is saved before anything else happens. A caller that restarts finds
#    the task again instead of sending a second request to ship the same order.
# #C The question goes to the customer. The assistant relays it and never answers it
#    itself.
# #D Failure, rejection and cancellation all end with a person or a workflow deciding
#    the next step.
# #E A task that outlives its deadline is canceled explicitly, so the fulfillment
#    agent stops working on it.
