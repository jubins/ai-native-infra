"""/ops/query: the control-plane route engineers and agents ask telemetry through."""
from common import telemetry
from common.http import serve
from .ask import ask_telemetry

tracer = telemetry.setup("ops-query")


def query(path, q, body, headers):
    question = (body or {}).get("question", "").strip()
    if not question:
        return 400, {"error": "question is required"}
    with tracer.start_as_current_span("POST /ops/query") as span:
        span.set_attribute("app.question", question[:200])
        return 200, ask_telemetry(question, component="ops-query")


if __name__ == "__main__":
    serve(8090, {("POST", "/ops/query"): query})
