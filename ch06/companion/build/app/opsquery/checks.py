"""Checks on model-drafted queries (listing 6.4, #A and #B). Pure code, no I/O.

A PromQL draft may use only metrics and labels in the catalog, allowlisted
functions and ranges up to six hours. A log query must be one SELECT that
reads error_logs and nothing else.
"""
import re

FUNCTIONS = {
    "sum", "avg", "min", "max", "count", "topk", "bottomk", "quantile", "rate", "irate",
    "increase", "delta", "deriv", "abs", "clamp_min", "clamp_max", "round", "histogram_quantile",
    "avg_over_time", "max_over_time", "min_over_time", "sum_over_time", "count_over_time",
    "last_over_time", "vector", "scalar", "time", "sort", "sort_desc", "label_replace", "absent",
    "predict_linear",
}
KEYWORDS = {"by", "without", "on", "ignoring", "group_left", "group_right", "and", "or",
            "unless", "bool", "offset", "inf", "nan"}
_DURATION = re.compile(r"(\d+)(ms|s|m|h|d|w|y)")
_UNIT_S = {"ms": 0.001, "s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800, "y": 31536000}
_WRITE = re.compile(r"\b(insert|update|delete|drop|alter|create|grant|revoke|truncate|copy|"
                    r"set|call|do|vacuum|lock|pg_sleep)\b", re.I)


def duration_s(text):
    total, pos = 0.0, 0
    for m in _DURATION.finditer(text):
        if m.start() != pos:
            return None
        total += int(m.group(1)) * _UNIT_S[m.group(2)]
        pos = m.end()
    return total if pos == len(text) and pos else None


def check_promql(expr, metrics, labels, max_range_s, range_minutes=15):
    """Return a problem string, or None when the draft may run."""
    if not expr or len(expr) > 1000:
        return "empty_or_too_long"
    if range_minutes * 60 > max_range_s:
        return "range_too_long"
    for d in re.findall(r"\[([^\]]+)\]", expr):
        span = d.split(":")[0]
        s = duration_s(span.strip())
        if s is None:
            return f"bad_range:{d}"
        if s > max_range_s:
            return "range_too_long"
    stripped = re.sub(r'"(?:[^"\\]|\\.)*"', '""', expr)            # string literals
    for block in re.findall(r"\{([^}]*)\}", stripped):
        for name in re.findall(r"([a-zA-Z_][a-zA-Z0-9_]*)\s*(?:=~|!~|!=|=)", block):
            if name != "__name__" and name not in labels:
                return f"unknown_label:{name}"
    no_blocks = re.sub(r"\{[^}]*\}", "", stripped)
    no_blocks = re.sub(r"\[[^\]]*\]", "", no_blocks)
    # by (...) / without (...) / on (...) hold label names, not metrics
    for grouping in re.findall(r"\b(?:by|without|on|ignoring|group_left|group_right)\s*\(([^)]*)\)",
                               no_blocks):
        for name in re.findall(r"[a-zA-Z_][a-zA-Z0-9_]*", grouping):
            if name not in labels:
                return f"unknown_label:{name}"
    no_blocks = re.sub(r"\b(by|without|on|ignoring|group_left|group_right)\s*\([^)]*\)", " ",
                       no_blocks)
    for m in re.finditer(r"[a-zA-Z_:][a-zA-Z0-9_:]*", no_blocks):
        word = m.group(0)
        rest = no_blocks[m.end():].lstrip()
        if rest.startswith("("):
            if word not in FUNCTIONS:
                return f"function_not_allowed:{word}"
            continue
        if word.lower() in KEYWORDS or duration_s(word) is not None:
            continue
        if word not in metrics:
            return f"unknown_metric:{word}"
    return None


def check_sql(sql):
    """One read of error_logs. Return a problem string or None."""
    s = sql.strip().rstrip(";").strip()
    if ";" in s:
        return "more_than_one_statement"
    if not re.match(r"(?is)^select\b", s):
        return "not_a_select"
    if _WRITE.search(s):
        return "write_keyword"
    tables = re.findall(r"(?i)\b(?:from|join)\s+([a-zA-Z_][a-zA-Z0-9_.]*)", s)
    if not tables or any(t.lower() != "error_logs" for t in tables):
        return "table_not_allowed"
    return None
