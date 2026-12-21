import unittest
from datetime import datetime, timedelta, timezone

from card.prague import to_prague
from card.stats import (CardError, build, classify, commit_side, last_month, mountain, peak_start,
                        top_langs)

UTC = timezone.utc
CFG = {"domain": "d", "tagline": "t", "discord": "", "projects": [{"name": "a", "what": "b"}] * 3}


def utc(*a):
    return datetime(*a, tzinfo=UTC)


class PragueTest(unittest.TestCase):
    # 2026: summer time from 29 March 01:00 UTC to 25 October 01:00 UTC
    def test_spring_switch(self):
        self.assertEqual(to_prague(utc(2026, 3, 29, 0, 59)), datetime(2026, 3, 29, 1, 59))
        self.assertEqual(to_prague(utc(2026, 3, 29, 1, 0)), datetime(2026, 3, 29, 3, 0))

    def test_autumn_switch(self):
        self.assertEqual(to_prague(utc(2026, 10, 25, 0, 59)), datetime(2026, 10, 25, 2, 59))
        self.assertEqual(to_prague(utc(2026, 10, 25, 1, 0)), datetime(2026, 10, 25, 2, 0))

    def test_other_year_and_offsets(self):
        # 2025: 30 March and 26 October
        self.assertEqual(to_prague(utc(2025, 3, 30, 0, 30)).hour, 1)
        self.assertEqual(to_prague(utc(2025, 3, 30, 1, 30)).hour, 3)
        self.assertEqual(to_prague(utc(2025, 10, 26, 0, 30)).hour, 2)
        self.assertEqual(to_prague(utc(2025, 10, 26, 1, 30)).hour, 2)
        self.assertEqual(to_prague(utc(2026, 12, 31, 23, 30)), datetime(2027, 1, 1, 0, 30))
        self.assertEqual(to_prague(utc(2026, 7, 1, 22, 0)), datetime(2026, 7, 2, 0, 0))


class PeakTest(unittest.TestCase):
    def test_window_over_midnight(self):
        self.assertEqual(peak_start({22: 5, 23: 5, 0: 5, 1: 5, 12: 9}), 22)

    def test_tie_takes_earliest_start(self):
        self.assertEqual(peak_start({2: 3, 14: 3}), 0)        # windows 0..2 and 11..14 tie -> 0
        self.assertEqual(peak_start({5: 4, 15: 4}), 2)


class ClassifyTest(unittest.TestCase):
    def test_classify(self):
        self.assertEqual(classify("src/x.lua"), "BE")
        self.assertEqual(classify("server/main.py"), "BE")
        self.assertEqual(classify("ui/app.js"), "FE")
        self.assertEqual(classify("src/App.tsx"), "FE")
        self.assertEqual(classify("web/style.css"), "FE")
        self.assertIsNone(classify("README.md"))
        self.assertIsNone(classify("node_modules/a/b.js"))
        self.assertIsNone(classify("src/x.min.js"))
        self.assertIsNone(classify("types/x.d.ts"))
        self.assertEqual(classify("types/x.ts"), "BE")

    def test_side_by_lines(self):
        self.assertEqual(commit_side([("src/x.lua", 10), ("ui/a.css", 11)]), ("FE", {"CSS": 11}))
        self.assertEqual(commit_side([("src/x.lua", 12), ("ui/a.css", 11)]), ("BE", {"Lua": 12}))

    def test_tie_goes_to_backend(self):
        self.assertEqual(commit_side([("src/x.lua", 5), ("ui/a.css", 5)])[0], "BE")

    def test_no_code_file(self):
        self.assertEqual(commit_side([("README.md", 50), ("types/x.d.ts", 9)]), (None, {}))
        self.assertEqual(commit_side([]), (None, {}))

    def test_file_over_3000_lines_skipped(self):
        self.assertEqual(commit_side([("src/x.lua", 3001), ("ui/a.css", 2)]), ("FE", {"CSS": 2}))
        self.assertEqual(commit_side([("src/x.lua", 3000)]), ("BE", {"Lua": 3000}))
        self.assertEqual(commit_side([("src/x.lua", 3001)]), (None, {}))

    def test_frontend_languages_only_frontend_extensions(self):
        side, lang = commit_side([("ui/a.lua", 40), ("ui/b.js", 30), ("ui/c.tsx", 5), ("ui/d.ts", 7)])
        self.assertEqual(side, "FE")
        self.assertEqual(lang, {"TypeScript": 5})

    def test_language_map_merges_names(self):
        side, lang = commit_side([("a/x.ts", 3), ("a/y.mjs", 2), ("a/z.cjs", 1), ("a/w.js", 4), ("a/v.luau", 1)])
        self.assertEqual((side, lang), ("BE", {"TypeScript": 3, "JavaScript": 7, "Luau": 1}))

    def test_top_langs(self):
        entries = [{"side": "BE", "lang": {"Lua": 10, "Python": 3}}, {"side": "BE", "lang": {"Luau": 4, "Go": 4}},
                   {"side": "FE", "lang": {"CSS": 99}}, {"side": None, "lang": {}}]
        self.assertEqual(top_langs(entries, "BE"), ["Lua", "Go", "Luau"])
        self.assertEqual(top_langs(entries, "FE"), ["CSS"])
        self.assertEqual(top_langs([], "FE"), [])


class MountainTest(unittest.TestCase):
    now = utc(2026, 12, 20, 12, 0)

    def test_week_bins(self):
        t = [self.now, self.now - timedelta(hours=5, minutes=59), self.now - timedelta(hours=6),
             self.now - timedelta(hours=167, minutes=59), self.now - timedelta(hours=168)]
        w = mountain(t, self.now, 28, timedelta(hours=6))
        self.assertEqual(len(w), 28)
        self.assertEqual((w[27], w[26], w[0], sum(w)), (2, 1, 1, 4))

    def test_day_bins_skip_future(self):
        t = [self.now + timedelta(minutes=1), self.now - timedelta(minutes=30), self.now - timedelta(hours=23, minutes=1)]
        d = mountain(t, self.now, 24, timedelta(hours=1))
        self.assertEqual((d[23], d[0], sum(d)), (1, 1, 2))

    def test_empty(self):
        self.assertEqual(mountain([], self.now, 24, timedelta(hours=1)), [0] * 24)

    def test_month_is_30_days_ending_yesterday(self):
        today = self.now.date()
        days = {"2026-12-20": 50, "2026-12-19": 7, "2026-11-20": 3, "2026-11-19": 99}
        m = last_month(days, today)
        self.assertEqual(len(m), 30)
        self.assertEqual((m[-1], m[0], sum(m)), (7, 3, 10))


class BuildTest(unittest.TestCase):
    now = utc(2026, 12, 20, 12, 0)

    def test_zero_commits_is_error(self):
        with self.assertRaises(CardError):
            build("someone", CFG, [], [(2026, 1)], {}, self.now)

    def test_both_sides_empty_is_error(self):
        e = [{"t": "2026-12-20T10:00:00Z", "merge": True, "side": None, "lang": {}}]
        with self.assertRaises(CardError):
            build("someone", CFG, e, [(2026, 1)], {}, self.now)

    def test_hours_weekdays_include_merges(self):
        e = [{"t": "2026-12-19T22:30:00Z", "merge": True, "side": None, "lang": {}},       # Sat 23:30 Prague
             {"t": "2026-12-20T09:00:00Z", "merge": False, "side": "FE", "lang": {"CSS": 3}}]  # Sun 10:00
        d = build("someone", CFG, e, [(2026, 5), (2025, 1)], {}, self.now)
        self.assertEqual(d["hours"], {10: 1, 23: 1})
        self.assertEqual(dict(d["weekdays"])["Sa"], 1)
        self.assertEqual(dict(d["weekdays"])["Su"], 1)
        self.assertEqual(d["stack"]["Frontend"], {"commits": 1, "top": ["CSS"]})
        self.assertEqual(d["stack"]["Game & backend"], {"commits": 0, "top": []})
        self.assertEqual(d["years"], [(2025, 1), (2026, 5)])
        self.assertEqual(sum(d["last_day"]), 2)


if __name__ == "__main__":
    unittest.main()
