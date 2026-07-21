"""
Listing 1.1 — A structured LLM call with Gemini.

Demonstrates the fundamental pattern of AI-native infrastructure:
send unstructured operational data to an LLM, receive structured
output back.

Run:
    export GEMINI_API_KEY="your-key"
    pip install google-generativeai==0.8.0
    python listing_1_1_structured_llm_call.py
"""
import google.generativeai as genai
import json, os

genai.configure(api_key=os.environ["GEMINI_API_KEY"])
model = genai.GenerativeModel("gemini-3.1-flash-lite")            #A

log_line = """
2026-03-14 02:13:45 ERROR PaymentService - Timeout
waiting for response from stripe-api.internal:443.
Retry attempt 3/3 failed. Transaction tx_8f2a91
will be marked as UNKNOWN.
"""                                                               #B

prompt = f"""Analyze this log entry and return JSON
with these fields:
- severity: one of "low", "medium", "high", "critical"
- component: the service or component that produced the error
- root_cause: one-sentence summary of the likely root cause
- suggested_action: one-sentence recommended action

Log entry: {log_line}
Return only valid JSON, no markdown formatting."""                 #C

response = model.generate_content(prompt)
analysis = json.loads(response.text)                              #D
print(json.dumps(analysis, indent=2))

#A Instantiates the Gemini flash-lite model.
#B A real infrastructure log line, not a synthetic example — the timeout and
#  retry exhaustion pattern shown here is what production payment failures
#  actually look like.
#C The four fields requested map directly onto the AI MAY quadrant from
#  Figure 1.3 — severity and root cause inform a decision, but nothing in
#  this schema authorizes an action on its own.
#D Parsing raises immediately on malformed output rather than passing bad
#  data downstream — this is the smallest possible version of the fallback
#  discipline the guardrail spec formalizes.
