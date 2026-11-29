#!/usr/bin/env python3
"""Print a verifiable progress report. Safe to paste: it never prints secrets.

    python scripts/checkpoint.py [rollout.local.yml] [--tests] [--video URL]

Every line is the result of a real check run on your machine (PASS / FAIL / INFO).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
SECRET = re.compile(r"(gsk_[A-Za-z0-9]{20,}|ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|sk-[A-Za-z0-9]{24,})")
results: list[bool] = []


def line(kind: str, name: str, detail: str = "") -> None:
    if kind in ("PASS", "FAIL"):
        results.append(kind == "PASS")
    print(f"{kind:<5} {name}" + (f": {detail}" if detail else ""))


def sh(*cmd: str, timeout: int = 300) -> tuple[int, str]:
    try:
        p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as e:
        return 127, type(e).__name__
    return p.returncode, (p.stdout + p.stderr).strip()


def git_checks() -> None:
    _, head = sh("git", "rev-parse", "--short", "HEAD")
    _, dirty = sh("git", "status", "--porcelain")
    line("PASS" if not dirty else "FAIL", "git working tree clean", "" if not dirty else dirty.replace("\n", "; ")[:200])
    code, remote = sh("git", "ls-remote", "origin", "HEAD")
    remote_sha = remote.split()[0][:7] if code == 0 and remote else ""
    _, full = sh("git", "rev-parse", "HEAD")
    line("PASS" if remote_sha and full.startswith(remote_sha) else "FAIL", "local HEAD is what GitHub has", f"local {head}, remote {remote_sha or 'unreachable'}")
    _, tracked = sh("git", "ls-files")
    files = tracked.splitlines()
    bad = [f for f in files if f == ".env.local" or f.endswith((".patch", ".pyc"))]
    line("PASS" if not bad else "FAIL", "no env files, patches or .pyc tracked", ", ".join(bad))
    hits = []
    for f in files:
        try:
            text = (ROOT / f).read_text(errors="ignore")
        except OSError:
            continue
        if SECRET.search(text) and not f.startswith("tests/"):
            hits.append(f)
    line("PASS" if not hits else "FAIL", "no API-key-shaped strings in tracked files", ", ".join(hits))
    line("PASS" if "docs/agent-run.md" in files else "FAIL", "docs/agent-run.md is tracked")


def github_checks(repo: str, token: str, sha: str) -> None:
    h = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}
    api = f"https://api.github.com/repos/{repo}"
    try:
        info = requests.get(api, headers=h, timeout=20).json()
        line("PASS" if info.get("private") is False else "FAIL", "repo is public", f"description={bool(info.get('description'))}")
        topics = requests.get(api + "/topics", headers=h, timeout=20).json().get("names", [])
        line("PASS" if "flagsmith" in topics else "FAIL", "repo topics include flagsmith", ",".join(topics))
        runs = requests.get(api + f"/actions/runs?head_sha={sha}", headers=h, timeout=20).json().get("workflow_runs", [])
        if runs:
            line("PASS" if runs[0].get("conclusion") == "success" else "FAIL", "CI for this commit", f"{runs[0].get('status')}/{runs[0].get('conclusion')}")
        else:
            line("FAIL", "CI for this commit", "no run found (not pushed yet, or still queued)")
        prs = requests.get(api + "/pulls?state=open", headers=h, timeout=20).json()
        line("PASS" if not prs else "INFO", "open pull requests", ", ".join(f"#{p['number']}" for p in prs) or "none")
    except (requests.RequestException, ValueError, AttributeError, KeyError) as e:
        line("FAIL", "GitHub API reachable", type(e).__name__)


def readme_checks(video: str | None) -> None:
    readme = (ROOT / "README.md").read_text()
    m = re.search(r"https?://(?:www\.)?(?:youtube\.com/watch\?v=|youtu\.be/|loom\.com/share/)[\w-]+", readme)
    line("PASS" if m else "FAIL", "README links the demo video", m.group(0) if m else "")
    for phrase in ("no audit log", "no change request"):
        if phrase in readme.lower():
            line("FAIL", "README still has the unsupported audit-log claim", phrase)
    url = video or (m.group(0) if m else None)
    if url:
        try:
            r = requests.get("https://www.youtube.com/oembed", params={"url": url, "format": "json"}, timeout=20)
            title = r.json().get("title") if r.status_code == 200 else ""
            line("PASS" if r.status_code == 200 else "FAIL", "video URL is playable without login", title or f"HTTP {r.status_code}")
        except (requests.RequestException, ValueError):
            line("INFO", "video check skipped", "could not reach youtube oembed (Loom links can't be checked here)")


def local_checks(config: str) -> None:
    base = (os.environ.get("FLAGSMITH_API_URL") or "http://localhost:8000").rstrip("/")
    try:
        code = requests.get(base + "/health/liveness/", timeout=5).status_code
    except requests.RequestException:
        code = 0
    line("PASS" if code == 200 else "FAIL", "Flagsmith liveness", f"HTTP {code}")
    if Path(ROOT / config).exists():
        rc, out = sh("slowroll", "doctor", config)
        line("PASS" if rc == 0 else "FAIL", "slowroll doctor", out.replace("\n", " | ")[:300])
        rc, out = sh("slowroll", "status", config)
        line("INFO", "slowroll status", out.splitlines()[-1] if out else "")
    try:
        data = requests.get("http://127.0.0.1:8080/api/health", timeout=5).json()
        line("INFO", "demo app health", f"healthy={data.get('healthy')} detail={data.get('detail')}")
    except (requests.RequestException, ValueError):
        line("INFO", "demo app health", "demo app not running on :8080")
    try:
        snap = requests.get("http://127.0.0.1:8090/api/status", timeout=5).json()
        line("INFO", "dashboard snapshot", f"status={snap.get('status')} percent={snap.get('percent')} override={snap.get('override')} errors={snap.get('errors')}")
    except (requests.RequestException, ValueError):
        line("INFO", "dashboard snapshot", "dashboard not running on :8090")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("config", nargs="?", default="rollout.local.yml")
    ap.add_argument("--tests", action="store_true", help="also run the test suite")
    ap.add_argument("--video", help="video URL to verify")
    a = ap.parse_args()
    print(f"== Slowroll checkpoint ==")
    git_checks()
    if a.tests:
        rc, out = sh(sys.executable, "-m", "pytest", "-q")
        line("PASS" if rc == 0 else "FAIL", "test suite", out.splitlines()[-1] if out else "")
    local_checks(a.config)
    repo, token = os.environ.get("GITHUB_REPOSITORY", ""), os.environ.get("GITHUB_TOKEN", "")
    _, sha = sh("git", "rev-parse", "HEAD")
    if repo and token:
        github_checks(repo, token, sha)
    else:
        line("FAIL", "GitHub checks", "GITHUB_REPOSITORY / GITHUB_TOKEN not set in this shell")
    readme_checks(a.video)
    print(f"== {sum(results)} passed, {len(results) - sum(results)} failed ==")
    return 0


if __name__ == "__main__":
    sys.exit(main())