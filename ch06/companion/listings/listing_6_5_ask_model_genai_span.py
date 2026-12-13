"""Listing 6.5 ask_model with a GenAI span and a usage row.

The chapter's listing as Python. The runnable version is
../build/app/common/model.py (ask_model and embed).
"""
from opentelemetry import trace
from opentelemetry.trace import SpanKind

from build_helpers import MODEL_NAME, PROVIDER, call_inside_envelope, caller_name, db  # noqa: F401

tracer = trace.get_tracer("listing-6-5")


def ask_model(prompt, schema, timeout_s, fallback, min_confidence=0.0,
              domain_check=None, retries=1, component=None):
    component = component or caller_name()
    with tracer.start_as_current_span(f"chat {MODEL_NAME}", kind=SpanKind.CLIENT) as span:  #A
        span.set_attribute("gen_ai.operation.name", "chat")
        span.set_attribute("gen_ai.provider.name", PROVIDER)
        span.set_attribute("gen_ai.request.model", MODEL_NAME)
        result = call_inside_envelope(prompt, schema, timeout_s,
                                      fallback, min_confidence,
                                      domain_check, retries)
        span.set_attribute("gen_ai.usage.input_tokens", result.input_tokens)
        span.set_attribute("gen_ai.usage.output_tokens", result.output_tokens)
        span.set_attribute("app.answer_source", result.source)            #B
        if result.error:
            span.set_attribute("error.type", result.error.type)
        db.insert("model_usage", component, MODEL_NAME, result.tokens,
                  result.latency_ms, result.source, result.reason)        #C
        return result

# #A Span and attribute names follow the GenAI conventions. Any OpenTelemetry backend can read them.
# #B Model or fallback. No convention covers this field yet, and alerts on agent health depend on it.
# #C One row per call, written even when the call falls back. Token totals per
#    component come from this table.
