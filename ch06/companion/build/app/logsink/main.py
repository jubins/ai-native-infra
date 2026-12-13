"""The error-log sink: keeps the last seven days of logs.errors in error_logs."""
import datetime
import json

from common import bus, config, db, telemetry

telemetry.setup("log-sink")

if __name__ == "__main__":
    c = bus.consumer("log-sink", [config.LOGS_TOPIC])
    last_prune = datetime.datetime.min
    while True:
        msgs = c.consume(num_messages=200, timeout=1.0)
        for m in msgs:
            if m.error():
                continue
            r = json.loads(m.value())
            db.execute("INSERT INTO error_logs (at, service, message, signature, trace_id, span_id,"
                       " order_id) VALUES (%s,%s,%s,%s,%s,%s,%s)",
                       (r["at"], r["service"], r["message"], telemetry.signature_of(r["message"]),
                        r.get("trace_id"), r.get("span_id"), r.get("order_id")))
        if msgs:
            c.commit(asynchronous=False)
        if datetime.datetime.now() - last_prune > datetime.timedelta(hours=1):
            db.execute("DELETE FROM error_logs WHERE at < now() - interval '7 days'")
            last_prune = datetime.datetime.now()
