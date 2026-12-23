# zalvantic-lead-scout-kashaf-ul-hassan

Lead Scout is an AI agent for incoming sales leads. It scores each lead
(hot / warm / cold), matches it to a service, drafts a validated proposal for the
hot ones, and waits for a human to approve before anything is sent.

```
collect -> label -> score -> draft + critique -> HUMAN APPROVES -> send
```

- **Collect:** the leads are synthetic for now (`src/leadscout/synth.py`, 220 rows in
  `data/synthetic_leads.csv`). Scraping real leads is the intended source and is not built yet.
- **Label:** `data/labels.csv`, following `docs/labelling-guide.md`.
- **Score:** LLM zero-shot prompt (`src/leadscout/llm_zero_shot.py`).
- **Draft:** week-6 generator, then the week-7 critique pass, both checked against the
  `Proposal` Pydantic model.
- **Approve and send:** the FastAPI service in `src/leadscout/workflow.py`. "Send" currently
  writes a markdown file; no email leaves the machine.

## Run it

From the repo root, with a Groq API key (it starts with `gsk_`):

```powershell
pip install -r requirements.txt
$env:GROQ_API_KEY = "gsk_..."
python -m uvicorn workflow:app --app-dir src/leadscout
```

In bash, use `export GROQ_API_KEY=gsk_...` instead. The model defaults to
`openai/gpt-oss-20b`; set `GROQ_MODEL` to change it. Interactive docs are at
<http://127.0.0.1:8000/docs>.

Runs are kept in memory: restarting the server forgets them, and it must run as a single
process (no `--workers`).

## Endpoints

The examples are for bash or Git Bash. In PowerShell, the `/docs` page is easier.

| Endpoint | What it does |
|---|---|
| `POST /submit` | Scores the lead and, if hot, drafts a proposal. Returns the result and a `review_url`. |
| `GET /review/{lead_id}` | Shows the score, draft, critique, status and any error. |
| `POST /approve/{lead_id}` | Records the human decision. Approval sends the summary. |

```bash
# 1. submit (budget_band: low|medium|high|unknown; timeline_weeks: 1-52, optional)
curl -X POST http://127.0.0.1:8000/submit -H "Content-Type: application/json" \
  -d '{"need": "We need a customer support chatbot. Please send a proposal.", "budget_band": "high", "timeline_weeks": 5}'

# 2. review, using the lead_id from step 1
curl http://127.0.0.1:8000/review/live-1a2b3c4d

# 3a. approve, optionally correcting fields of the draft
curl -X POST http://127.0.0.1:8000/approve/live-1a2b3c4d -H "Content-Type: application/json" \
  -d '{"approved": true, "edited_fields": {"timeline_weeks": 6}}'

# 3b. or reject
curl -X POST http://127.0.0.1:8000/approve/live-1a2b3c4d -H "Content-Type: application/json" \
  -d '{"approved": false}'
```

## Approval flow

```
received -> scored -> awaiting_approval -> approved   (summary written to the outbox)
               |              \---------> rejected   (human said no)
               \-> rejected                          (not hot, automatic)
any LLM step fails for good -> failed                (error shown in /review)
```

- Only `/approve` can send, and only for a lead in `awaiting_approval`. Any other status
  returns 409, so a lead cannot be sent twice.
- `edited_fields` accepts any `Proposal` field except `lead_id`. Edits are validated like the
  model's output; an invalid edit returns 422 and the lead keeps waiting.
- There is no login, so anyone who can reach the port can approve. Keep it on localhost.

## Failures and retries

- Each LLM call has a 10s timeout and up to 3 retries (after 1s, 4s, 16s) on 429, timeout or
  connection errors. Other HTTP errors, such as 401 for a bad key, fail at once.
- A reply that fails validation gets one retry with the error fed back.
- If a step still fails, `/submit` returns 200 with `status: "failed"` and the stored error.

To see it, run the demo. It starts its own server, first with no API key and then with an
invalid one, and checks that the lead fails cleanly while the API stays up:

```bash
python scripts/demo_failure.py
```

## Where things are

| Path | Contents |
|---|---|
| `logs/workflow.log` | One line per stage with the `lead_id`; also printed to the console. The API key is never logged. |
| `data/outbox/{lead_id}_summary.md` | Approved summaries ("sent"). |
| `docs/` | Weekly reports, labelling guide and rubric. |

## Results by week

| Week | Work | Result |
|---|---|---|
| 1 | Schema and synthetic data | 220 leads |
| 2 | Labelling guide and labels | 220 labelled, 30 relabelled blind |
| 3 | TF-IDF + logistic regression baseline | 0.877 temperature accuracy |
| 4 | Model comparison | LLM zero-shot **0.964** (MiniLM + LR: 0.873) |
| 5 | Error analysis | all 8 LLM errors trace to one ambiguous labelling rule |
| 6 | Proposal generator | **20/20** valid proposals |
| 7 | Critique and revision | rubric pass rate 19/20 -> 20/20 |
| 8 | This service | submit, review, approve |

These numbers come from synthetic, rule-labelled leads. Expect lower scores on real ones.
