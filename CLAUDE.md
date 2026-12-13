# depop_seller

Depop Seller turns a shoot's clothing photos into Depop listings, on the seller's own computer:
Claude groups the photos into items, the seller fixes the grouping by drag and drop, Claude Code
writes each description in the seller's style, and a Chrome helper fills in Depop's listing form for
the seller to check and post. Windows and macOS. The users are not engineers, and the code is public.

This file holds the rules for every task. Read the detail only when the task needs it:

- [`docs/architecture.md`](docs/architecture.md) - how each feature works, and the data layout.
  **Read a feature's section before changing it, and update it in the same commit.**
- [`docs/workflow.md`](docs/workflow.md) - merging, the guard, reviews, CI and releases in detail.
- [`docs/mac-checklist.md`](docs/mac-checklist.md) - what still needs checking by hand on a Mac.
- [`docs/LESSONS.md`](docs/LESSONS.md) and [`docs/decisions/`](docs/decisions/) - add to them only
  for a failure that changes a rule, or a big choice. Day-to-day history lives in git and pull
  requests, never here.
- `chrome_extension/CLAUDE.md`, `depop_seller/static/CLAUDE.md` - loaded in those folders.

## Reporting back

End every finished task with a short summary of what changed and what was checked, then a **TL;DR**
of two or three plain-language lines: what it means for the owner and what they need to do next.
Say what is still open.

## How changes are made

- **Each chat works in its own git worktree**, so two chats never switch branches under each other.
  `git fetch` and branch from `origin/main`.
- **Branch, pull request, CI, merge.** Push the branch, open a pull request with `gh pr create`, and
  once CI (tests, Ruff, mypy on Windows and macOS) is green, merge with
  `python .claude/hooks/merge.py <number>` - never another way. Then tell the owner what was merged.
- **Reviews:** only changes to `.claude/` or `.github/` get an independent review (a fresh Sonnet
  subagent given only the PR number). The deep review (`code-reviewer`) runs only when the owner asks.
  Everything else merges on CI.
- **Privacy check:** run the `privacy-reviewer` agent before committing changes to the README,
  `CHANGELOG.md` or release notes.
- **Before every commit:** `ruff check .`, `mypy`, `pytest -q`.
- **After a change to a page or a route,** check it in the real app on a demo data folder
  (`verify-ui` skill), never on the seller's data.
- **Commit subjects are written for sellers:** they become the release notes and "What's new".
- **Releases** are the owner's: only when asked, through the `release` skill. The owner approves on
  the computer and again on GitHub before anything is published.
- **The guard** (`.claude/hooks/guard.py`) checks every shell command. If it stops something, fix the
  cause; when it asks, the answer is the owner's. Never work around it.

## Invariants

Each is explained, with its tests, in `docs/architecture.md` (section in brackets).

- The reviewer's photo order (`photo_no`) is sacred: nothing re-sorts it. (Photo pipeline)
- The app only ever adds to `raw_image/`; its own work never changes, moves or deletes a photo.
  Deleting a batch is the seller's explicit choice and goes to the Recycle Bin or Trash. (Pages)
- The API key is for grouping only. Descriptions and style changes run on the seller's Claude
  subscription, enforced twice in code. (Descriptions; decision 0002)
- The app never presses Post. The Depop tab never calls the app; the helper's background worker does.
  (Selling on Depop; decision 0001)
- Only Depop's pages get CORS, and only on the helper's routes; every foreign POST is refused. (Safety)
- No console windows; closing the app window closes the app. (Safety)
- Updates touch the app folder only. `DepopSeller.zip` keeps its `depop_seller_app/` folder, the
  installer's `AppId` never changes, and changing `project.dependencies` sends every installed copy
  to a new installer - a release decision, never a tidy-up. (Releases)
- Nothing that is built or installed may name a folder of the release machine. (Releases)
- Seller data lives only in the data folder (`~/DepopSeller`), never in the app folder. (Data layout)
- Windows and Mac are equals: a change that only works on one is not done, and where the mechanics
  differ, what the seller experiences must match.

## Public repo and privacy

- `github.com/doyoungp-dev/depop-seller`, **public**, MIT, branch `main`. Never create a repo called
  `depop_seller` (GitHub forwards that old name here). The pre-publication history lives in the
  private `depop_seller-archive` and never goes public.
- **Everything committed or posted is public** - code, docs, tests, commit messages, pull requests.
  Never commit photos, `manifest.csv`, `depop_seller.db`, `.env`, the seller's `description_style.md`,
  local paths (a home folder contains a real name), the shop handle, real listings, family or
  friends. Commit messages describe the software, never whose shop or batch prompted a change.
- **A personal project, not work.** The GitHub account is also used for the owner's job: never
  touch any organization's repos or APIs, and never suggest company resources. Only
  `doyoungp-dev/depop-seller` and `doyoungp-dev/depop_seller-archive`.
- Use the repo-local git identity already configured; do not change it.
- **Secrets:** never read, print or edit a `.env`, and never ask for a key in chat. Test fixtures use
  obviously fake keys (`sk-ant-test-...`), never the real `sk-ant-api03-` shape.
- **No cloud infrastructure.** The only network calls are the Anthropic API for grouping, Claude Code
  on the user's subscription for descriptions, Depop in the user's Chrome, and GitHub Releases when
  the user presses **Check for updates** or **Update** - never in the background. No hosted services,
  containers or deployment tooling.

## Environment

- Windows 11 (PowerShell 5.1; `git` and `gh` in `C:\Program Files\Git\cmd` and
  `C:\Program Files\GitHub CLI`, which a fresh shell may need on `$env:Path`) and a MacBook - two
  clones: `git pull` before starting, push when done.
- Anything OS-specific goes in `desktop.py` or behind a `sys.platform` / `os.name` branch with a test
  that fakes the other system - never a bare `os.startfile` or `taskkill` in feature code. Code for the
  other system gets `# type: ignore[attr-defined]`, never a changed platform check.
- Python 3.14 in `.venv` (`.venv\Scripts\python.exe` on Windows, `.venv/bin/python` on the Mac).
  **3.12-3.14 only, not 3.15** - see `docs/architecture.md` (Python versions) before changing that.
  Dependencies are in `pyproject.toml`; Playwright is the optional `automation` extra.
- Raw photos are iPhone `.HEIC`; decoding needs `pillow_heif.register_heif_opener()`.
- **Mac checks:** when a change is visible on a Mac in a way tests cannot prove (system dialogs,
  Finder, `desktop.py`, the `.app` bundle, `setup.sh`, the updater, downloads), add a line to
  `docs/mac-checklist.md` in the same commit.

## Conventions

- Python: type hints, `pathlib`, `argparse`, stdlib `logging`; small modules.
- Idempotent and safe: re-running never destroys data; `--apply` refuses a non-empty `sort_image/`
  unless `--force`.
- Tests use tiny synthetic images, never real photos.
- Follow the `claude-api` skill when touching `group.py` (no `budget_tokens`, no prefill;
  `output_config` for structured output).
- **Shell gotchas:** the Bash tool turns `\n` and backslashes inside heredocs into real characters -
  write files with the Write tool, or use `chr(10)` / `chr(92)`. In a page's JavaScript a real newline
  inside a quoted string stops the script from loading.
- `.claude/launch.json` (local) has `app-preview-8766`, which uses the seller's real data folder; for
  checks use the `verify-ui` skill's demo folder.
