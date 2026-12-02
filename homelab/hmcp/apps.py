"""App tools: inside the homelab apps (Jan's decisions 2026-11-26).

- Media: requests go through Jellyseerr (so the family sees them too); Sonarr/Radarr for calendar and queue,
  qBittorrent for downloads, Jellyfin for what is playing and what is new.
- Gitea: repos, commits, issues. Paperless: search only – title, date, short excerpt, never whole documents.
- Grafana: active alerts. n8n: workflows and runs (needs N8N_API_KEY).
Levels: reading = read; reversible actions (request a title, pause/resume downloads, create an issue) = action;
deleting or changing settings = risky (admin server, Jan approves every call). Vaultwarden and Authentik: never.
"""
import datetime as dt
import os
import re
from typing import Literal

import httpx
from mcp.server.mcpserver.exceptions import ToolError

from .levels import tool

E = os.environ.get
SEERR, SONARR, RADARR = "http://seerr-app-1:5055", "http://media-sonarr-1:8989", "http://media-radarr-1:7878"
QBIT, JELLYFIN = "http://media-qbittorrent-1:8080", "http://media-jellyfin-1:8096"
GITEA, PAPERLESS, GRAFANA = "http://gitea-ts-1:3000", "http://paperless-ts-1:8000", "http://monitoring-grafana-1:3000"
N8N = E("N8N_URL", "https://n8n.<tailnet>.ts.net")
REPO = re.compile(r"^[A-Za-z0-9_.-]{1,100}(/[A-Za-z0-9_.-]{1,100})?$")


async def _get(url: str, headers: dict, **params):
    async with httpx.AsyncClient(timeout=30) as c:
        r = await c.get(url, headers=headers, params=params)
    if r.status_code >= 400:
        raise ToolError(f"{url.split('/api')[0]}: HTTP {r.status_code} {r.text[:200]}")
    return r.json()


def _seerr():
    return {"X-Api-Key": E("SEERR_API_KEY", "")}


def _arr(key: str):
    return {"X-Api-Key": E(key, "")}


def _jf():
    return {"Authorization": f'MediaBrowser Token="{E("JELLYFIN_API_KEY", "")}"'}


STATUS = {1: "neznámé", 2: "čeká na schválení", 3: "zpracovává se", 4: "částečně dostupné", 5: "dostupné",
          6: "smazáno"}


def register(main, admin):
    # ================================================================== media: Jellyseerr
    @tool(main, "read", "Najít film nebo seriál",
          "Search movies and TV series (Jellyseerr / TMDB). Returns tmdb_id, type (movie|tv), title, year and whether "
          "it is already in the library or requested. Use the tmdb_id and type for media_request.")
    async def media_search(query: str) -> list[dict]:
        d = await _get(f"{SEERR}/api/v1/search", _seerr(), query=query, page=1, language="cs")
        out = []
        for r in d.get("results", [])[:10]:
            if r.get("mediaType") not in ("movie", "tv"):
                continue
            info = r.get("mediaInfo") or {}
            out.append({"tmdb_id": r["id"], "type": r["mediaType"], "title": r.get("title") or r.get("name"),
                        "original_title": r.get("originalTitle") or r.get("originalName"),
                        "year": (r.get("releaseDate") or r.get("firstAirDate") or "")[:4],
                        "in_library": STATUS.get(info.get("status"), "není") if info else "není",
                        "overview": (r.get("overview") or "")[:200]})
        return out

    @tool(main, "action", "Zažádat o film / seriál",
          "Request a movie or a TV series in Jellyseerr (it then goes to Radarr / Sonarr and downloads when an indexer "
          "finds it). type: movie | tv; for tv all seasons are requested. Get tmdb_id from media_search.")
    async def media_request(tmdb_id: int, type: Literal["movie", "tv"]) -> dict:
        body = {"mediaType": type, "mediaId": tmdb_id}
        if type == "tv":
            body["seasons"] = "all"
        async with httpx.AsyncClient(timeout=30) as c:
            r = await c.post(f"{SEERR}/api/v1/request", headers=_seerr(), json=body)
        if r.status_code == 409:
            return {"requested": False, "reason": "už je zažádané nebo v knihovně"}
        if r.status_code >= 400:
            raise ToolError(f"Jellyseerr: HTTP {r.status_code} {r.text[:200]}")
        d = r.json()
        return {"requested": True, "request_id": d.get("id"), "status": STATUS.get((d.get("media") or {}).get("status"), "?"),
                "note": "Stáhne se, až Prowlarr najde zdroj (indexer musí být nastavený)."}

    @tool(main, "read", "Žádosti o filmy a seriály", "Latest requests in Jellyseerr (who, what, state).")
    async def media_requests(limit: int = 15) -> list[dict]:
        d = await _get(f"{SEERR}/api/v1/request", _seerr(), take=max(1, min(limit, 50)), sort="added")
        out = []
        for r in d.get("results", []):
            m = r.get("media") or {}
            out.append({"id": r["id"], "type": r.get("type"), "tmdb_id": m.get("tmdbId"),
                        "title": m.get("title") or m.get("name") or r.get("subject"),
                        "state": STATUS.get(m.get("status"), "?"), "by": (r.get("requestedBy") or {}).get("displayName"),
                        "created": (r.get("createdAt") or "")[:10]})
        return out

    # ================================================================== media: Sonarr / Radarr
    @tool(main, "read", "Co vyjde (kalendář)",
          "Upcoming episodes (Sonarr) and movies (Radarr) in the next N days (default 7, max 60).")
    async def media_upcoming(days: int = 7) -> dict:
        start = dt.date.today()
        end = start + dt.timedelta(days=max(1, min(days, 60)))
        eps = await _get(f"{SONARR}/api/v3/calendar", _arr("SONARR_API_KEY"), start=start.isoformat(), end=end.isoformat(),
                         includeSeries="true")
        movies = await _get(f"{RADARR}/api/v3/calendar", _arr("RADARR_API_KEY"), start=start.isoformat(), end=end.isoformat())
        return {"episodes": [{"series": (e.get("series") or {}).get("title"), "season": e.get("seasonNumber"),
                              "episode": e.get("episodeNumber"), "title": e.get("title"),
                              "air": (e.get("airDateUtc") or "")[:16].replace("T", " "), "downloaded": e.get("hasFile")}
                             for e in eps][:40],
                "movies": [{"title": m.get("title"), "year": m.get("year"),
                            "digital": (m.get("digitalRelease") or m.get("physicalRelease") or m.get("inCinemas") or "")[:10],
                            "downloaded": m.get("hasFile")} for m in movies][:40]}

    @tool(main, "read", "Fronta stahování (Sonarr/Radarr)",
          "What Sonarr and Radarr are downloading right now (title, progress, time left, problems).")
    async def media_queue() -> list[dict]:
        out = []
        for name, url, key in (("seriál", SONARR, "SONARR_API_KEY"), ("film", RADARR, "RADARR_API_KEY")):
            d = await _get(f"{url}/api/v3/queue", _arr(key), pageSize=50)
            for q in d.get("records", []):
                size, left = q.get("size") or 0, q.get("sizeleft") or 0
                out.append({"type": name, "title": q.get("title"), "status": q.get("status"),
                            "progress_pct": round(100 * (size - left) / size, 1) if size else None,
                            "time_left": q.get("timeleft"), "problem": "; ".join(
                                m for s in q.get("statusMessages", []) for m in s.get("messages", []))[:200] or None})
        return out

    @tool(main, "read", "Seriály a filmy v knihovně",
          "Find a series (Sonarr) or movie (Radarr) already managed by the homelab, with its id (for media_remove), "
          "monitored state and how much is downloaded.")
    async def media_library(query: str = "", type: Literal["movie", "tv"] = "tv") -> list[dict]:
        if type == "tv":
            items = await _get(f"{SONARR}/api/v3/series", _arr("SONARR_API_KEY"))
            rows = [{"id": s["id"], "title": s["title"], "year": s.get("year"), "monitored": s.get("monitored"),
                     "episodes": f'{(s.get("statistics") or {}).get("episodeFileCount", 0)}/'
                                 f'{(s.get("statistics") or {}).get("episodeCount", 0)}'} for s in items]
        else:
            items = await _get(f"{RADARR}/api/v3/movie", _arr("RADARR_API_KEY"))
            rows = [{"id": m["id"], "title": m["title"], "year": m.get("year"), "monitored": m.get("monitored"),
                     "downloaded": m.get("hasFile")} for m in items]
        q = query.lower()
        return [r for r in rows if q in str(r["title"]).lower()][:30]

    @tool(admin, "risky", "Odebrat film / seriál",
          "Remove a movie (Radarr) or series (Sonarr) from the homelab by its id from media_library. "
          "delete_files=true also deletes the downloaded files (cannot be undone).")
    async def media_remove(id: int, type: Literal["movie", "tv"], delete_files: bool = False) -> dict:
        url, key = (f"{SONARR}/api/v3/series/{id}", "SONARR_API_KEY") if type == "tv" else (f"{RADARR}/api/v3/movie/{id}", "RADARR_API_KEY")
        async with httpx.AsyncClient(timeout=30) as c:
            r = await c.delete(url, headers=_arr(key), params={"deleteFiles": str(delete_files).lower()})
        if r.status_code >= 400:
            raise ToolError(f"HTTP {r.status_code} {r.text[:200]}")
        return {"removed": id, "type": type, "files_deleted": delete_files}

    # ================================================================== qBittorrent
    async def _qbit() -> httpx.AsyncClient:
        c = httpx.AsyncClient(base_url=QBIT, timeout=30)
        r = await c.post("/api/v2/auth/login", data={"username": E("QBIT_USER", ""), "password": E("QBIT_PASS", "")})
        if r.status_code >= 400 or r.text.strip() == "Fails.":
            await c.aclose()
            raise ToolError("qBittorrent login failed")
        return c

    @tool(main, "read", "Stahování (qBittorrent)",
          "Torrents in qBittorrent: name, state, progress, speed, ETA. filter: all | downloading | completed | paused | active.")
    async def downloads_list(filter: Literal["all", "downloading", "completed", "paused", "active"] = "all") -> list[dict]:
        c = await _qbit()
        try:
            f = {"paused": "stopped"}.get(filter, filter)
            r = await c.get("/api/v2/torrents/info", params={"filter": f, "sort": "added_on", "reverse": "true"})
            if r.status_code == 400 and filter == "paused":
                r = await c.get("/api/v2/torrents/info", params={"filter": "paused"})
            items = r.json()
        finally:
            await c.aclose()
        return [{"hash": t["hash"], "name": t["name"], "state": t["state"], "progress_pct": round(t["progress"] * 100, 1),
                 "down_mbps": round(t["dlspeed"] * 8 / 1e6, 1), "eta_min": round(t["eta"] / 60) if t["eta"] < 8640000 else None,
                 "size_gb": round(t["size"] / 1e9, 2)} for t in items[:40]]

    async def _qbit_cmd(new: str, old: str, hashes: str):
        c = await _qbit()
        try:
            r = await c.post(f"/api/v2/torrents/{new}", data={"hashes": hashes})
            if r.status_code == 404:  # qBittorrent 4.x names
                r = await c.post(f"/api/v2/torrents/{old}", data={"hashes": hashes})
            if r.status_code >= 400:
                raise ToolError(f"qBittorrent: HTTP {r.status_code}")
        finally:
            await c.aclose()

    @tool(main, "action", "Pozastavit stahování", "Pause torrents: hashes from downloads_list joined by '|', or 'all'.")
    async def downloads_pause(hashes: str = "all") -> dict:
        await _qbit_cmd("stop", "pause", hashes)
        return {"paused": hashes}

    @tool(main, "action", "Pokračovat ve stahování", "Resume torrents: hashes joined by '|', or 'all'.")
    async def downloads_resume(hashes: str = "all") -> dict:
        await _qbit_cmd("start", "resume", hashes)
        return {"resumed": hashes}

    @tool(admin, "risky", "Smazat torrent",
          "Delete torrents from qBittorrent (hashes joined by '|'); delete_files=true also deletes the data.")
    async def downloads_delete(hashes: str, delete_files: bool = False) -> dict:
        if hashes.strip() in ("", "all"):
            raise ToolError("Give exact hashes – deleting all at once is not allowed")
        c = await _qbit()
        try:
            r = await c.post("/api/v2/torrents/delete", data={"hashes": hashes, "deleteFiles": str(delete_files).lower()})
        finally:
            await c.aclose()
        if r.status_code >= 400:
            raise ToolError(f"qBittorrent: HTTP {r.status_code}")
        return {"deleted": hashes, "files_deleted": delete_files}

    # ================================================================== Jellyfin
    @tool(main, "read", "Co se přehrává (Jellyfin)", "Who is watching what in Jellyfin right now (user, title, device, progress).")
    async def jellyfin_now_playing() -> list[dict]:
        sessions = await _get(f"{JELLYFIN}/Sessions", _jf(), activeWithinSeconds=600)
        out = []
        for s in sessions:
            it = s.get("NowPlayingItem")
            if not it:
                continue
            pos, run = (s.get("PlayState") or {}).get("PositionTicks") or 0, it.get("RunTimeTicks") or 0
            title = f'{it.get("SeriesName")} – {it.get("Name")}' if it.get("SeriesName") else it.get("Name")
            out.append({"user": s.get("UserName"), "title": title, "device": s.get("DeviceName"),
                        "paused": (s.get("PlayState") or {}).get("IsPaused"),
                        "progress_pct": round(100 * pos / run, 0) if run else None})
        return out

    @tool(main, "read", "Novinky v knihovně (Jellyfin)", "Newest movies and episodes added to Jellyfin (default 10).")
    async def library_recent(limit: int = 10) -> list[dict]:
        d = await _get(f"{JELLYFIN}/Items", _jf(), Recursive="true", IncludeItemTypes="Movie,Episode",
                       SortBy="DateCreated", SortOrder="Descending", Limit=max(1, min(limit, 30)),
                       Fields="DateCreated,ProductionYear")
        return [{"title": f'{i.get("SeriesName")} – S{i.get("ParentIndexNumber", 0):02d}E{i.get("IndexNumber", 0):02d} {i.get("Name")}'
                 if i.get("Type") == "Episode" else i.get("Name"), "type": i.get("Type"), "year": i.get("ProductionYear"),
                 "added": (i.get("DateCreated") or "")[:10]} for i in d.get("Items", [])]

    # ================================================================== Gitea
    def _gt():
        return {"Authorization": f"token {E('GITEA_TOKEN', '')}"}

    def _repo(repo: str) -> str:
        if not REPO.match(repo):
            raise ToolError("repo: 'name' or 'owner/name'")
        return repo if "/" in repo else f"jan/{repo}"

    @tool(main, "read", "Repozitáře (Gitea)", "Jan's repositories in Gitea with last update and whether they are private.")
    async def gitea_repos() -> list[dict]:
        d = await _get(f"{GITEA}/api/v1/user/repos", _gt(), limit=50)
        return [{"repo": r["full_name"], "private": r["private"], "updated": r["updated_at"][:16].replace("T", " "),
                 "description": r.get("description", "")[:120], "open_issues": r.get("open_issues_count")} for r in d]

    @tool(main, "read", "Poslední commity (Gitea)", "Latest commits of a repository (default 10).")
    async def gitea_commits(repo: str, limit: int = 10) -> list[dict]:
        d = await _get(f"{GITEA}/api/v1/repos/{_repo(repo)}/commits", _gt(), limit=max(1, min(limit, 30)), stat="false")
        return [{"sha": c["sha"][:7], "message": c["commit"]["message"].splitlines()[0][:150],
                 "author": c["commit"]["author"]["name"], "date": c["commit"]["author"]["date"][:16].replace("T", " ")} for c in d]

    @tool(main, "read", "Issues (Gitea)", "Issues of a repository. state: open | closed | all.")
    async def gitea_issues(repo: str, state: Literal["open", "closed", "all"] = "open") -> list[dict]:
        d = await _get(f"{GITEA}/api/v1/repos/{_repo(repo)}/issues", _gt(), state=state, type="issues", limit=30)
        return [{"number": i["number"], "title": i["title"], "state": i["state"], "created": i["created_at"][:10],
                 "labels": [l["name"] for l in i.get("labels", [])]} for i in d]

    @tool(main, "action", "Nové issue (Gitea)", "Create an issue (a task or a note) in a repository.")
    async def gitea_issue_create(repo: str, title: str, body: str = "") -> dict:
        async with httpx.AsyncClient(timeout=30) as c:
            r = await c.post(f"{GITEA}/api/v1/repos/{_repo(repo)}/issues", headers=_gt(),
                             json={"title": title[:200], "body": (body + "\n\n— založil Jarvis")[:5000]})
        if r.status_code >= 400:
            raise ToolError(f"Gitea: HTTP {r.status_code} {r.text[:200]}")
        d = r.json()
        return {"number": d["number"], "url": d["html_url"]}

    @tool(admin, "risky", "Nový repozitář (Gitea)", "Create a new repository for Jan (private by default).")
    async def gitea_repo_create(name: str, description: str = "", private: bool = True) -> dict:
        if not re.fullmatch(r"[A-Za-z0-9_.-]{2,100}", name):
            raise ToolError("name: letters, digits, - _ .")
        async with httpx.AsyncClient(timeout=30) as c:
            r = await c.post(f"{GITEA}/api/v1/user/repos", headers=_gt(),
                             json={"name": name, "description": description[:250], "private": private, "auto_init": True,
                                   "default_branch": "main"})
        if r.status_code >= 400:
            raise ToolError(f"Gitea: HTTP {r.status_code} {r.text[:200]}")
        return {"repo": r.json()["full_name"], "url": r.json()["html_url"]}

    # ================================================================== Paperless
    @tool(main, "read", "Hledat v dokumentech (Paperless)",
          "Full-text search in Paperless. Returns title, date, correspondent, tags and a short excerpt – never the whole "
          "document. The documents are personal: quote only what the question needs.")
    async def paperless_search(query: str, limit: int = 8) -> list[dict]:
        h = {"Authorization": f"Token {E('PAPERLESS_TOKEN', '')}"}
        d = await _get(f"{PAPERLESS}/api/documents/", h, query=query, page_size=max(1, min(limit, 20)))
        out = []
        for doc in d.get("results", []):
            hit = doc.get("__search_hit__") or {}
            excerpt = re.sub(r"<[^>]+>", "", hit.get("highlights") or "")[:240] or (doc.get("content") or "")[:160]
            out.append({"id": doc["id"], "title": doc.get("title"), "created": (doc.get("created") or "")[:10],
                        "correspondent": doc.get("correspondent"), "tags": doc.get("tags"), "excerpt": excerpt})
        return out

    # ================================================================== Grafana
    @tool(main, "read", "Upozornění (Grafana)", "Active alerts in Grafana (what is wrong right now and since when).")
    async def grafana_alerts() -> list[dict]:
        d = await _get(f"{GRAFANA}/api/alertmanager/grafana/api/v2/alerts", {"Authorization": f"Bearer {E('GRAFANA_TOKEN', '')}"},
                       active="true", silenced="false", inhibited="false")
        return [{"name": a["labels"].get("alertname"), "severity": a["labels"].get("severity"),
                 "summary": (a.get("annotations") or {}).get("summary") or (a.get("annotations") or {}).get("description"),
                 "since": a.get("startsAt", "")[:16].replace("T", " ")} for a in d]

    # ================================================================== n8n (needs an API key from the n8n UI)
    def _n8n():
        key = E("N8N_API_KEY", "")
        if not key:
            raise ToolError("n8n ještě nemá API klíč: Jan ho vytvoří v n8n → Settings → n8n API (viz docs/RANO.md)")
        return {"X-N8N-API-KEY": key}

    @tool(main, "read", "Workflow (n8n)", "n8n workflows with active state.")
    async def n8n_workflows() -> list[dict]:
        d = await _get(f"{N8N}/api/v1/workflows", _n8n(), limit=100)
        return [{"id": w["id"], "name": w["name"], "active": w.get("active"), "updated": (w.get("updatedAt") or "")[:10]}
                for w in d.get("data", [])]

    @tool(main, "read", "Běhy workflow (n8n)", "Latest n8n executions (status, workflow, time); optional workflow_id.")
    async def n8n_executions(workflow_id: str = "", limit: int = 15) -> list[dict]:
        params = {"limit": max(1, min(limit, 50))}
        if workflow_id:
            params["workflowId"] = workflow_id
        d = await _get(f"{N8N}/api/v1/executions", _n8n(), **params)
        return [{"id": e["id"], "workflow_id": e.get("workflowId"), "status": e.get("status"),
                 "started": (e.get("startedAt") or "")[:16].replace("T", " ")} for e in d.get("data", [])]
