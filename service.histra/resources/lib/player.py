# -*- coding: utf-8 -*-
"""Posluchač přehrávání: převádí události xbmc.Player na scrobble do histra.net.

Mapování událostí:
  onAVStarted        → po krátké prodlevě `start` (prodleva = Kodi stihne
                       skočit na místo, kde se minule skončilo)
  každých N sekund   → `start` s aktuálním průběhem (backend uloží rozkoukané)
  onPlayBackPaused   → `pause`
  onPlayBackResumed  → `start`
  onPlayBackStopped  → `stop` s posledním známým průběhem
  onPlayBackEnded    → `stop` se 100 %

O tom, zda je titul zhlédnutý, rozhoduje backend (práh uživatele, výchozí
90 %): `pause` i `stop` nad prahem zapíšou historii, `start` nikdy.

Síťová volání běží v jednom vlákně z fronty, aby neblokovala Kodi a události
odcházely ve správném pořadí.
"""
import threading
import time
import uuid

try:
    import queue
except ImportError:  # pragma: no cover
    import Queue as queue

import xbmc

from resources.lib import api, kodiutil, media

START_DELAY_SECONDS = 3


class PlaybackSession(object):
    def __init__(self, ref, label):
        self.ref = ref
        self.label = label
        self.session_id = uuid.uuid4().hex
        self.started_at = time.time()
        self.position = 0.0
        self.total = 0.0
        self.paused = False
        self.sent_start = False  # první `start` už je ve frontě (hlídá hlavní vlákno)
        self.notified = False  # oznámení „Odesílám“ už se ukázalo (hlídá odesílací vlákno)
        self.last_progress_sent = 0.0
        self.disabled = False  # 404 / 401 → do konce přehrávání nic neposílat

    def percent(self):
        if self.total <= 0:
            return 0.0
        return max(0.0, min(100.0, self.position / self.total * 100.0))


class Sender(threading.Thread):
    """Jediné pracovní vlákno — posílá scrobble v pořadí, v jakém vznikly."""

    def __init__(self):
        super(Sender, self).__init__(name="histra-sender")
        self.daemon = True
        self._queue = queue.Queue()

    def submit(self, session, action, progress):
        body = dict(session.ref)
        body.update({"action": action, "progress": round(progress, 2), "session_id": session.session_id})
        self._queue.put((session, body))

    def stop(self, timeout=5):
        self._queue.put(None)
        self.join(timeout)

    def run(self):
        while True:
            job = self._queue.get()
            if job is None:
                return
            session, body = job
            if session.disabled:
                continue
            self._send(session, body)

    def _send(self, session, body):
        try:
            result = kodiutil.client().scrobble(body)
            kodiutil.log("scrobble %s %.0f%% %s → %s" % (body["action"], body["progress"], session.label, result),
                         xbmc.LOGDEBUG)
            if kodiutil.setting_bool("notify"):
                if result and result.get("completed"):
                    kodiutil.notify(kodiutil.tr(32105) % session.label)
                elif body["action"] == "start" and not session.notified:
                    session.notified = True
                    kodiutil.notify(kodiutil.tr(32104) % session.label)
        except api.AuthError:
            session.disabled = True
            kodiutil.log("API token chybí nebo byl odmítnut", xbmc.LOGWARNING)
            kodiutil.notify(kodiutil.tr(32101 if not kodiutil.setting("api_token") else 32102), error=True)
        except api.NotFoundError:
            session.disabled = True
            kodiutil.log("titul nenalezen: %s %s" % (session.label, session.ref), xbmc.LOGWARNING)
            if kodiutil.setting_bool("notify"):
                kodiutil.notify(kodiutil.tr(32106) % session.label, error=True)
        except api.NetworkError as e:
            # Výpadek sítě: příští průběh se pošle znovu, nic se nezahodí natrvalo.
            kodiutil.log("histra.net nedostupný: %s" % e, xbmc.LOGWARNING)
        except api.HistraError as e:
            kodiutil.log("scrobble selhal: %s" % e, xbmc.LOGWARNING)


class HistraPlayer(xbmc.Player):
    def __init__(self, sender):
        super(HistraPlayer, self).__init__()
        self.sender = sender
        self.session = None

    # ---- události Kodi ----

    def onAVStarted(self):
        self.session = None
        if not self.isPlayingVideo():
            return
        try:
            ref, label = media.identify(self)
        except Exception as e:  # nikdy neshodit službu kvůli jedné položce
            kodiutil.log("identifikace selhala: %s" % e, xbmc.LOGWARNING)
            return
        if ref is None:
            kodiutil.log("bez id, neposílám: %s" % label, xbmc.LOGDEBUG)
            return
        if "movie" in ref and not kodiutil.setting_bool("scrobble_movies"):
            return
        if "show" in ref and not kodiutil.setting_bool("scrobble_episodes"):
            return
        self.session = PlaybackSession(ref, label)
        self._update_position()

    def onPlayBackPaused(self):
        s = self.session
        if s is None:
            return
        self._update_position()
        s.paused = True
        self.sender.submit(s, "pause", s.percent())

    def onPlayBackResumed(self):
        s = self.session
        if s is None:
            return
        self._update_position()
        s.paused = False
        self._send_progress(s)

    def onPlayBackSeek(self, time_ms, seek_offset_ms):
        self._update_position()

    def onPlayBackStopped(self):
        self._finish(None)

    def onPlayBackEnded(self):
        self._finish(100.0)

    def onPlayBackError(self):
        self._finish(None)

    # ---- volá smyčka služby každou sekundu ----

    def tick(self):
        s = self.session
        if s is None or s.disabled or not self.isPlayingVideo():
            return
        self._update_position()
        if s.paused:
            return
        elapsed = time.time() - s.started_at
        if not s.sent_start:
            if elapsed >= START_DELAY_SECONDS:
                self._send_progress(s)
            return
        interval = max(15, kodiutil.setting_int("progress_interval") or 60)
        if time.time() - s.last_progress_sent >= interval:
            self._send_progress(s)

    def shutdown(self):
        """Kodi se vypíná uprostřed přehrávání — uložit průběh jako pauzu."""
        s = self.session
        self.session = None
        if s is not None and s.sent_start:
            self.sender.submit(s, "pause", s.percent())

    # ---- pomocné ----

    def _send_progress(self, s):
        s.sent_start = True
        s.last_progress_sent = time.time()
        self.sender.submit(s, "start", s.percent())

    def _update_position(self):
        s = self.session
        if s is None:
            return
        try:
            s.position = self.getTime()
            total = self.getTotalTime()
            if total > 0:
                s.total = total
        except RuntimeError:
            pass  # nic se nepřehrává (těsně po stopu)

    def _finish(self, forced_progress):
        s = self.session
        self.session = None
        if s is None:
            return
        if not s.sent_start and forced_progress is None:
            return  # pár sekund přehrávání — nic se neposlalo, nic neukončujeme
        progress = forced_progress if forced_progress is not None else s.percent()
        self.sender.submit(s, "stop", progress)
