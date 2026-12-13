---
name: release
description: Publish a new Depop Seller release to its users, from Windows or the MacBook (GitHub builds and publishes it). Use when the owner asks to release, publish or ship a version, or to get a change to sellers.
---

# Release Depop Seller

A release reaches every installed copy through **Check for updates**, so it is never a side effect of
other work: run it only when the owner asks for a release. The owner says yes twice:
`.claude/hooks/guard.py` asks before `release` runs (it pushes its own commit straight to `main`),
and GitHub's `release` environment waits for the owner's approval before anything is published.
That approval is the one person's check on everything merged since the last release (merges
themselves are automatic once CI passes, through `.claude/hooks/merge.py`), so the notes they read before
it must say what really changed.

Either machine works: `release` only checks, sets the version, commits, tags and pushes. The tag
starts `.github/workflows/release.yml`, which tests on Windows and macOS, builds the three files on a
fresh Windows machine and publishes them once approved.

## Before

1. `git switch main`, `git pull`, and a clean `git status`.
2. CI must be green on `HEAD`: `gh run list --repo doyoungp-dev/depop-seller --commit $(git rev-parse HEAD)`.
   `release` refuses otherwise. A red run means a test failed on Windows or macOS; read its log first.
3. Read **Check on a Mac** in `CLAUDE.md`. If an unchecked line covers a change going into this
   release, tell the owner; they decide whether it waits.
4. Draft the notes from `git log <last tag>..HEAD --format=%s` in plain words for sellers. Add:
   - if `chrome_extension/manifest.json`'s version changed: "open chrome://extensions in Chrome and
     press the reload arrow on Depop Seller";
   - if `project.dependencies` in `pyproject.toml` changed: installed Windows copies will be sent to
     the new installer instead of updating in place. Raise this with the owner before going on.
   Show the notes to the owner. They become the version's `CHANGELOG.md` section, which is what the
   release page and the app's "What's new" show.
5. A deep review runs only when the owner asks for one ("deep review before the release"); do not
   offer it. When they ask, start the `code-reviewer` agent on everything since the last tag and
   tell the owner what it found and what it could not check. If anything is fixed (through a pull
   request), `main` has moved: start again from step 1, so the checkout, CI and the notes are all
   current.

## Publish

6. `python -m depop_seller release X.Y.Z --notes "<notes>" --dry-run` (`.venv/bin/python` on the Mac,
   `.venv\Scripts\python.exe` on Windows), then fix every `!` line it reports. It builds the zips
   locally but publishes nothing.
7. Once the owner is happy with the notes: the same command without `--dry-run` (the guard asks
   the owner first). It commits `Release X.Y.Z` (versions,
   README buttons, `CHANGELOG.md`), tags, and pushes `main` and the tag. Every step can be re-run
   after a failure.
8. Tell the owner the release is waiting for them: on GitHub, Actions → **release** → the run for
   `vX.Y.Z` → **Review deployments** → tick `release` → **Approve and deploy**. It appears once the
   tests have passed and the files are built (about 20 minutes). Never approve it for them. A release
   the owner does not want is turned down with **Reject**, never left waiting: a waiting run stays
   open for 30 days and confuses what is current.
   Follow the run with `gh run watch <run id> --repo doyoungp-dev/depop-seller` (find the id with
   `gh run list --workflow release.yml --repo doyoungp-dev/depop-seller --limit 1`).

## After

9. Check `gh release view vX.Y.Z --repo doyoungp-dev/depop-seller`: `DepopSellerSetup.exe`,
   `DepopSeller.zip` and `DepopSeller-Mac.zip` must all be there, or a download button breaks, and
   it must not be a draft (`gh release list` shows drafts; delete a stray one only with the owner's yes).
   If the run failed, read its log. **Re-running the failed job** from the Actions tab only helps a
   one-off failure (a network or download hiccup): a re-run always uses the tagged commit's code and
   workflow. Anything that needs a fix goes through a pull request, and then a new `release`: tags
   never move, so it takes the next number by itself (`vX.Y.Z` stays as an unpublished tag, and its
   `CHANGELOG.md` section should be folded into the new one). The same applies when the owner turns a
   release down. Until the next release, the README's buttons show that unpublished number (the
   downloads themselves still serve the last published version) - tell the owner.
10. Check that the README's two buttons show the new version, `CHANGELOG.md` has the new section,
    and CI is green on the `Release X.Y.Z` commit.

Never publish a release missing one of its files, never replace a published file without the
owner's yes, and never force push.
