# -*- coding: utf-8 -*-
"""Hlavní smyčka služby: běží po celou dobu Kodi a jednou za sekundu tiká přehrávači."""
import xbmc

from resources.lib import ADDON_VERSION, kodiutil
from resources.lib.player import HistraPlayer, Sender


def run():
    kodiutil.log("služba spuštěna (verze %s)" % ADDON_VERSION)
    if not kodiutil.setting("api_token"):
        kodiutil.notify(kodiutil.tr(32101), error=True)

    sender = Sender()
    sender.start()
    player = HistraPlayer(sender)
    monitor = xbmc.Monitor()

    while not monitor.abortRequested():
        if monitor.waitForAbort(1):
            break
        try:
            player.tick()
        except Exception as e:  # služba nesmí spadnout kvůli jedné chybě
            kodiutil.log("tick selhal: %s" % e, xbmc.LOGWARNING)

    player.shutdown()
    sender.stop()
    kodiutil.log("služba ukončena")
