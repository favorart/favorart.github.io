"""Tests of markup.py: one small example per rule. Run: python -m unittest discover -s tests"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from markup import NBSP, drop_title_line, gh_slugify, linkify_bare, render_markdown, typo_nbsp  # noqa: E402


class Html(unittest.TestCase):
    def has(self, md, *parts):
        out = render_markdown(md)
        for p in parts:
            self.assertIn(p, out)
        return out

    def hasnt(self, md, *parts):
        out = render_markdown(md)
        for p in parts:
            self.assertNotIn(p, out)
        return out


class HeaderNames(Html):
    def test_header_in_text_stays_visible(self):
        self.has("1. Kernighan, <stdlib.h>, 1988", "&lt;stdlib.h&gt;")
        self.has("see <sys/mman.h> and <boost/any.hpp>", "&lt;sys/mman.h&gt;", "&lt;boost/any.hpp&gt;")

    def test_code_is_escaped_once(self):
        self.hasnt("`<stdlib.h>` and\n\n```cpp\n#include <vector.h>\n```\n\n    #include <a.h>\n", "&amp;lt;")

    def test_real_tags_are_kept(self):
        self.has("a<br>b <kbd>x</kbd>", "<br>", "<kbd>x</kbd>")


class GitHubHabits(Html):
    def test_list_right_after_a_paragraph(self):
        self.has("Text:\n- one\n- two", "<ul>", "<li>one</li>")

    def test_nested_list_by_two_spaces(self):
        self.assertEqual(render_markdown("- a\n  - b\n").count("<ul>"), 2)

    def test_table_and_fence_after_a_paragraph(self):
        self.has("Text\n| a | b |\n|---|---|\n| 1 | 2 |", "<table>")
        self.has("Text\n```\ncode\n```", "<pre>")

    def test_strikethrough_but_not_in_code(self):
        self.has("~~old~~ new", "<del>old</del>")
        self.hasnt("`~~x~~`", "<del>")

    def test_backslash_line_break(self):
        self.has("one\\\ntwo", "<br")

    def test_mermaid(self):
        self.has("```mermaid\ngraph LR\nA --> B\n```", '<pre class="mermaid">', "A --&gt; B")

    def test_images_load_lazily(self):
        self.has("![x](a.png)", 'loading="lazy"')

    def test_heading_ids_as_on_github(self):
        self.assertEqual(gh_slugify("Что такое C++?"), "что-такое-c")
        self.has("## Hello, World!", 'id="hello-world"')


class Formulas(Html):
    def test_inline_and_display(self):
        self.has("so $a_1 * b_2$ is", '<code class="math">a_1 * b_2</code>')
        self.has("$$x^2 < y$$", '<p class="math-block"><code class="math math-display">x^2 &lt; y</code></p>')

    def test_prices_are_not_formulas(self):
        self.hasnt("from $5 to $10", 'class="math"')

    def test_code_keeps_its_dollars(self):
        self.has("`$x$`", "<code>$x$</code>")

    def test_escaped_dollar(self):
        self.hasnt(r"\$x\$", 'class="math"', "\\")


class Citations(Html):
    REFS = "\n\n- [1] Knuth\n- [2] Hoare\n"

    def test_citation_leads_to_the_item(self):
        self.has("As in [1]." + self.REFS, '<a class="cite" href="#ref-1">[1]</a>', 'id="ref-1"')

    def test_several_numbers(self):
        self.has("As in [1, 2]." + self.REFS, 'href="#ref-1">1</a>', 'href="#ref-2">2</a>')

    def test_unknown_number_stays_text(self):
        self.hasnt("As in [7]." + self.REFS, "#ref-7")

    def test_numbered_list_as_references(self):
        self.has("As in [2].\n\n1. Knuth\n2. Hoare\n", 'href="#ref-2"', '<li id="ref-2">')

    def test_no_references_no_links(self):
        self.hasnt("array [1] of", "cite")

    def test_code_is_left_alone(self):
        self.hasnt("```\na[1]\n```" + self.REFS, 'class="cite"')


class BareLinks(unittest.TestCase):
    def test_bare_url(self):
        self.assertEqual(linkify_bare("<p>see https://www.example.org/a.</p>"),
                         '<p>see <a href="https://www.example.org/a">example.org/a</a>.</p>')

    def test_links_and_code_are_left_alone(self):
        for s in ('<a href="https://a.org">https://a.org</a>', "<code>https://a.org</code>"):
            self.assertEqual(linkify_bare(s), s)


class TitleLine(unittest.TestCase):
    def test_repeated_title_is_dropped(self):
        self.assertEqual(drop_title_line("Hello, WORLD\n\ntext", "Hello world!"), "text")

    def test_other_first_line_stays(self):
        self.assertEqual(drop_title_line("Intro\n\ntext", "Hello"), "Intro\n\ntext")


class Typography(unittest.TestCase):
    def test_short_words_numbers_and_dash(self):
        self.assertEqual(typo_nbsp("<p>в доме — 25 лет</p>"), "<p>в%sдоме%s— 25%sлет</p>" % (NBSP, NBSP, NBSP))

    def test_code_and_attributes_are_left_alone(self):
        for s in ("<code>a b in c</code>", '<img alt="cat in a box">', "<script>if (a in b) {}</script>"):
            self.assertEqual(typo_nbsp(s), s)


if __name__ == "__main__":
    unittest.main()
