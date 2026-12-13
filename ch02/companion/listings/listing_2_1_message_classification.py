"""Listing 2.1 Asking for a structured answer.

The chapter 2 build does not include a runnable version.
"""
from build_helpers import (CLASSIFY_INSTRUCTIONS, Schema, message, model_client,  # noqa: F401
                           number, one_of, optional, text)


class MessageClassification(Schema):
    intent: one_of("order_status", "refund", "product_question", "other")   #A
    urgency: one_of("low", "normal", "high")
    order_id: optional(text(max_length=20))
    summary: text(max_length=200)                            #B
    confidence: number(min=0, max=1)

response = model_client.generate(
    model="medium-model", system=CLASSIFY_INSTRUCTIONS,
    input=message, response_schema=MessageClassification,      #C
    max_output_tokens=150, temperature=0)
answer = MessageClassification.validate_json(response.text)  #D

# #A A fixed list of allowed values. Code can branch on "order_status". It cannot
#    branch reliably on a sentence that describes the same intent in different words.
# #B A length cap keeps the answer short, which keeps decode time and output tokens
#    down.
# #C Most providers accept the schema as JSON Schema and constrain generation to match
#    it.
# #D The caller validates as well. The provider's constraint lowers the error rate,
#    and the caller's own check is the one that counts.
