# -*- coding: utf-8 -*-
"""Akce spouštěné z nastavení (RunScript(service.histra,test))."""
import sys

import xbmcgui

from resources.lib import api, kodiutil


def test_connection():
    try:
        user = kodiutil.client().me() or {}
        name = user.get("display_name") or user.get("email") or "?"
        xbmcgui.Dialog().ok("histra.net", kodiutil.tr(32100) % name)
    except api.AuthError:
        message = 32101 if not kodiutil.setting("api_token") else 32102
        xbmcgui.Dialog().ok("histra.net", kodiutil.tr(message))
    except api.HistraError:
        xbmcgui.Dialog().ok("histra.net", kodiutil.tr(32103))


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "test":
        test_connection()
