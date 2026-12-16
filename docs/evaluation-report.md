# Critique and Revision — Week 7

## Rubric
See docs/rubric.md — 6 criteria, pass = at least 5/6, all scored by hand.

## Before and after

| Version | Pass rate | Most-failed criterion |
|---|---|---|
| v1 (week 6 drafts) | 19/20 (95%) | R3 timeline (5 fails), then R2 service_fit (4) |
| v2 (after critique pass) | 20/20 (100%) | R3 timeline (3 fails) |

## What the critique pass changed
- Common critiques returned: R6 "next step not concrete" (18/20 drafts), R2 "service_fit
  inconsistent" (4/20, the four dashboard leads), R3 "timeline unrealistic" (2/20). R1, R4
  and R5 were never raised.
- What the revision fixed:
  - R2 went from 4 fails to 0: all four dashboard drafts (0003, 0006, 0016, 0049) moved from
    web_backend to ai_automation.
  - R3 went from 5 fails to 3: lead-0036 went from 2 to 4 weeks and lead-0042 from 4 to 6 weeks.
  - lead-0003, the only v1 draft that failed overall, now passes. Its need was checked and
    really is a sales dashboard, so there is no lead mix-up.
  - Most next steps became a dated kickoff with a numbered agenda. This is better quality, but
    the score doesn't change, because "Schedule kickoff meeting" was already scored as concrete.
- What it didn't fix:
  - R3 is still wrong on lead-0003 and lead-0041 (2 weeks each) and lead-0017 (a 4-week plan
    that contains 4 weeks of support). The model keeps the lead's requested timeline; on
    lead-0041 the first run's critique even said R3 failed, and the draft still came back with
    2 weeks.
  - New problem: lead-0029 came back with an empty client_name.

## Prompt improvements made
- Rubric criteria embedded in the critique prompt (this was the lever). The revised JSON goes
  through the same week-6 Pydantic contract, so the critique never relaxes validation.
- Explicit service_fit values and mapping. The first run without it gave only 14/20 valid
  drafts: the model invented values like "dashboard" and "data_pipeline_migration", and one
  request failed with an HTTP 400 error. Adding one line listing the allowed values and which
  needs go with each gave 20/20 valid, and R2 was then flagged on exactly the four dashboard
  leads.
- One retry on validation failure (as in week 6). Added, but never needed in the final run.
- Didn't help enough: naming R3 in the prompt fixed only 2 of the 5 bad timelines.

## Conclusion
Done when: >=80% pass with before/after shown. Done: 20/20 (100%) in v2, up from 19/20 (95%).
v1 already met the bar, so the gain shows mainly in the targeted criteria (R2: 4 → 0, R3: 5 → 3).
Next: give the critique prompt minimum durations (cloud migration ≥ 4 weeks, production chatbot
≥ 3 weeks), require a non-empty client_name in the contract, and make R6 in the rubric require
a date or agenda.
