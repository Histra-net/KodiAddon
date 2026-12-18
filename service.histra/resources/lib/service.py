# -*- coding: utf-8 -*-
"""Hlavní smyčka služby: běží po celou dobu Kodi, jednou za sekundu tiká
přehrávači a v intervalu (a po aktualizaci knihovny) spouští synchronizaci."""
import threading
import time

import xbmc

from resources.lib import ADDON_VERSION, kodiutil, sync
from resources.lib.player import HistraPlayer, Sender

FIRST_SYNC_DELAY = 60  # s — po startu Kodi nechat doběhnout načtení knihovny


class LibraryMonitor(xbmc.Monitor):
    """Po dokončení aktualizace knihovny naplánuje synchronizaci."""

    def __init__(self):
        super(LibraryMonitor, self).__init__()
        self.scan_finished = False

    def onScanFinished(self, library):
        if library == "video":
            self.scan_finished = True


class SyncScheduler(object):
    """Rozhoduje, kdy synchronizovat; sync běží ve vlastním vlákně."""

    def __init__(self, monitor, player):
        self.monitor = monitor
        self.player = player
        self.next_run = time.time() + FIRST_SYNC_DELAY
        self.thread = None

    def tick(self):
        if not kodiutil.setting("api_token") or not kodiutil.setting_bool("sync_enabled"):
            return
        if self.thread is not None and self.thread.is_alive():
            return
        due = time.time() >= self.next_run or self.monitor.scan_finished
        if not due or self.player.isPlayingVideo():
            return  # během přehrávání nesahat do knihovny
        self.monitor.scan_finished = False
        hours = kodiutil.setting_int("sync_interval_hours")
        self.next_run = time.time() + (hours * 3600 if hours > 0 else 10 ** 9)
        self.thread = threading.Thread(target=sync.run_guarded, kwargs={"monitor": self.monitor, "quiet": True},
                                       name="histra-sync")
        self.thread.daemon = True
        self.thread.start()


def run():
    kodiutil.log("služba spuštěna (verze %s)" % ADDON_VERSION)
    if not kodiutil.setting("api_token"):
        kodiutil.notify(kodiutil.tr(32101), error=True)

    sender = Sender()
    sender.start()
    player = HistraPlayer(sender)
    monitor = LibraryMonitor()
    scheduler = SyncScheduler(monitor, player)

    while not monitor.abortRequested():
        if monitor.waitForAbort(1):
            break
        try:
            player.tick()
            scheduler.tick()
        except Exception as e:  # služba nesmí spadnout kvůli jedné chybě
            kodiutil.log("tick selhal: %s" % e, xbmc.LOGWARNING)

    player.shutdown()
    sender.stop()
    kodiutil.log("služba ukončena")
