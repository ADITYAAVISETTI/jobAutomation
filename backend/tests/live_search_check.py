"""Manual live check (not part of pytest). Never uses your saved profiles or your real data.

  ..\\.venv\\Scripts\\python tests\\live_search_check.py search [site ...]   # search pages, logged out
  ..\\.venv\\Scripts\\python tests\\live_search_check.py ats                  # dry-run fill of real ATS forms

The ATS dry run uses a fake profile and a throwaway database, uploads no resume and never submits.
"""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from playwright.sync_api import sync_playwright  # noqa: E402

from app import db, safety  # noqa: E402

db.DB_PATH = Path(tempfile.mkdtemp()) / "live.db"  # never touch the real database
db.init()

from app.sites import SITES  # noqa: E402
from app.sites.base import ApplyResult  # noqa: E402

FAKE_PROFILE = {"full_name": "Test Candidate", "email": "test.candidate@example.com", "phone": "+91 90000 00000",
                "city": "Bengaluru", "country": "India", "years_experience": "3", "notice_period_days": "30",
                "current_company": "Example Corp", "current_title": "Software Engineer",
                "linkedin_url": "https://www.linkedin.com/in/example", "github_url": "https://github.com/example",
                "willing_to_relocate": "Yes", "work_authorization": "Yes", "requires_sponsorship": "No",
                "highest_education": "Bachelor's Degree", "school": "Example University", "heard_about": "Job board"}
ATS_COMPANIES = {"greenhouse": "stripe", "lever": "palantir", "ashby": "openai", "workable": "huggingface"}


def search(names):
    safety.check_page = lambda page, site, pause=True: None  # logged-out pages may show login nags
    with sync_playwright() as p:
        b = p.chromium.launch(headless=False)
        for name in names:
            s = SITES[name]
            ctx = b.new_context(viewport={"width": 1366, "height": 820}, locale="en-IN")
            page = ctx.new_page()
            try:
                if s.kind == "ats":
                    jobs = s.list_jobs(ATS_COMPANIES[name])
                    print(f"{name:12} API ok: {len(jobs)} jobs at {ATS_COMPANIES[name]}  e.g. {jobs[0]['title'][:40]!r} | {jobs[0]['location'][:30]!r}")
                else:
                    cards = s.search(page, "Python Developer", "Bengaluru", 5)
                    print(f"{name:12} {len(cards)} jobs  url={page.url[:80]}")
                    for c in cards[:3]:
                        print(f"             - {c.title[:45]!r} | {c.company[:25]!r} | {c.location[:20]!r} | {c.url[:70]}")
            except Exception as e:
                print(f"{name:12} ERROR {type(e).__name__}: {str(e)[:160]}  url={page.url[:80]}")
            ctx.close()
        b.close()


def ats_dry_run():
    safety.sleep = lambda s: None
    db.set_setting("profile", FAKE_PROFILE)
    db.set_setting("safety", {"delay_between_actions_sec": [0.8, 0.8], "typing_delay_ms": [10, 20]})
    with sync_playwright() as p:
        b = p.chromium.launch(headless=False)
        for name, company in ATS_COMPANIES.items():
            s = SITES[name]
            page = b.new_page(viewport={"width": 1366, "height": 900})
            jobs = s.list_jobs(company)
            job = {"url": jobs[0]["url"], "title": jobs[0]["title"]}
            res, msg = s.apply(page, job, dry_run=True)
            filled = page.evaluate("""() => [...document.querySelectorAll('input:not([type=hidden]):not([type=file]), textarea')]
                .filter(e => e.offsetParent && (e.type === 'radio' || e.type === 'checkbox' ? e.checked : e.value)).length""")
            print(f"{name:12} {res:16} filled_fields={filled:3}  {msg[:230]}")
            page.screenshot(path=str(Path(tempfile.gettempdir()) / f"ats_{name}.png"), full_page=True)
            page.close()
        b.close()
    qs = db.query("SELECT site, question FROM questions ORDER BY site")
    print(f"\nQuestions the bot couldn't answer from the profile ({len(qs)}):")
    for q in qs:
        print(f"  [{q['site']}] {q['question'][:110]}")


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "search"
    if mode == "ats":
        ats_dry_run()
    else:
        search(sys.argv[2:] or [n for n, s in SITES.items() if s.kind != "ats" or True])
