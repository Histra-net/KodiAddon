# -*- coding: utf-8 -*-
"""Tenký klient veřejného API histra.net (jen standardní knihovna).

Klient se hlásí osobním API tokenem (`Authorization: Bearer hst_…`), který si
uživatel vytvoří na histra.net v Nastavení → API. Titul se identifikuje
externími id (tmdb / imdb / tvdb) přímo v těle `POST /api/v1/scrobble`, takže
addon nikdy nepotřebuje znát histra id.
"""
import json
import socket
from urllib import error, request

from resources.lib import ADDON_VERSION

TIMEOUT_SECONDS = 10


class HistraError(Exception):
    """Obecná chyba volání API."""


class AuthError(HistraError):
    """Token chybí nebo ho server odmítl (401)."""


class NotFoundError(HistraError):
    """Histra titul nezná ani po dohledání na TMDb (404)."""


class NetworkError(HistraError):
    """Server není dostupný (DNS, timeout, 5xx)."""


class HistraClient(object):
    def __init__(self, base_url, token):
        self.base_url = (base_url or "https://histra.net").rstrip("/")
        self.token = (token or "").strip()

    def me(self):
        """Ověří token: GET /api/v1/auth/me → uživatel."""
        return self._call("GET", "/api/v1/auth/me")

    def scrobble(self, body):
        """POST /api/v1/scrobble — start / pause / stop s průběhem v procentech."""
        return self._call("POST", "/api/v1/scrobble", body)

    def history(self, kind, limit, offset):
        """GET /api/v1/tracking/history — zhlédnuté (kind movie / episode), nejnovější první."""
        return self._call("GET", "/api/v1/tracking/history?kind=%s&limit=%d&offset=%d" % (kind, limit, offset))

    def continue_movies(self, limit, offset):
        """GET /api/v1/scrobble/continue — rozkoukané filmy."""
        return self._call("GET", "/api/v1/scrobble/continue?limit=%d&offset=%d" % (limit, offset))

    def continue_episodes(self, limit, offset):
        """GET /api/v1/scrobble/episodes/continue — rozkoukané epizody (id seriálu + SxE)."""
        return self._call("GET", "/api/v1/scrobble/episodes/continue?limit=%d&offset=%d" % (limit, offset))

    def sync_watched(self, movies, episodes):
        """POST /api/v1/sync/watched — stav knihovny; opakované volání nepřidává zhlédnutí."""
        return self._call("POST", "/api/v1/sync/watched", {"movies": movies, "episodes": episodes})

    def _call(self, method, path, body=None):
        if not self.token:
            raise AuthError("missing token")
        data = None
        headers = {
            "Authorization": "Bearer " + self.token,
            "Accept": "application/json",
            "User-Agent": "histra-kodi/" + ADDON_VERSION,
        }
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = request.Request(self.base_url + path, data=data, headers=headers, method=method)
        try:
            with request.urlopen(req, timeout=TIMEOUT_SECONDS) as resp:
                raw = resp.read()
                return json.loads(raw.decode("utf-8")) if raw else None
        except error.HTTPError as e:
            if e.code == 401:
                raise AuthError("unauthorized")
            if e.code == 404:
                raise NotFoundError(_error_message(e))
            if e.code >= 500:
                raise NetworkError("server error %d" % e.code)
            raise HistraError("HTTP %d: %s" % (e.code, _error_message(e)))
        except (error.URLError, socket.timeout, ConnectionError) as e:
            raise NetworkError(str(e))


def _error_message(http_error):
    """Strukturovaná chyba API: {"error": {"code", "message"}} nebo text."""
    try:
        payload = json.loads(http_error.read().decode("utf-8"))
        err = payload.get("error")
        if isinstance(err, dict):
            return err.get("message") or err.get("code") or ""
        return payload.get("message") or str(err or "")
    except Exception:
        return ""
