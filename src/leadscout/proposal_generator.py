"""Week 6: draft a sales proposal from a qualified (hot) lead.

Structured generation: prompt -> JSON -> Pydantic validation -> one retry.
"""
import json
import os
import time
from pathlib import Path
from urllib import error, request

import pandas as pd
from pydantic import BaseModel, Field, field_validator

ROOT = Path(__file__).resolve().parents[2]
GROQ_CHAT_URL = "https://api.groq.com/openai/v1/chat/completions"

# ---------- the contract the model must satisfy ----------


class Proposal(BaseModel):
    lead_id: str
    client_name: str
    service_fit: str = Field(pattern="^(ai_automation|web_backend)$")
    title: str = Field(min_length=10, max_length=120)
    scope: list[str] = Field(min_length=3, max_length=6)
    deliverables: list[str] = Field(min_length=3, max_length=8)
    timeline_weeks: int = Field(ge=1, le=26)
    price_range_pkr: tuple[int, int]
    assumptions: list[str] = Field(min_length=2)
    next_step: str

    @field_validator("price_range_pkr")
    @classmethod
    def low_le_high(cls, v):
        if v[0] >= v[1]:
            raise ValueError("price low must be < price high")
        return v

    @field_validator("scope", "deliverables")
    @classmethod
    def no_empty_items(cls, v):
        if any(not s.strip() for s in v):
            raise ValueError("empty scope/deliverable item")
        return v


PROMPT = """You are a sales engineer at Zalvantic, an AI and web consultancy in Pakistan.
Draft a client-ready project proposal for the lead below.

Reply with JSON only, exactly this shape:
{{"lead_id": "...", "client_name": "...", "service_fit": "ai_automation|web_backend",
"title": "...", "scope": ["..."], "deliverables": ["..."],
"timeline_weeks": <int 1-26>, "price_range_pkr": [<low int>, <high int>],
"assumptions": ["..."], "next_step": "..."}}

Rules: service_fit and timeline must reflect the lead's request. Prices in PKR,
realistic for a small Pakistani consultancy (total 300000-4000000). Scope 3-6
bullet points, deliverables 3-8, assumptions at least 2. No text outside the JSON.

Lead:
{lead}"""


def ask(prompt_text):
    model = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")
    api_key = os.environ.get("GROQ_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("GROQ_API_KEY is not set in the current environment.")

    if "json" not in prompt_text.lower():
        prompt_text = f"{prompt_text}\n\nRespond with valid JSON only."

    body = json.dumps({
        "model": model,
        "messages": [{"role": "user", "content": prompt_text}],
        "temperature": 0,
        "response_format": {"type": "json_object"},
    }).encode("utf-8")

    req = request.Request(
        GROQ_CHAT_URL,
        data=body,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "User-Agent": "leadscout-proposals/1.0",
        },
    )

    try:
        with request.urlopen(req, timeout=30) as resp:
            resp_text = resp.read().decode("utf-8")
    except error.HTTPError as e:
        err_body = e.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {e.code} ({model} @ {GROQ_CHAT_URL}): {err_body}") from e

    content = json.loads(resp_text)["choices"][0]["message"]["content"]
    return json.loads(content)


def generate_with_retry(lead_text, lead_id):
    """Validate with Pydantic; retry once on validation failure; back off on rate limits."""
    base_prompt = PROMPT.format(lead=lead_text)
    last_err = None

    for attempt in range(2):
        current_prompt = (
            base_prompt
            if attempt == 0
            else (
                f"{base_prompt}\n\n"
                f"Your previous JSON failed validation: {last_err}. Fix it and return JSON only."
            )
        )
        for sleep_s in [0, 10, 25, 50]:  # 429 backoff, waits for the TPM window
            if sleep_s:
                print(f"  rate limited, waiting {sleep_s}s...")
                time.sleep(sleep_s)
            try:
                raw = ask(current_prompt)
                return Proposal(**raw).model_dump(), attempt + 1, None
            except Exception as e:
                last_err = str(e)
                if "429" not in last_err and "rate_limit" not in last_err:
                    break  # not a rate-limit problem, don't back off

    return None, 2, last_err


def main():
    df = pd.read_csv(ROOT / "data" / "synthetic_leads.csv").merge(
        pd.read_csv(ROOT / "data" / "labels.csv"), on="lead_id"
    )
    hot = df[df["temperature"] == "hot"].head(20)
    assert len(hot) == 20, f"only {len(hot)} hot leads found"
    print(f"generating proposals for {len(hot)} hot leads\n")

    outdir = ROOT / "data" / "proposals"
    outdir.mkdir(parents=True, exist_ok=True)
    results = []

    for _, row in hot.iterrows():
        lead_text = (
            f"lead_id: {row['lead_id']} | need: {row['need']} | "
            f"budget: {row['budget_band']} | timeline_weeks: {row['timeline_weeks']}"
        )
        proposal, attempts, err = generate_with_retry(lead_text, row["lead_id"])
        if proposal is None:
            print(f"FAILED {row['lead_id']} after retry: {err}")
            results.append({
                "lead_id": row["lead_id"],
                "valid": False,
                "attempts": 2,
                "error": err,
            })
            continue

        path = outdir / f"{row['lead_id']}_proposal.json"
        path.write_text(json.dumps(proposal, indent=2), encoding="utf-8")
        # re-open and re-validate from disk: proof the stored file itself is valid
        Proposal(**json.loads(path.read_text(encoding="utf-8")))
        results.append({
            "lead_id": row["lead_id"],
            "valid": True,
            "attempts": attempts,
            "error": None,
        })
        print(f"ok {row['lead_id']} (attempts: {attempts})")

    summary = pd.DataFrame(results)
    summary.to_csv(ROOT / "data" / "proposal_generation_log.csv", index=False)
    print(f"\n{summary['valid'].sum()}/20 valid drafts in data/proposals/")
    print(
        f"first-try valid: {(summary['attempts'] == 1).sum()}, "
        f"fixed on retry: {((summary['valid']) & (summary['attempts'] == 2)).sum()}"
    )


if __name__ == "__main__":
    main()