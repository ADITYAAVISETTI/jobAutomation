"""Company career pages hosted on applicant-tracking systems (ATS).

No login and no account, so there is nothing to ban. Jobs come from each ATS's public
JSON job-board API for the companies you list in Settings; applying fills the public
application form. A CAPTCHA on one of these forms just hands that job back to you.
"""
import html
from concurrent.futures import ThreadPoolExecutor
import json
import re
import urllib.error
import urllib.parse
import urllib.request

from .. import config, db, forms, safety
from .base import ApplyResult, JobCard, Site, location_matches, title_matches

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)", "Accept": "application/json"}
EMAIL_SEL = ("input[type=email], input[name*=email i], input[id*=email i], input[autocomplete=email], "
             "input[name='_systemfield_email']")
SUBMIT_RE = re.compile(r"^\s*submit( application| your application)?\s*$", re.I)


def html_text(s: str) -> str:
    s = html.unescape(s or "")
    s = re.sub(r"<(br|/p|/li|/h\d)[^>]*>", "\n", s, flags=re.I)
    return re.sub(r"[ \t]+", " ", re.sub(r"<[^>]+>", " ", s)).strip()


def fetch_json(url: str, timeout: int = 20):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return json.loads(r.read())


class AtsSite(Site):
    kind = "ats"
    group = "ats"
    requires_login = False
    pause_on_checkpoint = False
    region = "Global"
    api_hint = ""          # what the user should type as the company id

    # ---- override ----
    def list_jobs(self, company: str) -> list[dict]:
        """Return [{id,title,url,location,remote}] for one company."""
        raise NotImplementedError

    # ---- shared ----
    def is_logged_in(self, page) -> bool:
        return True

    def companies(self) -> list[str]:
        return [c.strip() for c in (config.preferences().get("ats_companies", {}).get(self.name) or []) if c.strip()]

    def check_company(self, company: str) -> tuple[bool, str, int]:
        try:
            jobs = self.list_jobs(company)
            return True, "", len(jobs)
        except urllib.error.HTTPError as e:
            return False, f"HTTP {e.code} (wrong company id?)", 0
        except Exception as e:
            return False, str(e)[:120], 0

    def search_all(self, prefs: dict) -> list[JobCard]:
        cards: list[JobCard] = []
        companies = self.companies()

        def load(company):
            if safety.STOP.is_set():
                return company, None, "stopped"
            try:
                return company, self.list_jobs(company), None
            except Exception as e:
                return company, None, str(e)[:120]

        # public job-list APIs (no account involved): 6 at a time keeps hundreds of companies quick but polite
        failed = matched_cos = 0
        with ThreadPoolExecutor(6) as ex:
            for company, jobs, err in ex.map(load, companies):
                if err:
                    failed += err != "stopped"
                    continue
                matched = [j for j in jobs if title_matches(j["title"], prefs.get("keywords", []))
                           and location_matches(j.get("location", ""), prefs.get("locations", []), j.get("remote", False))]
                if matched:
                    matched_cos += 1
                    db.log(f"{company}: {len(jobs)} open roles, {len(matched)} match your titles/locations", "info", self.name)
                for j in matched[: int(prefs.get("max_results_per_search", 25))]:
                    cards.append(JobCard(external_id=f"{company}:{j['id']}", url=j["url"], title=j["title"],
                                         company=j.get("company") or company, location=j.get("location", ""),
                                         snippet=j.get("description", "")))  # full text -> experience check
        if safety.STOP.is_set():
            raise safety.Stopped()
        db.log(f"Checked {len(companies)} companies: {matched_cos} have matching jobs"
               + (f", {failed} couldn't be loaded" if failed else ""), "info", self.name)
        return cards

    def _cookie_banner(self, page):
        for name in ("Decline all", "Reject all", "Decline", "Only necessary", "Accept all"):
            b = page.get_by_role("button", name=name, exact=True)
            try:
                if b.count() and b.first.is_visible():
                    b.first.click()
                    safety.sleep(0.8)
                    return
            except Exception:
                pass

    def _form(self, page):
        f = page.locator(f"form:has({EMAIL_SEL.split(',')[0]}), form:has(input[name*=email i]), form:has(input[id*=email i])")
        return f.first if f.count() else page.locator("body")

    def _wait_for_form(self, page, timeout=15000) -> bool:
        try:
            page.locator(EMAIL_SEL).first.wait_for(state="visible", timeout=timeout)
            return True
        except Exception:
            return False

    def apply(self, page, job, dry_run):
        try:
            self.goto(page, job["url"])
            self._cookie_banner(page)
            if not self._wait_for_form(page, 8000):
                btn = page.get_by_role("link", name=re.compile(r"^apply", re.I)).or_(
                    page.get_by_role("button", name=re.compile(r"^apply", re.I)))
                if btn.count():
                    self.click(page, btn.first)
                if not self._wait_for_form(page, 10000):
                    return ApplyResult.FAILED, "Application form not found (job closed?)"
            self._cookie_banner(page)
            form = self._form(page)
            forms.fill_form(form, self.name)
            unanswered = forms.fill_form(form, self.name)  # 2nd pass: follow-up questions appear after answers
            if unanswered:
                return ApplyResult.NEEDS_ATTENTION, "Unanswered: " + "; ".join(unanswered[:5])
            submit = page.get_by_role("button", name=SUBMIT_RE)
            if not submit.count():
                submit = page.locator("button[type=submit]:visible, input[type=submit]:visible")
            if not submit.count():
                return ApplyResult.FAILED, "Submit button not found"
            if dry_run:
                return ApplyResult.DRY_RUN, "Dry run: form filled, not submitted"
            self.click(page, submit.first)
            ok, err = False, ""
            for _ in range(10):
                safety.sleep(1.5)
                self.check(page)
                ok, err = forms.submission_outcome(page)
                if ok:
                    break
            if ok:
                return ApplyResult.APPLIED, "Submitted"
            return ApplyResult.NEEDS_ATTENTION, f"Not confirmed after submit. {err}".strip()
        except safety.CheckpointHit:
            return ApplyResult.NEEDS_ATTENTION, "CAPTCHA shown - open the job and finish it yourself"


class Greenhouse(AtsSite):
    name, label = "greenhouse", "Greenhouse"
    home_url = "https://job-boards.greenhouse.io"
    api_hint = "board token from job-boards.greenhouse.io/<token> or boards.greenhouse.io/<token>"

    def list_jobs(self, company):
        data = fetch_json(f"https://boards-api.greenhouse.io/v1/boards/{urllib.parse.quote(company)}/jobs?content=true")
        out = []
        for j in data.get("jobs", []):
            loc = (j.get("location") or {}).get("name", "")
            out.append({"id": j["id"], "title": j.get("title", ""), "location": loc, "remote": "remote" in loc.lower(),
                        "company": j.get("company_name"), "description": html_text(j.get("content", "")),
                        # embed URL always shows the plain Greenhouse form, even when the company uses its own careers site
                        "url": f"https://job-boards.greenhouse.io/embed/job_app?for={company}&token={j['id']}"})
        return out


class Lever(AtsSite):
    name, label = "lever", "Lever"
    home_url = "https://jobs.lever.co"
    api_hint = "company id from jobs.lever.co/<company>"

    def list_jobs(self, company):
        data = fetch_json(f"https://api.lever.co/v0/postings/{urllib.parse.quote(company)}?mode=json")
        out = []
        for j in data:
            cat = j.get("categories") or {}
            locs = cat.get("allLocations") or [cat.get("location", "")]
            loc = ", ".join(l for l in locs if l)
            out.append({"id": j["id"], "title": j.get("text", ""), "location": loc,
                        "remote": (j.get("workplaceType") == "remote") or "remote" in loc.lower(),
                        "description": " ".join([j.get("descriptionPlain") or "", *[f"{l.get('text','')}: {html_text(l.get('content',''))}" for l in j.get("lists") or []], j.get("additionalPlain") or ""]),
                        "url": j.get("applyUrl") or f"{j.get('hostedUrl')}/apply"})
        return out


class Ashby(AtsSite):
    name, label = "ashby", "Ashby"
    home_url = "https://jobs.ashbyhq.com"
    api_hint = "company id from jobs.ashbyhq.com/<company>"

    def list_jobs(self, company):
        data = fetch_json(f"https://api.ashbyhq.com/posting-api/job-board/{urllib.parse.quote(company)}")
        out = []
        for j in data.get("jobs", []):
            if j.get("isListed") is False:
                continue
            locs = [j.get("location", "")] + [s.get("location", "") for s in j.get("secondaryLocations") or []]
            out.append({"id": j["id"], "title": j.get("title", ""), "location": ", ".join(l for l in locs if l),
                        "remote": bool(j.get("isRemote")), "url": j.get("applyUrl") or f"{j.get('jobUrl')}/application",
                        "description": j.get("descriptionPlain") or html_text(j.get("descriptionHtml", ""))})
        return out


class Workable(AtsSite):
    name, label = "workable", "Workable"
    home_url = "https://apply.workable.com"
    api_hint = "company id from apply.workable.com/<company>"

    def list_jobs(self, company):
        data = fetch_json(f"https://apply.workable.com/api/v1/widget/accounts/{urllib.parse.quote(company)}")
        out = []
        for j in data.get("jobs", []):
            locs = j.get("locations") or [{"city": j.get("city"), "country": j.get("country")}]
            loc = "; ".join(", ".join(x for x in (l.get("city"), l.get("country")) if x) for l in locs)
            out.append({"id": j.get("shortcode"), "title": j.get("title", ""), "location": loc,
                        "remote": bool(j.get("telecommuting")),
                        "url": j.get("application_url") or f"{j.get('url')}/apply"})
        return out


ATS_SITES = [Greenhouse(), Lever(), Ashby(), Workable()]
