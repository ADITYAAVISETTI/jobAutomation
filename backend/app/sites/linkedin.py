import re
from urllib.parse import quote_plus

from .. import forms, safety
from .base import ApplyResult, JobCard, Site


class LinkedIn(Site):
    name = "linkedin"
    group = "linkedin"
    region = "Global"
    label = "LinkedIn"
    home_url = "https://www.linkedin.com/feed/"
    login_url = "https://www.linkedin.com/login"

    def is_logged_in(self, page) -> bool:
        return any(c["name"] == "li_at" for c in page.context.cookies("https://www.linkedin.com"))

    # 2026 layout: obfuscated classes, cards carry componentkey="job-card-component-ref-<id>"
    NEW_CARD = "div[role=button][componentkey^='job-card-component-ref-']"
    OLD_CARD = "li[data-occludable-job-id]"
    DIALOG = "dialog[open], [data-testid=dialog], div.jobs-easy-apply-modal, div[role='dialog']"

    def search(self, page, keyword, location, limit):
        # The 2026 search page ignores &location= (it reuses your last city), but understands "<role> in <city>"
        if not location:
            q = f"{keyword} in India"
        elif location.lower() == "remote":
            q = f"{keyword} remote jobs in India"
        else:
            q = f"{keyword} in {location}"
        url = f"https://www.linkedin.com/jobs/search-results/?keywords={quote_plus(q)}&f_AL=true&f_TPR=r604800&sortBy=DD"
        self.goto(page, url)
        try:
            page.locator(f"{self.NEW_CARD}, {self.OLD_CARD}").first.wait_for(timeout=12000)
        except Exception:
            if page.locator("text=/No matching jobs|No results found/i").count():
                return []
        cards: list[JobCard] = []
        seen = set()
        for _ in range(6):  # lazy-loaded list: scroll it a few times
            for c in self._read_cards(page):
                if c.external_id not in seen:
                    seen.add(c.external_id)
                    cards.append(c)
            if len(cards) >= limit:
                break
            items = page.locator(f"{self.NEW_CARD}, {self.OLD_CARD}")
            try:
                items.last.scroll_into_view_if_needed(timeout=3000)
            except Exception:
                break
            safety.sleep(1.5)
        return cards[:limit]

    def _read_cards(self, page) -> list[JobCard]:
        rows = page.evaluate(r"""() => {
          const out = [];
          for (const el of document.querySelectorAll("div[role=button][componentkey^='job-card-component-ref-']")) {
            const id = el.getAttribute('componentkey').replace('job-card-component-ref-', '');
            out.push({id, lines: el.innerText.split('\n').map(s => s.trim()).filter(Boolean)});
          }
          for (const li of document.querySelectorAll('li[data-occludable-job-id]')) {
            const t = li.querySelector('.job-card-list__title--link, .job-card-list__title, strong');
            if (!t) continue;
            const g = s => (li.querySelector(s) || {}).innerText || '';
            out.push({id: li.getAttribute('data-occludable-job-id'), lines: [t.innerText.split('\n')[0],
              g('.artdeco-entity-lockup__subtitle'), g('.artdeco-entity-lockup__caption, .job-card-container__metadata-wrapper')]});
          }
          return out;
        }""")
        cards = []
        for r in rows:
            lines = []
            for l in r["lines"]:
                if l in ("·", "Viewed", "Promoted", "Easy Apply", "Applied"):
                    continue
                # cards repeat the title as a screen-reader label: "Selected, <title> (Verified job)" then "<title>"
                bare = re.sub(r"^Selected,\s*|\s*\(Verified job\)\s*$", "", l).strip()
                if lines and bare == lines[-1]:
                    continue
                lines.append(bare)
            if len(lines) < 2 or not r["id"].isdigit():
                continue
            loc = lines[2] if len(lines) > 2 else ""
            cards.append(JobCard(external_id=r["id"], url=f"https://www.linkedin.com/jobs/view/{r['id']}/",
                                 title=lines[0].replace("(Verified job)", "").strip(), company=lines[1],
                                 location=loc, snippet="\n".join(lines)[:1500]))
        return cards

    def _btn(self, modal, *names):
        """A dialog button by aria-label or visible text (the new layout has no aria-labels)."""
        rx = "|".join(re.escape(n) for n in names)
        return modal.locator("button:visible").filter(has_text=re.compile(rf"^\s*({rx})\s*$", re.I)).or_(
            modal.locator(", ".join(f"button[aria-label='{n}']:visible" for n in names)))

    def _discard(self, page):
        try:
            page.locator("button[aria-label='Dismiss']:visible, button:visible:has-text('Dismiss')").first.click(timeout=5000)
            safety.sleep(1)
            page.locator("button[data-control-name='discard_application_confirm_btn'], "
                         "button:visible:has-text('Discard')").first.click(timeout=5000)
        except Exception:
            pass

    def _decimals_to_whole(self, modal) -> bool:
        """Replace decimal answers (2.9) with rounded-up whole numbers (3) in fields LinkedIn rejected."""
        if not re.search(r"invalid input|whole number|enter a (valid )?number", self.text(modal), re.I):
            return False
        changed = False
        for f in modal.locator("input[type=text]:visible, input[type=number]:visible").all():
            try:
                v = (f.input_value() or "").strip()
                if re.fullmatch(r"\d+\.\d+", v):
                    f.fill(forms.whole_up(v))
                    changed = True
                    safety.pause_action()
            except Exception:
                pass
        return changed

    def _errors(self, modal) -> str:
        """'<question>: <error>' for each field the form rejected, so it can be answered on the Answers page."""
        try:
            return modal.evaluate(r"""d => {
              const clean = s => (s || '').replace(/\s+/g, ' ').trim();
              const out = [];
              for (const el of d.querySelectorAll('[aria-invalid=true]')) {
                const lab = (el.id && d.querySelector(`label[for="${CSS.escape(el.id)}"]`)) || el.closest('fieldset')?.querySelector('legend');
                const ids = (el.getAttribute('aria-describedby') || '').split(/\s+/).map(i => document.getElementById(i)).filter(Boolean);
                out.push(clean(lab ? lab.innerText : el.getAttribute('aria-label') || el.name) + ': ' + clean(ids.map(e => e.innerText).join(' ')));
              }
              if (!out.length) {  // 2026 layout: plain text "Invalid input" under the question
                const lines = d.innerText.split('\n').map(clean).filter(Boolean);
                lines.forEach((l, i) => {
                  if (!/^(invalid|please (enter|select|make)|enter a (whole|decimal|valid)|this field is required|required)/i.test(l)) return;
                  let q = ''; for (let j = i - 1; j >= 0 && !q; j--) if (/[?*:]$/.test(lines[j])) q = lines[j];
                  out.push((q ? q + ' -> ' : '') + l);
                });
              }
              return [...new Set(out)].join('; ');
            }""")
        except Exception:
            return ""

    def _progress(self, modal) -> str:
        """'2/4 pages' in the new layout, the progress bar in the old one."""
        try:
            m = re.search(r"\b\d+\s*/\s*\d+\s*pages?\b|\b\d{1,3}\s*%", modal.inner_text(timeout=3000))
            return m.group(0) if m else self.text(modal.locator("[role='progressbar']"))
        except Exception:
            return ""

    def apply(self, page, job, dry_run):
        self.goto(page, job["url"])
        self.browse_scroll(page, 1)
        gate = self.experience_gate(page)  # check required experience before applying
        if gate:
            return gate
        if page.locator(".artdeco-inline-feedback--success:has-text('Applied'), "
                        "span:has-text('Application submitted')").count() or \
                page.locator(r"text=/Applied \d+ \w+ ago/i").count():
            return ApplyResult.ALREADY, "Already applied"

        btn = page.locator("button.jobs-apply-button:visible, button[aria-label*='Easy Apply']:visible").first
        if btn.count() == 0:
            return ApplyResult.EXTERNAL, "No Easy Apply button (external application)"
        if "easy apply" not in (btn.inner_text() or "").lower():
            return ApplyResult.EXTERNAL, "Applies on company website"
        self.click(page, btn)

        modal = page.locator(self.DIALOG).first
        modal.wait_for(timeout=15000)
        last_progress = None
        for step in range(12):
            safety.check_page(page, self.name)
            unanswered = forms.fill_form(modal, self.name)
            if unanswered:
                self._discard(page)
                return ApplyResult.NEEDS_ATTENTION, "Unanswered: " + "; ".join(unanswered[:5])

            # don't auto-follow the company
            follow = modal.locator("input#follow-company-checkbox, input[type=checkbox][id*='follow' i]")
            for i in range(follow.count()):
                if follow.nth(i).is_checked():
                    try:
                        follow.nth(i).uncheck(timeout=3000)
                    except Exception:
                        pass

            submit = self._btn(modal, "Submit application", "Submit")
            review = self._btn(modal, "Review your application", "Review")
            nxt = self._btn(modal, "Continue to next step", "Next")
            if submit.count():
                if dry_run:
                    self._discard(page)
                    return ApplyResult.DRY_RUN, "Dry run: reached submit, discarded"
                self.click(page, submit.first)
                safety.sleep(3)
                ok = page.locator("text=/application was sent|application submitted/i").count() > 0
                try:
                    page.locator("button[aria-label='Dismiss']").first.click(timeout=4000)
                except Exception:
                    pass
                return (ApplyResult.APPLIED, "Submitted") if ok else (ApplyResult.APPLIED, "Submitted (no confirmation seen)")
            target = review if review.count() else nxt
            if not target.count():
                self._discard(page)
                return ApplyResult.FAILED, "Could not find Next/Review/Submit button"
            progress = self._progress(modal)
            self.click(page, target.first)
            safety.sleep(1.5)
            # still on the same page after Next -> the form rejected something
            if progress and self._progress(modal) == progress and self._decimals_to_whole(modal):
                # LinkedIn said "Invalid input" for a decimal like 2.9 -> it now holds 3; try Next again
                self.click(page, target.first)
                safety.sleep(1.5)
            if progress and self._progress(modal) == progress and progress == last_progress:
                err = self._errors(modal)
                self._discard(page)
                return ApplyResult.NEEDS_ATTENTION, f"Form validation error: {(err or 'a field was rejected')[:220]}"
            last_progress = progress
        self._discard(page)
        return ApplyResult.FAILED, "Too many steps"
