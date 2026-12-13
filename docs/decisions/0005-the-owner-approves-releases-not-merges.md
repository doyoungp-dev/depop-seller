# 5. The owner approves releases, not merges

**Status:** accepted, 2026-12-12. **Area:** `.claude/settings.json`, `.claude/hooks/guard.py`,
`.claude/skills/release/SKILL.md`, `CLAUDE.md` (How changes are made).

## Context

Depop Seller is built by one person working with Claude Code. Until now that person approved
nearly everything: most shell commands (the shared settings allowed none), and every merge into `main`. That is the norm for a team, where
each approval is a second person's look at someone else's change. With one owner it became a
stream of prompts, and a prompt that comes fifty times a day gets clicked through, not read
(approval fatigue). A rubber-stamped approval protects no one but still looks like a safeguard.

`main` reaches no user by itself. A seller's copy only changes when a release is published and they
press **Update**, so the release is the moment that matters.

## Decision

Put the person's approval where users are reached, make everything else automatic, and check the
gates in code (GitHub's environment, the guard reading GitHub) rather than by prompting for everything:

| | What | Enforced by |
|---|---|---|
| Runs unasked | reading, editing in the repo, tests, Ruff, mypy, git on branches, pull requests, ordinary merges | the allow list in `.claude/settings.json` (`Bash` rules for the Mac, the same list as `PowerShell` rules for Windows) |
| Merges only if | both required checks passed on the pull request's latest commit, and the latest independent review left nothing unfixed | `guard.py` reads the checks on GitHub before the merge runs; `CLAUDE.md` (the review) |
| The owner approves | every release: `release` on the computer (it pushes straight to `main`), then GitHub's `release` environment | `guard.py`; GitHub (required reviewer: the owner) |
| Still asks | editing `.claude/` or `.github/`; a merge the guard cannot confirm; GitHub API calls that write; a push to `main`; a pushed version tag; `gh release` changes | ask rules in the settings, `guard.py` |
| Never | reading `.env`; force push; `--admin`; `--auto`; committing or posting (pull request text, comments) a home folder path or a real-looking key | deny rules, `guard.py` |

The deep review (`code-reviewer`) runs only when the owner asks for one; the release skill no
longer offers it.

## How this differs from the dropped "safe files" exception

On 2026-11-27 Claude Code was going to merge by itself when the changed files were on a list, and
two independent reviews showed no list is safe here (`docs/LESSONS.md`). This decision has no list:
every change takes the same path - CI, an independent review, then the merge - and the person's
check moves from each change to each release, where it covers all of them at once.

## Consequences

- The owner is asked about the few things that are hard to undo, so those prompts get read.
- **What is enforced in code and what is not.** Branch protection requires both checks, but it does
  not bind admins and the owner's account is one, so GitHub alone would accept a merge with checks
  pending. The guard therefore asks GitHub itself, just before the merge, whether the pull request
  is open, mergeable and green on both checks on its latest commit, and asks the owner when it
  cannot confirm that (a push in the same command, no number, another repository through `-R`, `GH_REPO`
  or the folder, GitHub's latest commit not being the one last pushed from here, GitHub unreachable). `--admin` and
  `--auto` are stopped. "Only after a clean independent review" is a rule Claude follows from
  `CLAUDE.md`; nothing in code can tell a clean review from a missing one.
- **The guard is a seatbelt, not a lock.** It reads the text of each command. Code that a command
  runs - a test, a script - can do anything the computer's GitHub login allows without the guard
  seeing it, and the allow list lets tests run unasked. The protection against that is the
  independent review of every change and the owner's approval of every release, not the guard.
- Pull requests are opened unasked, so their text gets the same check for anything personal as a
  commit: it is just as public.
- A change that weakens the tests could turn CI green. Edits to `.github/` ask, the independent
  review reads every test change, and the owner reads the release notes before approving; the deep
  review is there when a release deserves it.
- The settings, the guard and CI decide what runs unasked, so editing them asks (Claude Code also
  protects `.git` and `.claude` by itself, whatever the allow list says).
- A release approval covers everything since the last one, so its notes must say plainly what
  changed (`CLAUDE.md`: commit subjects are written for sellers).
- Tests: `test_a_merge_runs_by_itself_once_github_shows_both_checks_passed`,
  `test_a_merge_the_guard_cannot_confirm_waits_for_the_owner`,
  `test_the_guard_reads_both_required_checks_from_github`,
  `test_api_writes_and_every_push_to_main_wait_for_the_owner`, `test_publishing_a_release_asks_the_owner`,
  `test_routine_work_runs_freely_and_editing_the_rules_or_ci_asks`.
