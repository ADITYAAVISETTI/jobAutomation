import pytest

from app import db, experience
from app.sites import SITES
from app.sites.base import ApplyResult, JobCard, score_job
from app.worker import Worker
from conftest import serve


@pytest.mark.parametrize("text,expect", [
    ("Experience: 2-5 Yrs", "2-5 yrs"),
    ("1 to 3 Yrs", "1-3 yrs"),
    ("8 - 10 Years", "8-10 yrs"),
    ("We need 3+ years of experience with Angular", "3+ yrs"),
    ("Minimum 4 years of experience in Java", "4+ yrs"),
    ("At least 5 years of hands-on software development experience", "5+ yrs"),
    ("3+ years overall and 6+ years of Java", "6+ yrs"),       # strictest requirement wins
    ("Work Experience 0 - 3 years", "0-3 yrs"),
    ("Freshers welcome", "fresher"),
    ("Senior Frontend Developer - Bengaluru", None),
    ("Salary 3-5 Lacs, 100+ applicants", None),
])
def test_parse(text, expect):
    r = experience.parse(text)
    assert (r["text"] if r else None) == expect


@pytest.mark.parametrize("text,fits", [
    ("2-5 years", True), ("3-6 yrs", True), ("3+ years", True), ("0-3 yrs", True),
    ("4+ years", False), ("5-8 yrs", False), ("Senior Engineer, 3.5+ years", False), ("no requirement", True),
])
def test_limit_3(text, fits):
    db.set_setting("preferences", {"max_experience_years": 3})
    assert (experience.too_senior(experience.parse(text)) is None) == fits


def test_senior_title_is_not_auto_skipped():
    db.set_setting("preferences", {"keywords": ["Angular Developer"], "exclude_terms": ["React", "ReactJS", "React.js"]})
    assert score_job(JobCard("1", "u", "Senior Angular Developer"))[1] is None
    assert score_job(JobCard("1", "u", "Sr. Angular Developer"))[1] is None
    assert score_job(JobCard("1", "u", "React Developer"))[1]
    assert score_job(JobCard("1", "u", "ReactJS Frontend Engineer"))[1]
    assert score_job(JobCard("1", "u", "Frontend Engineer (React.js)"))[1]
    assert score_job(JobCard("1", "u", "Reactive Systems Java Engineer"))[1] is None  # whole words only


def test_search_skips_too_senior_and_stores_experience(page, monkeypatch):
    db.set_setting("preferences", {"keywords": ["Angular Developer"], "locations": ["Chennai"], "max_experience_years": 3})
    html = "".join(f"""<div class="srp-jobtuple-wrapper" data-job-id="{i}"><a class="title" href="https://www.naukri.com/job-listings-{i}">Senior Angular Developer {i}</a>
      <a class="comp-name">Acme</a><span class="expwdth">{exp}</span><span class="locWdth">Chennai</span></div>"""
                   for i, exp in enumerate(["2-5 Yrs", "5-8 Yrs", "3-6 Yrs", "Not disclosed"]))
    serve(page, {r"naukri\.com": html})
    w = Worker()
    monkeypatch.setattr(w, "_page", lambda s: page)
    monkeypatch.setattr(type(SITES["naukri"]), "is_logged_in", lambda self, p: True)
    db.update_site("naukri", logged_in=1)
    w._task_search(["naukri"])
    rows = {r["title"][-1]: r for r in db.query("SELECT title, status, experience, error FROM jobs")}
    assert rows["0"]["status"] == "new" and rows["0"]["experience"] == "2-5 yrs"
    assert rows["1"]["status"] == "skipped" and "5-8 yrs" in rows["1"]["error"]
    assert rows["2"]["status"] == "new" and rows["2"]["experience"] == "3-6 yrs"
    assert rows["3"]["status"] == "new" and rows["3"]["experience"] is None


def test_apply_time_check_reads_description_not_sidebar(page):
    db.set_setting("preferences", {"max_experience_years": 3})
    ok_page = """<main><div class="job-description">Angular developer. 2-4 years of experience required. TypeScript, RxJS and REST APIs. Great team and benefits.</div></main>
      <aside class="similar-jobs"><div>Staff Engineer 10-15 Yrs</div><div>Lead 8+ years</div></aside>"""
    serve(page, {r"internshala": ok_page})
    page.goto("https://internshala.com/job/detail/1")
    assert SITES["internshala"].experience_gate(page) is None
    serve(page, {r"internshala": ok_page.replace("2-4 years", "6+ years")})
    page.goto("https://internshala.com/job/detail/1")
    res = SITES["internshala"].experience_gate(page)
    assert res and res[0] == ApplyResult.TOO_SENIOR and "6+ yrs" in res[1]


def test_worker_rechecks_stored_experience_before_applying(page, monkeypatch):
    db.set_setting("safety", {"active_hours": [0, 24], "dry_run": False})
    db.set_setting("preferences", {"max_experience_years": 2})   # limit lowered after the search
    db.upsert_job("greenhouse", "a:1", "https://job-boards.greenhouse.io/x", "SDE", "Acme", "", "", 80, "3-5 yrs")
    db.execute("UPDATE jobs SET status='approved'")
    w = Worker()
    monkeypatch.setattr(w, "_page", lambda s: page)
    w._task_apply(["greenhouse"])
    row = db.query("SELECT status, error FROM jobs")[0]
    assert row["status"] == "skipped" and "3-5 yrs" in row["error"]


def test_search_rotation_covers_all_combinations():
    prefs = {"keywords": ["A", "B", "C"], "locations": ["X", "Y"], "max_searches_per_run": 4}
    w = Worker()
    first, second = w._next_combos("naukri", prefs), w._next_combos("naukri", prefs)
    assert len(first) == 4 and len(second) == 4
    assert set(first + second) == {(k, l) for k in "ABC" for l in "XY"}
