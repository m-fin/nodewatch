"""GitHub panel: parse public API payloads for m-fin."""
import unittest
from unittest.mock import patch

from nw.github import collect_github, summarize_runs


RUNS = {
    "workflow_runs": [
        {
            "name": "tests",
            "status": "completed",
            "conclusion": "success",
            "html_url": "https://github.com/m-fin/nodewatch/actions/runs/1",
            "head_branch": "main",
            "updated_at": "2026-12-31T10:00:00Z",
            "repository": {"full_name": "m-fin/nodewatch"},
        },
        {
            "name": "tests",
            "status": "completed",
            "conclusion": "failure",
            "html_url": "https://github.com/m-fin/other/actions/runs/2",
            "head_branch": "dev",
            "updated_at": "2026-12-30T10:00:00Z",
            "repository": {"full_name": "m-fin/other"},
        },
    ]
}


class GithubTests(unittest.TestCase):
    def test_summarize_runs(self):
        rows = summarize_runs(RUNS["workflow_runs"])
        self.assertEqual(rows[0]["repo"], "m-fin/nodewatch")
        self.assertEqual(rows[0]["conclusion"], "success")
        self.assertEqual(rows[1]["conclusion"], "failure")

    def test_collect_from_public_api(self):
        repos = [
            {"name": "nodewatch", "full_name": "m-fin/nodewatch", "pushed_at": "2026-12-31T09:00:00Z",
             "html_url": "https://github.com/m-fin/nodewatch", "private": False},
        ]
        pulls = [{"title": "Add dashboard", "html_url": "https://github.com/m-fin/nodewatch/pull/1",
                  "number": 1, "repository_url": "https://api.github.com/repos/m-fin/nodewatch"}]
        events = [{"type": "PushEvent", "repo": {"name": "m-fin/nodewatch"},
                   "created_at": "2026-12-31T09:00:00Z",
                   "payload": {"commits": [{"message": "feat: dashboard"}]}}]

        def fake_get(url, timeout=8, token=None):
            if url.endswith("/users/m-fin/repos?per_page=10&sort=pushed"):
                return repos
            if "search/issues" in url:
                return {"items": pulls, "total_count": 1}
            if url.endswith("/users/m-fin/events/public?per_page=15"):
                return events
            if "/actions/runs?per_page=3" in url:
                return RUNS
            raise AssertionError(url)

        with patch("nw.github.gh_available", return_value=False), \
             patch("nw.github.http_json", side_effect=fake_get):
            p = collect_github({"user": "m-fin"})
        self.assertTrue(p["ok"])
        self.assertEqual(p["metrics"]["open_pr_count"], 1)
        self.assertEqual(p["metrics"]["recent_pushes"][0]["repo"], "m-fin/nodewatch")
        self.assertTrue(p["metrics"]["runs"])

    def test_not_connected_on_api_failure(self):
        import nw.github as github
        github._CACHE["at"] = 0
        github._CACHE["panel"] = None
        with patch("nw.github.gh_available", return_value=False), \
             patch("nw.github.http_json", side_effect=OSError("rate limited")):
            p = collect_github({"user": "m-fin", "cache_seconds": 0})
        self.assertEqual(p["status"], "not connected")


if __name__ == "__main__":
    unittest.main()
