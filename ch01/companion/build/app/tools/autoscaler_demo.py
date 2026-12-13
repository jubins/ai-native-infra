"""Listing 1.3 on the two cases from section 1.5.2, plus a model outage.

    python -m tools.autoscaler_demo

1. 03:00, a nightly batch job pushes CPU to 78 percent while traffic is flat.
2. Requests pile up waiting on the database while CPU stays at 65 percent.
3. The same as case 2, with the model unavailable: the static rule decides.
"""
from common import config, usage
from autoscaler.decide import Context, Metrics, should_scale_up, static_rule

CASES = [
    ("nightly batch job at 03:00",
     Metrics(cpu_percent=78, request_rate_rps=900, request_rate_change_pct=0,
             queue_depth=0, p95_latency_ms=45),
     Context(time_of_day="03:00", pods=6, notes="nightly batch job running")),
    ("requests waiting on the database",
     Metrics(cpu_percent=65, request_rate_rps=4100, request_rate_change_pct=5,
             queue_depth=450, p95_latency_ms=820),
     Context(time_of_day="14:20", pods=6, notes="")),
]


def show(label, decision):
    conf = "-" if decision.confidence is None else f"{decision.confidence:.2f}"
    print(f"    {label:<15} scale_up={str(decision.scale_up):<5} confidence={conf:<5} "
          f"{decision.reason}")


def main():
    print(f"MODEL_PROVIDER={config.MODEL_PROVIDER}")
    for name, m, c in CASES:
        print(f"  {name}: cpu={m.cpu_percent:g}%  queue_depth={m.queue_depth}  "
              f"rate change={m.request_rate_change_pct:+g}%")
        show("static_rule", static_rule(m))
        show("should_scale_up", should_scale_up(m, c))
    name, m, c = CASES[1]
    saved = config.MODEL_PROVIDER
    config.MODEL_PROVIDER = "none"          # the model is unavailable
    print(f"  {name}, model unavailable:")
    show("should_scale_up", should_scale_up(m, c))
    config.MODEL_PROVIDER = saved
    usage.flush()


if __name__ == "__main__":
    main()
