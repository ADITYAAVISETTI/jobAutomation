import re

import pytest
from playwright.sync_api import sync_playwright

from app import db, safety

FAST_SAFETY = {"active_hours": [0, 24], "skip_weekends": False, "headless": True}
REAL_SLEEP = safety.sleep


def fast_sleep(seconds):
    if safety.STOP.is_set():
        raise safety.Stopped("Stopped by user")


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    """Fresh database per test, no real waiting."""
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test.db")
    db.init()
    db.set_setting("safety", dict(FAST_SAFETY))
    monkeypatch.setattr(safety, "sleep", fast_sleep)
    safety.STOP.clear()
    yield
    safety.STOP.clear()


@pytest.fixture(scope="session")
def browser():
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        yield b
        b.close()


@pytest.fixture
def page(browser):
    ctx = browser.new_context()
    pg = ctx.new_page()
    yield pg
    ctx.close()


def serve(page, routes: dict[str, str]):
    """Answer every request with fixture HTML whose regex matches the URL; block everything else."""
    def handler(route):
        url = route.request.url
        for pattern, html in routes.items():
            if re.search(pattern, url):
                return route.fulfill(status=200, content_type="text/html", body=html)
        return route.abort()
    page.context.route("**/*", handler)
