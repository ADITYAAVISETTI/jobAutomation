"""Back up / restore your settings and answer bank (not jobs or applications).

    python settings_backup.py backup    -> writes data/SETTINGS_BACKUP.md
    python settings_backup.py restore   -> loads data/SETTINGS_BACKUP.md back into the app
    python settings_backup.py restore other.md

The backup holds your personal details, so it lives in data/ (never pushed to GitHub).
Run from the backend folder: ..\\.venv\\Scripts\\python settings_backup.py backup
"""
import json
import re
import sys
from datetime import datetime
from pathlib import Path

from app import db

BACKUP = Path(__file__).resolve().parent.parent / "data" / "SETTINGS_BACKUP.md"
KEYS = ("profile", "preferences", "safety")


def _cell(v) -> str:
    if isinstance(v, list):
        v = ", ".join(str(x) for x in v)
    elif isinstance(v, dict):
        v = json.dumps(v, ensure_ascii=False)
    return str(v).replace("|", "\\|").replace("\n", " ")


def _table(d: dict) -> list[str]:
    out = ["| Setting | Value |", "|---|---|"]
    out += [f"| {k} | {_cell(v)} |" for k, v in d.items() if k != "ats_companies"]
    return out


def backup(path: Path = BACKUP):
    db.init()
    data = {k: db.get_setting(k, {}) or {} for k in KEYS}
    answers = [dict(r) for r in db.query(
        "SELECT question, answer, site FROM questions WHERE answer IS NOT NULL AND answer != '' ORDER BY id")]
    data["answers"] = answers
    ats = (data["preferences"].get("ats_companies") or {})
    L = [f"# Job Auto-Apply: settings backup", "",
         f"Saved {datetime.now():%Y-%m-%d %H:%M}. Contains your settings and answer bank, not jobs or applications.",
         "", "**Private:** has your phone, email and salary. Keep it off GitHub (the `data/` folder is ignored).", "",
         "## How to restore", "",
         "From the `backend` folder, with the app stopped:", "",
         "```", "..\\.venv\\Scripts\\python settings_backup.py restore", "```", "",
         "Or type the values below into the app's Settings and Answer bank pages by hand.", "",
         "Not included (redo by hand): your resume file (upload again in Settings), and site logins "
         "(Accounts page, press Connect for each site).", "",
         "## Profile", "", *_table(data["profile"]), "",
         "## Job preferences", "", *_table(data["preferences"]), "",
         "## Company career pages", ""]
    for kind, names in ats.items():
        L.append(f"**{kind}** ({len(names)}): {', '.join(names) if names else 'none'}")
        L.append("")
    L += ["## Safety and speed", "", *_table(data["safety"]), "",
          f"## Answer bank ({len(answers)} answers)", "", "| Question | Answer | Site |", "|---|---|---|"]
    L += [f"| {_cell(a['question'])} | {_cell(a['answer'])} | {_cell(a['site'] or '')} |" for a in answers]
    L += ["", "## Restore data", "", "Used by `settings_backup.py restore`. Don't edit unless you know JSON.", "",
          "```json", json.dumps(data, indent=2, ensure_ascii=False), "```", ""]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(L), encoding="utf-8")
    print(f"Backed up {len(answers)} answers and {sum(len(v) for v in ats.values())} companies to {path}")


def restore(path: Path = BACKUP):
    text = path.read_text(encoding="utf-8")
    m = re.search(r"## Restore data.*?```json\s*(\{.*\})\s*```", text, re.S)
    if not m:
        sys.exit(f"No restore data found in {path}")
    data = json.loads(m.group(1))
    db.init()
    for k in KEYS:
        if data.get(k):
            db.set_setting(k, data[k])
    for a in data.get("answers", []):
        q = a["question"].strip()
        if not db.one("SELECT id FROM questions WHERE question=?", (q,)):
            db.execute("INSERT INTO questions(question, site, last_seen) VALUES(?,?,?)", (q, a.get("site"), db.now()))
        db.execute("UPDATE questions SET answer=? WHERE question=?", (a["answer"], q))
    print(f"Restored {', '.join(k for k in KEYS if data.get(k))} and {len(data.get('answers', []))} answers")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "backup"
    target = Path(sys.argv[2]) if len(sys.argv) > 2 else BACKUP
    {"backup": backup, "restore": restore}.get(cmd, lambda p: sys.exit(__doc__))(target)
