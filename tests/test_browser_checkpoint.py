"""Offline tests for the manual CAPTCHA checkpoint (no browser/network required)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from adagent.browser_checkpoint import (
    BrowserCheckpointError,
    validate_amazon_product_url,
    verification_state,
)


def test_accepts_direct_amazon_product_routes():
    assert validate_amazon_product_url("https://www.amazon.com/dp/B07NQPYGYD") == "B07NQPYGYD"
    assert validate_amazon_product_url("https://amazon.com/gp/product/B07NQPYGYD?th=1") == "B07NQPYGYD"
    assert validate_amazon_product_url("https://www.amazon.com/gp/aw/d/B07NQPYGYD") == "B07NQPYGYD"


def test_rejects_non_amazon_and_non_product_urls():
    for url in (
        "http://www.amazon.com/dp/B07NQPYGYD",
        "https://amazon.example.com/dp/B07NQPYGYD",
        "https://www.amazon.com/",
        "https://amzn.to/example",
    ):
        try:
            validate_amazon_product_url(url)
            raise AssertionError(f"URL should have been rejected: {url}")
        except BrowserCheckpointError:
            pass


class FakeLocator:
    def __init__(self, text="", visible=False):
        self.text = text
        self.visible = visible

    def count(self):
        return 1 if self.visible else 0

    def nth(self, index):
        return self

    def is_visible(self):
        return self.visible

    def inner_text(self, timeout=0):
        return self.text


class FakePage:
    def __init__(self, body="", captcha=False):
        self.body = body
        self.captcha = captcha

    def locator(self, selector):
        if selector == "body":
            return FakeLocator(self.body)
        return FakeLocator(visible=self.captcha and selector == "input#captchacharacters")

    def wait_for_timeout(self, milliseconds):
        self.captcha = False


def test_detects_visible_captcha_input():
    assert verification_state(FakePage(captcha=True)) == "challenge"


def test_detects_robot_check_copy():
    assert verification_state(FakePage(body="Robot Check: enter the characters you see below")) == "challenge"


def test_stops_on_access_denied_without_treating_it_as_captcha():
    assert verification_state(FakePage(body="Access Denied. Automated access is blocked.")) == "restricted"


def test_clear_page_continues():
    assert verification_state(FakePage(body="Product details and specifications")) == "clear"


def test_wait_resumes_after_user_clears_challenge():
    page = FakePage(captcha=True)
    notices = []
    from adagent.browser_checkpoint import wait_for_manual_verification
    assert wait_for_manual_verification(
        page, timeout_seconds=2, poll_interval_ms=1,
        initial_grace_seconds=0, on_pause=notices.append,
    ) == "clear"
    assert len(notices) == 1 and "Complete the challenge yourself" in notices[0]


if __name__ == "__main__":
    for test in (
        test_accepts_direct_amazon_product_routes,
        test_rejects_non_amazon_and_non_product_urls,
        test_detects_visible_captcha_input,
        test_detects_robot_check_copy,
        test_stops_on_access_denied_without_treating_it_as_captcha,
        test_clear_page_continues,
        test_wait_resumes_after_user_clears_challenge,
    ):
        test()
    print("Manual browser checkpoint tests: OK")
