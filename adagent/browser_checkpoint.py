"""Visible Amazon product-page browser with a manual human-verification checkpoint.

This module never solves CAPTCHAs, clicks challenge controls, or bypasses access
controls. The user completes any challenge in the visible browser window.
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse


class BrowserCheckpointError(RuntimeError):
    """The browser could not safely continue."""


def validate_amazon_product_url(url: str) -> str:
    """Return the ASIN from a direct Amazon.com product URL or raise."""
    parsed = urlparse((url or "").strip())
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or not (host == "amazon.com" or host.endswith(".amazon.com")):
        raise BrowserCheckpointError("Use a direct HTTPS Amazon.com product-page URL.")
    match = re.search(r"/(?:dp|gp/product|gp/aw/d)/([A-Z0-9]{10})(?:[/?]|$)", parsed.path, re.I)
    if not match:
        raise BrowserCheckpointError(
            "The URL must contain an Amazon product route such as /dp/ASIN or /gp/product/ASIN."
        )
    return match.group(1).upper()


def _visible_selector(page, selector: str) -> bool:
    try:
        locator = page.locator(selector)
        for index in range(min(locator.count(), 5)):
            if locator.nth(index).is_visible():
                return True
    except Exception:
        return False
    return False


def verification_state(page) -> str:
    """Return 'challenge', 'restricted', or 'clear' from visible page evidence."""
    challenge_selectors = (
        "input#captchacharacters",
        "form[action*='validateCaptcha']",
        "iframe[src*='captcha']",
        "[id*='captcha']",
        "[class*='captcha']",
    )
    if any(_visible_selector(page, selector) for selector in challenge_selectors):
        return "challenge"

    try:
        body = page.locator("body").inner_text(timeout=2500).lower()
    except Exception:
        body = ""
    compact = re.sub(r"\s+", " ", body)
    challenge_phrases = (
        "robot check",
        "enter the characters you see below",
        "type the characters you see",
        "verify you are human",
        "confirm you are not a robot",
        "captcha",
    )
    if any(phrase in compact for phrase in challenge_phrases):
        return "challenge"

    restricted_phrases = (
        "access denied",
        "automated access",
        "request blocked",
        "sorry, you have been blocked",
        "unusual traffic",
    )
    if any(phrase in compact for phrase in restricted_phrases):
        return "restricted"
    return "clear"


def wait_for_manual_verification(
    page,
    *,
    timeout_seconds: int = 600,
    poll_interval_ms: int = 1200,
    initial_grace_seconds: float = 3.0,
    on_pause=None,
) -> str:
    """Wait for a visible challenge to be cleared by the user."""
    deadline = time.monotonic() + max(1, timeout_seconds)
    grace_deadline = min(deadline, time.monotonic() + max(0.0, initial_grace_seconds))
    announced = False

    while True:
        state = verification_state(page)
        if state == "restricted":
            raise BrowserCheckpointError(
                "Amazon is blocking or restricting this request. The agent will stop; it will not retry or bypass the restriction."
            )
        if state == "clear":
            if not announced and time.monotonic() < grace_deadline:
                page.wait_for_timeout(poll_interval_ms)
                continue
            if announced:
                print("Human verification cleared. Resuming the browser workflow.")
            return "clear"

        if not announced:
            announced = True
            message = (
                "Human verification detected. The browser is paused. Complete the challenge "
                "yourself in the open browser window; the workflow will resume when it disappears."
            )
            if on_pause:
                on_pause(message)
            else:
                print("\n" + message + "\n", flush=True)

        if time.monotonic() >= deadline:
            raise BrowserCheckpointError(
                f"Human verification was not completed within {timeout_seconds} seconds; browser workflow stopped."
            )
        page.wait_for_timeout(poll_interval_ms)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class AmazonBrowserSession:
    """A live visible browser session with a metadata-only activity log."""

    playwright: object
    browser: object
    context: object
    page: object
    asin: str
    requested_url: str
    opened_at: str
    events: list[dict] = field(default_factory=list)

    def close(self) -> None:
        try:
            self.context.close()
        finally:
            try:
                self.browser.close()
            finally:
                self.playwright.stop()


def open_amazon_product(
    url: str,
    *,
    timeout_seconds: int = 600,
    navigation_timeout_ms: int = 60000,
    on_pause=None,
) -> AmazonBrowserSession:
    """Open a product page in a visible Chromium window and wait for the user if challenged."""
    asin = validate_amazon_product_url(url)
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise BrowserCheckpointError(
            "Browser support is optional. Install it with: pip install -r requirements-browser.txt "
            "then run: python -m playwright install chromium"
        ) from exc

    manager = sync_playwright().start()
    browser = None
    context = None
    try:
        browser = manager.chromium.launch(headless=False)
        context = browser.new_context(viewport={"width": 1440, "height": 1000})
        page = context.new_page()
        page.set_default_navigation_timeout(navigation_timeout_ms)
        opened_at = _utc_now()
        events = []

        def record_navigation(frame):
            if frame == page.main_frame:
                events.append({"event": "main_frame_navigation", "url": frame.url, "at": _utc_now()})

        def record_document_response(response):
            try:
                if response.request.resource_type == "document":
                    events.append({
                        "event": "document_response",
                        "url": response.url,
                        "status": int(response.status),
                        "at": _utc_now(),
                    })
            except Exception:
                pass

        page.on("framenavigated", record_navigation)
        page.on("response", record_document_response)
        page.goto(url, wait_until="domcontentloaded")
        host = (urlparse(page.url).hostname or "").lower()
        if not (host == "amazon.com" or host.endswith(".amazon.com")):
            raise BrowserCheckpointError(
                "Amazon redirected outside Amazon.com. The browser workflow stopped for safety."
            )
        wait_for_manual_verification(
            page,
            timeout_seconds=timeout_seconds,
            on_pause=lambda message: (
                events.append({"event": "manual_verification_checkpoint", "at": _utc_now()}),
                on_pause(message) if on_pause else print("\\n" + message + "\\n", flush=True),
            ),
        )
        events.append({"event": "verification_clear", "at": _utc_now()})
        return AmazonBrowserSession(manager, browser, context, page, asin, url, opened_at, events)
    except Exception:
        if context is not None:
            context.close()
        if browser is not None:
            browser.close()
        manager.stop()
        raise



def write_review_manifest(session: AmazonBrowserSession, project_dir: Path, *, user_confirmed: bool) -> Path:
    """Persist only session metadata; never save Amazon page text, HTML, screenshots or media."""
    if not user_confirmed:
        raise BrowserCheckpointError("A browser review manifest requires explicit user confirmation.")
    project_dir = Path(project_dir).resolve()
    if not project_dir.is_dir():
        raise BrowserCheckpointError(f"Product project folder does not exist: {project_dir}")
    final_asin = validate_amazon_product_url(session.page.url)
    if final_asin != session.asin:
        raise BrowserCheckpointError(
            f"The reviewed page ASIN ({final_asin}) does not match the requested ASIN ({session.asin})."
        )
    manifest = {
        "schema_version": 1,
        "asin": session.asin,
        "requested_url": session.requested_url,
        "final_url": session.page.url,
        "opened_at": session.opened_at,
        "review_confirmed_at": _utc_now(),
        "status": "human_review_confirmed",
        "human_verification_checkpoint": any(
            event.get("event") == "manual_verification_checkpoint" for event in session.events
        ),
        "activity": list(session.events),
        "page_content_extracted": False,
        "page_content_saved": False,
        "note": "Metadata-only browser session record. Product facts and media must come from authorized sources.",
    }
    target = project_dir / "browser_review.json"
    temporary = target.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    temporary.replace(target)
    return target
