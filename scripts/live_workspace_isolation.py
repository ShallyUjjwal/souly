#!/usr/bin/env python3
"""Repeatable LIVE two-user / two-workspace isolation check.

This is intentionally NOT part of the hermetic unit suite: it needs two real
Souly access tokens and a running backend. It creates one dataset per user,
then proves that user B cannot read, rename, delete or list user A's dataset.

Required environment (never paste values into chat or commit them):
  SOULY_USER_A_TOKEN   Souly access token for user A (POST /auth/login)
  SOULY_USER_B_TOKEN   Souly access token for user B

Optional:
  SOULY_BACKEND_URL    default http://127.0.0.1:8000
  SOULY_API_KEY        backend server-to-server key, if configured
  SOULY_WORKSPACE_A    explicit workspace id for A
  SOULY_WORKSPACE_B    explicit workspace id for B

Run with the backend virtualenv:
  backend/.venv/Scripts/python.exe scripts/live_workspace_isolation.py

Exit codes: 0 = verified, 1 = isolation failure, 2 = missing credentials.
The script never prints tokens, cookies, API keys or database URLs.
"""

from __future__ import annotations

import os
import sys
import uuid

import requests

TIMEOUT = 30


def _required(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise SystemExit(
            f"BLOCKED: {name} is not set. Provide both user tokens to run the "
            "live two-user isolation check."
        )
    return value


def _session(token: str) -> requests.Session:
    session = requests.Session()
    session.headers.update(
        {
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
        }
    )
    api_key = os.getenv("SOULY_API_KEY", "").strip()
    if api_key:
        session.headers["X-API-Key"] = api_key
    return session


def _check(response: requests.Response, expected: int, label: str) -> None:
    if response.status_code != expected:
        # Never include request headers or response bodies that might contain
        # tokens. The status and backend error code are enough to diagnose.
        try:
            code = response.json().get("error", {}).get("code", "?")
        except ValueError:
            code = "non-json"
        raise AssertionError(
            f"{label}: expected {expected}, got {response.status_code} ({code})"
        )


def _me(session: requests.Session, base: str, label: str) -> dict:
    response = session.get(f"{base}/auth/me", timeout=TIMEOUT)
    _check(response, 200, f"{label} /auth/me")
    body = response.json()
    if not body.get("authenticated"):
        raise AssertionError(f"{label} is not authenticated")
    return body


def _workspace(me: dict, requested: str, label: str) -> str:
    workspace = requested.strip() or me.get("current_workspace_id")
    if not workspace:
        workspaces = me.get("workspaces") or []
        if workspaces:
            workspace = workspaces[0].get("id")
    if not workspace:
        raise AssertionError(f"{label} has no workspace; create one first")
    return str(workspace)


def main() -> int:
    token_a = os.getenv("SOULY_USER_A_TOKEN", "").strip()
    token_b = os.getenv("SOULY_USER_B_TOKEN", "").strip()
    if not token_a or not token_b:
        print(
            "BLOCKED: live two-user isolation needs SOULY_USER_A_TOKEN and "
            "SOULY_USER_B_TOKEN. No values were read from chat."
        )
        return 2

    base = os.getenv("SOULY_BACKEND_URL", "http://127.0.0.1:8000").rstrip("/")
    session_a = _session(token_a)
    session_b = _session(token_b)
    dataset_a: str | None = None
    dataset_b: str | None = None

    try:
        me_a = _me(session_a, base, "user A")
        me_b = _me(session_b, base, "user B")
        if me_a.get("id") == me_b.get("id"):
            raise AssertionError("the two tokens resolve to the same user")

        ws_a = _workspace(me_a, os.getenv("SOULY_WORKSPACE_A", ""), "user A")
        ws_b = _workspace(me_b, os.getenv("SOULY_WORKSPACE_B", ""), "user B")
        if ws_a == ws_b:
            raise AssertionError("user A and user B resolved to the same workspace")

        session_a.headers["X-Workspace-Id"] = ws_a
        session_b.headers["X-Workspace-Id"] = ws_b
        marker = uuid.uuid4().hex[:10]
        csv_a = f"id,secret_a\n1,only-a-{marker}\n".encode()
        csv_b = f"id,secret_b\n1,only-b-{marker}\n".encode()

        uploaded_a = session_a.post(
            f"{base}/datasets/upload",
            files={"file": (f"isolation-a-{marker}.csv", csv_a, "text/csv")},
            timeout=TIMEOUT,
        )
        _check(uploaded_a, 201, "user A upload")
        dataset_a = uploaded_a.json()["id"]

        uploaded_b = session_b.post(
            f"{base}/datasets/upload",
            files={"file": (f"isolation-b-{marker}.csv", csv_b, "text/csv")},
            timeout=TIMEOUT,
        )
        _check(uploaded_b, 201, "user B upload")
        dataset_b = uploaded_b.json()["id"]

        _check(session_a.get(f"{base}/datasets/{dataset_a}", timeout=TIMEOUT), 200, "A reads own dataset")
        _check(session_b.get(f"{base}/datasets/{dataset_b}", timeout=TIMEOUT), 200, "B reads own dataset")

        listed_b = session_b.get(f"{base}/datasets", timeout=TIMEOUT)
        _check(listed_b, 200, "B lists datasets")
        ids_b = {row["id"] for row in listed_b.json().get("datasets", [])}
        if dataset_a in ids_b:
            raise AssertionError("user B's dataset list contains user A's dataset")

        _check(session_b.get(f"{base}/datasets/{dataset_a}", timeout=TIMEOUT), 404, "B reads A dataset")
        _check(
            session_b.patch(
                f"{base}/datasets/{dataset_a}",
                json={"name": "cross-workspace rename"},
                timeout=TIMEOUT,
            ),
            404,
            "B renames A dataset",
        )
        _check(session_b.delete(f"{base}/datasets/{dataset_a}", timeout=TIMEOUT), 404, "B deletes A dataset")

        # Prove the blocked mutation did not rename A's resource.
        own_a = session_a.get(f"{base}/datasets/{dataset_a}", timeout=TIMEOUT)
        _check(own_a, 200, "A rereads own dataset after B attempts")
        if own_a.json().get("name") == "cross-workspace rename":
            raise AssertionError("user B's blocked rename changed user A's dataset")

        print("PASS: two-user workspace isolation verified")
        print("  - separate users and workspaces")
        print("  - dataset lists are workspace-scoped")
        print("  - cross-workspace read, rename and delete return 404")
        print("  - blocked mutation left the owner's dataset unchanged")
        print("  - temporary datasets are deleted below")
        return 0
    except AssertionError as exc:
        print(f"FAIL: {exc}")
        return 1
    finally:
        # Best-effort cleanup; never let cleanup hide the primary result.
        for session, dataset, label in (
            (session_a, dataset_a, "A"),
            (session_b, dataset_b, "B"),
        ):
            if dataset:
                try:
                    response = session.delete(
                        f"{base}/datasets/{dataset}", timeout=TIMEOUT
                    )
                    if response.status_code not in (204, 404):
                        print(f"WARN: cleanup for dataset {label} returned {response.status_code}")
                except requests.RequestException:
                    print(f"WARN: cleanup for dataset {label} could not reach the backend")


if __name__ == "__main__":
    sys.exit(main())
