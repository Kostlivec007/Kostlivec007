"""End-to-end runs of the generator against the fake GitHub, including the privacy test."""
import contextlib
import io
import json
import re
import shutil
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

import generate_card
from tests.fake import FakeGitHub, commit

ROOT = Path(__file__).resolve().parent.parent
NOW = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)
OLD = "<svg>old card</svg>"
SECRET = "Zq9secret"   # planted in a repo name, a file name and a commit message


def repos():
    return {
        "owner/repo-a": [commit("a1", "2026-12-20T09:00:00Z"), commit("a2", "2026-12-19T22:30:00Z", parents=2),
                         commit("a3", "2026-06-01T18:00:00Z")],
        f"owner/{SECRET}-repo": [commit("s1", "2026-12-18T20:00:00Z", message=f"add {SECRET} thing")],
        "owner/repo-empty": None,
    }


FILES = {"a1": [("src/x.lua", 10), ("ui/a.css", 3)], "a3": [("web/app.svelte", 40), ("src/x.lua", 2)],
         "s1": [(f"src/{SECRET}.lua", 7)]}


class GenerateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        shutil.copy(ROOT / "card.toml", self.tmp / "card.toml")
        (self.tmp / "generated").mkdir()
        self.card = self.tmp / "generated" / "card.svg"
        self.card.write_text(OLD, encoding="utf-8")
        self.cache = self.tmp / "cache" / "commits.json"
        self.env = {"ACCESS_TOKEN": "tok", "CARD_CACHE": str(self.cache)}

    def run_gen(self, fake, env=None):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = generate_card.main(env or self.env, NOW, fake, self.tmp)
        return code, out.getvalue(), err.getvalue()

    def assert_private(self, out, err):
        texts = [out, err, self.card.read_text(encoding="utf-8")]
        if self.cache.exists():
            texts.append(self.cache.read_text(encoding="utf-8"))
        for t in texts:
            self.assertNotIn(SECRET.lower(), t.lower())

    def set_toml(self, **fields):
        text = (self.tmp / "card.toml").read_text(encoding="utf-8")
        for key, value in fields.items():
            if key.startswith("name"):
                old = re.findall(r'^name = "(.*)"$', text, re.M)[int(key[4:]) - 1]
                text = text.replace(f'name = "{old}"', f'name = "{value}"')
            else:
                text = re.sub(rf'^{key} = ".*"', f'{key} = "{value}"', text, flags=re.M)
        (self.tmp / "card.toml").write_text(text, encoding="utf-8")

    # --- success, cache
    def test_success(self):
        code, out, err = self.run_gen(FakeGitHub(repos(), FILES))
        self.assertEqual((code, err), (0, ""))
        svg = self.card.read_text(encoding="utf-8")
        self.assertIn("someone", svg)
        self.assertIn("Game &amp; backend 67%", svg)        # a1 + s1 BE, a3 FE; a2 is a merge
        self.assertIn("Lua", svg)
        self.assertIn("30 contributions since 2025", svg)
        self.assertIn("commity 4 (merge 1)", out)
        cache = json.loads(self.cache.read_text(encoding="utf-8"))
        self.assertEqual((cache["version"], cache["total_commits"]), (generate_card.CACHE_VERSION, 4))
        self.assertEqual(cache["commits"]["a3"]["side"], "FE")
        self.assert_private(out, err)

    def test_cache_reuses_details(self):
        self.run_gen(FakeGitHub(repos(), FILES))
        fake = FakeGitHub(repos(), FILES)
        self.assertEqual(self.run_gen(fake)[0], 0)
        self.assertFalse([u for u in fake.urls if re.search(r"/commits/\w+", u)])

    def test_other_cache_version_is_discarded(self):
        self.cache.parent.mkdir()
        self.cache.write_text(json.dumps({"version": 0, "total_commits": 1000, "commits": {
            "a1": {"t": "2026-12-20T09:00:00Z", "merge": False, "side": "FE", "lang": {"CSS": 1}}}}))
        fake = FakeGitHub(repos(), FILES)
        self.assertEqual(self.run_gen(fake)[0], 0)        # no drop check against the old total
        self.assertTrue([u for u in fake.urls if "/commits/a1" in u])

    def test_unreadable_cache_is_discarded(self):
        self.cache.parent.mkdir()
        self.cache.write_text("not json")
        self.assertEqual(self.run_gen(FakeGitHub(repos(), FILES))[0], 0)

    def test_malformed_cache_is_discarded(self):
        self.cache.parent.mkdir()
        v = generate_card.CACHE_VERSION
        for data in ({"version": v, "total_commits": 4, "commits": []},
                     {"version": v, "total_commits": "4", "commits": {}}):
            self.cache.write_text(json.dumps(data))
            code, _, err = self.run_gen(FakeGitHub(repos(), FILES))
            self.assertEqual((code, err), (0, ""))
            self.assertEqual(json.loads(self.cache.read_text())["total_commits"], 4)

    # --- errors keep the old card and leak nothing
    def assert_failed(self, result, text):
        code, out, err = result
        self.assertEqual(code, 1)
        self.assertIn(text, err)
        self.assertEqual(self.card.read_text(encoding="utf-8"), OLD)
        self.assertNotIn("Traceback", err)
        self.assert_private(out, err)

    def test_404_in_the_middle(self):
        # the planted repo's commit detail fails, after repo-a is done
        fake = FakeGitHub(repos(), FILES, fail=lambda k, u: 404 if k == "commit" and SECRET in u else None)
        self.assert_failed(self.run_gen(fake), "commit: HTTP 404")

    def test_401(self):
        # the planted repo's commit listing fails
        self.assert_failed(self.run_gen(FakeGitHub(repos(), FILES, fail=lambda k, u: 401 if SECRET in u else None)),
                           "token neplatný nebo vypršel")

    def test_graphql_error(self):
        body = json.dumps({"errors": [{"message": f"Could not resolve owner/{SECRET}-repo"}]}).encode()
        fake = FakeGitHub(repos(), FILES, fail=lambda k, u: (200, body) if k == "graphql" else None)
        self.assert_failed(self.run_gen(fake), "graphql: HTTP 200")

    def test_unexpected_exception_prints_only_its_type(self):
        def broken(*a):
            raise ValueError(f"owner/{SECRET}-repo")
        self.assert_failed(self.run_gen(broken), "neočekávaná výjimka ValueError")

    def test_missing_token(self):
        self.assert_failed(self.run_gen(FakeGitHub(repos(), FILES), {"CARD_CACHE": str(self.cache)}),
                           "chybí ACCESS_TOKEN")

    def test_zero_repos(self):
        self.assert_failed(self.run_gen(FakeGitHub({})), "0 repozitářů")

    def test_zero_commits(self):
        self.assert_failed(self.run_gen(FakeGitHub({"owner/repo-empty": None, "owner/repo-b": []})),
                           "0 commitů celkem")

    # --- drop guard
    def write_cache_total(self, total):
        self.cache.parent.mkdir()
        self.cache.write_text(json.dumps({"version": generate_card.CACHE_VERSION, "total_commits": total,
                                          "commits": {}}))

    def fake_with(self, n):
        shas = [f"c{i}" for i in range(n)]
        return FakeGitHub({"owner/repo-a": [commit(s, "2026-12-01T10:00:00Z") for s in shas]},
                          {s: [("src/x.lua", 5)] for s in shas})

    def test_drop_over_10_percent_fails(self):
        self.write_cache_total(10)                         # 8 < 0.9 * 10
        self.assert_failed(self.run_gen(self.fake_with(8)), "ubylo commitů")
        self.assertEqual(json.loads(self.cache.read_text())["total_commits"], 10)

    def test_drop_of_10_percent_passes(self):
        self.write_cache_total(10)                         # 9 = 0.9 * 10: exactly 10 %
        self.assertEqual(self.run_gen(self.fake_with(9))[0], 0)
        self.assertEqual(json.loads(self.cache.read_text())["total_commits"], 9)

    def test_allow_drop(self):
        self.write_cache_total(100)
        code, _, _ = self.run_gen(FakeGitHub(repos(), FILES), dict(self.env, CARD_ALLOW_DROP="1"))
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(self.cache.read_text())["total_commits"], 4)

    # --- card.toml
    def test_longest_texts_fit(self):
        self.set_toml(tagline="I'm a dreamer. Nothing is impossible, ever.", discord="_Kostlivec_007_",
                      name1="Match recorder and stats", name2="Air-combat game server")
        self.assertEqual(self.run_gen(FakeGitHub(repos(), FILES))[:2][0], 0)

    def test_too_long_project_name(self):
        self.set_toml(name2="Air-combat game server with a very long name")
        self.assert_failed(self.run_gen(FakeGitHub(repos(), FILES)), "projects[2].name")

    def test_too_long_discord(self):
        self.set_toml(discord="_Kostlivec_With_A_Much_Longer_Discord_Name_")
        self.assert_failed(self.run_gen(FakeGitHub(repos(), FILES)), "discord")

    def test_too_long_tagline(self):
        self.set_toml(tagline="I'm a dreamer. Nothing is impossible, absolutely nothing, not even this.")
        self.assert_failed(self.run_gen(FakeGitHub(repos(), FILES)), "tagline")

    def test_bad_config(self):
        text = (self.tmp / "card.toml").read_text(encoding="utf-8")
        (self.tmp / "card.toml").write_text(text.rsplit("[[projects]]", 1)[0], encoding="utf-8")
        self.assert_failed(self.run_gen(FakeGitHub(repos(), FILES)), "přesně 3")

    # --- workflow
    def test_workflow_cache_key_matches_version(self):
        yml = (ROOT / ".github" / "workflows" / "main.yml").read_text(encoding="utf-8")
        v = generate_card.CACHE_VERSION
        self.assertIn(f"key: card-v{v}-${{{{ github.run_id }}}}", yml)
        self.assertIn(f"restore-keys: card-v{v}-\n", yml)


if __name__ == "__main__":
    unittest.main()
