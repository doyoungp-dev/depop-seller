"""Reaching the Chrome helper from a window that is not Chrome.

On a Mac the app shows its pages in its own window (a web view, installer/mac_app.m), and the
helper lives in Google Chrome, so it never sees those pages. A press on Depop, Mercari, Vinted,
Poshmark, Shop's Refresh or Settings' check therefore asks the server to open a hand-off page in
Chrome (`/chrome?t=<ticket>`, static/chrome.html). There the helper is present: the page passes the
job to it exactly as the app's pages do in Chrome, and then becomes the listing form.

A ticket is one-time and short-lived, and only the app's own pages can ask for one (foreign POSTs
are refused), so another website cannot send the seller's items anywhere by opening that page.
"""

from __future__ import annotations

import secrets
import time

TICKET_TTL_S = 120
SITES = ("depop", "mercari", "vinted", "poshmark")
KINDS = ("sell", "shop", "check")


class Tickets:
    def __init__(self) -> None:
        self.pending: dict[str, dict] = {}
        self.helper_seen: dict | None = None      # {"version", "at"} from the last hand-off page

    def make(self, job: dict) -> str:
        """A one-time ticket for `job`: {"kind": "sell", "batch", "item", "site"} | {"kind": "shop",
        "token", "what", "since"} | {"kind": "check"}."""
        kind = job.get("kind")
        if kind not in KINDS:
            raise ValueError(f"unknown hand-off {kind!r}")
        if kind == "sell":
            if job.get("site") not in SITES:
                raise ValueError(f"unknown site {job.get('site')!r}")
            job = {"kind": "sell", "site": job["site"], "batch": str(job.get("batch") or ""),
                   "item": int(job.get("item") or 0)}
        ticket = secrets.token_urlsafe(18)
        now = time.monotonic()
        self.pending = {k: v for k, v in self.pending.items() if now - v["at"] < TICKET_TTL_S}
        self.pending[ticket] = {"job": job, "at": now}
        return ticket

    def take(self, ticket: str) -> dict:
        held = self.pending.pop(str(ticket or ""), None)
        if held is None or time.monotonic() - held["at"] > TICKET_TTL_S:
            raise PermissionError("this page was already used, or it is too old - press the button in Depop Seller again")
        return held["job"]

    def seen(self, version: str) -> dict:
        self.helper_seen = {"version": str(version)[:20], "at": time.time()}
        return self.helper_seen
