"""The Mac app: its own window (installer/mac_app.m), its signature, and the pages' web app files."""

from __future__ import annotations

import hashlib
import json
import plistlib
import shutil
import struct
import subprocess
import sys
import threading
import urllib.request
from functools import partial
from importlib.resources import files
from pathlib import Path

import pytest

from depop_seller import config, desktop

APP = config.PROJECT_ROOT / "Depop Seller.app"
CONTENTS = APP / "Contents"
PAGES = ("hub", "review", "sell", "shop", "style", "settings")
IDENTIFIER = "dev.doyoungp.depopseller"


def test_the_mac_app_starts_with_a_universal_program_not_a_script():
    """An app whose main program is a script makes an Apple silicon Mac without Rosetta ask to
    install Rosetta instead of running it. The bundle's program is the app's own window, built as a
    universal binary from installer/mac_app.m, and the launcher script sits in Resources."""
    plist = plistlib.loads((CONTENTS / "Info.plist").read_bytes())
    assert plist["CFBundleIdentifier"] == IDENTIFIER
    program = (CONTENTS / "MacOS" / plist["CFBundleExecutable"]).read_bytes()
    magic, count = struct.unpack(">II", program[:8])
    assert magic == 0xCAFEBABE, "not a universal Mach-O binary"                  # FAT_MAGIC
    cpus = {struct.unpack(">I", program[8 + 20 * i:12 + 20 * i])[0] for i in range(count)}
    assert cpus == {0x0100000C, 0x01000007}, cpus                                  # arm64, x86_64
    assert b"WKWebView" in program and b"depop-seller" in program and b"DEPOP_NATIVE_WINDOW" in program
    assert sorted(p.name for p in (CONTENTS / "MacOS").iterdir()) == ["depop-seller"]   # nothing else to sign

    script = (CONTENTS / "Resources" / "depop-seller.sh").read_text(encoding="utf-8")
    assert script.startswith("#!/bin/bash") and 'main "$@"' in script
    # started by the window, the server opens none of its own
    assert '[ "${DEPOP_NATIVE_WINDOW:-}" = 1 ] && window=(--no-browser)' in script
    assert 'hub ${window[@]+"${window[@]}"} &' in script                         # safe in macOS's bash 3.2


def test_the_mac_app_asks_before_opening_protected_folders():
    """macOS shows these lines when it asks the seller to let the app into a protected folder."""
    plist = plistlib.loads((CONTENTS / "Info.plist").read_bytes())
    for key in ("NSDesktopFolderUsageDescription", "NSDocumentsFolderUsageDescription",
                "NSDownloadsFolderUsageDescription", "NSRemovableVolumesUsageDescription"):
        assert plist[key].startswith("Depop Seller opens"), key
    # releases never touch the bundle, so it carries no version that would go stale
    assert "CFBundleShortVersionString" not in plist and "CFBundleVersion" not in plist


def test_the_signature_matches_the_committed_files():
    """The app is committed signed. A change to its script or icon without signing it again would
    break the signature, and macOS would refuse it Desktop access - checked here on every system."""
    seal = plistlib.loads((CONTENTS / "_CodeSignature" / "CodeResources").read_bytes())["files2"]
    resources = sorted(p.relative_to(CONTENTS).as_posix() for p in (CONTENTS / "Resources").rglob("*") if p.is_file())
    assert sorted(seal) == resources
    for name in resources:
        expected = seal[name]["hash2"]
        assert hashlib.sha256((CONTENTS / name).read_bytes()).digest() == expected, (
            f"{name} changed since the app was signed - sign it again on a Mac (see installer/mac_app.m)")


@pytest.mark.skipif(sys.platform != "darwin" or not shutil.which("codesign"), reason="needs macOS")
def test_the_app_is_validly_signed_by_its_identifier(tmp_path: Path):
    """Identified by its bundle id rather than its exact bytes, so the seller's Desktop permission
    survives a rebuild. Checked on a copy without Finder's own notes on the folder, which a
    checkout in a synced folder picks up and which git and the release zip never carry."""
    copy = tmp_path / APP.name
    subprocess.run(["ditto", "--noextattr", "--norsrc", str(APP), str(copy)], check=True)
    verify = subprocess.run(["codesign", "--verify", "--strict", "--deep", str(copy)], capture_output=True, text=True)
    assert verify.returncode == 0, verify.stderr
    shown = subprocess.run(["codesign", "-d", "-r-", str(copy)], capture_output=True, text=True)
    assert f'designated => identifier "{IDENTIFIER}"' in shown.stdout + shown.stderr


@pytest.mark.skipif(sys.platform != "darwin" or not shutil.which("clang"), reason="needs macOS and clang")
def test_the_window_program_still_compiles(tmp_path: Path):
    source = config.PROJECT_ROOT / "installer" / "mac_app.m"
    done = subprocess.run(["clang", "-fsyntax-only", "-fobjc-arc", "-Wall", "-Werror", "-mmacosx-version-min=11.0",
                           str(source)], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr


def test_the_window_sends_depop_to_chrome_and_handles_what_a_browser_would():
    """A web view has no file picker, dialogs or downloads of its own, and the Chrome helper only
    works in Chrome: the window provides the first and hands Depop's pages to Chrome."""
    source = (config.PROJECT_ROOT / "installer" / "mac_app.m").read_text(encoding="utf-8")
    for needed in ("runOpenPanelWithParameters", "runJavaScriptAlertPanelWithMessage",
                   "runJavaScriptConfirmPanelWithMessage", "runJavaScriptTextInputPanelWithPrompt",
                   "decidePolicyForNavigationResponse", "createWebViewWithConfiguration",
                   '@"com.google.Chrome"', '@"depop.com"', '"/closing"', "NSDownloadsDirectory",
                   "applicationShouldTerminateAfterLastWindowClosed"):
        assert needed in source, needed


# ---- the pages as a web app (kept for copies installed as a Chrome app by an earlier version) ----

def test_every_page_links_the_manifest_and_the_service_worker():
    for page in PAGES:
        html = (files("depop_seller") / "static" / f"{page}.html").read_text(encoding="utf-8")
        assert '<link rel="manifest" href="/manifest.webmanifest">' in html, page
        assert "navigator.serviceWorker.register('/sw.js')" in html, page


def test_settings_no_longer_offers_install_as_an_app():
    html = (files("depop_seller") / "static" / "settings.html").read_text(encoding="utf-8")
    assert "Install as an app" not in html and "beforeinstallprompt" not in html


def test_the_service_worker_caches_nothing():
    """The pages must always come from disk (the stale-version banner depends on it): the worker
    only answers when the app cannot be reached at all."""
    script = (files("depop_seller") / "static" / "sw.js").read_text(encoding="utf-8")
    assert "caches." not in script and "cache.put" not in script
    assert "event.request.mode !== 'navigate'" in script
    assert ".catch(" in script


def test_manifest_service_worker_and_settings_routes(batch):
    from depop_seller.review import ReviewServer
    from depop_seller.web import ReviewHandler, _Server

    srv = _Server(("127.0.0.1", 8772), partial(ReviewHandler, ReviewServer()))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        def get(path: str) -> tuple[str, bytes]:
            with urllib.request.urlopen(f"http://127.0.0.1:8772{path}") as r:
                return r.headers.get("Content-Type"), r.read()

        kind, body = get("/manifest.webmanifest")
        assert kind == "application/manifest+json"
        manifest = json.loads(body)
        assert manifest["name"] == "Depop Seller" and manifest["id"] == desktop.APP_MANIFEST_ID
        assert manifest["start_url"] == desktop.APP_START and manifest["display"] == "standalone"
        assert get(manifest["icons"][0]["src"])[0] == "image/png"

        assert get("/sw.js")[0].startswith("text/javascript")
        assert "app" not in json.loads(get("/settings/state")[1])
    finally:
        srv.shutdown()
        srv.server_close()


def test_the_app_window_is_a_plain_chrome_window(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Where the app still opens Chrome (Windows, Linux, a Mac started without its window), it is a
    plain --app window at the page asked for."""
    exe = tmp_path / "chrome"
    exe.write_text("", encoding="utf-8")
    monkeypatch.setenv("DEPOP_BROWSER", str(exe))
    launched: list[list[str]] = []
    monkeypatch.setattr(desktop.subprocess, "Popen", lambda cmd, **kw: launched.append(cmd))
    for platform in ("darwin", "win32"):
        monkeypatch.setattr(desktop.sys, "platform", platform)
        desktop.app_window("http://127.0.0.1:8765/hub")
        assert launched[-1][1] == "--app=http://127.0.0.1:8765/hub"

