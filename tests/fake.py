"""Fake GitHub for tests. All names are invented."""
import json
import re
import urllib.parse

API = "https://api.github.com"


def commit(sha, date, parents=1, message="fix"):
    return {"sha": sha, "commit": {"author": {"date": date}, "message": message},
            "parents": [{"sha": f"p{i}"} for i in range(parents)]}


class FakeGitHub:
    """repos = {"owner/repo-a": [commit dicts] or None for an empty repo (409)};
    files = {sha: [(path, changes)]}; years = {year: total}; days = {"YYYY-MM-DD": count}.
    page_size splits list endpoints into Link-header pages (commit files: 300 per page);
    fail(kind, url) may return an error status."""

    def __init__(self, repos, files=None, years=None, days=None, page_size=100, fail=None, login="someone"):
        self.repos, self.files, self.login = repos, files or {}, login
        self.years = {2025: 10, 2026: 20} if years is None else years
        self.days, self.page_size, self.fail = days or {}, page_size, fail
        self.urls = []

    def page(self, url, items):
        q = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
        n = int(q.get("page", ["1"])[0])
        chunk = items[(n - 1) * self.page_size:n * self.page_size]
        headers = {}
        if n * self.page_size < len(items):
            base = re.sub(r"&page=\d+", "", url)
            headers["link"] = f'<{base}&page={n + 1}>; rel="next", <{base}&page=99>; rel="last"'
        return 200, headers, json.dumps(chunk).encode()

    def __call__(self, method, url, headers, body):
        self.urls.append(url)
        path = urllib.parse.urlsplit(url).path
        kind = ("graphql" if path == "/graphql" else "repos" if path.startswith("/user")
                else "commit" if re.fullmatch(r"/repos/[^/]+/[^/]+/commits/\w+", path) else "commits")
        failure = self.fail(kind, url) if self.fail else None
        if failure:
            status, data = failure if isinstance(failure, tuple) else (failure, b'{"message": "error"}')
            return status, {}, data
        if path == "/user":
            return 200, {}, json.dumps({"login": self.login}).encode()
        if path == "/user/repos":
            return self.page(url, [{"full_name": r, "fork": False} for r in self.repos]
                             + [{"full_name": "owner/forked", "fork": True}])
        if kind == "commits":
            items = self.repos[path.split("/", 2)[2].rsplit("/commits", 1)[0]]
            if items is None:
                return 409, {}, b'{"message": "Git Repository is empty."}'
            return self.page(url, items)
        if kind == "commit":
            sha = path.rsplit("/", 1)[1]
            n = int(urllib.parse.parse_qs(urllib.parse.urlsplit(url).query).get("page", ["1"])[0])
            all_files = self.files.get(sha, [])
            files = all_files[(n - 1) * 300:n * 300]
            headers = {"link": f'<{API}{path}?page={n + 1}>; rel="next"'} if n * 300 < len(all_files) else {}
            return 200, headers, json.dumps({"sha": sha, "files": [{"filename": f, "changes": c} for f, c in files]}).encode()
        query = json.loads(body)["query"]
        if "contributionYears" in query:
            days = [{"date": d, "contributionCount": c} for d, c in sorted(self.days.items())]
            cc = {"contributionYears": sorted(self.years, reverse=True),
                  "contributionCalendar": {"weeks": [{"contributionDays": days}]}}
            return 200, {}, json.dumps({"data": {"viewer": {"contributionsCollection": cc}}}).encode()
        out = {f"y{y}": {"contributionCalendar": {"totalContributions": self.years[int(y)]}}
               for y in re.findall(r"y(\d{4}):", query)}
        return 200, {}, json.dumps({"data": {"viewer": out}}).encode()
