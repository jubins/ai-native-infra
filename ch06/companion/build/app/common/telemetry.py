"""OpenTelemetry setup, trace context in Kafka headers, and ERROR lines.

Every service calls `setup()` once. Spans and metrics leave through OTLP to
the Collector, which forwards spans to Jaeger and metrics to Prometheus.
`error()` writes an ERROR line to stdout, counts it in log_errors_total and
publishes it to logs.errors with the trace and order IDs it knows.
"""
import datetime
import json
import logging
import re
import sys

from opentelemetry import metrics, propagate, trace
from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

from . import config

_errors = None
_producer = None
log = logging.getLogger("svc")


def setup(service):
    """Configure tracing, metrics and logging for one process."""
    global _errors
    config.SERVICE = service
    logging.basicConfig(level=logging.INFO, stream=sys.stdout,
                        format="%(asctime)s " + service + " %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    resource = Resource.create({"service.name": service})
    tp = TracerProvider(resource=resource)
    tp.add_span_processor(BatchSpanProcessor(
        OTLPSpanExporter(endpoint=f"{config.OTLP_ENDPOINT}/v1/traces"), schedule_delay_millis=1000))
    trace.set_tracer_provider(tp)
    reader = PeriodicExportingMetricReader(
        OTLPMetricExporter(endpoint=f"{config.OTLP_ENDPOINT}/v1/metrics"),
        export_interval_millis=5000)
    metrics.set_meter_provider(MeterProvider(resource=resource, metric_readers=[reader]))
    _errors = meter().create_counter("log_errors_total", description="ERROR lines written")
    return tracer()


def tracer():
    return trace.get_tracer(config.SERVICE)


def meter():
    return metrics.get_meter(config.SERVICE)


# ---------------------------------------------------------------- Kafka headers

def inject_headers(headers=None):
    """W3C traceparent for the current span, as Kafka header pairs."""
    carrier = {}
    propagate.inject(carrier)
    out = dict(headers or {})
    out.update(carrier)
    return out


def context_from_kafka(msg):
    carrier = {k: (v.decode() if isinstance(v, bytes) else v) for k, v in (msg.headers() or [])}
    return propagate.extract(carrier)


def link_from_kafka(msg):
    """A span link to the producer's span, per the messaging conventions."""
    ctx = trace.get_current_span(context_from_kafka(msg)).get_span_context()
    return [trace.Link(ctx)] if ctx.is_valid else []


def current_ids():
    ctx = trace.get_current_span().get_span_context()
    if not ctx.is_valid:
        return None, None
    return format(ctx.trace_id, "032x"), format(ctx.span_id, "016x")


# ---------------------------------------------------------------- ERROR lines

_ID = re.compile(r"\b[0-9a-f]{16,32}\b|\b\d{3,}\b|\d{4}-\d\d-\d\dT[\d:.]+Z?")


def signature_of(message):
    """The line with timestamps and IDs replaced by placeholders."""
    return _ID.sub("<id>", message)


def error(message, order_id=None, **fields):
    trace_id, span_id = current_ids()
    record = {
        "at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "service": config.SERVICE, "level": "ERROR", "message": message,
        "trace_id": trace_id, "span_id": span_id,
        "order_id": str(order_id) if order_id is not None else None, **fields,
    }
    log.error(json.dumps(record))
    if _errors is not None:
        _errors.add(1, {"service": config.SERVICE})
    try:
        global _producer
        if _producer is None:
            from . import bus
            _producer = bus.producer()
        _producer.produce(config.LOGS_TOPIC, key=config.SERVICE, value=json.dumps(record).encode())
        _producer.poll(0)
    except Exception:          # a log line never breaks the caller
        pass
