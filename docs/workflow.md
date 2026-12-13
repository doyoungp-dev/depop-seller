# How changes reach `main` and users

The detail behind the short rules in [`CLAUDE.md`](../CLAUDE.md). Read it before changing `.claude/`
or `.github/`, or when something here refuses. The reasoning is in
[`decisions/0005`](decisions/0005-the-owner-approves-releases-not-merges.md).

## Branches, pull requests and merging

- Every change goes on a branch and through a pull request; CI (`.github/workflows/tests.yml`: tests,
  Ruff and mypy on `windows-latest` and `macos-latest`, Python 3.14) runs on every pull request and
  every push to `main`. It needs no secrets; never give it the API key.
- Claude merges with `.claude/hooks/merge.py <number>` and no other way. It takes nothing but the
  number and checks the facts on GitHub itself: this repo, open, not a draft, aimed at `main`, no
  conflict, every run of both required checks passed on the latest commit, and that commit is the
  one last pushed from here. Then it merges exactly that commit (`--match-head-commit`). If it
  refuses, fix what it names or bring it to the owner. Tests: `tests/test_merge.py`.
- `main` is protected: no force pushes, no deletion, both checks required - but branch protection
  does not bind the owner's admin account, which is why `merge.py` checks for itself and a plain
  `gh pr merge` asks the owner.
- After merging, switch to `main` and pull (in that chat's own worktree).

## Permissions and the guard

- `.claude/settings.json` allows routine commands by name (tests, Ruff, mypy, git on branches, pull
  requests, the merge script), as `Bash(...)` rules for the Mac and the same list as
  `PowerShell(...)` rules for Windows; asks before edits to `.claude/` and `.github/`; denies reading
  or editing any `.env`; and turns commit attribution off. Claude Code itself also protects `.git`
  and `.claude`.
- `.claude/hooks/guard.py` runs before every shell command (`tests/test_guard.py`). It stops: force
  and mirror pushes, `--admin` and `--auto`, and a commit or pull request text (title, description,
  comment, message file) that would publish this computer's home folder - the repo's own path
  included - the user's name or a real-looking key. It asks before: any merge other than
  `merge.py`, a GitHub API call that writes, a push that may reach `main`, a pushed version tag,
  `release`, a `gh release` change, and a commit or post whose text the shell fills in (`$(...)`, a
  variable - write it out or use a quoted `<<'EOF'` heredoc). If the guard cannot run, the command
  is stopped.
- The guard reads command text, so it is a seatbelt against slips, not a lock: code a command runs
  (a test, a script) is invisible to it. Never look for a way around it; when it asks, the answer is
  the owner's.

## Reviews

- **Safety-setup changes** (`.claude/`, `.github/`) get an independent review before merging: a
  fresh subagent on Sonnet (never a fork) whose prompt holds only the PR number and the task, or
  `/code-review <PR number>` from a new session - plain, never `ultra`, `--comment` or `--post`.
  Report correctness problems and breaks of `CLAUDE.md`'s rules, privacy above all, not style. Fix
  what it confirms; review again only if the fixes are more than trivial, at most twice, then bring
  what remains to the owner.
- **Everything else** merges on CI alone.
- **The deep review** (`code-reviewer` agent) runs only when the owner asks ("deep review PR 5",
  "deep review before the release"), with only the PR number or range in its prompt. Never start or
  offer it otherwise.
- **The privacy check** (`privacy-reviewer` agent, Sonnet) runs before committing changes to the
  README, `CHANGELOG.md` or release notes - the prose people read, where a friend's name or the
  shop's handle can slip in that the guard cannot recognise. Code changes do not need it.

## Releases

- `python -m depop_seller release [X.Y.Z] [--notes ...] [--dry-run]`, through the `release` skill,
  from a clean `main` on either machine. It refuses unless this checkout is a fast-forward of
  `origin/main` with the same root commit - which keeps the private pre-publication history
  (`depop_seller-archive`) out of the public repo - and unless `tests.yml` passed on GitHub for that
  exact commit. It writes the version everywhere (including the README's download buttons and
  `CHANGELOG.md`), commits `Release X.Y.Z` straight to `main`, tags and pushes; the guard asks first.
- The tag starts `.github/workflows/release.yml`: tests on both systems, a fresh `windows-latest`
  machine builds `DepopSeller.zip`, `DepopSeller-Mac.zip` and the installer, and the publishing job
  waits in the `release` environment for the owner's approval (only `v*` tags). Details:
  [architecture.md](architecture.md) (Releases).
- Pushing to `main` reaches no user. Users get a change only through a release, and a release
  missing one of its three files would break a download button.
- The README's two download buttons point at `releases/latest/download/` (`DepopSellerSetup.exe`,
  `DepopSeller-Mac.zip`), so both always serve the newest version. Known Mac gaps: after **Update**
  a Mac closes and waits to be reopened (`updates.can_restart`), and Mac users install Python
  themselves while the Windows installer bundles it.
