"""Alertmanager's webhook receivers.

/firing copies every notification to alerts.firing and alert_history; the
investigation agent reads the topic. /page/<receiver> stands in for the
paging service and records who was paged. /ticket records tickets.
"""
from common import bus, config, db, telemetry
from common.http import serve

telemetry.setup("alerthooks")
producer = bus.producer()


def _alerts(body):
    for a in body.get("alerts", []):
        labels = a.get("labels", {})
        yield a, labels


def firing(path, query, body, headers):
    for a, labels in _alerts(body):
        db.execute("INSERT INTO alert_history (alertname, service, team, severity, status,"
                   " fingerprint, starts_at, labels) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                   (labels.get("alertname"), labels.get("service"), labels.get("team"),
                    labels.get("severity"), a.get("status"), a.get("fingerprint"),
                    a.get("startsAt"), db.jsonb(labels)))
        bus.send(producer, config.ALERTS_TOPIC, labels.get("service", ""),
                 {"status": a.get("status"), "labels": labels,
                  "annotations": a.get("annotations", {}), "startsAt": a.get("startsAt"),
                  "fingerprint": a.get("fingerprint")})
    producer.flush(5)
    return 200, {"ok": True}


def page(path, query, body, headers):
    receiver = path.rsplit("/", 1)[-1]
    for a, labels in _alerts(body):
        if a.get("status") == "firing":
            db.execute("INSERT INTO pages (receiver, alertname, service, fingerprint)"
                       " VALUES (%s,%s,%s,%s)",
                       (receiver, labels.get("alertname"), labels.get("service"), a.get("fingerprint")))
            telemetry.log.info("PAGE %s: %s (%s)", receiver, labels.get("alertname"), labels.get("service"))
    return 200, {"ok": True}


def ticket(path, query, body, headers):
    for a, labels in _alerts(body):
        if a.get("status") == "firing":
            db.execute("INSERT INTO tickets (alertname, service) VALUES (%s,%s)",
                       (labels.get("alertname"), labels.get("service")))
    return 200, {"ok": True}


if __name__ == "__main__":
    serve(8070, {("POST", "/firing"): firing, ("POST", "/page/"): page, ("POST", "/ticket"): ticket})
