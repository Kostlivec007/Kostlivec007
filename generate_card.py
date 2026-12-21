#!/usr/bin/env python3
"""Daily stats card: fetch from GitHub, compute, render, check overlaps, write generated/card.svg.
Logs are public: only totals are printed, and every failure prints just the call kind, HTTP status
and a short message."""
import json
import os
import sys
import tomllib
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))  # python -I does not put the script folder on sys.path

from card.api import ApiError, GitHub, urllib_transport  # noqa: E402
from card.check import check  # noqa: E402
from card.render import pct, render  # noqa: E402
from card.stats import BE, FE, CardError, build, commit_side, peak_start  # noqa: E402

CACHE_VERSION = 1  # bump when the classification rules change; the workflow cache key uses it too


def load_config(path):
    try:
        with open(path, "rb") as f:
            cfg = tomllib.load(f)
    except (OSError, tomllib.TOMLDecodeError):
        raise CardError("card.toml chybí nebo má chybnou syntaxi") from None
    for key in ("domain", "tagline", "discord"):
        if not isinstance(cfg.get(key), str):
            raise CardError(f"card.toml: chybí text {key}")
    projects = cfg.get("projects")
    if (not isinstance(projects, list) or len(projects) != 3
            or not all(isinstance(p, dict) and isinstance(p.get("name"), str) and isinstance(p.get("what"), str)
                       for p in projects)):
        raise CardError("card.toml: potřeba přesně 3 [[projects]] s name a what")
    return cfg


def load_cache(path):
    """-> (commits by sha, previous total); unreadable, malformed or another version = empty, no previous total."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if (isinstance(data, dict) and data.get("version") == CACHE_VERSION
                and isinstance(data.get("commits"), dict) and isinstance(data.get("total_commits"), int)):
            return data["commits"], data["total_commits"]
    except (OSError, ValueError):
        pass
    return {}, None


def write_atomic(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    os.replace(tmp, path)


def fetch_commits(gh, cached):
    """-> (login, number of repos, {sha: {t, merge, side, lang}}) for all own commits; details from cache."""
    login = gh.login()
    repos = gh.repos()
    if not repos:
        raise CardError("0 repozitářů")
    entries = {}
    for repo in repos:
        for c in gh.commits(repo, login):
            sha = c["sha"]
            if sha in entries:
                continue
            entry = cached.get(sha)
            if entry is None:
                merge = len(c["parents"]) > 1
                side, lang = (None, {}) if merge else commit_side(gh.commit_files(repo, sha))
                entry = {"t": c["commit"]["author"]["date"], "merge": merge, "side": side, "lang": lang}
            entries[sha] = entry
    return login, len(repos), entries


def contributions(gh, now):
    """-> ([(year, total)] for every contribution year, {date: contributions} around the last 30 days)."""
    today = now.date()
    cc = gh.graphql(
        f'{{ viewer {{ contributionsCollection(from: "{today - timedelta(days=30)}T00:00:00Z", '
        f'to: "{today}T00:00:00Z") {{ contributionYears contributionCalendar {{ weeks {{ '
        f'contributionDays {{ date contributionCount }} }} }} }} }} }}')["viewer"]["contributionsCollection"]
    days = {d["date"]: d["contributionCount"]
            for w in cc["contributionCalendar"]["weeks"] for d in w["contributionDays"]}
    years = cc["contributionYears"]
    if not years:
        return [], days
    v = gh.graphql("{ viewer { " + " ".join(
        f'y{y}: contributionsCollection(from: "{y}-01-01T00:00:00Z", to: "{y + 1}-01-01T00:00:00Z") '
        f'{{ contributionCalendar {{ totalContributions }} }}' for y in years) + " } }")["viewer"]
    return [(y, v[f"y{y}"]["contributionCalendar"]["totalContributions"]) for y in years], days


def overlap_message(cfg, problems):
    fields = [("domain", cfg["domain"]), ("tagline", cfg["tagline"]), ("discord", cfg["discord"])]
    fields += [(f"projects[{i}].{k}", p[k]) for i, p in enumerate(cfg["projects"], 1) for k in ("name", "what")]
    hit = sorted({name for _, texts in problems for s in texts for name, value in fields if value and value in s})
    return f"moc dlouhé pole v card.toml: {', '.join(hit)}" if hit else "překryv v kartě"


def summary(d, repos, entries, calls):
    hours = d["hours"]
    total = sum(hours.values())
    s = peak_start(hours)
    window = sum(hours.get((s + i) % 24, 0) for i in range(4))
    wk = dict(d["weekdays"])
    be, fe = d["stack"][BE]["commits"], d["stack"][FE]["commits"]
    ysum = sum(v for _, v in d["years"])
    print(f"repozitáře {repos}, commity {total} (merge {sum(e['merge'] for e in entries.values())}), "
          f"dotazy API {calls}")
    print(f"okno {s}–{(s + 4) % 24} h: {pct(window, total)} %, víkendy {pct(wk['Sa'] + wk['Su'], total)} %")
    print(f"BE/FE {be}/{fe} commitů = {pct(be, be + fe)}/{pct(fe, be + fe)} %; "
          f"jazyky BE {', '.join(d['stack'][BE]['top'])}; FE {', '.join(d['stack'][FE]['top'])}")
    print(f"contributions {ysum:,} od {d['years'][0][0]}: " + ", ".join(f"{y} {v}" for y, v in d["years"]))


def run(env, now, transport, root):
    token = env.get("ACCESS_TOKEN")
    if not token:
        raise CardError("chybí ACCESS_TOKEN")
    cfg = load_config(root / "card.toml")
    cache_path = Path(env.get("CARD_CACHE") or Path.home() / ".cache" / "card" / "commits.json")
    cached, prev_total = load_cache(cache_path)
    gh = GitHub(token, transport)
    login, repos, entries = fetch_commits(gh, cached)
    total = len(entries)
    if not total:
        raise CardError("0 commitů celkem")
    if prev_total and total < 0.9 * prev_total and env.get("CARD_ALLOW_DROP") != "1":
        raise CardError(f"ubylo commitů ({prev_total} → {total}) – zkontroluj přístup tokenu; "
                        "oprávněný pokles: ruční spuštění s allow_drop")
    write_atomic(cache_path, json.dumps({"version": CACHE_VERSION, "total_commits": total, "commits": entries}))
    years, days = contributions(gh, now)
    d = build(login, cfg, list(entries.values()), years, days, now)
    svg = render(d)
    problems = check(svg)
    if problems:
        raise CardError(overlap_message(cfg, problems))
    write_atomic(root / "generated" / "card.svg", svg)
    summary(d, repos, entries, gh.calls)


def main(env=os.environ, now=None, transport=urllib_transport, root=ROOT):
    try:
        run(env, now or datetime.now(timezone.utc), transport, root)
    except (ApiError, CardError) as e:
        print(f"chyba: {e}", file=sys.stderr)
        return 1
    except Exception as e:  # never print the message or traceback: they may carry names
        print(f"chyba: neočekávaná výjimka {type(e).__name__}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")  # Czech messages on a Windows console
    sys.exit(main())
