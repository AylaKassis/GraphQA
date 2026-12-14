"""graphqa fetch against local git repos standing in for GitHub / Azure DevOps."""
import base64
import shutil
import subprocess

import pytest

from graphqa.fetch import auth_env, fetch_all, fetch_repo, redact, remote_of

pytestmark = pytest.mark.skipif(not shutil.which("git"), reason="git not installed")


def git(*args, cwd=None):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=cwd, check=True, capture_output=True)


@pytest.fixture
def remote(tmp_path):
    """A 'cloud' repository with one commit on branch develop."""
    work, bare = tmp_path / "work", tmp_path / "remote.git"
    git("init", "-q", "-b", "develop", str(work))
    (work / "a.txt").write_text("1")
    git("add", ".", cwd=work); git("commit", "-q", "-m", "one", cwd=work)
    git("clone", "-q", "--bare", str(work), str(bare))
    return {"work": work, "url": f"file://{bare}"}


def push_change(remote, text):
    w = remote["work"]
    (w / "a.txt").write_text(text)
    git("commit", "-q", "-am", text, cwd=w); git("push", "-q", remote["url"], "develop", cwd=w)


def test_clone_then_update(remote, tmp_path):
    root = tmp_path / "ws"; root.mkdir()
    entry = {"path": "./svc", "url": remote["url"], "branch": "develop"}
    assert fetch_repo(entry, root) == "cloned"
    assert fetch_repo(entry, root) == "up to date"
    push_change(remote, "2")
    assert fetch_repo(entry, root).startswith("updated")
    assert (root / "svc/a.txt").read_text() == "2"


def test_local_changes_are_never_overwritten(remote, tmp_path):
    root = tmp_path / "ws"; root.mkdir()
    entry = {"path": "./svc", "url": remote["url"], "branch": "develop"}
    fetch_repo(entry, root)
    (root / "svc/a.txt").write_text("my edit")
    push_change(remote, "3")
    assert fetch_repo(entry, root).startswith("skipped (local changes")
    assert (root / "svc/a.txt").read_text() == "my edit"


def test_missing_token_variable_is_reported(remote, tmp_path, monkeypatch):
    monkeypatch.delenv("NO_SUCH_TOKEN", raising=False)
    res = fetch_repo({"path": "./svc", "url": remote["url"], "token_env": "NO_SUCH_TOKEN"}, tmp_path)
    assert res == "FAILED: environment variable NO_SUCH_TOKEN is not set"


def test_token_goes_in_env_for_that_host_only():
    env = auth_env("https://dev.azure.com/acme/shop/_git/orders", "s3cret")
    assert env["GIT_CONFIG_KEY_0"] == "http.https://dev.azure.com/.extraHeader"
    assert base64.b64decode(env["GIT_CONFIG_VALUE_0"].split()[-1]).decode() == ":s3cret"    # Azure DevOps: empty user
    gh = auth_env("https://github.com/acme/web", "t")
    assert base64.b64decode(gh["GIT_CONFIG_VALUE_0"].split()[-1]).decode() == "x-access-token:t"


def test_credentials_never_printed_or_written(tmp_path, remote):
    assert redact("https://user:token@dev.azure.com/acme/_git/x") == "https://dev.azure.com/acme/_git/x"
    clone = tmp_path / "c"
    git("clone", "-q", remote["url"], str(clone))
    git("remote", "set-url", "origin", "https://me:SECRET@github.com/acme/web", cwd=clone)
    url, branch = remote_of(clone)
    assert url == "https://github.com/acme/web" and branch == "develop"


def test_fetch_all_reads_the_config(remote, tmp_path):
    conf = {"_root": tmp_path, "frontend": {"path": "./web", "url": remote["url"], "branch": "develop"},
            "backends": [{"path": "./api"}]}
    res = fetch_all(conf, log=lambda *_: None)
    assert res == {"./web": "cloned", "./api": "skipped (no url)"}
