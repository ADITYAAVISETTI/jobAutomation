import re
from urllib.parse import quote_plus

from .. import config, db, forms, safety
from .base import ApplyResult, JobCard, Site


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


class Naukri(Site):
    name = "naukri"
    group = "naukri"
    label = "Naukri"
    home_url = "https://www.naukri.com/mnjuser/homepage"
    login_url = "https://www.naukri.com/nlogin/login"

    def is_logged_in(self, page) -> bool:
        names = {c["name"] for c in page.context.cookies("https://www.naukri.com")}
        return bool(names & {"nauk_at", "nauk_rt", "NKWAP"})

    def search(self, page, keyword, location, limit):
        path = f"{_slug(keyword)}-jobs" + (f"-in-{_slug(location)}" if location else "")
        url = f"https://www.naukri.com/{path}?k={quote_plus(keyword)}&l={quote_plus(location)}&jobAge=7"
        self.goto(page, url)
        self.browse_scroll(page, 3)
        cards = []
        tuples = page.locator("div.srp-jobtuple-wrapper, article.jobTuple")
        for i in range(min(tuples.count(), limit)):
            t = tuples.nth(i)
            link = t.locator("a.title").first
            href = link.get_attribute("href") if link.count() else None
            if not href:
                continue
            jid = t.get_attribute("data-job-id") or re.sub(r"\D", "", href.split("?")[0])[-12:] or href
            cards.append(JobCard(
                external_id=jid, url=href.split("?")[0],
                title=self.text(link), company=self.text(t.locator("a.comp-name, .comp-name")),
                location=self.text(t.locator(".locWdth, .loc-wrap, .location")),
                snippet=self.text(t)[:1500],  # whole card: includes "2-5 Yrs" and the description
            ))
        return cards

    def _chatbot(self, page) -> tuple[str, str] | None:
        """Answer Naukri's recruiter chatbot questions. Returns a result if it can't proceed."""
        drawer = page.locator(".chatbot_DrawerContentWrapper, [class*='chatbot_Drawer']").first
        profile, bank = config.profile(), db.answer_bank()
        for _ in range(10):
            if not drawer.is_visible():
                return None
            msgs = drawer.locator(".botMsg, [class*='botMsg']")
            question = self.text(msgs.last) if msgs.count() else ""
            answer = forms.resolve(question, profile, bank)
            chips = drawer.locator(".ssrc__radio-btn-container label, .chatbot_Chip, [class*='chip']")
            if not answer:
                db.record_question(question, self.name)
                return ApplyResult.NEEDS_ATTENTION, f"Chatbot question unanswered: {question[:150]}"
            if chips.count():
                # same matching as forms: exact, contains, then numbers (2.9 -> "3 years" / "2-4 years")
                i = forms.match_option([chips.nth(k).inner_text() or "" for k in range(chips.count())], answer)
                if i is not None:
                    self.click(page, chips.nth(i))
                else:
                    db.record_question(question, self.name)
                    return ApplyResult.NEEDS_ATTENTION, f"No chatbot option matches '{answer}' for: {question[:120]}"
            else:
                box = drawer.locator("div[contenteditable='true'], textarea, input[type='text']").first
                box.click()
                box.press_sequentially(answer, delay=safety.typing_delay())
            send = drawer.locator(".sendMsg, button:has-text('Save'), [class*='send']").first
            if send.count():
                self.click(page, send)
            safety.sleep(2)
        return ApplyResult.FAILED, "Chatbot loop did not finish"

    def apply(self, page, job, dry_run):
        self.goto(page, job["url"])
        self.browse_scroll(page, 2)
        gate = self.experience_gate(page)  # check required experience before applying
        if gate:
            return gate
        # exact "Applied" only: skill tags like "Applied Cloud Computing" must not count
        if page.locator("#already-applied").count() or \
                page.locator("button:visible, span:visible").filter(has_text=re.compile(r"^\s*Applied\s*$")).count():
            return ApplyResult.ALREADY, "Already applied"
        if page.locator("#company-site-button, button:has-text('Apply on company site')").count():
            return ApplyResult.EXTERNAL, "Applies on company website"
        btn = page.locator("#apply-button, button.apply-button, button:has-text('Apply')").first
        if btn.count() == 0:
            return ApplyResult.FAILED, "Apply button not found"
        if dry_run:
            # On Naukri clicking Apply submits immediately, so dry-run stops here.
            return ApplyResult.DRY_RUN, "Dry run: Apply button found, not clicked"
        self.click(page, btn)
        safety.sleep(3)
        res = self._chatbot(page)
        if res:
            return res
        if page.locator("text=/successfully applied|application sent|applied to/i").count():
            return ApplyResult.APPLIED, "Submitted"
        return ApplyResult.APPLIED, "Submitted (no confirmation seen)"
