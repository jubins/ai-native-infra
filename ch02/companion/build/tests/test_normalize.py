"""Listing 2.6 and section 2.4.2: normalization, signatures and the token budget."""
from normalize import (build_triage_prompt, count_tokens, event_time, normalize,
                       signature_of)

# The two lines from section 2.4.2, each as one log line.
LINE_A = "2026-11-05T10:15:01Z orders-pod-a12 ERROR payment timeout trace=ab12 waiting=143"
LINE_B = "2026-11-05T10:15:02Z orders-pod-b18 ERROR payment timeout trace=cd34 waiting=151"


def test_both_lines_share_the_chapter_signature():
    expected = "<ts> orders-pod-<pod> ERROR payment timeout trace=<id> waiting=<n>"
    assert signature_of(LINE_A) == expected
    assert signature_of(LINE_B) == expected


def test_prompt_form_keeps_counters():
    assert normalize(LINE_A) == "<ts> orders-pod-<pod> ERROR payment timeout trace=<id> waiting=143"


def test_hex_ids_need_a_digit_so_words_survive():
    line = "2026-11-05T10:15:01Z catalog-pod-c01 ERROR add to cart failed for decade trace=4bf92f3577b34da6a3ce929d0e0e4736"
    out = normalize(line)
    assert "add to cart failed for decade" in out
    assert out.endswith("trace=<id>")


def test_service_line_signature_masks_waiting_and_idle():
    line = ("2026-11-05T10:15:01Z orders-pod-a12 ERROR timeout acquiring a connection from the pool "
            "route=/orders/{id} db=orders trace=4bf92f3577b34da6a3ce929d0e0e4736 waiting=143 idle=0")
    other = line.replace("a12", "x07").replace("waiting=143", "waiting=57").replace("4bf9", "9ab1")
    assert signature_of(line) == signature_of(other)
    assert "waiting=<n> idle=<n>" in signature_of(line)


def test_event_time_is_kept_as_metadata():
    assert event_time(LINE_A) == "2026-11-05T10:15:01Z"
    prompt = build_triage_prompt(LINE_A, [])
    assert "Event time (metadata): 2026-11-05T10:15:01Z" in prompt
    assert "Log line: <ts> orders-pod-<pod>" in prompt


def test_budget_drops_least_similar_incidents_first():
    incidents = [{"summary": f"incident {i} " + "x" * 1500} for i in range(5)]
    prompt = build_triage_prompt(LINE_A, incidents)
    assert "incident 0" in prompt and "incident 1" in prompt
    assert "incident 4" not in prompt
    assert count_tokens([prompt]) <= 1200
