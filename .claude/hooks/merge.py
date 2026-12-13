"""Merge one pull request of this repo into `main`, only once it is safe: the one way Claude merges
without asking the owner (CLAUDE.md, docs/decisions/0005).

    python .claude/hooks/merge.py <number>

It takes nothing but the pull request's number, so no repository, message or flag can be slipped
in, and checks the facts itself instead of trusting how a command is spelled:

- the folder it runs in is a clone of this repo;
- the pull request is open, not a draft, aimed at `main`, and GitHub sees no conflict;
- every run of both required checks (Windows and macOS) passed on its latest commit;
- that commit is the one this computer last pushed to the branch (`origin/<branch>`), so a push
  GitHub has not caught up with cannot merge on the previous commit's checks.

Then it squash-merges exactly that commit (`--match-head-commit`), so nothing pushed in between can
be merged with it. Anything it cannot confirm stops it, and a plain `gh pr merge` asks the owner
(`guard.py`). Standard library only, so it runs on Windows and macOS alike.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys

REPO = "doyoungp-dev/depop-seller"
REQUIRED_CHECKS = ("windows-latest", "macos-latest")       # main's branch protection requires both
MERGEABLE = ("CLEAN", "HAS_HOOKS", "UNSTABLE", "BEHIND")    # BEHIND: main does not require an up-to-date branch


def run(*args: str) -> tuple[int, str]:
    try:
        done = subprocess.run(list(args), capture_output=True, text=True, encoding="utf-8", errors="replace",
                              check=False, timeout=120)
    except (OSError, subprocess.SubprocessError) as e:
        return 1, f"{args[0]} could not run ({type(e).__name__})"
    return done.returncode, (done.stdout if done.returncode == 0 else done.stderr).strip()


def in_this_repo() -> bool:
    code, url = run("git", "remote", "get-url", "origin")
    return code == 0 and bool(re.search(r"github\.com[:/]doyoungp-dev/depop[-_]seller(?:\.git)?/?$", url))


def problems(number: str) -> tuple[list[str], str]:
    """What stops pull request `number` from being merged unasked (empty when nothing does), and the
    commit to merge."""
    if not re.fullmatch(r"[1-9]\d{0,6}", number):
        return ["give the pull request's number, nothing else"], ""
    if not in_this_repo():
        return [f"this folder is not a clone of {REPO}"], ""
    code, out = run("gh", "pr", "view", number, "--repo", REPO, "--json",
                    "state,isDraft,baseRefName,mergeStateStatus,statusCheckRollup,headRefName,headRefOid")
    if code != 0:
        return [f"GitHub could not be asked about pull request {number}: {out[:200]}"], ""
    try:
        pr = json.loads(out)
    except ValueError:
        return ["GitHub's answer could not be read"], ""
    if not isinstance(pr, dict):
        return ["GitHub's answer could not be read"], ""
    found = []
    if pr.get("state") != "OPEN":
        found.append(f"it is {str(pr.get('state')).lower()}, not open")
    if pr.get("isDraft"):
        found.append("it is a draft")
    if pr.get("baseRefName") != "main":
        found.append(f"it is aimed at {pr.get('baseRefName')!r}, not main")
    if pr.get("mergeStateStatus") not in MERGEABLE:
        found.append(f"GitHub reports it as {pr.get('mergeStateStatus')} (conflicts, blocked, or still working it out)")
    runs = [c for c in pr.get("statusCheckRollup") or [] if isinstance(c, dict)]
    for name in REQUIRED_CHECKS:
        results = [c.get("conclusion") for c in runs if c.get("name") == name]
        if not results:
            found.append(f"the {name} check has not run")
        elif any(r != "SUCCESS" for r in results):
            found.append(f"the {name} check has not passed ({', '.join(str(r).lower() for r in results)})")
    head, branch = str(pr.get("headRefOid") or ""), str(pr.get("headRefName") or "")
    code, local = run("git", "rev-parse", "--verify", "-q", f"refs/remotes/origin/{branch}") if branch else (1, "")
    if not head or code != 0 or local != head:
        found.append("GitHub's latest commit is not the one this computer last pushed to the branch "
                     "(wait a moment and try again, or fetch if it was pushed elsewhere)")
    return found, head


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print("Usage: python .claude/hooks/merge.py <pull request number>")
        return 2
    number = argv[0]
    found, head = problems(number)
    if found:
        print(f"Not merging pull request {number}:")
        for problem in found:
            print(f"- {problem}")
        print("Fix this and run it again, or ask the owner.")
        return 1
    code, out = run("gh", "pr", "merge", number, "--repo", REPO, "--squash", "--delete-branch",
                    "--match-head-commit", head)
    if code != 0:
        # gh merges on GitHub first, then tidies the local branch; a failed tidy-up is not a failed merge
        _, state = run("gh", "pr", "view", number, "--repo", REPO, "--json", "state", "--jq", ".state")
        if state != "MERGED":
            print(f"GitHub did not merge pull request {number}: {out[:300]}")
            return 1
        print(f"Merged pull request {number} ({head[:7]}) into main, but tidying the local branch failed: {out[:200]}")
        return 0
    print(f"Merged pull request {number} ({head[:7]}) into main.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
