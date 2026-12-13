from urllib.parse import quote_plus

from .. import forms, safety
from .base import ApplyResult, JobCard, Site

BASE = "https://in.indeed.com"  # change to www.indeed.com for US


class Indeed(Site):
    name = "indeed"
    group = "indeed"
    label = "Indeed"
    home_url = BASE
    login_url = "https://secure.indeed.com/auth"
    blocked = "Blocked: Indeed's Cloudflare protection refuses sign-in from the bot's browser. Apply on Indeed yourself in your normal Chrome."

    def is_logged_in(self, page) -> bool:
        names = {c["name"] for c in page.context.cookies(["https://secure.indeed.com", BASE])}
        return bool(names & {"SOCK", "SHOE", "PPID"})

    def search(self, page, keyword, location, limit):
        # sc=0kf:attr(DSQF7); = "Easily apply" filter, fromage=7 = last 7 days
        url = (f"{BASE}/jobs?q={quote_plus(keyword)}&l={quote_plus(location)}"
               f"&fromage=7&sc=0kf%3Aattr%28DSQF7%29%3B")
        self.goto(page, url)
        self.browse_scroll(page, 3)
        cards = []
        beacons = page.locator("div.job_seen_beacon")
        for i in range(min(beacons.count(), limit)):
            b = beacons.nth(i)
            a = b.locator("a.jcs-JobTitle, h2 a").first
            jk = a.get_attribute("data-jk") if a.count() else None
            if not jk:
                continue
            cards.append(JobCard(
                external_id=jk, url=f"{BASE}/viewjob?jk={jk}",
                title=self.text(a), company=self.text(b.locator("[data-testid='company-name']")),
                location=self.text(b.locator("[data-testid='text-location']")),
                snippet=self.text(b.locator(".job-snippet, [data-testid='jobsnippet_footer']")),
            ))
        return cards

    def apply(self, page, job, dry_run):
        self.goto(page, job["url"])
        self.browse_scroll(page, 1)
        gate = self.experience_gate(page)  # check required experience before applying
        if gate:
            return gate
        if page.locator("text=/You applied|Applied on/i").count():
            return ApplyResult.ALREADY, "Already applied"
        btn = page.locator("#indeedApplyButton, button:has-text('Apply now')").first
        if btn.count() == 0 or page.locator("button:has-text('Apply on company site')").count():
            return ApplyResult.EXTERNAL, "Not an 'Easily apply' job"
        self.click(page, btn)
        safety.sleep(4)
        # Indeed apply usually opens smartapply.indeed.com in the same tab or a new one
        pages = page.context.pages
        flow = pages[-1] if len(pages) > 1 else page
        try:
            for _ in range(12):
                safety.check_page(flow, self.name)
                main = flow.locator("main, body").first
                unanswered = forms.fill_form(main, self.name)
                if unanswered:
                    return ApplyResult.NEEDS_ATTENTION, "Unanswered: " + "; ".join(unanswered[:5])
                submit = flow.locator("button:has-text('Submit your application'), button:has-text('Submit application')")
                cont = flow.locator("button:has-text('Continue'), button:has-text('Review your application')")
                if submit.count():
                    if dry_run:
                        return ApplyResult.DRY_RUN, "Dry run: reached submit, not submitted"
                    self.click(flow, submit.first)
                    safety.sleep(4)
                    return ApplyResult.APPLIED, "Submitted"
                if not cont.count():
                    return ApplyResult.FAILED, "No Continue/Submit button found"
                url_before = flow.url
                self.click(flow, cont.first)
                if flow.url == url_before and flow.locator("[role='alert'], .css-error").count():
                    return ApplyResult.NEEDS_ATTENTION, "Form validation error"
            return ApplyResult.FAILED, "Too many steps"
        finally:
            if flow is not page:
                flow.close()
