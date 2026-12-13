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
    "gh pr merge 9 -Rsomeorg/repo", "GH_REPO=someorg/work gh pr merge 9",         # spellings that once slipped past
    "gh pr merge 3 --squash && gh pr merge 9 --squash",                          # more than one
])
def test_a_plain_merge_always_waits_for_the_owner(command, tmp_path: Path):
    """Reading command text cannot tell a safe merge from an unsafe one (docs/LESSONS.md); the merge
    script (tests/test_merge.py) is the one way to merge unasked."""
    decision, reason = guard.decide(command, str(tmp_path), tmp_path)
    assert decision == "ask" and "owner" in reason and "merge.py" in reason


def test_the_merge_script_is_left_to_check_for_itself(tmp_path: Path):
    for command in (".venv/bin/python .claude/hooks/merge.py 9", "python .claude/hooks/merge.py 9"):
        assert guard.decide(command, str(tmp_path), tmp_path) is None, command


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
    for command in ("gh pr create --title Fix --body-file missing.md", "gh pr create --title Fix --body-file -",
                    'gh pr create --title t --body "$(cat leaky.md)"', "gh pr edit 9 --body `cat leaky.md`"):
        assert guard.decide(command, str(tmp_path), home)[0] == "ask", command


def test_text_quoting_the_repo_or_filled_in_by_the_shell_is_not_waved_through(tmp_path: Path):
    """The repo lives in the home folder, so its path is personal in a message even though naming it
    as the place to run (`cd <repo>`, `git -C <repo>`) is fine; and text the shell fills in after the
    guard has looked cannot be checked at all."""
    home = tmp_path / "Users" / "Some Body"
    repo = home / "Desktop" / "project"
    repo.mkdir(parents=True)
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True, capture_output=True)
    nl = chr(10)
    heredoc = "\"$(cat <<'EOF'" + nl + "Uses `merge.py` and $HOME literally" + nl + "EOF" + nl + ")\""
    for command in (f'cd "{repo}" && git commit -m tidy', f'git -C "{repo}" commit -m tidy',
                    f'cd "{repo}" && gh pr create --title Fix --body "All tests pass"',
                    "git commit -m " + heredoc, "gh pr create --title Fix --body " + heredoc,
                    # naming files by their full path is fine: only the message is published
                    f'git add "{repo}/CLAUDE.md" && git commit -m Docs',
                    f'git -C "{repo}" add "{repo}/CLAUDE.md" && git -C "{repo}" commit -m Docs',
                    f'"{repo}/.venv/bin/python" -m pytest -q && git commit -m Docs',
                    'git commit -m "Subject' + nl + nl + 'More; and more"'):
        assert guard.decide(command, str(repo), home) is None, command
    for command in (f'gh pr create --title Fix --body "Ran {repo}/.venv/bin/python -m pytest"',
                    f'git commit -m "Tested with {repo}/.venv/bin/python"',
                    f'gh pr comment 9 --body "see {repo.as_posix()}/docs"'):
        assert guard.decide(command, str(repo), home)[0] == "deny", command
    for command in ('gh pr create --title x -b "Data now lives in $HOME/DepopSeller"', 'git commit -m "in ${HOME}"',
                    "gh pr create --title x --body \"$(cat <<EOF" + nl + "$HOME" + nl + "EOF" + nl + ")\"",
                    "cat notes.md | gh pr create --title x --body-file /dev/stdin", "git commit -F /dev/stdin",
                    'gh pr create --title x --body "$(cat notes.md)"', "git commit -F missing.txt",
                    "$env:USERPROFILE | Out-Null; git commit -m $env:USERPROFILE",
                    'git commit -m "Subject' + nl + nl + 'The data folder is $HOME/DepopSeller"',   # a later line
                    'gh pr create --title t --body "Line' + nl + nl + 'Runs from `pwd`"',
                    'git commit -m "Fix a; by $USER"',                                  # after a ; inside quotes
                    'V=.venv/bin; "$V/ruff" check . && git commit -m tidy'):            # anywhere in the command
        assert guard.decide(command, str(repo), home)[0] == "ask", command
    # a leak is stopped even when something else in the command could not be read
    for command in (f'git commit -m "See {home}/x and $HOME"', f'gh pr create --title "{home}" --body "$(cat x)"'):
        assert guard.decide(command, str(repo), home)[0] == "deny", command
    (repo / "notes.md").write_text(f"photos in {home}/Pictures", encoding="utf-8")
    assert guard.decide('git add notes.md && git commit -m "Docs for $USER"', str(repo), home)[0] == "deny"
    (repo / "notes.md").unlink()
    (repo / "msg.txt").write_text(f"Built in {home}", encoding="utf-8")
    for command in ("git commit -F msg.txt", "git commit -aF msg.txt", "git commit --file=msg.txt"):
        assert guard.decide(command, str(repo), home)[0] == "deny", command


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
    # a guard that cannot run stops the command (exit 2) rather than letting the allow list wave it through
    assert all(x["command"].rstrip().endswith("exit 2; }") for h in hooks for x in h["hooks"] if "guard.py" in x["command"])
    assert {"Read(./.env)", "Edit(./.env)", "Read(~/DepopSeller/.env)"} <= set(settings["permissions"]["deny"])
    assert settings["attribution"] == {"commit": "", "pr": "", "sessionUrl": False}


def test_routine_work_runs_freely_and_editing_the_rules_or_ci_asks():
    """The allow list names routine commands one by one, on the Mac's shell and Windows' PowerShell
    alike; no rule runs any program at all. Editing the agent's own settings and guard, or CI, asks,
    since those decide what runs unasked. (Tests the allow list runs can still run any code, which
    the guard does not see: it is a seatbelt, and GitHub holds the hard gates.)"""
    permissions = json.loads((config.PROJECT_ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))["permissions"]
    allow = permissions["allow"]
    assert {"Bash(git commit:*)", "Bash(.venv/bin/python .claude/hooks/merge.py:*)", "PowerShell(git commit *)",
            "PowerShell(.venv\\Scripts\\python.exe .claude\\hooks\\merge.py *)"} <= set(allow)
    assert not any("pr merge" in rule for rule in allow)                       # merging goes through the script
    for tool in ("Bash", "PowerShell"):                                         # the same list on both systems
        assert len([r for r in allow if r.startswith(tool + "(git ")]) >= 8, tool
    for too_broad in ("Bash", "Bash(*)", "Bash(python:*)", "Bash(python3:*)", "Bash(sh:*)", "Bash(bash:*)",
                      "Bash(git:*)", "Bash(gh:*)", "Bash(gh api:*)", "Bash(.venv/bin/python:*)",
                      "PowerShell", "PowerShell(*)", "PowerShell(python *)", "PowerShell(git *)", "PowerShell(gh *)",
                      "PowerShell(gh api *)", "PowerShell(powershell *)", "PowerShell(Invoke-Expression *)"):
        assert too_broad not in allow, too_broad
    assert not any("depop_seller release" in rule for rule in allow)             # a release always asks
    assert {"Edit(./.claude/**)", "Edit(./.github/**)"} <= set(permissions["ask"])
