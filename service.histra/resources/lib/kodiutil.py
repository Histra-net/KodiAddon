# -*- coding: utf-8 -*-
"""Nastavení, překlady, logování a oznámení — jedno místo pro práci s Kodi API."""
import xbmc
import xbmcaddon
import xbmcgui

from resources.lib import ADDON_ID
from resources.lib.api import HistraClient


def addon():
    # Addon() se čte znovu, aby se projevily změny nastavení bez restartu.
    return xbmcaddon.Addon(ADDON_ID)


def setting(key):
    return addon().getSetting(key)


def setting_bool(key):
    return addon().getSettingBool(key)


def setting_int(key):
    return addon().getSettingInt(key)


def tr(string_id):
    return addon().getLocalizedString(string_id)


def log(message, level=xbmc.LOGINFO):
    if level == xbmc.LOGDEBUG and setting_bool("debug"):
        level = xbmc.LOGINFO
    xbmc.log("[%s] %s" % (ADDON_ID, message), level)


def notify(message, error=False):
    icon = xbmcgui.NOTIFICATION_ERROR if error else addon().getAddonInfo("icon")
    xbmcgui.Dialog().notification("histra.net", message, icon, 5000)


def client():
    return HistraClient(setting("base_url"), setting("api_token"))
