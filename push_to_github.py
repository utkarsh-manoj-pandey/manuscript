#!/usr/bin/env python3
"""Automated pre-flight verification and GitHub publishing tool for Manuscript-32 ISA.

Usage examples:
  python3 push_to_github.py --dry-run
  python3 push_to_github.py
  python3 push_to_github.py -m "Initial Manuscript-32 v1.0 ISA release"
  python3 push_to_github.py --owner utkarsh --repo manuscript --visibility public
  python3 push_to_github.py --remote git@github.com:utkarsh/manuscript.git --git-name "Utkarsh" --git-email "utkarsh@example.com"
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parent


def _run(
    cmd: list[str],
    *,
    check: bool = True,
    capture: bool = False,
) -> subprocess.CompletedProcess[str]:
    print(f"+ {' '.join(cmd)}")
    return subprocess.run(
        cmd,
        cwd=REPO_ROOT,
        text=True,
        check=check,
        capture_output=capture,
    )


def _git_output(args: list[str]) -> str:
    res = subprocess.run(
        ["git", *args],
        cwd=REPO_ROOT,
        text=True,
        capture_output=True,
        check=False,
    )
    return res.stdout.strip()


def _has_head_commit() -> bool:
    res = subprocess.run(
        ["git", "rev-parse", "--verify", "HEAD"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    return res.returncode == 0


def _gh_authenticated(gh_bin: str) -> bool:
    chk = subprocess.run([gh_bin, "auth", "status"], cwd=REPO_ROOT, capture_output=True, text=True, check=False)
    return chk.returncode == 0


def _gh_user_info(gh_bin: str) -> tuple[str, str, str] | None:
    """Return (login, display_name, email_or_noreply) if gh is authenticated."""
    if not _gh_authenticated(gh_bin):
        return None
    res = subprocess.run([gh_bin, "api", "user"], cwd=REPO_ROOT, capture_output=True, text=True, check=False)
    if res.returncode != 0:
        return None
    try:
        info = json.loads(res.stdout)
        login = str(info.get("login", "")).strip()
        name = str(info.get("name") or login).strip()
        email = str(info.get("email") or "").strip()
        if not email and login:
            uid = info.get("id")
            email = f"{uid}+{login}@users.noreply.github.com" if uid else f"{login}@users.noreply.github.com"
        return (login, name, email) if login else None
    except Exception:
        return None


def _ensure_prerequisites() -> None:
    if shutil.which("git") is None:
        raise RuntimeError("'git' binary not found in PATH.")
    gitignore = REPO_ROOT / ".gitignore"
    if not gitignore.is_file():
        raise RuntimeError(".gitignore is missing; refusing to push unignored build files.")


def _run_preflight_tests() -> None:
    print("[1/5] Running ISA compliance & verification test suite...")
    pytest_bin = shutil.which("pytest")
    cmd = [pytest_bin, "-v"] if pytest_bin else [sys.executable, "-m", "pytest", "-v"]
    _run(cmd, check=True)

    print("[2/5] Verifying ISA specification collision integrity...")
    _run([sys.executable, "-m", "manuscript", "info"], check=True)


def _ensure_git_repo(branch: str, git_name: str | None, git_email: str | None, dry_run: bool) -> None:
    git_dir = REPO_ROOT / ".git"
    if not git_dir.exists():
        print(f"[3/5] Initializing new Git repository on branch '{branch}'...")
        if not dry_run:
            _run(["git", "init", "-b", branch])
    else:
        print("[3/5] Existing Git repository detected.")

    if dry_run:
        return

    if git_name:
        _run(["git", "config", "user.name", git_name])
    if git_email:
        _run(["git", "config", "user.email", git_email])

    cur_name = _git_output(["config", "user.name"])
    cur_email = _git_output(["config", "user.email"])

    if not cur_name or not cur_email:
        gh_bin = shutil.which("gh")
        gh_info = _gh_user_info(gh_bin) if gh_bin else None
        if gh_info:
            _login, gh_name, gh_email = gh_info
            if not cur_name and gh_name:
                _run(["git", "config", "user.name", gh_name])
                cur_name = gh_name
            if not cur_email and gh_email:
                _run(["git", "config", "user.email", gh_email])
                cur_email = gh_email

    if (not cur_name or not cur_email) and sys.stdin.isatty():
        print("\nGit author identity is not configured yet for this repository.")
        if not cur_name:
            cur_name = input("Enter Git user.name (e.g. Utkarsh): ").strip()
            if cur_name:
                _run(["git", "config", "user.name", cur_name])
        if not cur_email:
            cur_email = input("Enter Git user.email (e.g. you@users.noreply.github.com): ").strip()
            if cur_email:
                _run(["git", "config", "user.email", cur_email])

    if not cur_name or not cur_email:
        raise RuntimeError(
            "Git author identity is not configured. Run:\n"
            '  git config --global user.name "Your Name"\n'
            '  git config --global user.email "you@example.com"\n'
            "Or pass --git-name and --git-email."
        )


def _preview_files() -> None:
    git_dir = REPO_ROOT / ".git"
    if git_dir.exists():
        res = _run(["git", "status", "--short", "-uall"], check=False, capture=True)
        print(res.stdout or "(working tree clean)")
    else:
        print("Repository not initialized yet; files that would be committed (respecting .gitignore):")
        for p in sorted(REPO_ROOT.rglob("*")):
            if p.is_file() and "__pycache__" not in p.parts and ".pytest_cache" not in p.parts:
                print(f"  + {p.relative_to(REPO_ROOT)}")


def _ensure_remote_and_push(
    *,
    remote_url: str | None,
    owner: str | None,
    repo: str,
    visibility: str,
    branch: str,
    commit_msg: str,
    dry_run: bool,
    force_with_lease: bool,
) -> None:
    print("[4/5] Staging files (respecting .gitignore)...")
    if dry_run:
        _preview_files()
        print("[5/5] Dry-run complete. No commits or network pushes were performed.")
        return

    _run(["git", "add", "-A"])

    status = _git_output(["status", "--porcelain"])
    if status or not _has_head_commit():
        if not _has_head_commit() and not status:
            raise RuntimeError("No trackable files found to commit.")
        _run(["git", "commit", "-m", commit_msg])
    else:
        print("No new working tree changes to commit.")

    current_branch = _git_output(["branch", "--show-current"])
    if current_branch and current_branch != branch:
        _run(["git", "branch", "-M", branch])

    existing_origin = _git_output(["remote", "get-url", "origin"])
    if remote_url:
        if existing_origin:
            _run(["git", "remote", "set-url", "origin", remote_url])
        else:
            _run(["git", "remote", "add", "origin", remote_url])
        existing_origin = remote_url

    print("[5/5] Pushing to GitHub...")
    if existing_origin:
        push_cmd = ["git", "push", "-u", "origin", branch]
        if force_with_lease:
            push_cmd.insert(2, "--force-with-lease")
        _run(push_cmd)
        print(f"Successfully pushed branch '{branch}' to {existing_origin}")
        return

    gh_bin = shutil.which("gh")
    if gh_bin is not None and not _gh_authenticated(gh_bin) and sys.stdin.isatty():
        print("\nNo 'origin' remote is set and GitHub CLI ('gh') is not logged in yet.")
        entered = input(
            "Paste your GitHub remote URL (e.g. https://github.com/<user>/manuscript.git), "
            "or press Enter to run 'gh auth login': "
        ).strip()
        if entered:
            _run(["git", "remote", "add", "origin", entered])
            push_cmd = ["git", "push", "-u", "origin", branch]
            if force_with_lease:
                push_cmd.insert(2, "--force-with-lease")
            _run(push_cmd)
            print(f"Successfully pushed branch '{branch}' to {entered}")
            return
        _run([gh_bin, "auth", "login"])

    if gh_bin is None or not _gh_authenticated(gh_bin):
        if sys.stdin.isatty():
            entered = input("Enter GitHub remote URL (HTTPS or SSH): ").strip()
            if entered:
                _run(["git", "remote", "add", "origin", entered])
                _run(["git", "push", "-u", "origin", branch])
                print(f"Successfully pushed branch '{branch}' to {entered}")
                return
        raise RuntimeError(
            "No 'origin' remote configured and GitHub CLI ('gh') is not authenticated.\n"
            "Run 'gh auth login' or pass --remote https://github.com/<user>/manuscript.git"
        )

    gh_info = _gh_user_info(gh_bin)
    eff_owner = owner or (gh_info[0] if gh_info else None)
    target_slug = f"{eff_owner}/{repo}" if eff_owner else repo

    # Check if repo already exists on GitHub so we don't fail on 'gh repo create'
    view_res = subprocess.run(
        [gh_bin, "repo", "view", target_slug, "--json", "url"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    if view_res.returncode == 0:
        repo_url = json.loads(view_res.stdout).get("url", f"https://github.com/{target_slug}.git")
        if not repo_url.endswith(".git"):
            repo_url = f"{repo_url}.git"
        _run(["git", "remote", "add", "origin", repo_url])
        push_cmd = ["git", "push", "-u", "origin", branch]
        if force_with_lease:
            push_cmd.insert(2, "--force-with-lease")
        _run(push_cmd)
        print(f"Successfully pushed branch '{branch}' to existing repo {repo_url}")
        return

    vis_flag = "--public" if visibility == "public" else "--private"
    _run([
        gh_bin,
        "repo",
        "create",
        target_slug,
        vis_flag,
        "--source",
        ".",
        "--remote",
        "origin",
        "--push",
        "--description",
        "Manuscript-32 (MS32): Industrial-grade 32-bit clean-slate ISA, toolchain, simulator & Nucleus/Plasma contracts",
    ])
    print(f"Successfully created and pushed GitHub repository '{target_slug}'!")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify & push Manuscript-32 ISA repository to GitHub")
    parser.add_argument("-m", "--message", default="Update Manuscript-32 (MS32) ISA, toolchain, and docs", help="Commit message")
    parser.add_argument("--branch", default="main", help="Target Git branch (default: main)")
    parser.add_argument("--remote", default=None, help="Explicit git remote URL (HTTPS or SSH)")
    parser.add_argument("--owner", default=None, help="GitHub owner/org when creating repo via gh")
    parser.add_argument("--repo", default="manuscript", help="GitHub repository name (default: manuscript)")
    parser.add_argument("--visibility", choices=["public", "private"], default="public", help="Visibility if creating via gh")
    parser.add_argument("--git-name", default=None, help="Set local git user.name if unset")
    parser.add_argument("--git-email", default=None, help="Set local git user.email if unset")
    parser.add_argument("--skip-tests", action="store_true", help="Skip pre-flight pytest compliance check")
    parser.add_argument("--force-with-lease", action="store_true", help="Use --force-with-lease when pushing")
    parser.add_argument("--dry-run", action="store_true", help="Run tests & preview actions without committing/pushing")

    args = parser.parse_args(argv)
    try:
        _ensure_prerequisites()
        if not args.skip_tests:
            _run_preflight_tests()
        _ensure_git_repo(args.branch, args.git_name, args.git_email, args.dry_run)
        _ensure_remote_and_push(
            remote_url=args.remote,
            owner=args.owner,
            repo=args.repo,
            visibility=args.visibility,
            branch=args.branch,
            commit_msg=args.message,
            dry_run=args.dry_run,
            force_with_lease=args.force_with_lease,
        )
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
