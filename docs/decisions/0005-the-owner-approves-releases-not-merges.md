# 5. The owner approves releases, not merges

**Status:** accepted, 2026-12-12. **Area:** `.claude/settings.json`, `.claude/hooks/guard.py`,
`.claude/skills/release/SKILL.md`, `CLAUDE.md` (How changes are made).

## Context

Depop Seller is built by one person working with Claude Code. Until now that person approved
nearly everything: most shell commands (the shared settings allowed none), every merge into `main`,
and every release twice (once on the computer, once on GitHub). That is the norm for a team, where
each approval is a second person's look at someone else's change. With one owner it became a
stream of prompts, and a prompt that comes fifty times a day gets clicked through, not read
(approval fatigue). A rubber-stamped approval protects no one but still looks like a safeguard.

`main` reaches no user by itself. A seller's copy only changes when a release is published and they
press **Update**, so the release is the moment that matters.

## Decision

Put the person's approval where users are reached, make everything else automatic, and keep the
hard gates in GitHub rather than in a prompt:

| | What | Enforced by |
|---|---|---|
| Runs unasked | reading, editing in the repo, tests, Ruff, mypy, git on branches, pull requests, ordinary merges, `release` | the allow list in `.claude/settings.json` |
| Merges only if | both CI checks pass, and the latest independent review left nothing unfixed | GitHub's branch protection (the checks); `CLAUDE.md` (the review) |
| The owner approves | every release, on GitHub's `release` environment | GitHub (required reviewer: the owner) |
| Still asks | editing `.claude/` or `.github/`; GitHub API calls that write; a push to `main` without a pull request; a pushed version tag; `gh release` changes | ask rules in the settings, `guard.py` |
| Never | reading `.env`; force push; `--admin`; `--auto`; committing a home folder path or a real-looking key | deny rules, `guard.py` |

The deep review (`code-reviewer`) runs only when the owner asks for one; the release skill no
longer offers it.

## How this differs from the dropped "safe files" exception

On 2026-11-27 Claude Code was going to merge by itself when the changed files were on a list, and
two independent reviews showed no list is safe here (`docs/LESSONS.md`). This decision has no list:
every change takes the same path - CI, an independent review, then the merge - and the person's
check moves from each change to each release, where it covers all of them at once.

## Consequences

- The owner is asked about the few things that are hard to undo, so those prompts get read.
- **What is enforced in code and what is not.** GitHub will not merge without both checks, and
  `gh pr merge` refuses rather than skip them (`--admin` and `--auto` are stopped by the guard).
  "Only after a clean independent review" is a rule Claude follows from `CLAUDE.md`; nothing in
  code can tell a clean review from a missing one. Branch protection does not bind admins, which is
  why API calls that write still ask.
- A change that weakens the tests could turn CI green. Edits to `.github/` ask, the independent
  review reads every test change, and the owner reads the release notes before approving; the deep
  review is there when a release deserves it.
- The settings, the guard and CI decide what runs unasked, so editing them always asks: the agent
  cannot quietly loosen its own rules.
- A release approval covers everything since the last one, so its notes must say plainly what
  changed (`CLAUDE.md`: commit subjects are written for sellers).
- Tests: `test_an_ordinary_merge_runs_because_github_waits_for_the_checks`,
  `test_api_writes_and_every_push_to_main_wait_for_the_owner`,
  `test_publishing_around_the_release_environment_asks_the_owner`,
  `test_routine_work_runs_freely_but_the_agent_cannot_quietly_loosen_its_own_rules`.
