# -*- coding: utf-8 -*-
"""Zjištění, co se přehrává, a převod na referenci pro POST /api/v1/scrobble.

Film:    {"movie": {"tmdb": "27205", "imdb": "tt1375666"}}
Epizoda: {"show": {"tvdb": "121361", "tmdb": "1399"}, "episode": {"season": 1, "number": 2}}

U epizody se posílají id SERIÁLU (ne epizody) + číslo série a dílu — tak
backend epizodu dohledá. Id seriálu bere addon z knihovny Kodi přes JSON-RPC.
"""
import json

import xbmc

# Klíče uniqueid v Kodi → pole externí reference v histra API.
_ID_KEYS = ("tmdb", "imdb", "tvdb")


def _rpc(method, params):
    payload = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
    raw = xbmc.executeJSONRPC(json.dumps(payload))
    try:
        return json.loads(raw).get("result") or {}
    except ValueError:
        return {}


def _clean_ref(unique_ids):
    """Vybere použitelná id (tmdb/imdb/tvdb) a zahodí prázdná a nesmyslná."""
    ref = {}
    for key in _ID_KEYS:
        value = str((unique_ids or {}).get(key) or "").strip()
        if not value or value in ("0", "-1"):
            continue
        if key == "imdb" and not value.startswith("tt"):
            continue
        if key in ("tmdb", "tvdb") and not value.isdigit():
            continue
        ref[key] = value
    return ref


def _video_player_id():
    for player in _rpc("Player.GetActivePlayers", {}) or []:
        if player.get("type") == "video":
            return player.get("playerid")
    return None


def _infotag_ids(info_tag):
    """Uniqueid z VideoInfoTag — funguje i pro položky z doplňků mimo knihovnu."""
    ids = {}
    for key in _ID_KEYS:
        try:
            ids[key] = info_tag.getUniqueID(key)
        except Exception:
            pass
    if not ids.get("imdb"):
        try:
            ids["imdb"] = info_tag.getIMDBNumber()
        except Exception:
            pass
    return ids


def identify(player):
    """Vrátí (reference, popisek) pro právě přehrávanou položku, nebo (None, popisek).

    reference je dict s klíči movie, nebo show + episode.
    """
    player_id = _video_player_id()
    item = {}
    if player_id is not None:
        item = (_rpc("Player.GetItem", {
            "playerid": player_id,
            "properties": ["title", "showtitle", "season", "episode", "tvshowid", "uniqueid", "year"],
        }) or {}).get("item") or {}

    try:
        info_tag = player.getVideoInfoTag()
    except Exception:
        info_tag = None

    media_type = item.get("type") or (info_tag.getMediaType() if info_tag else "")
    title = item.get("title") or (info_tag.getTitle() if info_tag else "") or item.get("label") or ""

    if media_type == "movie":
        ids = item.get("uniqueid") or {}
        if info_tag is not None:
            for key, value in _infotag_ids(info_tag).items():
                ids.setdefault(key, value)
        ref = _clean_ref(ids)
        label = "%s (%s)" % (title, item.get("year")) if item.get("year") else title
        return ({"movie": ref} if ref else None), label

    if media_type == "episode":
        season = item.get("season", -1)
        number = item.get("episode", -1)
        if info_tag is not None and (season is None or season < 0):
            season, number = info_tag.getSeason(), info_tag.getEpisode()
        show_title = item.get("showtitle") or (info_tag.getTVShowTitle() if info_tag else "")
        label = "%s S%02dE%02d" % (show_title, max(season or 0, 0), max(number or 0, 0))
        if season is None or number is None or season < 0 or number <= 0:
            return None, label

        show_ids = {}
        tvshow_id = item.get("tvshowid", -1)
        if tvshow_id is not None and tvshow_id >= 0:
            details = _rpc("VideoLibrary.GetTVShowDetails", {
                "tvshowid": tvshow_id, "properties": ["uniqueid"],
            }).get("tvshowdetails") or {}
            show_ids = details.get("uniqueid") or {}
        ref = _clean_ref(show_ids)
        if not ref:
            # Epizoda mimo knihovnu: id seriálu Kodi nezná, id epizody backendu
            # nepomůže (hledá seriál + SxE). Nic neposíláme.
            return None, label
        return {"show": ref, "episode": {"season": season, "number": number}}, label

    return None, title
