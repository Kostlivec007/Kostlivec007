"""GitHub API calls, sequential; one retry on a 502/503/504, none on limits. The transport is injectable.
Tests fake GitHub through it. Errors carry only the call kind, the HTTP status and a short message: never a URL or a response body."""
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

API = "https://api.github.com"


class ApiError(Exception):
    def __init__(self, kind, status, message):
        super().__init__(f"{kind}: HTTP {status}: {message}")


def limit_error(kind, status, h):
    reset = datetime.fromtimestamp(int(h.get("x-ratelimit-reset", 0)), timezone.utc)
    return ApiError(kind, status, f"vyčerpaný limit API, reset {reset:%Y-%m-%d %H:%M} UTC")


def urllib_transport(method, url, headers, body):
    """-> (status, headers with lowercase names, body bytes); HTTP errors are returned, not raised."""
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, {k.lower(): v for k, v in r.headers.items()}, r.read()
    except urllib.error.HTTPError as e:
        return e.code, {k.lower(): v for k, v in e.headers.items()}, b""


def next_link(headers):
    m = re.search(r'<([^>]+)>;\s*rel="next"', headers.get("link", ""))
    return m.group(1) if m else None


class GitHub:
    def __init__(self, token, transport=urllib_transport):
        self.token, self.transport, self.calls = token, transport, 0
        self.retry_pause = 5

    def request(self, kind, url, body=None, ok=(200,)):
        self.calls += 1
        headers = {"Authorization": f"Bearer {self.token}", "Accept": "application/vnd.github+json",
                   "User-Agent": "stats-card", "X-GitHub-Api-Version": "2022-11-28"}
        if body is not None:
            body = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        status, h, data = self.transport("POST" if body else "GET", url, headers, body)
        if status in (502, 503, 504):  # GitHub's transient gateway errors: one retry, never a loop
            time.sleep(self.retry_pause)
            self.calls += 1
            status, h, data = self.transport("POST" if body else "GET", url, headers, body)
        if status in ok:
            return status, h, json.loads(data) if status == 200 else None
        if status == 401:
            raise ApiError(kind, status, "token neplatný nebo vypršel")
        if status in (403, 429) and h.get("x-ratelimit-remaining") == "0":
            raise limit_error(kind, status, h)
        raise ApiError(kind, status, "neočekávaná odpověď")

    def pages(self, kind, url, ok=(200,)):
        """All items of a list endpoint, following the Link header; a non-200 ok status = no items."""
        items = []
        while url:
            status, h, data = self.request(kind, url, ok=ok)
            if status != 200:
                return items
            items += data
            url = next_link(h)
        return items

    def login(self):
        return self.request("repos", f"{API}/user")[2]["login"]

    def repos(self):
        url = f"{API}/user/repos?affiliation=owner,collaborator,organization_member&per_page=100"
        return [r["full_name"] for r in self.pages("repos", url) if not r["fork"]]

    def commits(self, repo, login):
        """Own commits on the default branch; 409 = empty repository = no commits."""
        url = f"{API}/repos/{repo}/commits?author={urllib.parse.quote(login)}&per_page=100"
        return self.pages("commits", url, ok=(200, 409))

    def commit_files(self, repo, sha):
        """[(path, changed lines)] of one commit; follows the Link header, at most 10 pages (3000 files)."""
        files, url = [], f"{API}/repos/{repo}/commits/{sha}"
        for _ in range(10):
            _, h, data = self.request("commit", url)
            files += [(f["filename"], f["changes"]) for f in data.get("files") or []]
            url = next_link(h)
            if not url:
                break
        return files

    def graphql(self, query):
        _, h, data = self.request("graphql", f"{API}/graphql", body={"query": query})
        if data.get("errors") or not data.get("data"):
            if h.get("x-ratelimit-remaining") == "0":  # a GraphQL limit comes as 200 with errors[]
                raise limit_error("graphql", 200, h)
            raise ApiError("graphql", 200, "dotaz vrátil chybu")
        return data["data"]
