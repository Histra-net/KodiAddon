# -*- coding: utf-8 -*-
"""Obousměrná synchronizace knihovny Kodi s histra.net.

Histra → Kodi
  - zhlédnuté filmy a epizody se v knihovně označí jako zhlédnuté (playcount),
  - rozkoukané dostanou pozici, odkud pokračovat (resume), pokud ji Kodi nemá.
Kodi → Histra
  - zhlédnuté z knihovny, které histra ještě nemá, jdou do POST /api/v1/sync/watched.
    Endpoint hlásí STAV, ne nové přehrání: opakovaný běh nepřidává zhlédnutí.

Synchronizace jen přidává. Zrušení zhlédnutí se nepřenáší (nedá se poznat,
jestli titul někdo „odznačil“, nebo ho jen druhá strana ještě nemá) — odznačit
je potřeba na obou stranách.

Párování: film podle tmdb/imdb, epizoda podle tvdb/tmdb/imdb seriálu + SxE.
"""
import json

import xbmc

from resources.lib import kodiutil

PAGE = 200  # strop stránky /tracking/history i rozkoukaných
PUSH_BATCH = 100
_ID_KEYS = ("tmdb", "imdb", "tvdb")


class SyncResult(object):
    def __init__(self):
        self.marked_movies = 0
        self.marked_episodes = 0
        self.resumed = 0
        self.pushed_movies = 0
        self.pushed_episodes = 0

    def total(self):
        return (self.marked_movies + self.marked_episodes + self.resumed
                + self.pushed_movies + self.pushed_episodes)

    def __str__(self):
        return ("Kodi: +%d filmů, +%d epizod, %d pozic; histra: +%d filmů, +%d epizod"
                % (self.marked_movies, self.marked_episodes, self.resumed,
                   self.pushed_movies, self.pushed_episodes))


# ---- klíče pro párování ----

def _keys(ids):
    """Všechny použitelné klíče titulu, např. {"tmdb:27205", "imdb:tt1375666"}."""
    out = set()
    for key in _ID_KEYS:
        value = str((ids or {}).get(key) or "").strip()
        if value and value not in ("0", "-1"):
            out.add("%s:%s" % (key, value))
    return out


def _clean_ids(ids):
    """Id pro tělo requestu (jen neprázdná tmdb / imdb / tvdb)."""
    return dict(k.split(":", 1) for k in _keys(ids))


def _episode_keys(show_ids, season, number):
    return set("%s|%d|%d" % (k, season, number) for k in _keys(show_ids))


# ---- Kodi JSON-RPC ----

def _rpc(method, params):
    raw = xbmc.executeJSONRPC(json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}))
    try:
        return json.loads(raw).get("result") or {}
    except ValueError:
        return {}


def _kodi_movies():
    return _rpc("VideoLibrary.GetMovies", {
        "properties": ["title", "uniqueid", "playcount", "resume", "runtime"],
    }).get("movies") or []


def _kodi_episodes():
    """Epizody knihovny s id jejich seriálu: [(epizoda, uniqueid seriálu)]."""
    out = []
    shows = _rpc("VideoLibrary.GetTVShows", {"properties": ["uniqueid"]}).get("tvshows") or []
    for show in shows:
        episodes = _rpc("VideoLibrary.GetEpisodes", {
            "tvshowid": show["tvshowid"],
            "properties": ["season", "episode", "playcount", "resume", "runtime"],
        }).get("episodes") or []
        for ep in episodes:
            out.append((ep, show.get("uniqueid") or {}))
    return out


# ---- histra ----

def _paged(fetch, key):
    offset = 0
    while True:
        page = (fetch(PAGE, offset) or {}).get(key) or []
        for item in page:
            yield item
        if len(page) < PAGE:
            return
        offset += PAGE


def _histra_watched(client):
    movies, episodes = set(), set()
    for e in _paged(lambda l, o: client.history("movie", l, o), "entries"):
        movies |= _keys(e.get("external_ids"))
    for e in _paged(lambda l, o: client.history("episode", l, o), "entries"):
        episodes |= _episode_keys(e.get("external_ids"), e.get("season_number", 0), e.get("episode_number", 0))
    return movies, episodes


def _histra_progress(client):
    """Rozkoukané: klíč → procenta."""
    progress = {}
    for p in _paged(client.continue_movies, "items"):
        for k in _keys(p.get("external_ids")):
            progress[k] = p.get("progress") or 0
    for p in _paged(client.continue_episodes, "items"):
        for k in _episode_keys(p.get("external_ids"), p.get("season_number", 0), p.get("episode_number", 0)):
            progress[k] = p.get("progress") or 0
    return progress


# ---- synchronizace ----

def _resume_for(item, keys, progress):
    """Pozice v sekundách z rozkoukaného v histře, nebo None."""
    if (item.get("resume") or {}).get("position"):
        return None  # Kodi má vlastní pozici — ta je čerstvější, nepřepisovat
    runtime = item.get("runtime") or 0
    percent = max((progress[k] for k in keys if k in progress), default=0)
    if runtime <= 0 or percent <= 0:
        return None
    return {"position": int(runtime * percent / 100.0), "total": int(runtime)}


def run_sync(client, monitor=None, report=None):
    """Proběhne celou synchronizaci; vrátí SyncResult. report(percent, text) = průběh."""
    def step(percent, text):
        if report:
            report(percent, text)

    def aborted():
        return monitor is not None and monitor.abortRequested()

    pull_watched = kodiutil.setting_bool("sync_pull_watched")
    pull_progress = kodiutil.setting_bool("sync_pull_progress")
    push_watched = kodiutil.setting_bool("sync_push_watched")
    result = SyncResult()

    step(5, "histra.net")
    h_movies, h_episodes = _histra_watched(client)
    progress = _histra_progress(client) if pull_progress else {}

    step(35, "Kodi")
    to_push_movies, to_push_episodes = [], []

    for m in _kodi_movies():
        if aborted():
            return result
        keys = _keys(m.get("uniqueid"))
        if not keys:
            continue
        watched_in_histra = bool(keys & h_movies)
        if m.get("playcount", 0) > 0:
            if push_watched and not watched_in_histra:
                to_push_movies.append(_clean_ids(m.get("uniqueid")))
        elif pull_watched and watched_in_histra:
            _rpc("VideoLibrary.SetMovieDetails", {"movieid": m["movieid"], "playcount": 1})
            result.marked_movies += 1
        elif pull_progress:
            resume = _resume_for(m, keys, progress)
            if resume:
                _rpc("VideoLibrary.SetMovieDetails", {"movieid": m["movieid"], "resume": resume})
                result.resumed += 1

    step(60, "Kodi")
    for ep, show_ids in _kodi_episodes():
        if aborted():
            return result
        season, number = ep.get("season", -1), ep.get("episode", -1)
        keys = _episode_keys(show_ids, season, number)
        if not keys or number <= 0:
            continue
        watched_in_histra = bool(keys & h_episodes)
        if ep.get("playcount", 0) > 0:
            if push_watched and not watched_in_histra:
                to_push_episodes.append({"show": _clean_ids(show_ids), "season": season, "number": number})
        elif pull_watched and watched_in_histra:
            _rpc("VideoLibrary.SetEpisodeDetails", {"episodeid": ep["episodeid"], "playcount": 1})
            result.marked_episodes += 1
        elif pull_progress:
            resume = _resume_for(ep, keys, progress)
            if resume:
                _rpc("VideoLibrary.SetEpisodeDetails", {"episodeid": ep["episodeid"], "resume": resume})
                result.resumed += 1

    step(85, "histra.net")
    for i in range(0, len(to_push_movies), PUSH_BATCH):
        if aborted():
            return result
        res = client.sync_watched(to_push_movies[i:i + PUSH_BATCH], []) or {}
        result.pushed_movies += (res.get("added") or {}).get("movies", 0)
    for i in range(0, len(to_push_episodes), PUSH_BATCH):
        if aborted():
            return result
        res = client.sync_watched([], to_push_episodes[i:i + PUSH_BATCH]) or {}
        result.pushed_episodes += (res.get("added") or {}).get("episodes", 0)

    step(100, "")
    kodiutil.log("synchronizace: %s" % result)
    return result


# ---- spuštění se zámkem a oznámením (služba i ruční akce) ----

_LOCK = "histra.sync.running"


def run_guarded(monitor=None, report=None, quiet=False):
    """Spustí synchronizaci, pokud už neběží (služba a ruční akce běží v různých
    procesech, zámek je proto vlastnost domovského okna Kodi). Chyby oznámí."""
    import xbmcgui
    from resources.lib import api

    home = xbmcgui.Window(10000)
    if home.getProperty(_LOCK):
        if not quiet:
            kodiutil.notify(kodiutil.tr(32124))
        return None
    home.setProperty(_LOCK, "1")
    try:
        result = run_sync(kodiutil.client(), monitor, report)
        if not quiet or result.total():
            kodiutil.notify(kodiutil.tr(32121) % (
                result.marked_movies + result.marked_episodes + result.resumed,
                result.pushed_movies + result.pushed_episodes))
        return result
    except api.AuthError:
        kodiutil.notify(kodiutil.tr(32101 if not kodiutil.setting("api_token") else 32102), error=True)
    except api.NetworkError:
        if not quiet:
            kodiutil.notify(kodiutil.tr(32103), error=True)
        kodiutil.log("synchronizace: histra.net nedostupný", xbmc.LOGWARNING)
    except api.HistraError as e:
        kodiutil.notify(kodiutil.tr(32122), error=True)
        kodiutil.log("synchronizace selhala: %s" % e, xbmc.LOGWARNING)
    finally:
        home.clearProperty(_LOCK)
    return None
