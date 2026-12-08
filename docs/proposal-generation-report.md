# Proposal Generation — Week 6

## Result

20 drafts generated for all 20 hot leads. **Every stored file re-read from
disk and re-validated against the Pydantic schema: 20/20 valid JSON.**

| Attempts | Count |
|---|---|
| First-try valid | 16 |
| Fixed on retry (validation error fed back) | 4 |
| Failed after retry | 0 |

Generation log: `data/proposal_generation_log.csv`. Drafts: `data/proposals/`.

## The contract: Pydantic schema

The schema (in `src/leadscout/proposal_generator.py`) is the agreement between
the generator and everything downstream:

- `service_fit` constrained by regex to `ai_automation|web_backend` — blocks
  free-text service names like "AI & Automation Consulting"
- `timeline_weeks`: integer 1–26 — blocks "6-8 weeks" (a string) and nonsense
  like 100 weeks
- `price_range_pkr`: tuple of ints with `low < high` — blocks swapped or
  string prices
- `scope` (3–6 items) and `deliverables` (3–8 items) with no empty entries —
  blocks lazy one-bullet proposals
- `assumptions` (min 2) forces the model to surface what it is guessing

## Retry on validation failure

On failure, the retry prompt includes the exact validation error, e.g.
"price low must be < price high" — feeding the error back is what makes the
second attempt succeed (4/4 retries succeeded this way). Hard cap: one retry,
then the lead is logged as failed rather than looping.

## Operational lesson: rate limits

First run: 14/20 failed with HTTP 429 (Groq free tier = 8,000 tokens/minute;
each proposal prompt is ~1,250 tokens, and the retry doubled the burn). Fix:
8-second pacing between calls plus exponential backoff (10/25/50s) on 429.
The fixed run completed 20/20. Free-tier LLM work is a throughput problem,
not just an accuracy problem.

## Example draft (lead-0011, customer support chatbot)

Title: "Customer Support Chatbot Development Proposal" · 5 weeks ·
PKR 1,200,000–2,000,000 · 4 scope items · 5 deliverables · 2 assumptions ·
next step: kickoff meeting. Full file: `data/proposals/lead-0011_proposal.json`.

## Caveats

- Prices and timelines are LLM estimates inside a wide instructed band —
  drafts, not quotations. A human reviews before anything is sent.
- `client_name` is a placeholder ("Client") because the source data has no
  company field; in production this comes from the CRM record.
- All 20 drafts came from hot leads on synthetic data; real leads will need
  prompt guards against hallucinated client details.