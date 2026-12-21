"""Golden test against the approved mockup, plus year bars and empty mountains."""
import copy
import re
import unittest
from pathlib import Path

from card.check import check
from card.render import render

GOLDEN = Path(__file__).parent / "golden" / "karta.svg"

# DATA from the approved mockup (navrh/render_card.py); the domain was hard-coded there
DATA = {
    "login": "Kostlivec007",
    "domain": "builds game systems, tools and web apps",
    "tagline": "I'm a dreamer. Nothing is impossible.",
    "hours": {0: 54, 1: 23, 2: 6, 5: 1, 8: 3, 9: 15, 10: 10, 11: 50, 12: 50, 13: 44, 14: 32, 15: 35,
              16: 55, 17: 71, 18: 79, 19: 60, 20: 72, 21: 74, 22: 92, 23: 120},
    "weekdays": [("Mo", 123), ("Tu", 109), ("We", 92), ("Th", 91), ("Fr", 103), ("Sa", 186), ("Su", 242)],
    "discord": "_Kostlivec_",
    # own non-merge commits; each goes to the side where it changed more code
    "stack": {"Game & backend": {"commits": 634, "top": ["Lua", "Luau", "Python"]},
              "Frontend": {"commits": 82, "top": ["TypeScript", "CSS", "Svelte"]}},
    "projects": [("Match recorder", "match reports, player stats, PDF exports"),
                 ("Air-combat game server", "jets, missiles, leaderboards"),
                 ("Server scripts", "player systems, company economy, vehicle impound")],
    # mountains, oldest -> newest: contributions per day (30 days), commits per 6 h (7 days), commits per hour (24 h)
    "last_month": [0, 0, 5, 0, 4, 4, 2, 14, 2, 0, 2, 0, 1, 4, 1, 0, 6, 2, 0, 1, 7, 3, 9, 4, 0, 1, 0, 1, 14, 28],
    "last_week": [0, 0, 0, 2, 0, 0, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0, 0, 2, 3, 5, 0, 4, 0, 0, 18],
    "last_day": [2, 1, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 3, 6, 8, 1],
    "years": [(2021, 202), (2022, 44), (2023, 364), (2024, 161), (2025, 625), (2026, 648)],
}


def year_bar_x(svg):
    return [int(x) for x in re.findall(r'<rect x="(\d+)" y="[\d.]+" width="50" height="[\d.]+" rx="4"', svg)]


def with_years(years):
    d = copy.deepcopy(DATA)
    d["years"] = years
    return d


class RenderTest(unittest.TestCase):
    def test_golden(self):
        # the mockup wrote CRLF in Windows text mode and git may check out CRLF: compare with LF endings
        self.assertEqual(render(DATA).encode("utf-8"), GOLDEN.read_bytes().replace(b"\r\n", b"\n"))

    def test_golden_passes_check(self):
        self.assertEqual(check(render(DATA)), [])

    def test_seven_years_start_in_first_column(self):
        svg = render(with_years([(2021 + i, 100 * i) for i in range(7)]))
        self.assertEqual(check(svg), [])
        self.assertEqual(year_bar_x(svg)[0], 410)           # first bar at the grid's first column X
        self.assertIn(">2027</text>", svg)
        self.assertIn("2,100 contributions since 2021", svg)

    def test_eight_years_show_last_seven_and_total_all(self):
        years = [(2020 + i, 10000 + i) for i in range(8)]
        svg = render(with_years(years))
        self.assertEqual(check(svg), [])
        self.assertNotIn(">2020</text>", svg)
        self.assertIn(">2021</text>", svg)
        self.assertIn(">2027</text>", svg)
        self.assertIn(f"{sum(v for _, v in years):,} contributions since 2020", svg)
        self.assertIn("2027 to date", svg)

    def test_few_years_keep_mockup_position(self):
        svg = render(with_years([(2025, 5), (2026, 9)]))
        self.assertEqual(check(svg), [])
        self.assertEqual(year_bar_x(svg), [476, 542])       # X + BW + GAP, as in the mockup

    def test_seven_zero_years(self):
        svg = render(with_years([(2020 + i, 0) for i in range(7)]))
        self.assertEqual(check(svg), [])
        self.assertIn("0 contributions since 2020", svg)

    def test_empty_mountains_and_empty_side(self):
        d = copy.deepcopy(DATA)
        d["last_month"], d["last_week"], d["last_day"] = [0] * 30, [0] * 28, [0] * 24
        d["stack"]["Frontend"] = {"commits": 0, "top": []}
        svg = render(d)
        self.assertEqual(check(svg), [])
        self.assertIn("Frontend 0%", svg)


if __name__ == "__main__":
    unittest.main()
