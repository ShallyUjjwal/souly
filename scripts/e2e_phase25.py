"""Phase 25 live E2E: the bounded AI Analyst investigation, end to end.

Runs the REAL backend (uvicorn, mock AI env) against the REAL mock AI server
(scripts/mock_ai_server.py) and drives the full acceptance path (spec §49):

    create investigation -> AI plan -> backend validation -> user approval ->
    run (verified pipeline per step) -> adaptive phase -> synthesis ->
    follow-up (reuse) -> create report -> create dashboard.

Usage (from the repo root):
    backend/.venv/Scripts/python.exe scripts/e2e_phase25.py
"""

import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
PY = str(BACKEND / ".venv" / "Scripts" / "python.exe")
FIXTURE = ROOT / "scripts" / "phase25_e2e_fixture.csv"

PORT = 8765
BASE = f"http://127.0.0.1:{PORT}"
MOCK_PORT = 8971
DB = "dbname=souly user=postgres password=postgres host=localhost"


def http(method: str, path: str, payload=None):
    data = None
    headers = {"Accept": "application/json"}
    if payload is not None:
        data = json.dumps(payload).encode()
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(BASE + path, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            body = r.read()
    except urllib.error.HTTPError as e:
        print(f"  !! {method} {path} -> {e.code}: {e.read().decode()[:400]}")
        raise
    return json.loads(body) if body else None


def upload_csv(path: Path) -> dict:
    boundary = uuid.uuid4().hex
    body = (
        f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{path.name}"\r\n'
        f"Content-Type: text/csv\r\n\r\n"
    ).encode() + path.read_bytes() + f"\r\n--{boundary}--\r\n".encode()
    req = urllib.request.Request(
        BASE + "/datasets/upload",
        data=body,
        method="POST",
        headers={
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read())


def wait_http(url: str, timeout: float = 60.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2):
                return
        except Exception:
            time.sleep(0.5)
    raise RuntimeError(f"server at {url} did not come up")


def table_name_for(dataset_id: str) -> str:
    import psycopg2  # backend venv dependency

    with psycopg2.connect(DB) as conn, conn.cursor() as cur:
        cur.execute("SELECT table_name FROM datasets WHERE id = %s", (dataset_id,))
        row = cur.fetchone()
    if row is None:
        raise RuntimeError(f"dataset {dataset_id} not found")
    return row[0]


def main() -> None:
    procs: list[subprocess.Popen] = []
    logs = open(ROOT / "scripts" / "e2e_backend.log", "w")
    try:
        # 1. Start the real backend with the AI pointed at the mock server.
        env = {
            **os.environ,
            "AI_API_KEY": "mock",
            "AI_BASE_URL": f"http://127.0.0.1:{MOCK_PORT}/v1",
            "AI_MODEL": "mock",
        }
        backend = subprocess.Popen(
            [PY, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(PORT)],
            cwd=BACKEND, env=env, stdout=logs, stderr=logs,
        )
        procs.append(backend)
        wait_http(f"{BASE}/openapi.json")

        # 2. Upload the fixture dataset (no AI involved).
        ds = upload_csv(FIXTURE)
        print(f"dataset: {ds['id']} ({ds['row_count']} rows)")

        # 3. Start the mock AI server knowing the ingested table name.
        mock_env = {
            **os.environ,
            "MOCK_SINGLE_TABLE": "1",
            "MOCK_ORDERS_TABLE": table_name_for(ds["id"]),
        }
        mock = subprocess.Popen(
            [PY, str(ROOT / "scripts" / "mock_ai_server.py")],
            cwd=ROOT, env=mock_env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        procs.append(mock)
        time.sleep(1.0)

        # 4. Create the investigation (draft; nothing planned yet).
        inv = http("POST", "/investigations", {
            "title": "E2E Q3 Revenue",
            "goal": "Analyze regional revenue performance.",
            "dataset_id": ds["id"],
        })
        assert inv["status"] == "draft", inv
        print(f"investigation created: {inv['id']}")

        # 5. AI plans; backend validates; user approves.
        preview = http("POST", f"/investigations/{inv['id']}/plan", {})
        assert preview["estimated_analyses"] == 2, preview
        assert [s["status"] for s in preview["steps"]] == ["pending", "pending"], preview
        print(f"plan: {len(preview['steps'])} steps, estimated analyses: {preview['estimated_analyses']}")

        approved = http("POST", f"/investigations/{inv['id']}/approve", {})
        assert approved["status"] == "awaiting_approval", approved

        # 6. Run: every step through the verified pipeline, then adaptive
        #    (the mock answers "evidence sufficient"), then synthesis.
        detail = http("POST", f"/investigations/{inv['id']}/run", {})
        assert detail["status"] == "completed", detail.get("status")
        statuses = {s["title"]: (s["status"], s["analysis_id"] is not None) for s in detail["steps"]}
        print(f"steps: {statuses}")
        assert all(s == "completed" and a for s, a in statuses.values()), statuses

        verified = [f for f in detail["findings"] if f["status"] == "verified"]
        assert verified, [(f["title"], f["status"]) for f in detail["findings"]]
        print(f"findings: {[(f['title'], f['status']) for f in detail['findings']]}")
        print(f"summary: {detail['summary']}")

        # 7. Follow-up with an equivalent question -> existing analysis reused,
        #    not re-executed (spec §24).
        first_analysis = detail["steps"][0]["analysis_id"]
        detail2 = http("POST", f"/investigations/{inv['id']}/follow-up",
                       {"question": "What is revenue by region?"})
        last = detail2["steps"][-1]
        assert last["origin"] == "follow_up" and last["status"] == "completed", last
        assert last["analysis_id"] == first_analysis, (last, first_analysis)
        print("follow-up: reused the existing verified analysis")

        # 8. User creates artifacts (nothing autonomous — user action).
        rep = http("POST", f"/investigations/{inv['id']}/create-report", {})
        dash = http("POST", f"/investigations/{inv['id']}/create-dashboard", {})
        assert rep["blocks"] >= 1 and rep["sections"] >= 1, rep
        assert dash["items"] >= 1, dash
        report = http("GET", f"/reports/{rep['report_id']}")
        assert len(report["blocks"]) == rep["blocks"], report
        print(f"report: {rep['report_id']} ({rep['sections']} sections, {rep['blocks']} blocks)")
        print(f"dashboard: {dash['dashboard_id']} ({dash['items']} items)")

        print("PHASE 25 E2E PASSED")
    finally:
        for p in procs:
            p.terminate()
        for p in procs:
            try:
                p.wait(timeout=10)
            except Exception:
                p.kill()
        logs.close()


if __name__ == "__main__":
    sys.exit(main())
