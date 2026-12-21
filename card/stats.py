"""Pure computations: file classification, commit sides, languages, dial, mountains, years."""
from collections import Counter
from datetime import datetime, timedelta

from card.prague import to_prague

# classification from the approved mockup (befe.py), with the .d.ts fix
CODE = {"lua", "luau", "py", "js", "mjs", "cjs", "ts", "tsx", "jsx", "vue", "svelte", "html", "css", "scss",
        "less", "cs", "sql", "go", "rs", "sh", "ps1"}
FE_EXT = {"html", "css", "scss", "less", "vue", "svelte", "tsx", "jsx"}
FE_DIRS = {"ui", "web", "html", "nui", "frontend", "front", "client-ui", "public"}
SKIP_DIRS = {"node_modules", "vendor", "dist", "build", "libs", "lib", ".github", "fontawesome", "stream"}
LANG = {"lua": "Lua", "luau": "Luau", "py": "Python", "js": "JavaScript", "mjs": "JavaScript", "cjs": "JavaScript",
        "jsx": "JavaScript", "ts": "TypeScript", "tsx": "TypeScript", "vue": "Vue", "svelte": "Svelte",
        "html": "HTML", "css": "CSS", "scss": "SCSS", "less": "Less", "cs": "C#", "sql": "SQL", "go": "Go",
        "rs": "Rust", "sh": "Shell", "ps1": "PowerShell"}
MAX_LINES = 3000      # a file with more changed lines is skipped
BE, FE = "Game & backend", "Frontend"
WEEKDAYS = ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"]


class CardError(Exception):
    """Run failure with a message that is safe for public logs."""


def ext_of(path):
    name = path.lower().rsplit("/", 1)[-1]
    return name.rsplit(".", 1)[-1] if "." in name else ""


def classify(path):
    parts = path.lower().split("/")
    name = parts[-1]
    ext = name.rsplit(".", 1)[-1] if "." in name else ""
    if ext not in CODE or ".min." in name or name.endswith(".d.ts"):
        return None
    if any(p in SKIP_DIRS for p in parts[:-1]):
        return None
    if ext in FE_EXT or any(p in FE_DIRS for p in parts[:-1]):
        return "FE"
    return "BE"


def commit_side(files):
    """files = [(path, changed lines)] of one non-merge commit -> (side "BE"/"FE"/None, {language: lines}).
    The side with more changed code lines wins, a tie goes to BE, no code file -> None.
    Languages count the winning side's files; the frontend list counts only frontend extensions."""
    lines, langs, code = {"BE": 0, "FE": 0}, {"BE": Counter(), "FE": Counter()}, False
    for path, n in files:
        side = classify(path)
        if side is None or n > MAX_LINES:
            continue
        code = True
        lines[side] += n
        ext = ext_of(path)
        if side == "BE" or ext in FE_EXT:
            langs[side][LANG[ext]] += n
    if not code:
        return None, {}
    side = "BE" if lines["BE"] >= lines["FE"] else "FE"
    return side, dict(langs[side])


def top_langs(entries, side):
    total = Counter()
    for e in entries:
        if e["side"] == side:
            total.update(e["lang"])
    return [name for name, _ in sorted(total.items(), key=lambda kv: (-kv[1], kv[0]))[:3]]


def peak_start(hours, span=4):
    """Start of the strongest circular window; a tie goes to the earliest start from 0:00."""
    return max(range(24), key=lambda s: sum(hours.get((s + i) % 24, 0) for i in range(span)))


def mountain(times, now, bins, size):
    """Counts per bin of `size`, aligned to the run time, newest bin last; future times are skipped."""
    out = [0] * bins
    for t in times:
        if t > now:
            continue
        k = (now - t) // size
        if k < bins:
            out[bins - 1 - k] += 1
    return out


def last_month(days, today):
    """days = {"YYYY-MM-DD": contributions} -> the 30 full days ending yesterday, missing = 0."""
    return [days.get((today - timedelta(days=k)).isoformat(), 0) for k in range(30, 0, -1)]


def parse_time(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def build(login, cfg, entries, years, month_days, now):
    """Card data for render(). entries = cache entries {t, merge, side, lang} of all own commits."""
    if not entries:
        raise CardError("0 commitů celkem")
    times = [parse_time(e["t"]) for e in entries]
    local = [to_prague(t) for t in times]
    hours = Counter(t.hour for t in local)
    days = Counter(t.weekday() for t in local)
    sides = {s: sum(1 for e in entries if e["side"] == s) for s in ("BE", "FE")}
    if not sides["BE"] and not sides["FE"]:
        raise CardError("žádný commit s kódem (BE i FE prázdné)")
    if not years:
        raise CardError("GraphQL nevrátil žádný rok contributions")
    return {
        "login": login,
        "domain": cfg["domain"],
        "tagline": cfg["tagline"],
        "discord": cfg["discord"],
        "hours": dict(sorted(hours.items())),
        "weekdays": [(name, days[i]) for i, name in enumerate(WEEKDAYS)],
        "stack": {BE: {"commits": sides["BE"], "top": top_langs(entries, "BE")},
                  FE: {"commits": sides["FE"], "top": top_langs(entries, "FE")}},
        "projects": [(p["name"], p["what"]) for p in cfg["projects"]],
        "last_month": last_month(month_days, now.date()),
        "last_week": mountain(times, now, 28, timedelta(hours=6)),
        "last_day": mountain(times, now, 24, timedelta(hours=1)),
        "years": sorted(years),
    }
