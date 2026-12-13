import random
import re
from dataclasses import dataclass, field

from .. import config, safety


@dataclass
class JobCard:
    external_id: str
    url: str
    title: str = ""
    company: str = ""
    location: str = ""
    snippet: str = ""
    easy_apply: bool = True
    extra: dict = field(default_factory=dict)


# Text of the job description only - not "similar jobs" sidebars, which list other jobs' experience.
DESCRIPTION_JS = r"""() => {
  const sels = ['#job-details', '.jobs-description', '#jobDescriptionText', "[class*='job-desc' i]", "[class*='jobdesc' i]",
    "[class*='jd-header' i]", "[class*='description' i]", "[id*='description' i]", "[class*='jd-' i]", 'article', 'main', '[role=main]'];
  const parts = [];
  // pages with scrambled class names (LinkedIn 2026): the box under an "About the job" / "Job description" heading
  const h = [...document.querySelectorAll('h1, h2, h3')].find(h => /^(about the job|job description|description)$/i.test(h.innerText.trim()));
  const box = h && (h.closest('section, article, [componentkey]') || h.parentElement);
  if (box && box.innerText.length > 80) parts.push(box.innerText);
  for (const s of (parts.length ? [] : sels)) {
    const els = [...document.querySelectorAll(s)].filter(e => (e.innerText || '').trim().length > 40)
      .filter(e => !e.closest("[class*='similar' i], [class*='recommend' i], [class*='also-viewed' i], aside"));
    if (els.length) { parts.push(els.sort((a, b) => b.innerText.length - a.innerText.length)[0].innerText); if (parts.join(' ').length > 400) break; }
  }
  // headers often show "2-5 Yrs" next to the title
  const head = document.querySelector("[class*='exp' i]:not([class*='expand' i]):not([class*='export' i]):not([class*='expir' i])");
  if (head && head.innerText.length < 40 && !head.closest("[class*='similar' i], aside")) parts.unshift(head.innerText);
  return (parts.join('\n') || document.body.innerText).slice(0, 30000);
}"""


class ApplyResult:
    APPLIED = "applied"
    DRY_RUN = "dry_run_ok"           # form filled, not submitted (dry-run mode)
    EXTERNAL = "external"            # site sends you to company page - skipped
    NEEDS_ATTENTION = "needs_attention"
    ALREADY = "already_applied"
    FAILED = "failed"
    TOO_SENIOR = "skipped"           # job asks for more experience than your limit


class Site:
    name = "base"
    label = "Base"
    home_url = ""
    login_url = ""
    group = "boards"              # dashboard grouping: linkedin|naukri|indeed|wellfound|boards|ats
    kind = "board"                # "board" (you log in) or "ats" (company career pages, no login)
    requires_login = True
    pause_on_checkpoint = True    # protect the account: pause the whole site on any CAPTCHA
    region = "India"
    beta = False                  # selectors verified only on logged-out pages so far
    note = ""
    blocked = ""   # reason this site is turned off (shown in the UI; never searched, applied to or connected)

    # ---------- override these ----------
    def is_logged_in(self, page) -> bool:
        raise NotImplementedError

    def search(self, page, keyword: str, location: str, limit: int) -> list[JobCard]:
        raise NotImplementedError

    def apply(self, page, job: dict, dry_run: bool) -> tuple[str, str]:
        """Returns (ApplyResult, message)."""
        raise NotImplementedError

    def meta(self) -> dict:
        return {"name": self.name, "label": self.label, "group": self.group, "kind": self.kind,
                "requires_login": self.requires_login, "region": self.region, "beta": self.beta,
                "note": self.note, "login_url": self.login_url, "blocked": self.blocked}

    def experience_gate(self, page) -> tuple[str, str] | None:
        """Read the job page before applying; returns a skip result if it asks for too much experience."""
        from .. import experience
        try:
            text = page.evaluate(DESCRIPTION_JS)
        except Exception:
            return None
        why, req = experience.gate_text(text)
        if why:
            return ApplyResult.TOO_SENIOR, f"Experience check: {why}"
        if req is None and config.preferences().get("skip_unknown_experience"):
            return ApplyResult.TOO_SENIOR, "Experience check: posting doesn't state required experience"
        return None

    # ---------- human-like helpers ----------
    def check(self, page):
        safety.check_page(page, self.name, pause=self.pause_on_checkpoint)

    def goto(self, page, url: str):
        page.goto(url, wait_until="domcontentloaded", timeout=45000)
        safety.sleep(random.uniform(2.0, 4.0))
        self.check(page)

    def click(self, page, locator):
        locator.scroll_into_view_if_needed(timeout=5000)
        safety.sleep(random.uniform(0.3, 0.9))
        locator.hover(timeout=5000)
        safety.sleep(random.uniform(0.2, 0.6))
        locator.click(timeout=10000)
        safety.pause_action()
        self.check(page)

    def browse_scroll(self, page, times: int = 3):
        for _ in range(times):
            page.mouse.wheel(0, random.randint(300, 900))
            safety.sleep(random.uniform(0.8, 2.0))

    @staticmethod
    def text(loc, timeout=1500) -> str:
        try:
            if loc.count() == 0:
                return ""
            return re.sub(r"\s+", " ", loc.first.inner_text(timeout=timeout)).strip()
        except Exception:
            return ""


GENERIC_WORDS = {"developer", "engineer", "senior", "junior", "lead", "the", "and", "for", "with", "sr", "jr",
                 "staff", "principal", "associate", "intern", "remote", "manager"}

CITY_ALIASES = {
    "bengaluru": ["bengaluru", "bangalore"], "bangalore": ["bengaluru", "bangalore"],
    "gurugram": ["gurugram", "gurgaon"], "gurgaon": ["gurugram", "gurgaon"],
    "mumbai": ["mumbai", "bombay"], "chennai": ["chennai", "madras"],
    "new delhi": ["delhi", "new delhi", "ncr"], "delhi": ["delhi", "new delhi", "ncr"],
    "noida": ["noida", "ncr"], "pune": ["pune"], "hyderabad": ["hyderabad", "secunderabad"],
}


def _has_word(text: str, word: str) -> bool:
    """Whole-word match, so 'ui' doesn't match 'recruiter' and 'sde' doesn't match 'inside'."""
    return re.search(rf"(?<![a-z0-9]){re.escape(word)}(?![a-z0-9])", text) is not None


def title_matches(title: str, keywords: list[str]) -> bool:
    """Does a job title match any of the user's keywords? Used where the site can't search for us (ATS)."""
    t = re.sub(r"front[\s-]+end", "frontend", re.sub(r"full[\s-]+stack", "fullstack", title.lower()))
    for kw in keywords:
        k = re.sub(r"front[\s-]+end", "frontend", re.sub(r"full[\s-]+stack", "fullstack", kw.lower()))
        words = [w for w in re.split(r"[^a-z0-9.+#]+", k) if len(w) > 1]
        specific = [w for w in words if w not in GENERIC_WORDS]
        if specific and all(_has_word(t, w) for w in specific):
            return True
        if not specific and _has_word(t, k.strip()):
            return True
    return False


# A remote job only counts if it's open to India (or worldwide), not "Remote - US"
REMOTE_OK = re.compile(r"india|anywhere|everywhere|worldwide|global|apac|asia", re.I)


def location_matches(location: str, wanted: list[str], is_remote: bool = False) -> bool:
    if not wanted:
        return True
    loc = (location or "").lower()
    for w in wanted:
        w = w.lower().strip()
        if w == "remote":
            if is_remote or "remote" in loc:
                rest = re.sub(r"remote|hybrid|[^a-z]+", " ", loc).strip()
                if not rest or REMOTE_OK.search(loc):
                    return True
            continue
        if any(_has_word(loc, a) for a in CITY_ALIASES.get(w, [w])):
            return True
    return False


def score_job(card: JobCard) -> tuple[int, str | None]:
    """Simple keyword scoring. Returns (score, skip_reason)."""
    prefs = config.preferences()
    hay = f"{card.title} {card.snippet}".lower()
    title = card.title.lower()
    for t in prefs.get("exclude_terms", []):
        if t and _has_word(title, t.lower().strip()):   # whole words: 'IV' must not hit 'Executive'
            return 0, f"excluded term '{t}'"
    for c in prefs.get("blocked_companies", []):
        if c and c.lower() in card.company.lower():
            return 0, f"blocked company '{c}'"
    score = 50
    for kw in prefs.get("keywords", []):
        words = [w for w in re.split(r"\W+", kw.lower()) if len(w) > 2]
        score += sum(8 for w in words if w in title)
    for t in prefs.get("include_terms", []):
        if t and t.lower() in hay:
            score += 6
    if prefs.get("remote_only") and "remote" not in f"{hay} {card.location.lower()}":
        return 0, "not remote"
    return min(score, 100), None
