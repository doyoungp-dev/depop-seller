"""Publish a new version - for whoever maintains the app; sellers never use this. Works the same
from Windows and from a Mac, because the files people download are built on GitHub.

    python -m depop_seller release              # the next patch version (1.0.3 -> 1.0.4)
    python -m depop_seller release 1.1.0        # or name it
    python -m depop_seller release --dry-run    # every check and the zips, but nothing is published

Here, in order: the checkout must be clean and on main; GitHub must be reachable, signed in, public,
and hold the same history as this checkout; the tests must have passed on GitHub (Windows and macOS)
for exactly this commit. Then the version is written into the files that carry it and CHANGELOG.md
gets the notes, that is committed as `Release X.Y.Z`, tagged `vX.Y.Z`, and main and the tag are
pushed.

The tag starts `.github/workflows/release.yml` on GitHub: the tests again on both systems, then on a
fresh Windows machine `build_for_github` builds `DepopSeller.zip` from the committed files only
(checked exactly the way the app's updater will check it), `DepopSeller-Mac.zip` (the same files in a
"Depop Seller" folder, for the Mac download button) and the Windows installer. The release is
published with all three only after the owner approves it on GitHub (the `release` environment).
From then on every copy of the app finds it under Settings -> Check for updates.

Every step can be run again after a failure: the commit, the tag and the pushes are only made when
missing, and a version counts as released only once GitHub has the release.

The push is guarded. The public repository started from a clean snapshot; a checkout whose history
does not start at the same commit as the remote's main (one still carrying the private history the
snapshot was cut from) is refused, so that history can never reach it - not even through a tag.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import zipfile
from datetime import datetime
from pathlib import Path

from . import config, installer, share, updates

VERSION_FILES = ("pyproject.toml", "depop_seller/__init__.py", "Depop Seller.app/Contents/Info.plist", "README.md")
DIST = "dist"                                       # gitignored; the zip is built here
MAC_ASSET = "DepopSeller-Mac.zip"                   # what the README's Mac button downloads
MAC_FOLDER = "Depop Seller"                         # the folder a Mac user sees once it unzips


class ReleaseError(RuntimeError):
    pass


def _tool(name: str) -> str:
    found = shutil.which(name)
    if found:
        return found
    if os.name == "nt":                             # a fresh shell may not have them on PATH yet
        for folder in (r"C:\Program Files\Git\cmd", r"C:\Program Files\GitHub CLI"):
            guess = Path(folder) / f"{name}.exe"
            if guess.is_file():
                return str(guess)
    raise ReleaseError(f"{name} is not installed, or not on PATH")


def _run(*args: str, root: Path, check: bool = True) -> str:
    done = subprocess.run(list(args), cwd=str(root), capture_output=True, text=True,
                          encoding="utf-8", errors="replace")
    if check and done.returncode != 0:
        what = " ".join([Path(args[0]).stem, *args[1:3]])
        raise ReleaseError(f"{what} failed: {(done.stderr or done.stdout).strip()[-600:]}")
    return done.stdout.strip()


# ---- versions -------------------------------------------------------------------------------

def read_version(root: Path) -> str:
    text = (root / "depop_seller" / "__init__.py").read_text(encoding="utf-8")
    found = re.search(r'__version__\s*=\s*"([^"]+)"', text)
    if not found:
        raise ReleaseError("depop_seller/__init__.py has no __version__")
    return found.group(1)


def next_version(current: str, released: set[str]) -> str:
    """The version a release gets when none is named: the current one if it has never been
    released (the very first release), otherwise the next patch number."""
    if f"v{current}" not in released:
        return current
    major, minor, patch = (list(updates.parse_version(current)) + [0, 0])[:3]
    return f"{major}.{minor}.{patch + 1}"


def set_version(root: Path, version: str) -> list[str]:
    """Write the version into every file that carries it. Returns the files that changed."""
    rules = {
        "pyproject.toml": (r'(?m)^version = "[^"]*"', f'version = "{version}"'),
        "depop_seller/__init__.py": (r'__version__ = "[^"]*"', f'__version__ = "{version}"'),
        "Depop Seller.app/Contents/Info.plist": (
            r"(<key>CFBundle(?:ShortVersionString|Version)</key>\s*<string>)[^<]*(</string>)",
            rf"\g<1>{version}\g<2>"),
        # The download buttons carry the version in their own address. A badge that looks the
        # version up stayed stale on the project page, because GitHub keeps its own copy of
        # README images; a new address per release is a picture no cache has seen.
        "README.md": (r"(https://img\.shields\.io/badge/Download%20for%20(?:Windows|Mac)-)v[0-9.]+(-)",
                      rf"\g<1>v{version}\g<2>"),
    }
    changed = []
    for name, (pattern, replacement) in rules.items():
        path = root / name
        text = path.read_text(encoding="utf-8")
        new, count = re.subn(pattern, replacement, text)
        if count == 0:
            raise ReleaseError(f"no version found in {name}")
        if new != text:
            path.write_text(new, encoding="utf-8", newline=chr(10))
            changed.append(name)
    return changed


def default_notes(root: Path, git: str, previous: str | None) -> str:
    """What changed, for the release page and for Check for updates: the commit subjects since the
    last release. They are public already, and written for people rather than for machines."""
    if previous is None:
        return "The first release."
    subjects = _run(git, "log", "--no-merges", "--format=%s", f"{previous}..HEAD", root=root)
    lines = [f"- {s}" for s in subjects.splitlines() if s and not s.startswith("Release ")]
    return chr(10).join(lines) or "Small fixes."


CHANGELOG = "CHANGELOG.md"


def add_to_changelog(root: Path, version: str, notes: str, day: str) -> bool:
    """Put this release's notes at the top of CHANGELOG.md, under its heading. Does nothing when the
    version is already there, so running release again after a failure adds it once."""
    path = root / CHANGELOG
    if not path.is_file():
        return False
    text = path.read_text(encoding="utf-8")
    if re.search(rf"(?m)^## {re.escape(version)} ", text):
        return False
    section = f"## {version} - {day}" + chr(10) * 2 + notes.strip() + chr(10) * 2
    first = re.search(r"(?m)^## ", text)
    text = text[:first.start()] + section + text[first.start():] if first else text.rstrip() + chr(10) * 2 + section
    path.write_text(text, encoding="utf-8", newline=chr(10))
    return True


# ---- the zip ----------------------------------------------------------------------------------

def build_zip(root: Path, tracked: list[str], expect: str) -> Path:
    """DepopSeller.zip from the files git tracks - never whatever else sits in the folder - checked
    with the same code every installed app runs before it installs an update."""
    dest = root / DIST / updates.ASSET_NAME
    dest.parent.mkdir(exist_ok=True)
    dest.unlink(missing_ok=True)
    share.make_share_zip(dest, files=[root / name for name in tracked if name])
    version, files = updates.read_update(dest)
    if version != expect:
        raise ReleaseError(f"the zip says it is version {version}, expected {expect}")
    return dest


def build_mac_zip(root: Path, tracked: list[str], update_zip: Path) -> Path:
    """DepopSeller-Mac.zip: the same files as DepopSeller.zip, in a folder called "Depop Seller",
    which is what a Mac user sees when the download unzips. DepopSeller.zip itself keeps its
    `depop_seller_app/` folder: every installed copy's updater refuses a zip without it."""
    dest = root / DIST / MAC_ASSET
    dest.unlink(missing_ok=True)
    share.make_share_zip(dest, files=[root / name for name in tracked if name], top=MAC_FOLDER)

    def inside(path: Path, top: str) -> set[str]:
        return {n.removeprefix(top + "/") for n in zipfile.ZipFile(path).namelist()}

    if inside(dest, MAC_FOLDER) != inside(update_zip, updates.ZIP_ROOT):
        raise ReleaseError(f"{MAC_ASSET} does not hold the same files as {updates.ASSET_NAME}")
    return dest


# ---- the whole thing ------------------------------------------------------------------------

def release(version: str | None = None, *, notes: str | None = None, dry_run: bool = False,
            root: Path | None = None, say=print) -> dict:
    root = root or config.PROJECT_ROOT
    problems: list[str] = []

    def blocker(message: str) -> None:
        """A dry run lists everything that would stop the release; a real one stops at the first."""
        if not dry_run:
            raise ReleaseError(message)
        problems.append(message)
        say(f"   ! {message}")

    if not (root / ".git").exists():
        raise ReleaseError(f"{root} is not a git checkout")
    git = _tool("git")

    say("Checking the checkout")
    branch = _run(git, "rev-parse", "--abbrev-ref", "HEAD", root=root)
    if branch != "main":
        blocker(f"on branch {branch} - releases are made from main")
    dirty = _run(git, "status", "--porcelain", root=root)
    if dirty:
        blocker("there are uncommitted changes:" + chr(10) + dirty)

    say(f"Checking GitHub ({updates.REPO})")
    gh = _tool("gh")
    released: set[str] = set()
    origin = _run(git, "remote", "get-url", "origin", root=root, check=False).removesuffix(".git").rstrip("/")
    if not origin.lower().endswith(f"github.com/{updates.REPO}".lower()):
        blocker(f"origin is {origin or 'not set'}, but the app looks for updates at github.com/{updates.REPO}")
    elif subprocess.run([gh, "auth", "status"], capture_output=True).returncode != 0:
        blocker("the GitHub CLI is not signed in - run: gh auth login")
    else:
        private = _run(gh, "api", f"repos/{updates.REPO}", "--jq", ".private", root=root, check=False)
        if private != "false":
            blocker(f"github.com/{updates.REPO} is private (or missing): the app's Check for updates cannot see its releases")
        released = set(_run(gh, "api", f"repos/{updates.REPO}/releases", "--paginate", "--jq", ".[].tag_name",
                            root=root, check=False).split())
        _run(git, "fetch", "--quiet", "--tags", "origin", root=root)
        remote = _run(git, "rev-parse", "--verify", "--quiet", "origin/main", root=root, check=False)
        mine = sorted(_run(git, "rev-list", "--max-parents=0", "HEAD", root=root).split())
        if not remote:
            blocker("origin has no main branch yet - push the first snapshot by hand")
        elif mine != sorted(_run(git, "rev-list", "--max-parents=0", "origin/main", root=root).split()):
            blocker("this checkout's history does not start where origin's main does - refusing to push it there")
        elif subprocess.run([git, "merge-base", "--is-ancestor", "origin/main", "HEAD"], cwd=str(root)).returncode != 0:
            blocker("origin/main has commits this checkout does not - pull them first")

    current = read_version(root)
    head = _run(git, "rev-parse", "HEAD", root=root)
    # A version whose tag was pushed but never published (its build failed on GitHub, or the owner
    # turned it down) is spent: a tag never moves, so the next release takes the next number.
    spent = {t for t in _run(git, "tag", "--list", "v*", root=root, check=False).split()
             if t not in released and _run(git, "rev-parse", f"{t}^{{commit}}", root=root, check=False) != head}
    version = (version or next_version(current, released | spent)).lstrip("vV")
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise ReleaseError(f"{version!r} is not a version like 1.2.0")
    if f"v{version}" in released:
        blocker(f"v{version} has already been released")
    elif f"v{version}" in spent:
        blocker(f"the tag v{version} is already on an earlier commit (that release was never published) - release the next version instead")
    elif released and updates.parse_version(version) <= max(updates.parse_version(t) for t in released):
        blocker(f"{version} is not newer than the last release")
    if updates.parse_version(version) < updates.parse_version(current):
        blocker(f"{version} is older than the version already in the code ({current})")
    previous = max(released, key=updates.parse_version) if released else None
    say(f"Version {version}" + (f" (last release {previous})" if previous else " (the first release)"))

    say("Checking the tests on GitHub")
    tested = head
    pushed = subprocess.run([git, "merge-base", "--is-ancestor", "HEAD", "origin/main"], cwd=str(root)).returncode == 0
    if not pushed and _run(git, "log", "-1", "--format=%s", root=root, check=False) == f"Release {version}":
        tested = _run(git, "rev-parse", "HEAD^", root=root)   # an earlier run made this commit but could not push it
    verdict = tests_on_github(gh, root, tested)
    if verdict != "success":
        blocker(verdict)
    else:
        say("   passed on Windows and macOS for this commit")

    notes = (notes or "").strip() or default_notes(root, git, previous)
    if dry_run:
        tracked = _run(git, "ls-files", "-z", root=root).split(chr(0))
        zip_path = build_zip(root, tracked, current)
        say(f"Built {zip_path} ({zip_path.stat().st_size // 1024} KB) from {len([t for t in tracked if t])} tracked files; the updater accepts it")
        mac_zip = build_mac_zip(root, tracked, zip_path)
        say(f"Built {mac_zip} - the same files, in a \"{MAC_FOLDER}\" folder")
        setup = None
        if installer.find_iscc() is not None:          # only where Inno Setup is installed; GitHub always builds it
            say("Building the Windows installer")
            try:
                setup = installer.build(root, zip_path, current, say=say)
            except installer.BuildError as e:
                blocker(str(e))
        say("Release notes:" + chr(10) + notes)
        say("Dry run: nothing was committed, tagged, pushed or published.")
        if problems:
            say(f"{len(problems)} thing(s) would stop a real release - see the ! lines above.")
        else:
            say(f"Ready: `python -m depop_seller release {version}` would publish it.")
        return {"version": version, "zip": str(zip_path), "setup": str(setup) if setup else None, "problems": problems}

    say("Setting the version")
    changed = set_version(root, version)
    if add_to_changelog(root, version, notes, datetime.now().strftime("%Y-%m-%d")):
        changed.append(CHANGELOG)
    if changed:
        _run(git, "add", "--", *changed, root=root)
        _run(git, "commit", "--quiet", "-m", f"Release {version}", root=root)

    say("Tagging and pushing")
    tag = f"v{version}"
    head = _run(git, "rev-parse", "HEAD", root=root)
    tagged = _run(git, "rev-parse", "--verify", "--quiet", f"{tag}^{{commit}}", root=root, check=False)
    if not tagged:
        _run(git, "tag", "-a", tag, "-m", f"Depop Seller {version}", root=root)
    elif tagged != head:
        raise ReleaseError(f"the tag {tag} already exists on another commit")
    on_github = bool(_run(git, "ls-remote", "--tags", "origin", f"refs/tags/{tag}", root=root, check=False))
    _run(git, "push", "--quiet", "origin", "main", root=root)
    _run(git, "push", "--quiet", "origin", tag, root=root)

    url = f"https://github.com/{updates.REPO}/actions/workflows/release.yml"
    if on_github:                       # pushing it again starts nothing
        say(f"{tag} was already on GitHub, so no new run started. Open its run and re-run the failed jobs: {url}")
    else:
        say(f"Pushed {tag}. GitHub now tests it on Windows and macOS and builds the three files;")
        say(f"the release is published once you approve it there: {url}")
    return {"version": version, "tag": tag, "actions": url, "problems": []}


# ---- on GitHub --------------------------------------------------------------------------------

TESTS_WORKFLOW = "tests.yml"


def tests_on_github(gh: str, root: Path, sha: str) -> str:
    """'success' when the tests workflow passed on GitHub for exactly this commit (it runs on both
    systems at once), otherwise a sentence saying why not. A release never waits for a local run of
    the tests: GitHub's clean Windows and Mac machines are the ones that count."""
    out = _run(gh, "api", f"repos/{updates.REPO}/actions/workflows/{TESTS_WORKFLOW}/runs?head_sha={sha}&per_page=20",
               "--jq", ".workflow_runs[] | [.status, (.conclusion // \"\")] | join(\" \")", root=root, check=False)
    runs = [line.split() + [""] for line in out.splitlines() if line.strip()]
    if any(r[0] == "completed" and r[1] == "success" for r in runs):
        return "success"
    if any(r[0] != "completed" for r in runs):
        return "the tests are still running on GitHub for this commit - wait for them, then run release again"
    if runs:
        return "the tests failed on GitHub for this commit - read the log on the Actions tab"
    return "GitHub has not tested this commit - push it to main first (a pull request, merged)"


def changelog_notes(root: Path, version: str) -> str:
    """The notes this version got in CHANGELOG.md: the same words on the release page and in the app."""
    text = (root / CHANGELOG).read_text(encoding="utf-8")
    found = re.search(rf"(?ms)^## {re.escape(version)} [^\n]*\n(.*?)(?=^## |\Z)", text)
    if not found or not found.group(1).strip():
        raise ReleaseError(f"{CHANGELOG} has no notes for {version}")
    return found.group(1).strip()


def build_for_github(tag: str, *, root: Path | None = None, say=print) -> dict:
    """What .github/workflows/release.yml runs on a fresh Windows machine for a pushed tag: build
    the three files people download, and the notes, into dist/. Refuses a tag that does not match
    the version in the code or that is not on main - a release only ever comes from main."""
    root = root or config.PROJECT_ROOT
    git = _tool("git")
    version = tag.removeprefix("v")
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise ReleaseError(f"{tag!r} is not a release tag like v1.2.0")
    if read_version(root) != version:
        raise ReleaseError(f"the code says {read_version(root)}, but the tag is {tag}")
    if subprocess.run([git, "merge-base", "--is-ancestor", "HEAD", "origin/main"], cwd=str(root)).returncode != 0:
        raise ReleaseError(f"{tag} is not on main - releases are made from main")
    asked = subprocess.run([_tool("gh"), "api", f"repos/{updates.REPO}/releases/latest", "--jq", ".tag_name"],
                           cwd=str(root), capture_output=True, text=True, encoding="utf-8", errors="replace")
    if asked.returncode != 0 and "HTTP 404" not in asked.stderr:     # 404: nothing published yet
        raise ReleaseError(f"could not ask GitHub for the latest release: {asked.stderr.strip()[-300:]}")
    latest = asked.stdout.strip() if asked.returncode == 0 else ""
    if latest.startswith("v") and updates.parse_version(latest) >= updates.parse_version(version):
        raise ReleaseError(f"{latest} is published already - {tag} would replace a newer or equal version as the latest")
    notes = changelog_notes(root, version)
    tracked = _run(git, "ls-files", "-z", root=root).split(chr(0))
    say("Building the zips")
    zip_path = build_zip(root, tracked, version)
    mac_zip = build_mac_zip(root, tracked, zip_path)
    say("Building the Windows installer")
    try:
        setup = installer.build(root, zip_path, version, say=say)
    except installer.BuildError as e:
        raise ReleaseError(str(e)) from e
    notes_file = root / DIST / "notes.md"
    notes_file.write_text(notes + chr(10), encoding="utf-8", newline=chr(10))
    files = [setup, zip_path, mac_zip]
    say("Built " + ", ".join(f.name for f in files))
    return {"version": version, "files": [str(f) for f in files], "notes": str(notes_file)}

