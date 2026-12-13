"""The Claude Code guard in .claude/hooks/guard.py: what it stops, what it asks about, and that an
ordinary command passes untouched. It runs before every shell command Claude starts in this repo."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

from depop_seller import config

GUARD = config.PROJECT_ROOT / ".claude" / "hooks" / "guard.py"
_spec = importlib.util.spec_from_file_location("guard", GUARD)
guard = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(guard)

FAKE_KEY = "sk-ant-api" + "03-" + "x" * 30          # built here so no key-shaped text sits in the repo


@pytest.fixture(autouse=True)
def _no_github(monkeypatch):
    """The guard asks GitHub whether a merge's checks passed; tests never reach GitHub."""
    monkeypatch.setattr(guard, "_gh", lambda cwd, *args: "")


@pytest.mark.parametrize("command", ["git push --force origin main", "git push -f", "git push origin +main",
                                     "git push --force-with-lease", "cd x && git push -uf origin main"])
def test_a_force_push_is_stopped(command, tmp_path: Path):
    assert guard.decide(command, str(tmp_path), tmp_path)[0] == "deny"


@pytest.mark.parametrize("command", [".venv/bin/python -m depop_seller release 1.2.0", "python -m depop_seller release",
                                     "gh release create v1.2.0 dist/x.zip", "gh release upload v1.2.0 x.zip",
                                     "gh release delete v1.2.0", "gh release edit v1.2.0 --draft=false",
                                     '"C:/Program Files/GitHub CLI/gh.exe" release create v1.2.0'])
def test_publishing_a_release_asks_the_owner(command, tmp_path: Path):
    assert guard.decide(command, str(tmp_path), tmp_path)[0] == "ask"


@pytest.mark.parametrize("command", ["git status", "git push origin my-change", "git push -u origin my-change",
                                     "python -m depop_seller release --dry-run", "gh release list",
                                     "gh pr create --title x", "gh pr view 7", "python -m pytest -q"])
def test_ordinary_commands_pass(command, tmp_path: Path):
    assert guard.decide(command, str(tmp_path), tmp_path) is None


def test_personal_paths_names_and_keys_are_recognised_in_any_spelling(tmp_path: Path):
    home = tmp_path / "Users" / "Some Body"
    marks = guard.markers(home)
    for text in (f"built in {home}", f"built in {home.as_posix().upper()}", "thanks, some body!"):
        assert guard.leaks(text, marks) == ["this computer's home folder or the user's name"]
    assert guard.leaks(f"key = {FAKE_KEY}", marks) == ["a real-looking API key or GitHub token"]
    assert guard.leaks("sk-ant-test-short and C:/Users/you/DepopSeller", marks) == []


def _repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    for args in (["init", "-q"], ["config", "user.email", "t@example.com"], ["config", "user.name", "t"]):
        subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)
    (repo / "ok.txt").write_text("hello", encoding="utf-8")
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-q", "-m", "start"], cwd=repo, check=True, capture_output=True)
    return repo


def test_a_commit_carrying_the_home_folder_or_a_key_is_stopped(tmp_path: Path):
    repo, home = _repo(tmp_path), tmp_path / "Users" / "Some Body"
    assert guard.decide("git commit -m tidy", str(repo), home) is None
    (repo / "notes.md").write_text(f"photos are in {home}/DepopSeller", encoding="utf-8")   # new, not yet added
    decision, reason = guard.decide("git add -A && git commit -m notes", str(repo), home)
    assert decision == "deny" and "notes.md" in reason and str(home) not in reason
    (repo / "notes.md").unlink()
    (repo / "ok.txt").write_text(f"hello {FAKE_KEY}", encoding="utf-8")                      # tracked, changed
    decision, reason = guard.decide("git commit -am change", str(repo), home)
    assert decision == "deny" and "ok.txt" in reason and FAKE_KEY not in reason


def test_naming_the_repo_s_own_folder_in_the_command_is_fine_but_nothing_else_personal(tmp_path: Path):
    home = tmp_path / "Users" / "Some Body"
    repo = home / "Desktop" / "project"
    repo.mkdir(parents=True)
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True, capture_output=True)
    for spelling in (str(repo), repo.as_posix()):
        assert guard.decide(f'cd "{spelling}" && git commit -m tidy', str(repo), home) is None
    decision, _ = guard.decide(f'git commit -m "photos live in {home}/Pictures"', str(repo), home)
    assert decision == "deny"


@pytest.mark.parametrize("command", [
    "gh pr merge 7 --squash --delete-branch",
    '"C:/Program Files/GitHub CLI/gh.exe" pr merge 7 --squash',                 # a full path, quoted
    "gh.exe pr merge 7",
    "gh pr -R doyoungp-dev/depop-seller merge 7",                                # flags before the subcommand
    "gh pr merge 3 --squash && gh pr merge 9 --squash",                          # more than one
    'cd "{repo}" && gh pr merge 8 --squash --delete-branch && git switch -q main && git pull -q',
])
def test_a_merge_runs_by_itself_once_github_shows_both_checks_passed(command, tmp_path: Path, monkeypatch):
    asked: list[str] = []
    monkeypatch.setattr(guard, "in_this_repo", lambda cwd: True)
    monkeypatch.setattr(guard, "checks_passed", lambda number, cwd: asked.append(number) or True)
    assert guard.decide(command.format(repo=tmp_path), str(tmp_path), tmp_path) is None
    assert asked                                                                 # GitHub was asked first


@pytest.mark.parametrize("command", [
    "gh pr merge 7 --squash",                                                    # checks pending or failed
    "gh pr merge --squash",                                                      # no number: the current branch
    "gh pr merge my-branch --squash",
    "gh pr merge 7 -R someone/else --squash", "gh pr merge 7 --repo=someone/else",
    "cd ../elsewhere && gh pr merge 7 --squash",
    "git push && gh pr merge 7 --squash",                                        # the checks are for an older commit
    "gh pr merge 7 --squash; git push origin my-change",
    "GH_REPO=someone/else gh pr merge 7 --squash",                               # gh's own setting for the repo
    "export GH_REPO=someone/else; gh pr merge 7 --squash", "$env:GH_REPO='someone/else'; gh pr merge 7 --squash",
])
def test_a_merge_the_guard_cannot_confirm_waits_for_the_owner(command, tmp_path: Path, monkeypatch):
    # GitHub says the checks passed everywhere except the first case, so each other reason asks by itself
    monkeypatch.setattr(guard, "in_this_repo", lambda cwd: True)
    monkeypatch.setattr(guard, "checks_passed", lambda number, cwd: command != "gh pr merge 7 --squash")
    decision, reason = guard.decide(command, str(tmp_path), tmp_path)
    assert decision == "ask" and "owner" in reason


def test_a_merge_from_a_folder_that_is_not_this_repo_waits_for_the_owner(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(guard, "checks_passed", lambda number, cwd: True)
    repo = _repo(tmp_path)
    assert guard.decide("gh pr merge 7 --squash", str(repo), tmp_path)[0] == "ask"          # no remote at all
    for url, ours in (("https://github.com/someorg/work.git", False), ("git@github.com:doyoungp-dev/depop-seller.git", True),
                      ("https://github.com/doyoungp-dev/depop_seller", True)):
        subprocess.run(["git", "remote", "remove", "origin"], cwd=repo, capture_output=True)
        subprocess.run(["git", "remote", "add", "origin", url], cwd=repo, check=True, capture_output=True)
        assert guard.in_this_repo(str(repo)) is ours, url


def _pr(state="OPEN", merge_state="CLEAN", head="abc123", **checks):
    rollup = [{"name": name, "status": "COMPLETED", "conclusion": result} for name, result in checks.items()]
    return json.dumps({"state": state, "mergeStateStatus": merge_state, "statusCheckRollup": rollup,
                       "headRefName": "my-change", "headRefOid": head})


@pytest.mark.parametrize(("answer", "passed"), [
    (_pr(**{"windows-latest": "SUCCESS", "macos-latest": "SUCCESS"}), True),
    (_pr(merge_state="UNKNOWN", **{"windows-latest": "SUCCESS", "macos-latest": "SUCCESS"}), False),
    (_pr(merge_state="BLOCKED", **{"windows-latest": "SUCCESS", "macos-latest": "SUCCESS"}), False),
    (_pr(state="MERGED", **{"windows-latest": "SUCCESS", "macos-latest": "SUCCESS"}), False),
    (_pr(**{"windows-latest": "SUCCESS", "macos-latest": None}), False),         # still running
    (_pr(**{"windows-latest": "SUCCESS", "macos-latest": "FAILURE"}), False),
    (_pr(**{"windows-latest": "SUCCESS"}), False),                               # one check missing
    (_pr(head="older1", **{"windows-latest": "SUCCESS", "macos-latest": "SUCCESS"}), False),   # GitHub behind a push
    ("", False), ("not json", False), ("[]", False),                            # GitHub unreachable or odd
])
def test_the_guard_reads_both_required_checks_from_github(answer, passed, monkeypatch):
    seen: list[tuple[str, ...]] = []
    monkeypatch.setattr(guard, "_gh", lambda cwd, *args: seen.append(args) or answer)
    # this computer last pushed abc123 to the branch
    monkeypatch.setattr(guard, "_git", lambda cwd, *args: "abc123\n" if args[-1] == "refs/remotes/origin/my-change" else "")
    assert guard.checks_passed("9", ".") is passed
    assert seen[0][:3] == ("pr", "view", "9") and "doyoungp-dev/depop-seller" in seen[0]


@pytest.mark.parametrize("command", [
    "gh api -X PUT repos/doyoungp-dev/depop-seller/pulls/7/merge",               # the REST API
    "gh api repos/o/r/merges -f base=main -f head=feat",                         # any API call that writes
    "gh api --method=PATCH repos/o/r/git/refs/heads/main",
    "gh api -X 'PUT' repos/o/r/pulls/7/merge", "gh api repos/o/r/merges -fbase=main -fhead=feat",
    "gh api graphql -F query=@mutation.graphql",
    "gh api graphql -f query='mutation { mergePullRequest(input: {}) { clientMutationId } }'",
    "git push origin main", "git push origin HEAD:main", "git push origin refs/heads/main",
    'git push origin "main"', "git push origin 'feat:main'", 'bash -c "git push origin main"',
    "powershell -Command \"git push origin main\"", "git push --all origin",
    # a version tag starts a release on GitHub
    "git push origin v1.1.8", "git push origin refs/tags/v2.0.0", "git push --tags origin", "git push --follow-tags",
])
def test_api_writes_and_every_push_to_main_wait_for_the_owner(command, tmp_path: Path):
    decision, reason = guard.decide(command, str(tmp_path), tmp_path)
    assert decision == "ask" and "owner" in reason


def test_a_bare_push_from_main_waits_for_the_owner_but_one_from_a_branch_does_not(tmp_path: Path):
    repo = _repo(tmp_path)
    subprocess.run(["git", "branch", "-M", "main"], cwd=repo, check=True, capture_output=True)
    for command in ("git push", "git push origin", "git push origin HEAD", "git push -u origin @",
                    "git push origin 2>&1", "git push origin 2>&1 | tee log", "git push origin > out.txt",
                    "git push -o ci.skip origin", "git.exe push origin"):
        assert guard.decide(command, str(repo), tmp_path)[0] == "ask", command
    for command in ("git log --grep push", "git help push", "git config --get push.default",
                    'git commit -m "The guard asks before any push that may reach main"'):
        assert guard.decide(command, str(repo), tmp_path) is None, command          # not pushes at all
    subprocess.run(["git", "switch", "-q", "-c", "my-change"], cwd=repo, check=True, capture_output=True)
    for command in ("git push", "git push origin HEAD", "git push -u origin my-change", "git stash push",
                    "git push origin my-change 2>&1", "git push --dry-run origin main"):
        assert guard.decide(command, str(repo), tmp_path) is None, command
    for command in ("git push origin my-change:heads/main", "git push --repo=origin main", "git push --all origin",
                    "git -C ../elsewhere push", "cd ../elsewhere && git push", "git push origin HEAD:refs/heads/main",
                    "git switch main && git merge my-change && git push",           # onto main in the same line
                    "git checkout main; git pull; git push origin HEAD", 'git push origin "$BRANCH"',
                    "Push-Location ../elsewhere; git push"):
        assert guard.decide(command, str(repo), tmp_path)[0] == "ask", command
    for command in ("git switch -c another && git push -u origin HEAD", "git push -uq origin my-change",
                    "git switch my-change && git push"):
        assert guard.decide(command, str(repo), tmp_path) is None, command
    for command in ("git push --mirror origin", "gh pr merge 7 --squash && git push --mirror origin"):
        assert guard.decide(command, str(repo), tmp_path)[0] == "deny", command


@pytest.mark.parametrize("command", ["gh pr create --title 'Every merge waits for the owner'", "gh pr list --search merge",
                                     "gh pr view 7", "gh api repos/doyoungp-dev/depop-seller/pulls/7",
                                     "gh api -X GET repos/o/r/actions/runs", "gh api -X GET search/issues -f q=x",
                                     "gh api graphql -f query='query { viewer { login } }'"])
def test_reading_and_creating_pull_requests_is_not_mistaken_for_a_merge(command, tmp_path: Path):
    assert guard.decide(command, str(tmp_path), tmp_path) is None


def test_a_pull_request_carrying_the_home_folder_or_a_key_is_stopped(tmp_path: Path):
    home = tmp_path / "Users" / "Some Body"
    (tmp_path / "clean.md").write_text("Fixes the guard.", encoding="utf-8")
    (tmp_path / "leaky.md").write_text(f"Failed at {home}/Desktop/x.py", encoding="utf-8")
    for command in ('gh pr create --title "Fix" --body "All tests pass"', "gh pr create --title Fix --body-file clean.md",
                    "gh pr edit 9 --body-file clean.md", "gh pr view 9", "gh pr list"):
        assert guard.decide(command, str(tmp_path), home) is None, command
    for command in (f'gh pr create --title "Fix" --body "Failed at {home}/Desktop/x.py"',
                    "gh pr create --title Fix --body-file leaky.md", "gh pr edit 9 -F leaky.md",
                    f'gh pr comment 9 --body "key {FAKE_KEY}"', f'gh issue create --title "{home}"'):
        decision, reason = guard.decide(command, str(tmp_path), home)
        assert decision == "deny" and str(home) not in reason and FAKE_KEY not in reason, command
    for command in ("gh pr create --title Fix --body-file missing.md", "gh pr create --title Fix --body-file -"):
        assert guard.decide(command, str(tmp_path), home)[0] == "ask", command


def test_merging_can_never_skip_the_checks_or_go_unattended(tmp_path: Path):
    bash_newline, ps_newline = chr(92) + chr(10), "`" + chr(10)                 # line continuations
    for command in ("gh pr merge 7 --admin --squash", "gh pr merge 7 --squash --auto", "gh pr merge 7 --admin=true",
                    "gh pr merge 7 --squash " + bash_newline + "  --admin", "gh pr merge 7 " + ps_newline + " --auto"):
        assert guard.decide(command, str(tmp_path), tmp_path)[0] == "deny", command


def test_one_part_of_a_command_cannot_switch_off_another_check(tmp_path: Path):
    repo, home = _repo(tmp_path), tmp_path / "Users" / "Some Body"
    decision, reason = guard.decide(f'git commit -m "see {home}" && gh pr merge 7 --squash', str(repo), home)
    assert decision == "deny" and "public" in reason                            # the commit check still ran


def test_the_hook_answers_claude_code_in_its_own_format(tmp_path: Path):
    payload = json.dumps({"tool_name": "Bash", "cwd": str(tmp_path), "tool_input": {"command": "git push -f"}})
    done = subprocess.run([sys.executable, str(GUARD)], input=payload, capture_output=True, text=True, check=True)
    answer = json.loads(done.stdout)["hookSpecificOutput"]
    assert answer["hookEventName"] == "PreToolUse" and answer["permissionDecision"] == "deny"
    quiet = json.dumps({"tool_name": "Bash", "cwd": str(tmp_path), "tool_input": {"command": "git status"}})
    assert subprocess.run([sys.executable, str(GUARD)], input=quiet, capture_output=True, text=True).stdout == ""


def test_the_shared_settings_run_the_guard_and_keep_the_key_file_unreadable():
    settings = json.loads((config.PROJECT_ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))
    hooks = settings["hooks"]["PreToolUse"]
    assert any("Bash" in h["matcher"] and any("guard.py" in x["command"] for x in h["hooks"]) for h in hooks)
    assert {"Read(./.env)", "Edit(./.env)", "Read(~/DepopSeller/.env)"} <= set(settings["permissions"]["deny"])
    assert settings["attribution"] == {"commit": "", "pr": "", "sessionUrl": False}


def test_routine_work_runs_freely_and_editing_the_rules_or_ci_asks():
    """The allow list names routine commands one by one, on the Mac's shell and Windows' PowerShell
    alike; no rule runs any program at all. Editing the agent's own settings and guard, or CI, asks,
    since those decide what runs unasked. (Tests the allow list runs can still run any code, which
    the guard does not see: it is a seatbelt, and GitHub holds the hard gates.)"""
    permissions = json.loads((config.PROJECT_ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))["permissions"]
    allow = permissions["allow"]
    assert {"Bash(git commit:*)", "Bash(gh pr merge:*)", "PowerShell(git commit *)", "PowerShell(gh pr merge *)"} <= set(allow)
    for tool in ("Bash", "PowerShell"):                                         # the same list on both systems
        assert len([r for r in allow if r.startswith(tool + "(git ")]) >= 8, tool
    for too_broad in ("Bash", "Bash(*)", "Bash(python:*)", "Bash(python3:*)", "Bash(sh:*)", "Bash(bash:*)",
                      "Bash(git:*)", "Bash(gh:*)", "Bash(gh api:*)", "Bash(.venv/bin/python:*)",
                      "PowerShell", "PowerShell(*)", "PowerShell(python *)", "PowerShell(git *)", "PowerShell(gh *)",
                      "PowerShell(gh api *)", "PowerShell(powershell *)", "PowerShell(Invoke-Expression *)"):
        assert too_broad not in allow, too_broad
    assert not any("depop_seller release" in rule for rule in allow)             # a release always asks
    assert {"Edit(./.claude/**)", "Edit(./.github/**)"} <= set(permissions["ask"])
