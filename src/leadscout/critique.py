"""Week 7: self-critique and revise proposals, v2 prompt."""
import json, os, time
from pathlib import Path

import pandas as pd
from urllib import request

ROOT = Path(__file__).resolve().parents[2]

from proposal_generator import Proposal  # reuse the week-6 contract


CRITIQUE_PROMPT = """You are a tough sales director reviewing a draft proposal written by a junior.
Check it against these criteria:
R1 scope matches the lead's actual need (not generic)
R2 service_fit consistent with the need
R3 timeline plausible for the scope
R4 price realistic (PKR 300000-4000000 total) and low < high
R5 no invented client facts (no company names, no assumed tech stack)
R6 next step concrete (a meeting with a proposed agenda, not a platitude)

Lead: {lead}

Draft: {draft}

service_fit must be exactly one of: "ai_automation" (chatbot, invoice automation,
sales/analytics dashboard) or "web_backend" (backend redesign, cloud/data-pipeline migration).

Reply with JSON only: {{"critique": ["one string per criterion that fails, or 'none'"],
"revised": {{...the full corrected proposal JSON, same schema and keys as the draft...}}}}"""


def ask(content):
    body = json.dumps({
        "model": os.getenv("GROQ_MODEL", "openai/gpt-oss-20b"),
        "messages": [{"role": "user", "content": content}],
        "temperature": 0,
        "response_format": {"type": "json_object"},
    }).encode()
    req = request.Request("https://api.groq.com/openai/v1/chat/completions",
                          data=body,
                          headers={"Authorization": f"Bearer {os.environ['GROQ_API_KEY']}",
                                   "Content-Type": "application/json",
                                   "User-Agent": "leadscout-critique/1.0"})
    reply = json.loads(request.urlopen(req, timeout=60).read())["choices"][0]["message"]["content"]
    return json.loads(reply)


def main():
    outdir = ROOT / "data" / "proposals_v2"
    outdir.mkdir(exist_ok=True)
    leads = pd.read_csv(ROOT / "data" / "synthetic_leads.csv").merge(
        pd.read_csv(ROOT / "data" / "labels.csv"), on="lead_id")
    hot = leads[leads["temperature"] == "hot"].head(20).set_index("lead_id")

    n_ok = 0
    log = []
    for path in sorted((ROOT / "data" / "proposals").glob("*_proposal.json")):
        lead_id = path.stem.replace("_proposal", "")
        lead_text = (f"lead_id: {lead_id} | need: {hot.loc[lead_id, 'need']} | "
                     f"budget: {hot.loc[lead_id, 'budget_band']} | "
                     f"timeline_weeks: {hot.loc[lead_id, 'timeline_weeks']}")
        base = CRITIQUE_PROMPT.format(lead=lead_text, draft=path.read_text())
        last_err, done = None, False
        for attempt in range(2):  # one retry on validation failure, as in week 6
            prompt = base if attempt == 0 else (
                f"{base}\n\nYour previous JSON failed validation: {last_err}. "
                "Fix it and return JSON only.")
            for sleep_s in [0, 10, 25, 50]:
                if sleep_s:
                    print(f"  rate limited, waiting {sleep_s}s...")
                    time.sleep(sleep_s)
                try:
                    result = ask(prompt)
                    revised = Proposal(**result["revised"]).model_dump()
                    (outdir / f"{lead_id}_proposal.json").write_text(
                        json.dumps(revised, indent=2))
                    print(f"ok {lead_id} (attempts: {attempt + 1}) | critique: {result['critique']}")
                    log.append({"lead_id": lead_id, "valid": True, "attempts": attempt + 1,
                                "critique": " || ".join(map(str, result["critique"]))})
                    n_ok += 1
                    done = True
                    break
                except Exception as e:
                    last_err = str(e)
                    if "429" not in last_err and "rate_limit" not in last_err:
                        break  # not a rate-limit problem, go to the validation retry
            if done:
                break
            time.sleep(8)
        if not done:
            print(f"FAILED {lead_id} after retry: {last_err}")
            log.append({"lead_id": lead_id, "valid": False, "attempts": 2,
                        "critique": f"ERROR: {last_err}"})
        time.sleep(8)

    pd.DataFrame(log).to_csv(ROOT / "data" / "critique_log.csv", index=False)
    print(f"\n{n_ok}/20 v2 drafts in data/proposals_v2/")


if __name__ == "__main__":
    main()
