# 5. The owner approves releases, not merges

**Status:** accepted, 2026-12-12. **Area:** `.claude/settings.json`, `.claude/hooks/guard.py`,
`.claude/hooks/merge.py`, `.claude/skills/release/SKILL.md`, `CLAUDE.md` (How changes are made).

## Context

Depop Seller is built by one person working with Claude Code. Until now that person approved
nearly everything: most shell commands (the shared settings allowed none) and every merge into
`main`, and every pull request also waited for an independent AI review. That is the norm for a
team, where each approval is a second person's look at someone else's change. With one owner it
became a stream of prompts, and a prompt that comes fifty times a day gets clicked through, not read
(approval fatigue). A rubber-stamped approval protects no one but still looks like a safeguard.

`main` reaches no user by itself. A seller's copy only changes when a release is published and they
press **Update**, so the release is the moment that matters.

## Decision

Put the person's approval where users are reached, make everything else automatic, and check the
remaining gates in code rather than by prompting for everything:

| | What | Enforced by |
|---|---|---|
| Runs unasked | reading, editing in the repo, tests, Ruff, mypy, git on branches, pull requests, the merge script | the allow list in `.claude/settings.json` (`Bash` rules for the Mac, the same list as `PowerShell` rules for Windows) |
| Merges only if | this repo, open, aimed at `main`, no conflict, every run of both required checks passed on the latest commit, and that commit is the one last pushed from here | `.claude/hooks/merge.py`, the one way to merge unasked; it merges exactly the commit it checked |
| The owner approves | every release: `release` on the computer (it pushes straight to `main`), then GitHub's `release` environment | `guard.py`; GitHub (required reviewer: the owner) |
| Still asks | any other merge (`gh pr merge`); GitHub API calls that write; a push to `main`; a pushed version tag; `gh release` changes; editing `.claude/` or `.github/`; posting text the guard cannot read | `guard.py`, ask rules in the settings |
| Never | reading `.env`; force push; `--admin`; `--auto`; committing or posting (pull request text, comments) a home folder path or a real-looking key | deny rules, `guard.py` |

Reviews: an independent AI review only for pull requests that change the safety setup (`.claude/`,
`.github/`); other changes merge on CI. The deep review (`code-reviewer`) runs only when the owner
asks for one, typically before a release that touches updates, the installer or sellers' data.

## Why a merge script, not a smarter guard

The first version let `gh pr merge` run unasked and taught the guard, which reads each command's
text, to judge whether the merge was safe. Three independent reviews each found new spellings that
slipped past it: the repo glued to `-R`, `GH_REPO`, a message pulled in through `$(...)`, GitHub
briefly reporting the previous commit's checks. Reading text cannot settle facts. The script takes
nothing from the command but a number and asks GitHub and git for the facts itself, so there is no
spelling to get wrong.

## How this differs from the dropped "safe files" exception

On 2026-11-27 Claude Code was going to merge by itself when the changed files were on a list, and
two independent reviews showed no list is safe here (`docs/LESSONS.md`). Here no list decides
whether a person or a check is skipped: every change passes the same checks and every release the
same approval. The one folder list only decides when an extra review is added, so getting it wrong
costs a review, never a gate.

## Consequences

- The owner is asked about the few things that are hard to undo, so those prompts get read.
- **What is enforced in code and what is not.** Branch protection requires both checks but does not
  bind admins, and the owner's account is one, so `merge.py` checks them itself and the guard asks
  before any other merge. "Review safety-setup changes" is a rule Claude follows from `CLAUDE.md`.
- **The guard is a seatbelt, not a lock.** It reads the text of each command. Code that a command
  runs - a test, a script - can do anything the computer's GitHub login allows without the guard
  seeing it, and the allow list lets tests run unasked. The protection against that is CI, the
  review of safety-setup changes and the owner's approval of every release, not the guard. A guard
  that cannot run stops the command instead of letting the allow list wave it through.
- A change that weakens the tests could turn CI green. Edits to `.github/` ask and get a review,
  and the owner reads the release notes before approving; the deep review is there when a release
  deserves it.
- Pull requests are opened unasked, so their text gets the same check for anything personal as a
  commit: it is just as public.
- A release approval covers everything since the last one, so its notes must say plainly what
  changed (`CLAUDE.md`: commit subjects are written for sellers).
- Tests: `tests/test_merge.py`; in `tests/test_guard.py`,
  `test_a_plain_merge_always_waits_for_the_owner`, `test_api_writes_and_every_push_to_main_wait_for_the_owner`,
  `test_publishing_a_release_asks_the_owner`, `test_a_pull_request_carrying_the_home_folder_or_a_key_is_stopped`,
  `test_routine_work_runs_freely_and_editing_the_rules_or_ci_asks`,
  `test_the_shared_settings_run_the_guard_and_keep_the_key_file_unreadable`.
