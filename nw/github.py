"""GitHub panel for m-fin: Actions, open PRs, recent pushes. gh CLI or public API."""
import json
import os
import time
import urllib.parse

from nw.status import not_connected, ok
from nw.util import http_json, run, which

_CACHE = {"at": 0, "panel": None}


def gh_available():
    gh = which("gh")
    if not gh:
        return False
    code, out, _ = run([gh, "auth", "status"], timeout=5)
    return code == 0


def gh_json(args, timeout=12):
    gh = which("gh")
    code, out, err = run([gh] + args, timeout=timeout)
    if code != 0:
        raise RuntimeError(err.strip() or "gh failed")
    return json.loads(out) if out.strip() else None


def summarize_runs(runs):
    rows = []
    for run_ in runs or []:
        repo = run_.get("repository") or {}
        rows.append({
            "repo": repo.get("full_name") or run_.get("repository_full_name"),
            "name": run_.get("name"),
            "status": run_.get("status"),
            "conclusion": run_.get("conclusion"),
            "branch": run_.get("head_branch"),
            "url": run_.get("html_url"),
            "updated_at": run_.get("updated_at"),
        })
    return rows


def _public_collect(user):
    repos = http_json(
        "https://api.github.com/users/%s/repos?per_page=10&sort=pushed" % user
    )
    if not isinstance(repos, list):
        raise RuntimeError("unexpected repos payload")
    query = urllib.parse.quote("user:%s is:pr is:open" % user)
    search = http_json("https://api.github.com/search/issues?q=%s&per_page=10" % query)
    events = http_json(
        "https://api.github.com/users/%s/events/public?per_page=15" % user
    )
    runs = []
    for repo in repos[:5]:
        full = repo.get("full_name")
        if not full:
            continue
        try:
            payload = http_json(
                "https://api.github.com/repos/%s/actions/runs?per_page=3" % full
            )
            for item in (payload or {}).get("workflow_runs") or []:
                item.setdefault("repository", {"full_name": full})
                runs.append(item)
        except Exception:
            continue
    return repos, search, events, runs


def _gh_collect(user):
    repos = gh_json(["api", "users/%s/repos?per_page=10&sort=pushed" % user])
    query = urllib.parse.quote("user:%s is:pr is:open" % user)
    search = gh_json(["api", "search/issues?q=%s&per_page=10" % query])
    events = gh_json(["api", "users/%s/events/public?per_page=15" % user])
    runs = []
    for repo in (repos or [])[:5]:
        full = repo.get("full_name")
        if not full:
            continue
        try:
            payload = gh_json(["api", "repos/%s/actions/runs?per_page=3" % full])
            for item in (payload or {}).get("workflow_runs") or []:
                item.setdefault("repository", {"full_name": full})
                runs.append(item)
        except Exception:
            continue
    return repos, search, events, runs


def collect_github(cfg):
    cfg = cfg or {}
    user = cfg.get("user") or "m-fin"
    cache_s = int(cfg.get("cache_seconds") or 300)
    now = time.time()
    if _CACHE["panel"] and now - _CACHE["at"] < cache_s:
        return _CACHE["panel"]

    source = "public API"
    try:
        if gh_available():
            repos, search, events, runs = _gh_collect(user)
            source = "gh CLI"
        else:
            repos, search, events, runs = _public_collect(user)
    except Exception as exc:
        if _CACHE["panel"]:
            return _CACHE["panel"]
        return not_connected("github", exc)

    pulls = []
    for item in (search or {}).get("items") or []:
        repo_url = item.get("repository_url") or ""
        repo = repo_url.rsplit("/repos/", 1)[-1] if "/repos/" in repo_url else None
        pulls.append({
            "title": item.get("title"),
            "url": item.get("html_url"),
            "number": item.get("number"),
            "repo": repo,
        })

    pushes = []
    for event in events or []:
        if event.get("type") != "PushEvent":
            continue
        payload = event.get("payload") or {}
        commits = payload.get("commits") or []
        message = (commits[-1].get("message") if commits else "") or ""
        if not message:
            ref = payload.get("ref") or ""
            size = payload.get("size")
            message = "pushed %s%s" % (ref.replace("refs/heads/", ""), (" (%s commits)" % size) if size else "")
        pushes.append({
            "repo": (event.get("repo") or {}).get("name"),
            "at": event.get("created_at"),
            "message": message.strip(),
        })

    recent_repos = []
    for repo in repos or []:
        recent_repos.append({
            "name": repo.get("full_name") or repo.get("name"),
            "pushed_at": repo.get("pushed_at"),
            "url": repo.get("html_url"),
        })

    run_rows = summarize_runs(runs)
    run_rows.sort(key=lambda r: r.get("updated_at") or "", reverse=True)

    metrics = {
        "user": user,
        "source": source,
        "open_pr_count": (search or {}).get("total_count", len(pulls)),
        "open_prs": pulls[:10],
        "recent_pushes": pushes[:10],
        "recent_repos": recent_repos[:10],
        "runs": run_rows[:12],
    }
    failing = sum(1 for r in run_rows if r.get("conclusion") == "failure")
    detail = "%s open PRs" % metrics["open_pr_count"]
    if failing:
        detail += ", %s failing runs" % failing
    panel = ok("github", detail, metrics)
    _CACHE["at"] = now
    _CACHE["panel"] = panel
    return panel
