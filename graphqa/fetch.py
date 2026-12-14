"""graphqa fetch - get or update the repositories listed in graphqa.yml (GitHub, Azure DevOps, GitLab, any git).

    frontend:
      path: ./web
      url: https://github.com/acme/web
      branch: main
    backends:
      - path: ./orders
        url: https://dev.azure.com/acme/shop/_git/orders
        branch: develop
        token_env: AZDO_PAT          # optional: NAME of an environment variable holding a read-only token

Rules:
- read only: clone and fast-forward pull, nothing else; a folder with local changes is skipped, never overwritten
- without token_env, git's own credentials are used (credential manager, SSH keys) - nothing to configure
- with token_env, the token is read from the environment at run time, handed to git through environment
  variables (not command arguments, which other processes can see), and never written to disk or to logs
"""
from __future__ import annotations

import base64
import os
import re
import subprocess
from pathlib import Path
from urllib.parse import urlparse


def redact(url: str) -> str:
    """Drop any user:password@ from a URL before it is printed or written."""
    return re.sub(r'(https?://)[^/@]+@', r'\1', url or "")


def auth_env(url: str, token: str) -> dict:
    """git config passed through the environment: an HTTP Authorization header for this host only."""
    host = urlparse(url).hostname or ""
    user = ("x-access-token" if "github" in host else
            "" if ("dev.azure.com" in host or "visualstudio.com" in host) else
            "oauth2" if "gitlab" in host else "token")
    basic = base64.b64encode(f"{user}:{token}".encode()).decode()
    return {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": f"http.{urlparse(url).scheme}://{host}/.extraHeader",
            "GIT_CONFIG_VALUE_0": f"Authorization: Basic {basic}", "GIT_TERMINAL_PROMPT": "0"}


def _git(args: list[str], cwd: Path | None = None, env: dict | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=cwd, env={**os.environ, **(env or {})}, capture_output=True, text=True)


def fetch_repo(entry: dict, root: Path, log=print) -> str:
    url, branch = entry.get("url"), entry.get("branch")
    path = (root / entry["path"]).resolve()
    if not url:
        return "skipped (no url)"
    env = {}
    if entry.get("token_env"):
        token = os.environ.get(entry["token_env"])
        if not token:
            return f"FAILED: environment variable {entry['token_env']} is not set"
        env = auth_env(url, token)
    if not path.exists():
        args = ["clone", "--depth", "50"] + (["--branch", branch] if branch else []) + [url, str(path)]
        p = _git(args, env=env)
        return "cloned" if p.returncode == 0 else "FAILED: " + _clean(p.stderr, url)
    if not (path / ".git").exists():
        return "skipped (folder exists and is not a git clone)"
    if _git(["status", "--porcelain"], cwd=path).stdout.strip():
        return "skipped (local changes - commit or stash them; GraphQA never overwrites your work)"
    if branch:
        _git(["fetch", "--depth", "50", "origin", branch], cwd=path, env=env)
        cur = _git(["rev-parse", "--abbrev-ref", "HEAD"], cwd=path).stdout.strip()
        if cur != branch:
            p = _git(["checkout", branch], cwd=path, env=env)
            if p.returncode != 0: return "FAILED: " + _clean(p.stderr, url)
    before = _git(["rev-parse", "HEAD"], cwd=path).stdout.strip()
    p = _git(["pull", "--ff-only", "origin", branch] if branch else ["pull", "--ff-only"], cwd=path, env=env)
    if p.returncode != 0:
        return "FAILED: " + _clean(p.stderr, url)
    after = _git(["rev-parse", "HEAD"], cwd=path).stdout.strip()
    return "up to date" if before == after else f"updated {before[:7]} -> {after[:7]}"


def _clean(err: str, url: str) -> str:
    return redact(err.strip().splitlines()[-1] if err.strip() else "git error")


def fetch_all(conf: dict, log=print) -> dict:
    root = conf["_root"]
    entries = ([conf["frontend"]] if conf.get("frontend") else []) + list(conf.get("backends") or [])
    results = {}
    for e in entries:
        res = fetch_repo(e, root, log)
        results[e["path"]] = res
        log(f"{e['path']:28} {redact(e.get('url') or ''):60} {res}")
    return results


def remote_of(path: Path) -> tuple[str | None, str | None]:
    """origin URL (credentials removed) and current branch of a clone - used by `graphqa init`."""
    if not (path / ".git").exists():
        return None, None
    url = _git(["remote", "get-url", "origin"], cwd=path).stdout.strip() or None
    branch = _git(["rev-parse", "--abbrev-ref", "HEAD"], cwd=path).stdout.strip() or None
    return (redact(url) if url else None), (branch if branch != "HEAD" else None)
