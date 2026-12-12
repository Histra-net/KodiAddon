#!/usr/bin/env python3
"""Zabalí Kodi addon service.histra do instalovatelného zipu.

Použití:  python package.py
Výstup:   dist/service.histra-<verze>.zip

Kodi vyžaduje, aby v zipu byla složka se jménem id addonu (service.histra/…).
"""
import os
import re
import sys
import zipfile

ROOT = os.path.dirname(os.path.abspath(__file__))
ADDON_DIR = os.path.join(ROOT, "service.histra")
DIST_DIR = os.path.join(ROOT, "dist")
SKIP_DIRS = {"__pycache__", ".git"}
SKIP_EXT = {".pyc", ".pyo"}


def version():
    with open(os.path.join(ADDON_DIR, "addon.xml"), encoding="utf-8") as f:
        match = re.search(r'<addon[^>]*\sversion="([^"]+)"', f.read())
    if not match:
        sys.exit("addon.xml nemá verzi")
    return match.group(1)


def main():
    os.makedirs(DIST_DIR, exist_ok=True)
    target = os.path.join(DIST_DIR, "service.histra-%s.zip" % version())
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as zf:
        for base, dirs, files in os.walk(ADDON_DIR):
            dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
            for name in sorted(files):
                if os.path.splitext(name)[1] in SKIP_EXT:
                    continue
                path = os.path.join(base, name)
                arc = os.path.join("service.histra", os.path.relpath(path, ADDON_DIR))
                zf.write(path, arc.replace(os.sep, "/"))
    print(target)


if __name__ == "__main__":
    main()
