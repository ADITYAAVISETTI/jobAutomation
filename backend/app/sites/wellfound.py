import re

from .. import config, db, forms, safety
from .base import ApplyResult, JobCard, Site


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


# Wellfound uses older city names in its URLs
CITY_ALIASES = {"bengaluru": "bangalore", "gurugram": "gurgaon", "mumbai": "mumbai", "new-delhi": "delhi",
                "chennai": "chennai", "hyderabad": "hyderabad", "pune": "pune", "kolkata": "kolkata"}


class Wellfound(Site):
    name = "wellfound"
    group = "wellfound"
    region = "Global"
    label = "Wellfound"
    home_url = "https://wellfound.com/jobs"
    login_url = "https://wellfound.com/login"

    def is_logged_in(self, page) -> bool:
        names = {c["name"] for c in page.context.cookies("https://wellfound.com")}
        return any(n.startswith("_wellfound") or n in {"_angellist", "ajs_user_id"} for n in names)

    def search(self, page, keyword, location, limit):
        url = f"https://wellfound.com/role/{_slug(keyword)}"
        if location and location.lower() != "remote":
            city = CITY_ALIASES.get(_slug(location), _slug(location))
            url = f"https://wellfound.com/role/l/{_slug(keyword)}/{city}"
        elif location.lower() == "remote":
            url = f"https://wellfound.com/role/r/{_slug(keyword)}"
        self.goto(page, url)
        try:
            page.wait_for_load_state("networkidle", timeout=6000)  # the city redirect can happen after load
        except Exception:
            pass
        if any(seg in url and seg not in page.url for seg in ("/role/l/", "/role/r/")):
            # Wellfound has no page for this city and redirected to a worldwide list - don't take those jobs
            db.log(f"No '{location}' page on Wellfound for '{keyword}' - skipped", "info", self.name)
            return []
        self.browse_scroll(page, 4)
        cards, seen = [], set()
        links = page.locator("a[href*='/jobs/']")
        for i in range(links.count()):
            a = links.nth(i)
            href = a.get_attribute("href") or ""
            m = re.search(r"/jobs/(\d+)", href)
            if not m or m.group(1) in seen:
                continue
            title = self.text(a)
            if not title or len(title) > 120:
                continue
            seen.add(m.group(1))
            company = ""
            try:
                # jobs are grouped under a company card; take the nearest ancestor holding exactly one <h2>
                company = a.evaluate("""el => { let p = el; for (let i=0;i<8&&p;i++,p=p.parentElement){
                    const hs = p.querySelectorAll('h2'); if (hs.length === 1) return hs[0].innerText;
                    if (hs.length > 1) return ''; } return ''; }""")
            except Exception:
                pass
            around = ""
            try:  # the card: "Title / Full-time / In office • Bengaluru / 2 years of exp / ..."
                around = a.evaluate("el => { let p = el; for (let i = 0; i < 3 && p.parentElement; i++) p = p.parentElement; return p.innerText; }")
            except Exception:
                pass
            lm = re.search(r"^((?:In office|Remote(?: only)?|Hybrid|Onsite)[^\n]*)$", around or "", re.M | re.I)
            full = href if href.startswith("http") else f"https://wellfound.com{href}"
            cards.append(JobCard(external_id=m.group(1), url=full.split("?")[0], title=title.split("\n")[0], company=company or "",
                                 location=lm.group(1).replace("•", "-").strip() if lm else "", snippet=(around or "")[:1500]))
            if len(cards) >= limit:
                break
        return cards

    def apply(self, page, job, dry_run):
        self.goto(page, job["url"])
        self.browse_scroll(page, 1)
        gate = self.experience_gate(page)  # check required experience before applying
        if gate:
            return gate
        if page.locator("button:visible").filter(has_text=re.compile(r"^\s*Applied\s*$")).count() or \
                page.locator("text=/You applied/i").count():
            return ApplyResult.ALREADY, "Already applied"
        btn = page.locator("button:has-text('Apply'), a:has-text('Apply')").first
        if btn.count() == 0:
            return ApplyResult.FAILED, "Apply button not found"
        if (btn.get_attribute("href") or "").startswith("http") and "wellfound" not in btn.get_attribute("href"):
            return ApplyResult.EXTERNAL, "Applies on company website"
        self.click(page, btn)
        dialog = page.locator("div[role='dialog'], form").last
        dialog.wait_for(timeout=10000)
        note = dialog.locator("textarea").first
        if note.count() and note.is_disabled():
            # Wellfound locks the form when it won't take your application (location/visa limits, incomplete profile...)
            why = re.sub(r"\s+", " ", self.text(dialog))[:200]
            page.keyboard.press("Escape")
            return ApplyResult.NEEDS_ATTENTION, f"Wellfound won't accept an application here: {why}"
        if note.count() and not (note.input_value() or "").strip():
            note.click()
            note.press_sequentially(config.profile()["cover_note"], delay=safety.typing_delay())
            safety.pause_action()
        unanswered = forms.fill_form(dialog, self.name)
        if unanswered:
            page.keyboard.press("Escape")
            return ApplyResult.NEEDS_ATTENTION, "Unanswered: " + "; ".join(unanswered[:5])
        send = dialog.locator("button:has-text('Send application'), button[type='submit']").first
        if send.count() == 0:
            return ApplyResult.FAILED, "Send button not found"
        if send.is_disabled():
            page.keyboard.press("Escape")
            return ApplyResult.NEEDS_ATTENTION, "Send button is disabled - a required field is missing"
        if dry_run:
            page.keyboard.press("Escape")
            return ApplyResult.DRY_RUN, "Dry run: filled, not sent"
        self.click(page, send)
        safety.sleep(3)
        if page.locator("text=/application (was )?sent|you applied|applied/i").count():
            return ApplyResult.APPLIED, "Submitted"
        return ApplyResult.APPLIED, "Submitted (no confirmation seen)"
