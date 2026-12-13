"""Each site adapter, run end-to-end against mock pages that mirror the real markup."""
import pytest

import fixtures as fx
from app import db, safety
from app.sites import SITES
from app.sites.base import ApplyResult
from app.worker import Worker
from conftest import serve

PROFILE = {"full_name": "Asha Rao", "email": "asha@example.com", "phone": "9876543210", "city": "Bengaluru",
           "years_experience": "3", "notice_period_days": "30", "expected_ctc": "12 LPA",
           "willing_to_relocate": "Yes"}


@pytest.fixture(autouse=True)
def profile():
    db.set_setting("profile", PROFILE)


def job(site, url):
    return {"id": 1, "site": site, "url": url, "title": "Dev", "company": "Acme"}


# ---------------- search ----------------
@pytest.mark.parametrize("site,pattern,html,expect", [
    ("linkedin", r"linkedin\.com/jobs/search", fx.LINKEDIN_SEARCH, ("1", "Python Developer 1", "Acme 1")),
    ("naukri", r"naukri\.com/python-developer-jobs-in-bengaluru", fx.NAUKRI_SEARCH, ("101", "Python Developer 1", "Acme 1")),
    ("indeed", r"indeed\.com/jobs", fx.INDEED_SEARCH, ("jk1", "Backend Engineer 1", "Globex 1")),
    ("wellfound", r"wellfound\.com/role/l/python-developer/bangalore", fx.WELLFOUND_SEARCH, ("551", "Python Engineer 1", "Startup 1")),
])
def test_search(page, site, pattern, html, expect):
    serve(page, {pattern: html})
    cards = SITES[site].search(page, "Python Developer", "Bengaluru", 10)
    assert cards, f"{site}: no cards parsed"
    c = cards[0]
    assert (c.external_id, c.title, c.company) == expect
    assert c.url.startswith("https://")


# ---------------- LinkedIn ----------------
def test_linkedin_full_submit(page):
    serve(page, {r"jobs/view": fx.linkedin_job()})
    res, msg = SITES["linkedin"].apply(page, job("linkedin", "https://www.linkedin.com/jobs/view/1/"), dry_run=False)
    assert res == ApplyResult.APPLIED and msg == "Submitted"
    ans = page.evaluate("window.answers")
    assert ans["ph"] == "9876543210" and ans["y"] == "3" and ans["r1"] is True
    assert page.evaluate("window.followed") is False  # unticked "follow company"


def test_linkedin_dry_run_never_submits(page):
    serve(page, {r"jobs/view": fx.linkedin_job()})
    res, _ = SITES["linkedin"].apply(page, job("linkedin", "https://www.linkedin.com/jobs/view/1/"), dry_run=True)
    assert res == ApplyResult.DRY_RUN
    assert page.evaluate("window.submitted") is None
    assert page.evaluate("window.discarded") is True


def test_linkedin_unknown_question(page):
    serve(page, {r"jobs/view": fx.linkedin_job(extra_question=True)})
    res, msg = SITES["linkedin"].apply(page, job("linkedin", "https://www.linkedin.com/jobs/view/1/"), dry_run=False)
    assert res == ApplyResult.NEEDS_ATTENTION and "design pattern" in msg
    assert page.evaluate("window.submitted") is None
    assert any("design pattern" in q["question"] for q in db.query("SELECT question FROM questions"))


def test_linkedin_answer_bank_unblocks(page):
    db.execute("INSERT INTO questions(question, answer) VALUES (?, ?)", ("Describe your favourite design pattern", "Strategy"))
    serve(page, {r"jobs/view": fx.linkedin_job(extra_question=True)})
    res, _ = SITES["linkedin"].apply(page, job("linkedin", "https://www.linkedin.com/jobs/view/1/"), dry_run=False)
    assert res == ApplyResult.APPLIED
    assert page.evaluate("window.answers")["q"] == "Strategy"


def test_linkedin_external(page):
    serve(page, {r"jobs/view": fx.linkedin_job(easy=False)})
    res, _ = SITES["linkedin"].apply(page, job("linkedin", "https://www.linkedin.com/jobs/view/1/"), dry_run=False)
    assert res == ApplyResult.EXTERNAL


# ---------------- Naukri ----------------
def test_naukri_chatbot_submit(page):
    serve(page, {r"job-listings": fx.naukri_job()})
    res, _ = SITES["naukri"].apply(page, job("naukri", "https://www.naukri.com/job-listings-x"), dry_run=False)
    assert res == ApplyResult.APPLIED
    assert page.evaluate("window.answer") == "30 Days"


def test_naukri_dry_run_does_not_click(page):
    serve(page, {r"job-listings": fx.naukri_job()})
    res, _ = SITES["naukri"].apply(page, job("naukri", "https://www.naukri.com/job-listings-x"), dry_run=True)
    assert res == ApplyResult.DRY_RUN
    assert not page.locator(".chatbot_DrawerContentWrapper").is_visible()


def test_naukri_unknown_chatbot_question(page):
    serve(page, {r"job-listings": fx.naukri_job(chatbot_q="Rate your Kubernetes skills", chips=("1", "2", "3"))})
    res, _ = SITES["naukri"].apply(page, job("naukri", "https://www.naukri.com/job-listings-x"), dry_run=False)
    assert res == ApplyResult.NEEDS_ATTENTION


def test_naukri_company_site(page):
    serve(page, {r"job-listings": fx.naukri_job(company_site=True)})
    res, _ = SITES["naukri"].apply(page, job("naukri", "https://www.naukri.com/job-listings-x"), dry_run=False)
    assert res == ApplyResult.EXTERNAL


# ---------------- Indeed ----------------
def test_indeed_multistep(page):
    serve(page, {r"viewjob": fx.INDEED_JOB})
    res, _ = SITES["indeed"].apply(page, job("indeed", "https://in.indeed.com/viewjob?jk=1"), dry_run=False)
    assert res == ApplyResult.APPLIED
    assert page.evaluate("window.vals") == {"n": "Asha Rao", "e": "asha@example.com", "c": "12 LPA"}


def test_indeed_dry_run(page):
    serve(page, {r"viewjob": fx.INDEED_JOB})
    res, _ = SITES["indeed"].apply(page, job("indeed", "https://in.indeed.com/viewjob?jk=1"), dry_run=True)
    assert res == ApplyResult.DRY_RUN and page.evaluate("window.submitted") is None


# ---------------- Wellfound ----------------
def test_wellfound_note_and_send(page):
    db.set_setting("profile", {**PROFILE, "cover_note": "Hello team!"})
    serve(page, {r"wellfound\.com/jobs": fx.WELLFOUND_JOB})
    res, _ = SITES["wellfound"].apply(page, job("wellfound", "https://wellfound.com/jobs/551"), dry_run=False)
    assert res == ApplyResult.APPLIED and page.evaluate("window.note") == "Hello team!"


# ---------------- worker orchestration ----------------
def _worker(page, monkeypatch, site):
    w = Worker()
    monkeypatch.setattr(w, "_page", lambda s: page)
    monkeypatch.setattr(type(SITES[site]), "is_logged_in", lambda self, p: True)
    db.update_site(site, logged_in=1)
    return w


def _add_jobs(site, n, status="approved"):
    for i in range(n):
        db.upsert_job(site, str(i), f"https://www.linkedin.com/jobs/view/{i}/", f"Dev {i}", "Acme", "BLR", "", 70)
    db.execute("UPDATE jobs SET status=?", (status,))


def test_worker_respects_daily_cap(page, monkeypatch):
    db.set_setting("safety", {"active_hours": [0, 24], "dry_run": False, "daily_caps": {"linkedin": 2}})
    serve(page, {r"jobs/view": fx.linkedin_job()})
    _add_jobs("linkedin", 4)
    _worker(page, monkeypatch, "linkedin")._task_apply(["linkedin"])
    statuses = [r["status"] for r in db.query("SELECT status FROM jobs ORDER BY id")]
    assert statuses.count("applied") == 2 and statuses.count("approved") == 2
    assert any("Daily cap" in l["message"] for l in db.query("SELECT message FROM logs"))


def test_worker_review_mode_ignores_unapproved(page, monkeypatch):
    db.set_setting("safety", {"active_hours": [0, 24], "dry_run": False})
    serve(page, {r"jobs/view": fx.linkedin_job()})
    _add_jobs("linkedin", 3, status="new")
    _worker(page, monkeypatch, "linkedin")._task_apply(["linkedin"])
    assert db.query("SELECT COUNT(*) n FROM jobs WHERE status='applied'")[0]["n"] == 0


def test_worker_dry_run_status(page, monkeypatch):
    db.set_setting("safety", {"active_hours": [0, 24], "dry_run": True})
    serve(page, {r"jobs/view": fx.linkedin_job()})
    _add_jobs("linkedin", 2)
    _worker(page, monkeypatch, "linkedin")._task_apply(["linkedin"])
    assert {r["status"] for r in db.query("SELECT status FROM jobs")} == {"dry_run_ok"}


def test_worker_stops_on_checkpoint(page, monkeypatch):
    db.set_setting("safety", {"active_hours": [0, 24], "dry_run": False})
    serve(page, {r"jobs/view": fx.CHECKPOINT})
    _add_jobs("linkedin", 3)
    with pytest.raises(safety.CheckpointHit):
        _worker(page, monkeypatch, "linkedin")._task_apply(["linkedin"])
    assert safety.site_paused("linkedin")[0]
    # the interrupted job goes back to the queue, nothing else was touched
    assert {r["status"] for r in db.query("SELECT status FROM jobs")} == {"approved"}


def test_worker_not_logged_in_skips(page, monkeypatch):
    db.set_setting("safety", {"active_hours": [0, 24]})
    _add_jobs("linkedin", 1)
    w = Worker()
    monkeypatch.setattr(w, "_page", lambda s: page)
    w._task_apply(["linkedin"])  # site_state.logged_in is 0
    assert db.query("SELECT status FROM jobs")[0]["status"] == "approved"


def test_worker_search_saves_and_skips(page, monkeypatch):
    db.set_setting("preferences", {"keywords": ["Python Developer"], "locations": ["Bengaluru"], "exclude_terms": ["developer 2"]})
    serve(page, {r"naukri\.com": fx.NAUKRI_SEARCH})
    _worker(page, monkeypatch, "naukri")._task_search(["naukri"])
    rows = db.query("SELECT title, status FROM jobs ORDER BY id")
    assert len(rows) == 4
    assert [r["status"] for r in rows if r["title"] == "Python Developer 2"] == ["skipped"]
    # searching again creates no duplicates
    _worker(page, monkeypatch, "naukri")._task_search(["naukri"])
    assert len(db.query("SELECT id FROM jobs")) == 4
