"""Job boards that use one shared search/apply engine, configured per site.

Search selectors were checked against each site's live public search page. The apply flow is
generic (find the Apply button, fill whatever form/dialog appears, step through Next/Submit)
and is marked beta until it has been watched on a logged-in account in dry-run mode.
"""
import re
from urllib.parse import quote_plus, urlparse

from .. import db, forms, safety
from .base import ApplyResult, JobCard, Site, location_matches, title_matches


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (s or "").lower()).strip("-")


APPLY_RE = re.compile(r"^\s*(easy apply|quick apply|1-click apply|apply now|apply|apply for this job|"
                      r"i'?m interested|apply to job)\s*$", re.I)
EXTERNAL_RE = re.compile(r"company('s)? (site|website)|employer('s)? (site|website)|external|apply on ", re.I)
NEXT_RE = re.compile(r"^\s*(next|continue|review|save (and|&) continue|proceed|review your application)\s*$", re.I)
SUBMIT_RE = re.compile(r"^\s*(submit|submit application|submit your application|send application|apply|"
                       r"confirm|finish|done applying)\s*$", re.I)
ALREADY_RE = re.compile(r"\b(already applied|you applied|applied on \d|application sent|you have applied)\b", re.I)
LOGIN_LINK_RE = re.compile(r"^\s*(log ?in|sign ?in|login ?\/ ?register|login|register|sign up)\s*$", re.I)


class Board(Site):
    # ---- per-site config ----
    card = ""                   # CSS for one job card on the results page
    link = "a"                  # CSS inside the card for the job link (href)
    title_sel = ""              # CSS for the title (defaults to link text)
    company_sel = ""
    location_sel = ""
    id_attr = ""                # card attribute holding the job id
    id_re = r"(\d{5,})"         # else: regex on the job URL
    url_template = ""           # build the job URL from the id when cards have no link
    one_click = False           # clicking Apply submits immediately -> dry run stops before it
    beta = True

    def search_url(self, keyword: str, location: str) -> str:
        raise NotImplementedError

    def is_logged_in(self, page) -> bool:
        if urlparse(page.url).netloc.split(".")[-2:] != urlparse(self.home_url).netloc.split(".")[-2:]:
            page.goto(self.home_url, wait_until="domcontentloaded", timeout=45000)
            safety.sleep(2.5)
        try:
            for loc in (page.get_by_role("link", name=LOGIN_LINK_RE), page.get_by_role("button", name=LOGIN_LINK_RE)):
                if any(loc.nth(i).is_visible() for i in range(min(loc.count(), 5))):
                    return False
        except Exception as e:  # fail closed: when unsure, treat as logged out
            db.log(f"Login check failed: {e}", "warning", self.name)
            return False
        return True

    def _abs(self, href: str) -> str:
        if href.startswith("http"):
            return href
        p = urlparse(self.home_url)
        return f"{p.scheme}://{p.netloc}{href if href.startswith('/') else '/' + href}"

    def search(self, page, keyword, location, limit):
        self.goto(page, self.search_url(keyword, location))
        self.browse_scroll(page, 3)
        cards, seen = [], set()
        els = page.locator(self.card)
        for i in range(min(els.count(), limit * 2)):
            c = els.nth(i)
            a = c.locator(self.link).first if self.link else None
            href = (a.get_attribute("href") if a is not None and a.count() else None) or ""
            jid = c.get_attribute(self.id_attr) if self.id_attr else None
            if not jid and href:
                m = re.search(self.id_re, href)
                jid = m.group(1) if m else href.split("?")[0]
            if not jid or jid in seen:
                continue
            url = self._abs(href.split("?")[0]) if href else self.url_template.format(id=jid)
            title = self.text(c.locator(self.title_sel)) if self.title_sel else self.text(a) if a is not None else ""
            if not title:
                continue
            seen.add(jid)
            cards.append(JobCard(external_id=jid, url=url, title=title[:200],
                                 company=self.text(c.locator(self.company_sel)) if self.company_sel else "",
                                 location=self.text(c.locator(self.location_sel)) if self.location_sel else "",
                                 snippet=self.text(c)[:1500]))  # card text usually shows "2-5 Yrs"
            if len(cards) >= limit:
                break
        return cards

    # ---------- apply ----------
    def _visible_buttons(self, scope, pattern):
        out = []
        for role in ("button", "link"):
            loc = scope.get_by_role(role, name=pattern)
            for i in range(min(loc.count(), 6)):
                try:
                    if loc.nth(i).is_visible():
                        out.append(loc.nth(i))
                except Exception:
                    pass
        return out

    def _scope(self, page):
        dlg = page.locator("[role=dialog]:visible, .modal.show:visible, [class*='modal' i]:visible:has(input, textarea, button)")
        return dlg.last if dlg.count() else page.locator("body")

    def _close(self, page):
        try:
            page.keyboard.press("Escape")
        except Exception:
            pass

    def apply(self, page, job, dry_run):
        self.goto(page, job["url"])
        self.browse_scroll(page, 1)
        gate = self.experience_gate(page)  # check required experience before applying
        if gate:
            return gate
        body = self.text(page.locator("body"), timeout=4000)
        if ALREADY_RE.search(body):
            return ApplyResult.ALREADY, "Already applied"
        external = self._visible_buttons(page, EXTERNAL_RE)
        buttons = [b for b in self._visible_buttons(page, APPLY_RE) if not EXTERNAL_RE.search(b.inner_text() or "")]
        if not buttons:
            return (ApplyResult.EXTERNAL, "Applies on company website") if external else (ApplyResult.FAILED, "Apply button not found")
        if dry_run and self.one_click:
            return ApplyResult.DRY_RUN, "Dry run: Apply button found, not clicked (one-click site)"

        before = len(page.context.pages)
        self.click(page, buttons[0])
        safety.sleep(2.5)
        flow = page
        if len(page.context.pages) > before:  # opened a new tab
            flow = page.context.pages[-1]
            flow.wait_for_load_state("domcontentloaded")
        try:
            site_domain = ".".join(urlparse(self.home_url).netloc.split(".")[-2:])
            if site_domain not in urlparse(flow.url).netloc:
                return ApplyResult.EXTERNAL, f"Redirected to {urlparse(flow.url).netloc}"
            for _ in range(10):
                self.check(flow)
                ok, _ = forms.submission_outcome(flow)
                if ok or ALREADY_RE.search(self.text(flow.locator("body"), timeout=3000)):
                    return ApplyResult.APPLIED, "Submitted"
                scope = self._scope(flow)
                unanswered = forms.fill_form(scope, self.name)
                if unanswered:
                    self._close(flow)
                    return ApplyResult.NEEDS_ATTENTION, "Unanswered: " + "; ".join(unanswered[:5])
                submit = [b for b in self._visible_buttons(scope, SUBMIT_RE)]
                nxt = self._visible_buttons(scope, NEXT_RE)
                if submit and scope.locator("input, textarea, select").count():
                    if dry_run:
                        self._close(flow)
                        return ApplyResult.DRY_RUN, "Dry run: form filled, not submitted"
                    self.click(flow, submit[0])
                    safety.sleep(3)
                    ok, err = forms.submission_outcome(flow)
                    if ok:
                        return ApplyResult.APPLIED, "Submitted"
                    if err:
                        return ApplyResult.NEEDS_ATTENTION, f"Form error: {err}"
                    continue
                if nxt:
                    self.click(flow, nxt[0])
                    continue
                if self.one_click:
                    return ApplyResult.APPLIED, "Submitted (no confirmation seen)"
                return ApplyResult.FAILED, "No form or Submit button after clicking Apply"
            return ApplyResult.FAILED, "Too many steps"
        finally:
            if flow is not page:
                flow.close()


# ---------------------------------------------------------------- India
class Internshala(Board):
    name, label = "internshala", "Internshala"
    home_url = "https://internshala.com"
    login_url = "https://internshala.com/login/user"
    card = ".individual_internship[internshipid]"
    link = "a.job-title-href"
    company_sel = ".company-name"
    location_sel = ".locations"
    id_attr = "internshipid"
    note = "Jobs & internships for freshers and early-career."

    def search_url(self, keyword, location):
        loc = {"bengaluru": "bangalore"}.get(slug(location), slug(location))
        return f"https://internshala.com/jobs/{slug(keyword)}-jobs" + (f"-in-{loc}/" if loc else "/")


class Instahyre(Board):
    name, label = "instahyre", "Instahyre"
    home_url = "https://www.instahyre.com"
    login_url = "https://www.instahyre.com/login/"
    card = "div.employer-block"
    link = "a[href*='/job-']"
    title_sel = "h2.company-name"
    id_re = r"/job-(\d+)"
    one_click = True
    note = "Recruiters reach out; 'Apply' is one click once your profile is complete."

    def search_url(self, keyword, location):
        kw = slug(re.sub(r"\b(developer|engineer)\b", "", keyword, flags=re.I)) or slug(keyword)
        loc = {"bengaluru": "bangalore"}.get(slug(location), slug(location))
        return f"https://www.instahyre.com/{kw}-jobs" + (f"-in-{loc}/" if loc else "/")

    def search(self, page, keyword, location, limit):
        cards = super().search(page, keyword, location, limit)
        for c in cards:  # heading is "Company - Title"
            if " - " in c.title:
                c.company, c.title = c.title.split(" - ", 1)
        return cards


class Cutshort(Board):
    name, label = "cutshort", "Cutshort"
    home_url = "https://cutshort.io"
    login_url = "https://cutshort.io/login"
    id_re = r"-([A-Za-z0-9]{6,})$"
    note = "Startup and tech jobs."

    def search_url(self, keyword, location):
        kw = slug(re.sub(r"\b(developer|engineer)\b", "", keyword, flags=re.I)) or slug(keyword)
        city = {"bengaluru": "bangalore-bengaluru", "bangalore": "bangalore-bengaluru"}.get(slug(location), slug(location))
        return f"https://cutshort.io/jobs/{kw}-jobs" + (f"-in-{city}" if city else "")

    def search(self, page, keyword, location, limit):
        # cards have generated class names, so start from each job link and find its company nearby
        self.goto(page, self.search_url(keyword, location))
        self.browse_scroll(page, 3)
        rows = page.evaluate("""() => [...document.querySelectorAll("h2 a[href*='/job/']")].map(a => {
            let p = a, company = '';
            for (let i = 0; i < 7 && p && !company; i++, p = p.parentElement) {
              const c = p.querySelector("a[href*='/company/']"); if (c && c.innerText.trim()) company = c.innerText.trim();
            }
            return {href: a.href, title: a.innerText.trim(), company};
        })""")
        cards, seen = [], set()
        for r in rows:
            m = re.search(self.id_re, r["href"].split("?")[0])
            jid = m.group(1) if m else r["href"]
            if jid in seen or not r["title"]:
                continue
            seen.add(jid)
            cards.append(JobCard(external_id=jid, url=r["href"].split("?")[0], title=r["title"], company=r["company"]))
            if len(cards) >= limit:
                break
        return cards


class Shine(Board):
    name, label = "shine", "Shine"
    home_url = "https://www.shine.com"
    login_url = "https://www.shine.com/myshine/login/"
    card = "article[itemtype*='ListItem']"
    link = "h2 a"
    company_sel = "[class*='result-card_company']"
    location_sel = "[class*='location'], [class*='loc']"
    id_re = r"/(\d{6,})"
    one_click = True

    def search_url(self, keyword, location):
        return f"https://www.shine.com/job-search/{slug(keyword)}-jobs" + (f"-in-{slug(location)}" if location else "")


class TimesJobs(Board):
    name, label = "timesjobs", "TimesJobs"
    home_url = "https://www.timesjobs.com"
    login_url = "https://www.timesjobs.com/login"
    card = ".srp-card"
    link = "a[href*='job-detail']"
    title_sel = "h2"
    company_sel = "h2 + div span"
    id_re = r"jobid-([^&/]+)"
    one_click = True

    def search_url(self, keyword, location):
        return ("https://www.timesjobs.com/job-search?searchType=personalizedSearch&from=submit"
                f"&txtKeywords={quote_plus(keyword)}&txtLocation={quote_plus(location)}")


class Foundit(Board):
    name, label = "foundit", "Foundit (Monster)"
    home_url = "https://www.foundit.in"
    login_url = "https://www.foundit.in/rio/login"
    card = ".srpResultCardContainer .cardContainer[id]"
    link = ""
    title_sel = ".jobTitle"
    company_sel = ".companyName"
    location_sel = ".details.location"
    id_attr = "id"
    url_template = "https://www.foundit.in/job/{id}"
    one_click = True
    note = "Formerly Monster India."

    def search_url(self, keyword, location):
        return f"https://www.foundit.in/srp/results?query={quote_plus(keyword)}&locations={quote_plus(location)}"


# ---------------------------------------------------------------- global
class Glassdoor(Board):
    name, label = "glassdoor", "Glassdoor"
    home_url = "https://www.glassdoor.co.in"
    login_url = "https://www.glassdoor.co.in/profile/login_input.htm"
    card = "li[data-test='jobListing'][data-jobid]"
    link = "a[data-test='job-title'], a[class*='JobCard_jobTitle']"
    company_sel = "[class*='EmployerProfile_compactEmployerName']"
    location_sel = "[data-test='emp-location']"
    id_attr = "data-jobid"
    region = "Global"
    note = "Only 'Easy Apply' jobs; others go to the company site."
    blocked = "Blocked: Glassdoor is owned by Indeed and uses the same Cloudflare protection, which refuses sign-in from the bot's browser."

    def search_url(self, keyword, location):
        return (f"https://www.glassdoor.co.in/Job/jobs.htm?sc.keyword={quote_plus(keyword)}"
                f"&locKeyword={quote_plus(location)}&applicationType=1")

    def search(self, page, keyword, location, limit):
        # Glassdoor's search is loose (ignores the city, mixes unrelated titles): keep only real matches
        cards = super().search(page, keyword, location, limit * 3)
        keep = [c for c in cards if title_matches(c.title, [keyword])
                and (not location or not c.location or location_matches(c.location, [location, "remote"]))]
        return keep[:limit]


class Dice(Board):
    name, label = "dice", "Dice"
    home_url = "https://www.dice.com"
    login_url = "https://www.dice.com/dashboard/login"
    card = "[data-testid='job-card'][data-job-guid]"
    link = "a[data-testid='job-search-job-card-link']"
    company_sel = "a[href*='company-profile']:not([aria-label])"
    id_attr = "data-job-guid"
    region = "US"
    note = "US tech jobs; 'Easy Apply' only."

    def search_url(self, keyword, location):
        return (f"https://www.dice.com/jobs?q={quote_plus(keyword)}&location={quote_plus(location)}"
                "&filters.easyApply=true")

    def search(self, page, keyword, location, limit):
        # Dice titles live in the link's aria-label: "View Details for <title> (<id>)"
        cards = []
        self.goto(page, self.search_url(keyword, location))
        self.browse_scroll(page, 2)
        els = page.locator(self.card)
        for i in range(min(els.count(), limit)):
            c = els.nth(i)
            jid = c.get_attribute("data-job-guid")
            a = c.locator(self.link).first
            aria = (a.get_attribute("aria-label") or "") if a.count() else ""
            title = re.sub(r"^View Details for\s+|\s*\([0-9a-f]+\)\s*$", "", aria).strip()
            if jid and title:
                cards.append(JobCard(external_id=jid, url=f"https://www.dice.com/job-detail/{jid}", title=title,
                                     company=self.text(c.locator(self.company_sel))))
        return cards


BOARD_SITES = [Internshala(), Instahyre(), Cutshort(), Shine(), TimesJobs(), Foundit(), Glassdoor(), Dice()]
