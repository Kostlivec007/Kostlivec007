import unittest

from card.api import ApiError, GitHub
from tests.fake import FakeGitHub, commit


class ApiTest(unittest.TestCase):
    def test_repos_paginate_and_skip_forks(self):
        fake = FakeGitHub({f"owner/repo-{i}": [] for i in range(5)}, page_size=2)
        self.assertEqual(GitHub("tok", fake).repos(), [f"owner/repo-{i}" for i in range(5)])
        self.assertEqual(len(fake.urls), 3)

    def test_commits_paginate(self):
        items = [commit(f"c{i}", "2026-12-01T10:00:00Z") for i in range(250)]
        fake = FakeGitHub({"owner/repo-a": items})
        got = GitHub("tok", fake).commits("owner/repo-a", "someone")
        self.assertEqual([c["sha"] for c in got], [c["sha"] for c in items])
        self.assertEqual(len(fake.urls), 3)
        self.assertIn("author=someone", fake.urls[0])
        self.assertNotIn("sha=", fake.urls[0])

    def test_empty_repo_409_is_no_commits(self):
        self.assertEqual(GitHub("tok", FakeGitHub({"owner/repo-a": None})).commits("owner/repo-a", "someone"), [])

    def test_commit_files_paginate_by_300(self):
        files = [(f"src/f{i}.lua", 1) for i in range(650)]
        fake = FakeGitHub({}, files={"abc": files})
        self.assertEqual(GitHub("tok", fake).commit_files("owner/repo-a", "abc"), files)
        self.assertEqual(len(fake.urls), 3)
        fake = FakeGitHub({}, files={"abc": files[:300]})
        GitHub("tok", fake).commit_files("owner/repo-a", "abc")
        self.assertEqual(len(fake.urls), 1)                 # no Link next = last page, even when full

    def test_commit_files_stop_at_10_pages(self):
        files = [(f"src/f{i}.lua", 1) for i in range(3300)]
        fake = FakeGitHub({}, files={"abc": files})
        self.assertEqual(GitHub("tok", fake).commit_files("owner/repo-a", "abc"), files[:3000])
        self.assertEqual(len(fake.urls), 10)

    def test_errors_are_short(self):
        def gh(status, headers=None):
            return GitHub("tok", lambda *a: (status, headers or {}, b'{"message": "secret-name"}'))
        with self.assertRaises(ApiError) as e:
            gh(401).repos()
        self.assertEqual(str(e.exception), "repos: HTTP 401: token neplatný nebo vypršel")
        with self.assertRaises(ApiError) as e:
            gh(403, {"x-ratelimit-remaining": "0", "x-ratelimit-reset": "1798761600"}).commits("o/r", "x")
        self.assertEqual(str(e.exception), "commits: HTTP 403: vyčerpaný limit API, reset 2027-01-01 00:00 UTC")
        with self.assertRaises(ApiError) as e:
            gh(404).commit_files("o/r", "abc")
        self.assertEqual(str(e.exception), "commit: HTTP 404: neočekávaná odpověď")


    def test_gateway_error_retried_once(self):
        answers = [(502, {}, b""), (200, {}, b'{"login": "someone"}')]
        gh = GitHub("tok", lambda *a: answers.pop(0))
        gh.retry_pause = 0
        self.assertEqual(gh.login(), "someone")
        self.assertEqual(gh.calls, 2)
        answers = [(502, {}, b""), (502, {}, b""), (200, {}, b"{}")]
        gh = GitHub("tok", lambda *a: answers.pop(0))
        gh.retry_pause = 0
        with self.assertRaises(ApiError) as e:
            gh.login()
        self.assertEqual(str(e.exception), "repos: HTTP 502: neočekávaná odpověď")
        self.assertEqual(len(answers), 1)                  # no second retry

    def test_graphql_errors(self):
        body = b'{"data": null, "errors": [{"message": "Could not resolve secret-name"}]}'
        with self.assertRaises(ApiError) as e:
            GitHub("tok", lambda *a: (200, {}, body)).graphql("{ viewer { login } }")
        self.assertEqual(str(e.exception), "graphql: HTTP 200: dotaz vrátil chybu")

    def test_graphql_rate_limit(self):
        body = b'{"errors": [{"type": "RATE_LIMITED", "message": "API rate limit exceeded for secret-name"}]}'
        h = {"x-ratelimit-remaining": "0", "x-ratelimit-reset": "1798761600"}
        with self.assertRaises(ApiError) as e:
            GitHub("tok", lambda *a: (200, h, body)).graphql("{ viewer { login } }")
        self.assertEqual(str(e.exception), "graphql: HTTP 200: vyčerpaný limit API, reset 2027-01-01 00:00 UTC")


if __name__ == "__main__":
    unittest.main()
