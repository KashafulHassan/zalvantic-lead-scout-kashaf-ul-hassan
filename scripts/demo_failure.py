"""Demo: the LLM step fails, the lead ends in status=failed, the API stays up.

    python scripts/demo_failure.py

Starts its own server on a free port, once with no GROQ_API_KEY and once with
an invalid one, so it never uses your real key or touches a running server.
The server's own log lines (INFO / ERROR) appear in between.
"""
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib import error, request

ROOT = Path(__file__).resolve().parents[1]
LEAD = {"need": "We need a customer support chatbot. Budget approved.",
        "budget_band": "high", "timeline_weeks": 5}


def call(method, url, body=None, timeout=300):
    req = request.Request(url, method=method,
                          data=None if body is None else json.dumps(body).encode(),
                          headers={"Content-Type": "application/json"})
    try:
        with request.urlopen(req, timeout=timeout) as resp:
            return resp.status, json.load(resp)
    except error.HTTPError as e:
        return e.code, json.loads(e.read())


def wait_until_up(base, server):
    for _ in range(120):
        if server.poll() is not None:
            sys.exit("server exited during startup, see its output above")
        try:
            return call("GET", f"{base}/openapi.json", timeout=2)
        except OSError:
            time.sleep(0.5)
    sys.exit("server did not start within 60s")


def check(label, ok):
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}", flush=True)
    return ok


def run_case(name, api_key):
    print(f"\n=== {name} ===", flush=True)
    env = {k: v for k, v in os.environ.items() if k != "GROQ_API_KEY"}
    if api_key:
        env["GROQ_API_KEY"] = api_key
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    base = f"http://127.0.0.1:{port}"
    server = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "workflow:app", "--app-dir", "src/leadscout",
         "--port", str(port), "--log-level", "warning"], cwd=ROOT, env=env)
    try:
        wait_until_up(base, server)
        code, lead = call("POST", f"{base}/submit", LEAD)
        print(f"  POST /submit -> {code} status={lead['status']}\n  error: {lead['error']}")
        ok = check("submit answered 200 with status=failed",
                   code == 200 and lead["status"] == "failed")
        code, seen = call("GET", base + lead["review_url"])
        ok &= check("/review shows the stored error", code == 200 and bool(seen["error"]))
        code, _ = call("POST", f"{base}/approve/{lead['lead_id']}", {"approved": True})
        ok &= check("a failed lead cannot be approved (409)", code == 409)
        code, _ = call("POST", f"{base}/submit", LEAD)
        ok &= check("API is still up and takes another lead",
                    code == 200 and server.poll() is None)
        return ok
    finally:
        server.terminate()
        server.wait(timeout=10)


if __name__ == "__main__":
    results = [run_case("GROQ_API_KEY absent", None),
               run_case("GROQ_API_KEY invalid", "gsk_invalid_demo_key")]
    print("\nall checks passed" if all(results) else "\nSOME CHECKS FAILED")
    sys.exit(0 if all(results) else 1)
