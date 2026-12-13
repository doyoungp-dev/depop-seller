"""Claude Code guard for this repo, run before every shell command (see .claude/settings.json).

- A commit, or a pull request's title, description or comment, that would publish this computer's
  home folder, the user's name, or a real-looking API key or GitHub token is stopped: everything
  committed or posted here is public.
- A force push, which would rewrite the public history, is stopped.
- A person approves every release, because a release is what reaches installed copies: `release`
  (which pushes its own commit straight to `main`) and `gh release` changes ask, and GitHub's
  `release` environment waits for the owner again before anything is published.
- An ordinary `gh pr merge <number>` runs only when the guard has itself read on GitHub that both
  required checks (Windows and macOS) passed on the pull request's latest commit. Branch protection
  does not bind the owner's admin account, so this is checked here rather than trusted to GitHub;
  Claude also merges only after a clean independent review (CLAUDE.md). A merge the guard cannot
  confirm - checks pending or failed, no number, another repo (`-R`, `GH_REPO`, another folder), a
  push in the same command, GitHub's latest commit differing from the one this computer last
  pushed, GitHub unreachable - asks. Skipping the checks (--admin) or turning on auto-merge (--auto) is stopped.
  A GitHub API call that writes, a push that may reach `main` and a pushed version tag need the
  owner's yes.

Every check runs on every command and the strictest answer wins (stop, then ask, then run).

Reads the hook payload on stdin and answers with a PreToolUse decision on stdout; says nothing when
the command is fine. Standard library only, so it runs on Windows and macOS alike.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

KEY = re.compile(r"sk-ant-api\d\d-[A-Za-z0-9_-]{20,}|\bgh[pousr]_[A-Za-z0-9]{30,}|\bgithub_pat_[A-Za-z0-9_]{30,}")
FORCE_PUSH = re.compile(r"\bgit\b[^;&|\n]*\bpush\b[^;&|\n]*(\s--force(-with-lease)?\b|\s-[a-zA-Z]*f\b|\s\+[^\s]+)")
RELEASE = re.compile(r"\bdepop_seller\s+release\b(?![^;&|\n]*--dry-run)"
                     r"|\bgh(?:\.exe)?[\"']?\s+release\s+(create|delete|upload|edit)\b")
COMMIT = re.compile(r"\bgit\b[^;&|\n]*\bcommit\b")
# any way of running gh: gh, gh.exe, a quoted full path ("C:/Program Files/GitHub CLI/gh.exe")
GH = r"\bgh(?:\.exe)?[\"']?"
FLAGS = r"(?:-\S+(?:\s+[^-\s]\S*)?\s+)*"          # flags, some with a value: -R owner/repo, --repo x
# `gh pr merge`, with flags such as -R before or between the words - but not `merge` in a title
MERGE = re.compile(GH + r"\s+" + FLAGS + r"pr\s+" + FLAGS + r"merge\b")
API = re.compile(GH + r"\s+api\b(?P<rest>[^;&|\n]*)")
BYPASS = re.compile(r"\s--(?:admin|auto)\b")
REPO = "doyoungp-dev/depop-seller"
REQUIRED_CHECKS = ("windows-latest", "macos-latest")       # main's branch protection requires both
# what may follow `gh pr merge` before the pull request's number: flags that take no value
MERGE_TARGET = re.compile(r"^(?:\s+(?:--squash|--merge|--rebase|--delete-branch|-[sdmr]+))*\s+[\"']?(\d+)[\"']?(?=\s|$)")
# text that becomes public on GitHub: a pull request's title and description, comments, reviews
POST = re.compile(GH + r"\s+" + FLAGS + r"(?:pr|issue)\s+" + FLAGS + r"(?:create|edit|comment|review)\b")
BODY_FILE = re.compile(r"(?:^|\s)(?:--body-file|-F)(?:\s+|=)[\"']?([^\"'\s;&|]+)")
OTHER_REPO = re.compile(r"(?:^|\s)(?:-R|--repo)[\s=]+[\"']?(?!" + re.escape(REPO) + r"[\"'\s]|" + re.escape(REPO) + r"$)\S")
# `git push` as the command run - git, git.exe or a quoted path, global options, then `push` - so
# `git log --grep push` or a commit message about pushing is not taken for one
PUSH = re.compile(r"\bgit(?:\.exe)?[\"']?\s+(?P<globals>(?:(?:-C|-c)\s+\S+\s+|--?[\w-]+(?:=\S+)?\s+)*)"
                  r"push\b(?P<rest>[^;&|\n]*)")
ELSEWHERE = re.compile(r"(?:^|[;&|(\s])(?:cd|chdir|pushd|Set-Location|Push-Location|sl)\s", re.IGNORECASE)
# `git switch <branch>` / `git checkout <branch>` earlier in the same command changes what a bare push sends
SWITCH = re.compile(r"\bgit(?:\.exe)?[\"']?\s+(?:switch|checkout)\b(?P<rest>[^;&|\n]*)")
# push options that take no value; any other option may hide a remote or a branch, so it asks
PUSH_FLAGS = {"-u", "--set-upstream", "-v", "--verbose", "-q", "--quiet", "--tags", "--follow-tags",
              "--no-verify", "--verify", "--progress", "--no-progress", "--porcelain", "-4", "-6", "--ipv4",
              "--ipv6", "--atomic", "--no-atomic", "--thin", "--no-thin", "-d", "--delete", "--prune"}
CONTINUATION = re.compile(r"(?:\\|`)\r?\n")       # a bash backslash or PowerShell backtick continuation
MAX_FILE = 2 * 1024 * 1024


def _short_name(folder: Path) -> str | None:
    """Windows' 8.3 spelling of a folder (C:\\Users\\ABCDEF~1), which keeps part of the name."""
    if os.name != "nt":
        return None
    import ctypes
    buffer = ctypes.create_unicode_buffer(1024)
    if ctypes.windll.kernel32.GetShortPathNameW(str(folder), buffer, len(buffer)):
        return buffer.value
    return None


def markers(home: Path) -> list[str]:
    """What must never appear in a commit, lower-cased: the home folder in every spelling, and its
    name (on most computers the user's own name)."""
    found = {str(home), home.as_posix()}
    short = _short_name(home)
    if short:
        found |= {short, Path(short).as_posix()}
    if len(home.name) >= 5:
        found.add(home.name)
    return sorted({m.lower() for m in found if m})


def without_repo_path(command: str, repo: Path) -> str:
    """The command minus the repo's own folder, which a command may name (`cd <repo> && git commit`)
    without anything of it being committed. Any other mention of the home folder still counts."""
    spellings = {str(repo), repo.as_posix()}
    short = _short_name(repo)
    if short:
        spellings |= {short, Path(short).as_posix()}
    posix = repo.as_posix()
    if len(posix) > 2 and posix[1] == ":":                       # Git Bash spells C:/x as /c/x
        spellings.add("/" + posix[0].lower() + posix[2:])
    for spelling in sorted(spellings, key=len, reverse=True):
        command = re.sub(re.escape(spelling), "<repo>", command, flags=re.IGNORECASE)
    return command


def leaks(text: str, marks: list[str]) -> list[str]:
    """Plain names of what this text gives away (never the secret itself)."""
    found = []
    lower = text.lower()
    if any(m in lower for m in marks):
        found.append("this computer's home folder or the user's name")
    if KEY.search(text):
        found.append("a real-looking API key or GitHub token")
    return found


def _git(cwd: str, *args: str) -> str:
    done = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", check=False)
    return done.stdout if done.returncode == 0 else ""


def pending_changes(cwd: str) -> dict[str, str]:
    """Every line a commit could take from here: added lines of tracked files (staged or not, since
    `git add` may run in the same command) and the contents of new, not-ignored files."""
    out: dict[str, str] = {}
    current = None
    for line in _git(cwd, "diff", "HEAD", "--no-color", "-U0").splitlines():
        if line.startswith("+++ "):
            current = line[6:] if line.startswith("+++ b/") else None
        elif current and line.startswith("+"):
            out[current] = out.get(current, "") + line[1:] + "\n"
    for name in _git(cwd, "ls-files", "--others", "--exclude-standard").splitlines():
        path = Path(cwd) / name
        try:
            if path.is_file() and path.stat().st_size <= MAX_FILE:
                out[name] = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
    return out


def pushes_main(rest: str, cwd: str, elsewhere: bool = False) -> str | None:
    """'deny', 'ask' or None for what follows `git push`. Only a push that clearly names another
    branch goes ahead; anything that might reach `main`, or cannot be read for sure, asks.
    `elsewhere`: the push runs in another checkout (`-C`, `cd ...`), whose branch is unknown."""
    rest = re.split(r"\s*\d*[<>]", rest)[0]         # a redirect (2>&1, > log) is not a refspec
    words = re.sub(r"[\"'()]", " ", rest).split()
    flags = []
    for w in (w for w in words if w.startswith("-")):
        # combined short options (-uq) are the single ones (-u -q)
        flags += [f"-{c}" for c in w[1:]] if re.fullmatch(r"-[a-z]{2,}", w) else [w]
    if any(c in w for w in words for c in "$%`"):   # a branch held in a variable cannot be read
        return "ask"
    if "--mirror" in flags:                         # mirrors every branch, forced and with deletions
        return "deny"
    if "-n" in flags or "--dry-run" in flags:       # changes nothing
        return None
    if any(f not in PUSH_FLAGS for f in flags):     # --all, --repo=, -o value, ...: cannot be read for sure
        return "ask"
    if "--tags" in flags or "--follow-tags" in flags:   # may push a version tag, which starts a release
        return "ask"
    refspecs = [w for w in words if not w.startswith("-")][1:]   # the first word is the remote
    on_main = None
    for spec in refspecs or [""]:
        target = spec.split(":")[-1].lstrip("+")
        target = re.sub(r"^(?:refs/)?(?:heads/)?", "", target)
        if target in ("", "HEAD", "@"):             # nothing named: the current branch
            if on_main is None:
                on_main = elsewhere or _git(cwd, "rev-parse", "--abbrev-ref", "HEAD").strip() in ("main", "")
            if on_main:
                return "ask"
        elif target == "main":
            return "ask"
        elif re.fullmatch(r"(?:refs/)?(?:tags/)?v\d+(?:\.\d+)*", target):   # a version tag starts a release on GitHub
            return "ask"
    return None


def _gh(cwd: str, *args: str) -> str:
    try:
        done = subprocess.run(["gh", *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", check=False, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return ""
    return done.stdout if done.returncode == 0 else ""


def in_this_repo(cwd: str) -> bool:
    """Whether the folder the command runs in is a clone of this repo, so `gh` acts on it."""
    url = _git(cwd, "remote", "get-url", "origin").strip()
    return bool(re.search(r"github\.com[:/]doyoungp-dev/depop[-_]seller(?:\.git)?/?$", url))


def checks_passed(number: str, cwd: str) -> bool:
    """Whether pull request `number` is open, mergeable, and both required checks passed on its latest
    commit, as GitHub reports it right now - and that commit is the one this computer last saw on the
    branch (`origin/<branch>`), so a push GitHub has not caught up with yet cannot slip through on the
    previous commit's checks. Anything unreadable counts as not passed."""
    try:
        pr = json.loads(_gh(cwd, "pr", "view", number, "--repo", REPO,
                            "--json", "state,mergeStateStatus,statusCheckRollup,headRefName,headRefOid"))
    except ValueError:
        return False
    if not isinstance(pr, dict) or pr.get("state") != "OPEN" or pr.get("mergeStateStatus") not in (
            "CLEAN", "HAS_HOOKS", "UNSTABLE", "BEHIND"):
        return False
    head, branch = str(pr.get("headRefOid") or ""), str(pr.get("headRefName") or "")
    if not head or not branch or _git(cwd, "rev-parse", "--verify", "-q", f"refs/remotes/origin/{branch}").strip() != head:
        return False
    results = {c.get("name"): c.get("conclusion") for c in pr.get("statusCheckRollup") or [] if isinstance(c, dict)}
    return all(results.get(name) == "SUCCESS" for name in REQUIRED_CHECKS)


def merge_unconfirmed(command: str, cwd: str) -> str | None:
    """Why the guard cannot confirm a `gh pr merge` in this command is safe to run unasked, or None."""
    merges = list(MERGE.finditer(command))
    if not merges:
        return None
    if PUSH.search(command):
        return "it pushes in the same command, so the checks GitHub reports are for an older commit"
    if OTHER_REPO.search(command) or re.search(r"\bGH_REPO\b", command, re.IGNORECASE):
        return "it may name another repository"
    if not in_this_repo(cwd):
        return "its folder is not a clone of this repository"
    here = re.sub(r"(?:cd|chdir|pushd|Set-Location|Push-Location|sl)\s+[\"']?<repo>[\"']?", " ",
                  without_repo_path(command, Path(cwd)), flags=re.IGNORECASE)      # `cd <this repo>` is fine
    if ELSEWHERE.search(here):
        return "it runs in another folder"
    for merge in merges:
        target = MERGE_TARGET.match(command[merge.end():])
        if not target:
            return "it does not name the pull request by number"
        if not checks_passed(target.group(1), cwd):
            return (f"GitHub does not show pull request {target.group(1)} as open and mergeable with both "
                    "required checks passed on its latest commit")
    return None


def api_writes(rest: str) -> bool:
    """Whether a `gh api` call may change something: a method other than GET, a field or body
    (gh then sends POST), or a GraphQL mutation (or a query read from a file the guard cannot see)."""
    method = re.search(r"(?:^|\s)(?:-X|--method)[\s=]*[\"']?([A-Za-z]+)", rest)
    if method and method.group(1).upper() != "GET":
        return True
    if re.search(r"\bgraphql\b", rest):
        return "mutation" in rest.lower() or "=@" in rest or "--input" in rest
    return bool(re.search(r"\s-[fF]|\s--(?:field|raw-field|input)\b", rest)) and not method


def check_merge(command: str, cwd: str) -> tuple[str, str] | None:
    """An ordinary merge runs once the guard has read on GitHub that its required checks passed;
    skipping the checks and mirror pushes are stopped; any other merge, any GitHub API call that
    writes, and any push that might reach `main` or push a version tag, ask. Every part of the command
    is checked and the strictest answer wins."""
    verdicts: list[tuple[str, str]] = []
    api_write = any(api_writes(m.group("rest")) for m in API.finditer(command))
    if (MERGE.search(command) or api_write) and BYPASS.search(command):
        verdicts.append(("deny", "Never skip the required checks (--admin) or turn on auto-merge (--auto). Wait "
                                 "for the checks, then merge normally."))
    elif api_write:
        verdicts.append(("ask", "This GitHub API call can change main or the repo's settings without the required "
                                "checks, so the owner approves it."))
    else:
        why = merge_unconfirmed(command, cwd)
        if why:
            verdicts.append(("ask", f"A merge runs by itself only once both required checks have passed, and the guard "
                                    f"cannot confirm that here: {why}. The owner decides."))
    moved = bool(ELSEWHERE.search(command))
    for push in PUSH.finditer(command):
        switched = False
        for switch in SWITCH.finditer(command[:push.start()]):
            words = re.sub(r"[\"'()]", " ", switch.group("rest")).split()
            new_branch = any(w in ("-c", "-C", "-b", "-B", "--create", "--orphan") for w in words)
            named = [w for w in words if not w.startswith("-")]
            switched = switched or (not new_branch and (not named or named[0] in ("main", "-", "@{-1}")))
        elsewhere = (moved or switched
                     or bool(re.search(r"(?:^|\s)(?:-C|--git-dir|--work-tree)\b", push.group("globals"))))
        verdict = pushes_main(push.group("rest"), cwd, elsewhere)
        if verdict == "deny":
            verdicts.append(("deny", "A mirror push overwrites and deletes branches on GitHub. Push one branch instead."))
        elif verdict == "ask":
            verdicts.append(("ask", "This push may reach main without a pull request, or push a version tag (which "
                                    "starts a release), so the owner approves it."))
    for level in ("deny", "ask"):
        found = [v for v in verdicts if v[0] == level]
        if found:
            return found[0]
    return None


def check_commit(command: str, cwd: str, home: Path) -> tuple[str, str] | None:
    """Nothing personal in a commit: everything committed here is public."""
    if not COMMIT.search(command):
        return None
    marks = markers(home)
    problems = [f"the command: {what}" for what in leaks(without_repo_path(command, Path(cwd)), marks)]
    for name, text in pending_changes(cwd).items():
        problems += [f"{name}: {what}" for what in leaks(text, marks)]
    if problems:
        return "deny", ("Everything committed here is public, and this commit would include "
                        + "; ".join(sorted(set(problems))[:5]) + ". Remove it, then commit again.")
    return None


def check_post(command: str, cwd: str, home: Path) -> tuple[str, str] | None:
    """Nothing personal in a pull request's title, description or comment: they are public too."""
    if not POST.search(command):
        return None
    marks = markers(home)
    problems = [f"the command: {what}" for what in leaks(without_repo_path(command, Path(cwd)), marks)]
    for name in BODY_FILE.findall(command):
        if name == "-":
            return "ask", "This posts text read from standard input, which the guard cannot check for anything personal."
        path = Path(cwd) / name
        try:
            text = path.read_text(encoding="utf-8", errors="ignore") if path.stat().st_size <= MAX_FILE else None
        except OSError:
            text = None
        if text is None:
            return "ask", f"This posts {name}, which the guard cannot read to check for anything personal."
        problems += [f"{name}: {what}" for what in leaks(text, marks)]
    if problems:
        return "deny", ("Everything posted on GitHub here is public, and this would include "
                        + "; ".join(sorted(set(problems))[:5]) + ". Remove it, then post again.")
    return None


def decide(command: str, cwd: str, home: Path) -> tuple[str, str] | None:
    """(decision, reason) for a shell command, or None to let it run. Every check runs and the
    strictest answer wins, so one part of a command cannot switch off the check on another."""
    command = CONTINUATION.sub(" ", command)
    verdicts = [
        ("deny", "Force pushing rewrites the public history of this repo. Push normally, or ask the owner.")
        if FORCE_PUSH.search(command) else None,
        ("ask", "This publishes a release, or changes one, and pushes straight to main. The owner decides.")
        if RELEASE.search(command) else None,
        check_merge(command, cwd),
        check_commit(command, cwd, home),
        check_post(command, cwd, home),
    ]
    for level in ("deny", "ask"):
        found = [v for v in verdicts if v and v[0] == level]
        if found:
            return level, " ".join(reason for _, reason in found)
    return None


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except ValueError:
        return 0
    command = str((payload.get("tool_input") or {}).get("command") or "")
    if not command:
        return 0
    cwd = next((c for c in (payload.get("cwd"), os.environ.get("CLAUDE_PROJECT_DIR"), os.getcwd())
                if c and Path(c).is_dir()), os.getcwd())
    try:
        verdict = decide(command, cwd, Path.home())
    except Exception as e:  # noqa: BLE001 - a guard that cannot check asks instead of crashing
        verdict = ("ask", f"The repo's guard could not check this command ({type(e).__name__}). Please look at it.")
    if verdict:
        decision, reason = verdict
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                                 "permissionDecision": decision,
                                                 "permissionDecisionReason": reason}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
