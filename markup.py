"""Text processing for build.py: Markdown -> HTML and the passes over it. No site data, no files, no network, so
every rule here has a test in tests/test_markup.py; add one with every new rule or fix.

  render_markdown  GitHub habits, Mermaid, TeX formulas, citations -> HTML
  linkify_bare     bare URLs in text -> short links
  drop_title_line  a post's first line that repeats its title
  typo_nbsp        non-breaking spaces after short words, before dashes
"""
import html
import re
import urllib.parse

import markdown

esc = html.escape
TOKEN_RE = re.compile(r"(<[^>]+>)")  # tags and the text between them


def gh_slugify(value, separator="-"):
    """GitHub-like heading ids: keep unicode letters, drop punctuation."""
    value = re.sub(r"<[^>]+>", "", value)
    value = html.unescape(value).strip().lower()
    value = re.sub(r"[^\w\- ]", "", value, flags=re.U)
    return value.replace(" ", separator)


LIST_RE = re.compile(r"^(\s*)([-*+]|\d+[.)])\s+\S")
FENCE_RE = re.compile(r"^\s*(```|~~~)")


STRIKE_RE = re.compile(r"(?<!~)~~(?=\S)(.+?)(?<=\S)~~(?!~)")


def gfm_fixups(md_text):
    """Bridge GitHub-flavoured Markdown habits that Python-Markdown does not accept:
    lists/tables/fences right after a paragraph (no blank line), 2-space nested lists."""
    out, in_fence, prev = [], False, ""
    for line in md_text.replace("\r\n", "\n").split("\n"):
        if FENCE_RE.match(line):
            if not in_fence and prev.strip() and not LIST_RE.match(prev):
                out.append("")
            in_fence = not in_fence
        elif not in_fence:
            m = LIST_RE.match(line)
            if m:
                indent = len(m.group(1).expandtabs(4))
                if indent and indent % 4:
                    line = " " * (indent * 2) + line.lstrip()
                if prev.strip() and not LIST_RE.match(prev) and not prev.startswith((" ", "\t")):
                    out.append("")
            elif line.startswith("|") and prev.strip() and not prev.startswith("|"):
                out.append("")
            # a hard line break written as a trailing backslash (Pandoc/CommonMark) -> two trailing spaces
            if line.endswith("\\") and not line.endswith("\\\\"):
                line = line[:-1].rstrip() + "  "
            # ~~strikethrough~~ (GFM), outside inline code
            if "~~" in line and "`" not in line:
                line = STRIKE_RE.sub(lambda m: "<del>%s</del>" % m.group(1), line)
        out.append(line)
        prev = line
    return "\n".join(out)


MERMAID_RE = re.compile(r"^```mermaid[ \t]*\n(.*?)\n```[ \t]*$", re.M | re.S)


def mermaid_blocks(text):
    """```mermaid fences become <pre class="mermaid"> (drawn in the browser by mermaid.js, see templates/base.html)."""
    return MERMAID_RE.sub(lambda m: '\n<pre class="mermaid">%s</pre>\n' % html.escape(m.group(1), quote=False), text)


# TeX formulas: $$...$$ (display) and $...$ (inline), outside code. The source $ must hug the formula
# ($x$, not "$5 and $10"), so prices stay text. They become <code class="math">, which the Markdown
# converter, the typography pass and the link passes leave alone; KaTeX draws them in the browser
# (templates/base.html), and without JS the reader still sees the TeX source.
MATH_DISPLAY_RE = re.compile(r"\$\$(.+?)\$\$", re.S)
MATH_INLINE_RE = re.compile(r"(?<![\\$\w])\$(?=[^\s$])([^$\n]*?[^\s$\\])\$(?![\w$])")
CODE_SPAN_RE = re.compile(r"(`+).+?\1", re.S)


def math_spans(text):
    """Swap formulas for placeholders before Markdown (so _, *, ^ and backslashes inside stay as written)."""
    found = []

    def formulas(part):  # \$ is a literal dollar sign
        return MATH_INLINE_RE.sub(keep(False), MATH_DISPLAY_RE.sub(keep(True), part)).replace("\\$", "$")

    def keep(display):
        def sub(m):
            found.append((display, m.group(1).strip()))
            return "MATHPH%dX" % (len(found) - 1)
        return sub

    out, in_fence = [], False
    for chunk in re.split(r"(^[ \t]*(?:```|~~~).*$)", text, flags=re.M):
        if FENCE_RE.match(chunk) and "\n" not in chunk:
            in_fence = not in_fence
        elif not in_fence:
            pieces, pos = [], 0
            for m in CODE_SPAN_RE.finditer(chunk):  # inline code keeps its $
                pieces += [formulas(chunk[pos:m.start()]), m.group(0)]
                pos = m.end()
            pieces.append(formulas(chunk[pos:]))
            chunk = "".join(pieces)
        out.append(chunk)
    return "".join(out), found


def math_restore(html_text, found):
    def tag(i):
        display, tex = found[i]
        return '<code class="math%s">%s</code>' % (" math-display" if display else "", html.escape(tex, quote=False))
    # a display formula alone in a paragraph is a block of its own
    html_text = re.sub(r"<p>\s*MATHPH(\d+)X\s*</p>",
                       lambda m: '<p class="math-block">%s</p>' % tag(int(m.group(1))), html_text)
    return re.sub(r"MATHPH(\d+)X", lambda m: tag(int(m.group(1))), html_text)


# Citations: a reference list whose items start with [N] (literature) or {N} (sources) gets anchors, and every
# [N] / {N} in the text of the same page (or `{N}` as code) becomes a link to its item.
REF_ITEM_RE = re.compile(r"<(li|p)>(\s*(?:<p>)?\s*)([\[{])(\d+)([\]}])")  # a list item or a footnote paragraph
CITE_RE = re.compile(r"\[(\d+(?:\s*,\s*\d+)*)\]|\{(\d+)\}")


def numbered_refs(html_text, ids):
    """A reference list written as a plain numbered list (1. 2. …): when the text cites [N], the last <ol> of
    the page that has at least as many items as the largest N is the list, and its items become ref-1, ref-2, …"""
    cited = [int(n) for m in CITE_RE.finditer(re.sub(r"<(pre|code)\b.*?</\1>", "", html_text, flags=re.S))
             if m.group(1) for n in re.findall(r"\d+", m.group(1))]
    opens = list(re.finditer(r"<ol(?:\s[^>]*)?>", html_text))
    if not cited or not opens:
        return html_text
    m = opens[-1]
    start = int((re.search(r'\bstart="(\d+)"', m.group(0)) or [0, 1])[1])
    out, depth, n = [], 0, start
    for tag in re.finditer(r"<(/?)(ol|ul|li)\b[^>]*>", html_text[m.end():]):
        t = tag.group(0)
        if tag.group(2) in ("ol", "ul"):
            if tag.group(1) and depth == 0:
                break
            depth += -1 if tag.group(1) else 1
        elif t == "<li>" and depth == 0:
            out.append((m.end() + tag.start(), m.end() + tag.end(), n))
            n += 1
    if n - start < max(cited):
        return html_text
    for a, b, k in reversed(out):
        html_text = html_text[:a] + '<li id="ref-%d">' % k + html_text[b:]
        ids.add(("ref", str(k)))
    return html_text


def cite_links(html_text):
    ids = set()

    def anchor(m):  # the item's own label is hidden from the citation pass as REFLBL…
        kind = "ref" if m.group(3) == "[" else "src"
        if (kind, m.group(4)) in ids:  # the same number twice: only the first gets the anchor
            return m.group(0).replace(m.group(3) + m.group(4), "REFLBL%s%sR" % ("1" if kind == "ref" else "2", m.group(4)), 1)
        ids.add((kind, m.group(4)))
        return '<%s id="%s-%s">%sREFLBL%s%sR' % (m.group(1), kind, m.group(4), m.group(2), "1" if kind == "ref" else "2",
                                                 m.group(4))
    html_text = REF_ITEM_RE.sub(anchor, html_text)
    if not ids:
        html_text = numbered_refs(html_text, ids)
    if not ids:
        return html_text

    def link(kind, n, label):
        return '<a class="cite" href="#%s-%s">%s</a>' % (kind, n, label)

    def cite(m):
        if m.group(2):
            return link("src", m.group(2), m.group(0)) if ("src", m.group(2)) in ids else m.group(0)
        nums = re.findall(r"\d+", m.group(1))
        if not all(("ref", n) in ids for n in nums):
            return m.group(0)
        if len(nums) == 1:
            return link("ref", nums[0], m.group(0))
        return "[%s]" % re.sub(r"\d+", lambda d: link("ref", d.group(0), d.group(0)), m.group(1))

    html_text = re.sub(r"<code>\{(\d+)\}</code>", lambda m: link("src", m.group(1), m.group(0))
                       if ("src", m.group(1)) in ids else m.group(0), html_text)
    out, skip = [], 0
    for tok in TOKEN_RE.split(html_text):
        if tok.startswith("<"):
            m = re.match(r"<(/?)(a|pre|code|h[1-6])\b", tok, re.I)
            if m:
                skip += -1 if m.group(1) else 1
            out.append(tok)
        else:
            out.append(tok if skip else CITE_RE.sub(cite, tok))
    return re.sub(r"REFLBL([12])(\d+)R", lambda m: ("[%s]" if m.group(1) == "1" else "{%s}") % m.group(2), "".join(out))


# A C/C++ header named in running text, <stdlib.h>: Markdown passes it through as a tag and a browser shows
# nothing. In code it is escaped already, so whatever is still a "tag" here is running text.
HEADER_RE = re.compile(r"</?([\w./+-]+\.(?:h|hh|hpp|hxx))>")


def render_markdown(text):
    md = markdown.Markdown(
        extensions=["extra", "sane_lists", "codehilite", "toc"],
        extension_configs={
            "codehilite": {"css_class": "codehilite", "guess_lang": False},
            "toc": {"slugify": gh_slugify},
        },
        output_format="html5",
    )
    # pictures in a text load as the reader scrolls to them (a post may carry many heavy GIFs)
    text, formulas = math_spans(mermaid_blocks(gfm_fixups(text)))
    body = cite_links(math_restore(HEADER_RE.sub(r"&lt;\1&gt;", md.convert(text)), formulas))
    return re.sub(r"<img (?![^>]*\bloading=)", '<img loading="lazy" decoding="async" ', body)


# ---------------------------------------------------------------- bare links, repeated title

BARE_URL_RE = re.compile(r"https?://[^\s<>\"']+")


def short_url(url, limit=42):
    """Readable label for a bare URL: domain + path, trimmed."""
    parts = urllib.parse.urlsplit(url)
    label = (parts.netloc[4:] if parts.netloc.startswith("www.") else parts.netloc) + parts.path.rstrip("/")
    if len(label) > limit:
        label = label[:limit].rsplit("/", 1)[0] + "/…"
    return label


def linkify_bare(html_text):
    """Turn bare URLs in text (not in links/code) into short links."""
    out, skip = [], 0
    for tok in TOKEN_RE.split(html_text):
        if tok.startswith("<"):
            m = re.match(r"<(/?)(a|pre|code)\b", tok, re.I)
            if m:
                skip += -1 if m.group(1) else 1
            out.append(tok)
        elif skip or "http" not in tok:
            out.append(tok)
        else:
            def link(m):
                url = html.unescape(m.group(0))
                tail = ""
                while url and url[-1] in ".,;:!?)]}":
                    tail, url = url[-1] + tail, url[:-1]
                return '<a href="%s">%s</a>%s' % (esc(url, quote=True), esc(short_url(url)), esc(tail))
            out.append(BARE_URL_RE.sub(link, tok))
    return "".join(out)


def drop_title_line(md, title):
    """A LinkedIn post usually starts with its headline; on the site the headline is the page title, so a first
    paragraph that repeats the title (ignoring case, escapes and punctuation) is not shown twice."""
    norm = lambda x: re.sub(r"[\W_]+", " ", x.replace("\\#", "#")).strip().lower()
    head, sep, rest = md.lstrip("\n").partition("\n\n")
    if norm(head) and norm(head) == norm(str(title)):
        return rest
    return md


# ---- typography: no short word (preposition, conjunction, article) or number left hanging at a line end ----
SHORT_WORDS = {
    "ru": "в во на к ко с со у о об обо от до по за из изо и а но не ни для без при над под про как что или да же ли бы то это я мы ты он она их его её ещё уже".split(),
    "en": "a an the of to in on at by for and or but is as if it I my we no nor via".split(),
    "es": "a y e o u de el la los las lo un una del al en con por que se no su sus mi ni sin".split(),
    "sr": "i u na sa s za od do po o a ali da ne ni iz k ka bez pri uz kao".split(),
    "uz": "va bu u ham har bir yoki bilan".split(),
}
_SHORT_ALL = sorted({w for ws in SHORT_WORDS.values() for w in ws}, key=len, reverse=True)
_SHORT_RE = re.compile(r"(?<![\w\-.\u02bb\u02bc'\u2019])(%s|\d{1,4}|\u2116|\u00a7)[ \t\n]+(?=[^\s<])"
                       % "|".join(map(re.escape, _SHORT_ALL)), re.IGNORECASE)
_DASH_RE = re.compile(r"(?<=\S)[ \t\n]+(?=\u2014)")  # "word —": the dash never starts a line
_SKIP_RE = re.compile(r"<(pre|code|script|style|textarea|svg|kbd|samp|title)\b.*?</\1>|<[^>]*>", re.S | re.I)
NBSP = "\u00a0"


def typo_nbsp(page_html):
    """Bind short words and numbers to the next word, and a dash to the previous one, with U+00A0 — in text only,
    never inside tags, attributes, code, scripts or styles. Same rule in every language (lists merged): a
    non-breaking space after a short word of another language costs nothing."""
    out, pos = [], 0
    for m in _SKIP_RE.finditer(page_html):
        out.append(_fix_text(page_html[pos:m.start()]))
        out.append(m.group(0))
        pos = m.end()
    out.append(_fix_text(page_html[pos:]))
    return "".join(out)


def _fix_text(text):
    if not text.strip():
        return text
    return _DASH_RE.sub(NBSP, _SHORT_RE.sub(lambda m: m.group(1) + NBSP, text))
