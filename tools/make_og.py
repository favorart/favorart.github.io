#!/usr/bin/env python3
"""Share pictures (og:image): a PNG of every SVG cover, because social networks do not show SVG.

    python tools/make_og.py            # makes the missing og/<slug>-<hash>.png, deletes the outdated ones

The name carries the hash of the SVG, so the build notices a changed cover and asks to run this. Commit og/.
Needs: pip install playwright, and Google Chrome.
"""
import os
import re
import sys

from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import build  # noqa: E402


def main():
    build.LANGS.update(build.load_languages())
    want = {}
    for item in build.load_items():
        for t in build.LANGS.values():
            svg = build.share_svg(item, t)
            if svg:
                want["%s-%s.png" % (item["slug"], build.text_hash(svg))] = svg
    out = os.path.join(ROOT, "og")
    os.makedirs(out, exist_ok=True)
    for name in set(os.listdir(out)) - set(want):
        os.remove(os.path.join(out, name))
    todo = {n: s for n, s in sorted(want.items()) if not os.path.isfile(os.path.join(out, n))}
    # the site's own fonts, so the text looks the same whatever is installed here
    with open(os.path.join(ROOT, "assets", "site.css"), encoding="utf-8") as f:
        fonts = "\n".join(re.findall(r"@font-face \{.*?\}", f.read(), re.S))
    page_file = os.path.join(ROOT, "assets", "_og.html")  # next to fonts/, so their relative URLs work
    try:
        with sync_playwright() as p:
            br = p.chromium.launch(channel="chrome", args=["--headless=new"])
            pg = br.new_page(viewport={"width": 1200, "height": 630})
            for name, svg in todo.items():
                with open(svg, encoding="utf-8") as f:
                    body = f.read()
                with open(page_file, "w", encoding="utf-8") as f:
                    f.write('<!doctype html><meta charset="utf-8"><style>%s body{margin:0} svg{display:block;width:1200px;'
                            'height:630px}</style>%s' % (fonts, body[body.index("<svg"):]))
                pg.goto("file:///" + page_file.replace(os.sep, "/"))
                pg.evaluate("document.fonts.ready")
                pg.screenshot(path=os.path.join(out, name))
                print("made og/" + name)
            br.close()
    finally:
        if os.path.isfile(page_file):
            os.remove(page_file)
    print("%d share pictures, %d new" % (len(want), len(todo)))


if __name__ == "__main__":
    main()
