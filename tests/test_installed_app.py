"""Installing the pages as an app of their own, so a Mac shows "Depop Seller" rather than
"Google Chrome" in the Dock, when minimised and in full screen (desktop.py: the installed app)."""

from __future__ import annotations

import json
import threading
import urllib.request
from functools import partial
from importlib.resources import files
from pathlib import Path

import pytest

from depop_seller import desktop

ORIGIN = "http://127.0.0.1:8765"
PAGES = ("hub", "review", "sell", "shop", "style", "settings")


def test_app_id_is_chromes_hash_of_the_manifest_id():
    """Chrome names an installed app after the SHA-256 of its manifest id, as 32 letters a-p. The
    launcher finds the installed app by that name, so it must never drift."""
    import hashlib

    got = desktop.app_id(ORIGIN)
    assert len(got) == 32 and set(got) <= set("abcdefghijklmnop")
    digest = hashlib.sha256(b"http://127.0.0.1:8765/").hexdigest()[:32]
    assert got == "".join("abcdefghijklmnop"[int(c, 16)] for c in digest)
    assert got == "joedfhchehbhdokgmhnlgonnlecimeki"          # pinned: changing it loses every install
    assert desktop.app_id(ORIGIN + "/") == got
    assert desktop.app_id("http://127.0.0.1:8766") != got


def _fake_mac_chrome(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path]:
    """A Chrome program and its profile folder, laid out as on a Mac."""
    monkeypatch.setattr(desktop.sys, "platform", "darwin")
    exe = tmp_path / "Google Chrome.app" / "Contents" / "MacOS" / "Google Chrome"
    exe.parent.mkdir(parents=True)
    exe.write_text("", encoding="utf-8")
    monkeypatch.setenv("DEPOP_BROWSER", str(exe))
    user_data = tmp_path / "Chrome"
    monkeypatch.setitem(desktop._USER_DATA_MAC, "Google Chrome", str(user_data))
    (user_data / "Default").mkdir(parents=True)
    (user_data / "Profile 1").mkdir()
    return exe, user_data


def test_the_launcher_opens_the_installed_app_on_a_mac(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    exe, user_data = _fake_mac_chrome(tmp_path, monkeypatch)
    launched: list[list[str]] = []
    monkeypatch.setattr(desktop.subprocess, "Popen", lambda cmd, **kw: launched.append(cmd))

    # not installed yet: the plain --app window, as before
    assert desktop.installed_profile(exe, ORIGIN) is None
    desktop.app_window(ORIGIN + "/hub")
    assert launched[-1][1] == f"--app={ORIGIN}/hub"

    # installed in the seller's second profile: that profile's app opens instead
    (user_data / "Profile 1" / "Web Applications" / "Manifest Resources" / desktop.app_id(ORIGIN)).mkdir(parents=True)
    assert desktop.installed_profile(exe, ORIGIN) == "Profile 1"
    desktop.app_window(ORIGIN + "/hub")
    assert launched[-1] == [str(exe), "--profile-directory=Profile 1", f"--app-id={desktop.app_id(ORIGIN)}"]

    # a page other than the start page still opens as a plain window, at that page
    desktop.app_window(ORIGIN + "/sell?batch=x")
    assert launched[-1][1] == f"--app={ORIGIN}/sell?batch=x"

    # a Chromium browser whose profile folder we do not know: no offer, since it could never be found
    monkeypatch.setenv("DEPOP_BROWSER", str(exe.with_name("Arc")))
    exe.with_name("Arc").write_text("", encoding="utf-8")
    assert not desktop.offers_install()
    monkeypatch.setenv("DEPOP_BROWSER", str(exe))
    assert desktop.offers_install()

    # no profile folder at all: not installed
    monkeypatch.setitem(desktop._USER_DATA_MAC, "Google Chrome", str(tmp_path / "missing"))
    assert desktop.installed_profile(exe, ORIGIN) is None


def test_windows_keeps_the_plain_app_window(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """On Windows an --app window already has its own taskbar button and icon: nothing to install."""
    exe, user_data = _fake_mac_chrome(tmp_path, monkeypatch)
    (user_data / "Default" / "Web Applications" / "Manifest Resources" / desktop.app_id(ORIGIN)).mkdir(parents=True)
    monkeypatch.setattr(desktop.sys, "platform", "win32")
    launched: list[list[str]] = []
    monkeypatch.setattr(desktop.subprocess, "Popen", lambda cmd, **kw: launched.append(cmd))
    assert not desktop.offers_install()
    desktop.app_window(ORIGIN + "/hub")
    assert launched[-1][1] == f"--app={ORIGIN}/hub"


def test_every_page_links_the_manifest_and_the_service_worker():
    for page in PAGES:
        html = (files("depop_seller") / "static" / f"{page}.html").read_text(encoding="utf-8")
        assert '<link rel="manifest" href="/manifest.webmanifest">' in html, page
        assert "navigator.serviceWorker.register('/sw.js')" in html, page


def test_the_service_worker_caches_nothing():
    """The pages must always come from disk (the stale-version banner depends on it): the worker
    only answers when the app cannot be reached at all."""
    script = (files("depop_seller") / "static" / "sw.js").read_text(encoding="utf-8")
    assert "caches." not in script and "cache.put" not in script
    assert "event.request.mode !== 'navigate'" in script
    assert ".catch(" in script


def test_manifest_service_worker_and_settings_routes(batch, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    from depop_seller.review import ReviewServer
    from depop_seller.web import ReviewHandler, _Server

    _fake_mac_chrome(tmp_path, monkeypatch)
    srv = _Server(("127.0.0.1", 8772), partial(ReviewHandler, ReviewServer()))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        def get(path: str) -> tuple[str, bytes]:
            with urllib.request.urlopen(f"http://127.0.0.1:8772{path}") as r:
                return r.headers.get("Content-Type"), r.read()

        kind, body = get("/manifest.webmanifest")
        assert kind == "application/manifest+json"
        manifest = json.loads(body)
        assert manifest["name"] == "Depop Seller" and manifest["id"] == "/"
        assert manifest["start_url"] == desktop.APP_START and manifest["display"] == "standalone"
        assert get(manifest["icons"][0]["src"])[0] == "image/png"

        assert get("/sw.js")[0].startswith("text/javascript")

        app = json.loads(get("/settings/state")[1])["app"]
        assert app == {"offer": True, "installed": False}
    finally:
        srv.shutdown()
        srv.server_close()
