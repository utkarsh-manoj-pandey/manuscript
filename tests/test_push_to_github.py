"""End-to-end verification tests for push_to_github.py against an isolated bare remote."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import push_to_github as ptg


def test_push_to_github_end_to_end_local_bare_remote(tmp_path: Path, monkeypatch) -> None:
    work = tmp_path / "repo"
    work.mkdir()
    bare = tmp_path / "remote.git"

    # Copy minimal clean repo fixture + ignored build artifact
    shutil.copy(ptg.REPO_ROOT / ".gitignore", work / ".gitignore")
    (work / "README.md").write_text("# Manuscript Test\n", encoding="utf-8")
    (work / "ignored_build.bin").write_bytes(b"\x00\x01\x02\x03")

    subprocess.run(["git", "init", "--bare", str(bare)], check=True, capture_output=True)

    monkeypatch.setattr(ptg, "REPO_ROOT", work)

    rc = ptg.main([
        "--skip-tests",
        "--git-name",
        "Test User",
        "--git-email",
        "test@example.com",
        "--remote",
        str(bare),
        "-m",
        "Test commit",
    ])
    assert rc == 0

    # Verify branch 'main' was pushed to bare remote and ignored .bin was excluded
    ls_tree = subprocess.run(
        ["git", "--git-dir", str(bare), "ls-tree", "-r", "--name-only", "main"],
        check=True,
        capture_output=True,
        text=True,
    )
    files = set(ls_tree.stdout.splitlines())
    assert ".gitignore" in files
    assert "README.md" in files
    assert "ignored_build.bin" not in files


def test_push_to_github_interactive_prompts_when_unconfigured(tmp_path: Path, monkeypatch) -> None:
    work = tmp_path / "repo_prompt"
    work.mkdir()
    bare = tmp_path / "remote_prompt.git"
    shutil.copy(ptg.REPO_ROOT / ".gitignore", work / ".gitignore")
    (work / "README.md").write_text("# Interactive Test\n", encoding="utf-8")
    subprocess.run(["git", "init", "--bare", str(bare)], check=True, capture_output=True)

    monkeypatch.setattr(ptg, "REPO_ROOT", work)
    monkeypatch.setattr(ptg, "_gh_user_info", lambda _gh: None)
    monkeypatch.setattr(ptg, "_gh_authenticated", lambda _gh: False)
    monkeypatch.setattr(ptg.sys.stdin, "isatty", lambda: True)

    # Clear global user.name/email effect by setting local empty? Wait: read git config inside work
    # Simulate git config returning empty unless configured locally via monkeypatching _git_output
    orig_git_output = ptg._git_output

    def fake_git_output(args: list[str]) -> str:
        if args == ["config", "user.name"] or args == ["config", "user.email"]:
            res = subprocess.run(
                ["git", "config", "--local", args[1]],
                cwd=work,
                capture_output=True,
                text=True,
                check=False,
            )
            return res.stdout.strip()
        return orig_git_output(args)

    monkeypatch.setattr(ptg, "_git_output", fake_git_output)

    answers = iter(["Utkarsh", "utkarsh@example.com", str(bare)])
    monkeypatch.setattr("builtins.input", lambda _prompt="": next(answers))

    rc = ptg.main(["--skip-tests", "-m", "Interactive commit"])
    assert rc == 0

    ls_tree = subprocess.run(
        ["git", "--git-dir", str(bare), "ls-tree", "-r", "--name-only", "main"],
        check=True,
        capture_output=True,
        text=True,
    )
    assert "README.md" in set(ls_tree.stdout.splitlines())
