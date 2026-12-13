"""Listing 5.4 An event-type entry and the audit column.

The runnable version is ../build/registry/event-types/address-correction.yaml, with
the column in ../build/db/init.sql.
"""

EVENT_TYPE = """
# registry/event-types/address-correction.yaml, reviewed like code   #A
id:          event:address-correction
kind:        event_type
topic:       orders.address_correction_requested
priority:    urgent                                                 #B
description: Delivery notes that correct the address or delivery
             details of a confirmed order before dispatch.
does_not:    Does NOT cover returns, refunds or changes after dispatch.
examples:    ["wrong flat number, it is 12B", "please use my new postcode"]
owner:       orders
"""

AUDIT_COLUMN = """
ALTER TABLE routing_audit ADD COLUMN source TEXT;  -- topic/partition/offset #C
"""

# #A The refresher job embeds the description and examples and writes the row.
# #B The priority a match can suggest. Only a reviewed entry can carry one.
# #C The build's only schema change. Rows written by the gateway leave it empty.
