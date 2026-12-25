"""Tests of build.py: which page search engines get, share pictures, links to a post's files, the text of a 404."""
import glob
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import build  # noqa: E402

build.LANGS.update(build.load_languages())
build.ASSET_V.setdefault("site.css", "0")
RU, EN = build.LANGS["ru"], build.LANGS["en"]
SITE = build.SITE_URL


def head(**kw):
    return build.page(EN, "T", "<p>x</p>", "/writing/a/", **kw)


class SearchTags(unittest.TestCase):
    def setUp(self):
        del build.SITEMAP[:]

    def test_page_with_all_languages(self):
        out = head()
        self.assertIn('<link rel="canonical" href="%s/writing/a/">' % SITE, out)
        self.assertEqual(len(re.findall(r'rel="alternate" hreflang=', out)), len(build.LANGS) + 1)
        self.assertEqual(build.SITEMAP, ["/writing/a/"])

    def test_only_existing_versions_are_listed(self):
        out = head(versions={"en", "ru"})
        self.assertEqual(re.findall(r'hreflang="([\w-]+)" href="([^"]+)">', out.split("</head>")[0]), [
            ("en", SITE + "/writing/a/"), ("ru", SITE + "/ru/writing/a/"), ("x-default", SITE + "/writing/a/")])

    def test_repeated_text_points_at_the_original(self):
        out = head(canonical="/ru/writing/a/", versions={"ru"})
        self.assertIn('<link rel="canonical" href="%s/ru/writing/a/">' % SITE, out)
        self.assertNotIn('rel="alternate"', out)
        self.assertEqual(build.SITEMAP, [])

    def test_hidden_page_is_not_in_the_sitemap(self):
        self.assertIn('content="noindex"', head(noindex=True))
        self.assertEqual(build.SITEMAP, [])

    def test_share_picture(self):
        out = head(og_image="/og/a.png")
        self.assertIn('property="og:image" content="%s/og/a.png"' % SITE, out)
        self.assertIn('content="summary_large_image"', out)


class Files(unittest.TestCase):
    item = {"section": "writing", "slug": "a", "type": "post", "lang": "ru"}

    def test_relative_links_lead_to_the_one_copy(self):
        self.assertEqual(build.absolute_files('<img src="img/x.gif"><a href="./f.zip">', self.item),
                         '<img src="/writing/a/img/x.gif"><a href="/writing/a/f.zip">')

    def test_other_links_are_kept(self):
        s = '<a href="#ref-1"></a><a href="/cv/"></a><a href="https://a.org/x"></a><a href="mailto:x"></a>'
        self.assertEqual(build.absolute_files(s, self.item), s)

    def test_versions_of_an_untranslated_text(self):
        self.assertEqual(build.item_versions(self.item), {"ru"})
        self.assertEqual(build.item_versions(dict(self.item, type="project")), set(build.LANGS))
        paper = dict(self.item, type="paper", paper={"abstract_en": "x"})
        self.assertEqual(build.item_versions(paper), {"ru", "en"})


class Texts(unittest.TestCase):
    def test_every_language_has_the_same_keys(self):
        for code, t in build.LANGS.items():
            for key in ("privacy_title", "privacy_description", "nf_title", "nf_text"):
                self.assertTrue(t.get(key), "%s in i18n/%s.yml" % (key, code))

    def test_404_has_every_language(self):
        out = build.not_found_page(EN)
        for t in build.LANGS.values():
            self.assertIn('data-prefix="%s"' % t["prefix"], out)

    def test_privacy_page_names_every_service(self):
        """The page lists what the site loads from: a new outside service must be added to it."""
        with open(os.path.join(build.ROOT, "templates", "base.html"), encoding="utf-8") as f:
            base = f.read()
        names = {"cdn.jsdelivr.net": "jsDelivr", "gc.zgo.at": "GoatCounter"}
        used = set(re.findall(r"""(?:src=|href=|import\(|=\s*)["']https://([\w.-]+)/[^"']*\.(?:m?js|css)""", base))
        self.assertLessEqual(used, set(names), "unknown host in templates/base.html: add it to content/privacy.*.html")
        for path in glob.glob(os.path.join(build.ROOT, "content", "privacy.*.html")):
            with open(path, encoding="utf-8") as f:
                text = f.read()
            for name in ("Web3Forms", "GoatCounter", "GitHub", "jsDelivr", "YouTube"):
                self.assertIn(name, text, path)


if __name__ == "__main__":
    unittest.main()
