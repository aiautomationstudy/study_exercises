"""study_exercises 안내서 .md → GitHub Pages용 .html (기존 3기 HTML 안내서와 같은 밝은 모양).

쓰는 법(저장소 루트에서): python3 tools/md2html.py . <md 상대경로> <돌아가기 주소> <돌아가기 글자> [<md 상대경로> <주소> <글자> ...]
필요한 것: pip install markdown-it-py linkify-it-py
원문 .md를 고친 뒤 같은 명령으로 다시 만들면 HTML이 원문과 맞춰진다.
"""
import html
import re
import sys
import unicodedata
from pathlib import Path
from urllib.parse import quote, unquote

from markdown_it import MarkdownIt

REPO = "aiautomationstudy/study_exercises"
PAGES = "https://aiautomationstudy.github.io/study_exercises/"
BLOB = f"https://github.com/{REPO}/blob/main/"

CSS = """:root{color-scheme:light;--bg:#f5f1ea;--ink:#1c2430;--brand:#0e7c74;--line:#e4ded3}
*{box-sizing:border-box}html{scroll-behavior:smooth;scroll-padding-top:24px}
body{margin:0;background:var(--bg);color:var(--ink);font:17px/1.8 'Apple SD Gothic Neo','Malgun Gothic',sans-serif;word-break:keep-all;overflow-wrap:anywhere}
main{max-width:880px;margin:auto;padding:32px 22px 72px;background:white}
h1{font-size:30px;line-height:1.4}h2{font-size:24px;line-height:1.5;border-top:2px solid var(--line);padding-top:26px;margin-top:40px}h3{font-size:19px;line-height:1.5;margin-top:26px}h4{font-size:17px;margin-top:22px}
h1+h2{border-top:0;padding-top:0;margin-top:0;font-size:22px;color:#3b4654}
a{color:var(--brand);text-decoration-thickness:1px;text-underline-offset:3px}li{margin:7px 0}ul,ol{padding-left:24px}
blockquote{margin:18px 0;padding:4px 18px;border-left:4px solid var(--brand);background:#f3f8f6;border-radius:0 10px 10px 0}
.top{font-size:15px;margin-bottom:18px}.prompt{background:#f7f5f0;border:1px solid var(--line);border-radius:12px;padding:14px;margin:18px 0}
pre{white-space:pre-wrap;font-family:inherit;font-size:16px;line-height:1.8;overflow-wrap:anywhere;margin:14px 0 0}pre code{background:none;padding:0;border:0;font:inherit}
.figure pre{white-space:pre;overflow-x:auto;font-family:ui-monospace,Menlo,Consolas,monospace;font-size:14px;line-height:1.5;margin:0}
code{font:inherit;background:#f3f1eb;border-radius:4px;padding:1px 4px}.copy{font-family:inherit;font-size:16px;line-height:1.4;font-weight:700;background:var(--brand);color:white;border:0;border-radius:8px;padding:10px 18px;min-height:44px;cursor:pointer}.copy-status{margin-left:12px;font-size:14px;color:var(--brand)}
.copy:focus-visible{outline:3px solid #b46a00;outline-offset:3px}
.tablewrap{overflow-x:auto;margin:18px 0}table{border-collapse:collapse;width:100%;font-size:16px}td,th{border:1px solid var(--line);padding:10px;text-align:left;vertical-align:top}th{background:#f7f5f0}hr{border:0;border-top:1px solid var(--line);margin-top:36px}
img{max-width:100%;height:auto}
.source{font-size:15px;color:#5b6573}
@media(max-width:600px){body{font-size:16px}main{padding:22px 16px 60px}h1{font-size:25px}h2{font-size:21px}pre{font-size:15px}}
@media print{body{background:white}main{max-width:none}.copy,.copy-status{display:none}.prompt{break-inside:avoid}a{color:inherit}}"""

SCRIPT = """document.querySelectorAll('.copy').forEach(button=>button.addEventListener('click',async()=>{
 const pre=button.parentElement.querySelector('pre');
 const status=button.parentElement.querySelector('.copy-status');
 try{await navigator.clipboard.writeText(pre.textContent);status.textContent='복사했어요. 안내서가 말하는 곳에 붙여넣으세요.';}
 catch{const range=document.createRange();range.selectNodeContents(pre);const selection=window.getSelection();selection.removeAllRanges();selection.addRange(range);status.textContent='문장을 선택했어요. Ctrl+C(Mac은 ⌘+C)로 복사해 붙여넣으세요.';}
}));"""

BOX_CHARS = re.compile(r"[┌┐└┘├┤┬┴┼│─━┃]")


def slug(text, seen):
    """GitHub 머리말 앵커와 같은 꼴(github-slugger) — 글자·숫자·밑줄·하이픈·공백만 남기고 공백은 하이픈."""
    s = []
    for ch in text.lower():
        cat = unicodedata.category(ch)
        if ch in "-_ " or cat[0] in "LNM":
            s.append(ch)
    base = "".join(s).replace(" ", "-")
    out = base
    n = 0
    while out in seen:
        n += 1
        out = f"{base}-{n}"
    seen.add(out)
    return out


def rewrite_href(href, src_dir, root, html_exists):
    """다른 안내서 .md 링크를 공개 HTML(있으면) 또는 GitHub 원문 주소로."""
    if href.startswith("#"):
        return href
    frag = ""
    if "#" in href:
        href, frag = href.split("#", 1)
        frag = "#" + frag
    rel = None
    if href.startswith(BLOB):
        rel = unquote(href[len(BLOB):])
    elif href.startswith(PAGES):
        return href + frag
    elif not re.match(r"^[a-z]+:", href) and href.endswith(".md"):
        rel = (src_dir / unquote(href)).resolve().relative_to(root.resolve()).as_posix()
    if rel is None or not rel.endswith(".md"):
        return href + frag
    html_rel = rel[:-3] + ".html"
    if html_exists(html_rel):
        # 같은 폴더면 상대 주소 — 내려받아 열어도 이어진다.
        target = Path(html_rel)
        if (root / target).parent.resolve() == src_dir.resolve():
            return quote(target.name) + frag
        return PAGES + quote(html_rel) + frag
    return BLOB + quote(rel) + frag


def render(root, md_rel, back_href, back_text, html_exists):
    src = root / md_rel
    text = src.read_text(encoding="utf-8")
    # 스태프용 HTML 주석은 공개 페이지에 싣지 않는다.
    text = re.sub(r"<!--.*?-->\n?", "", text, flags=re.S)

    md = MarkdownIt("commonmark", {"html": True, "linkify": True}).enable(["table", "strikethrough", "linkify"])
    md.linkify.set({"fuzzy_link": False, "fuzzy_email": False})
    tokens = md.parse(text)

    seen = set()
    title_parts = []
    for i, t in enumerate(tokens):
        if t.type == "heading_open":
            inline = tokens[i + 1]
            plain = "".join(c.content for c in inline.children if c.type in ("text", "code_inline"))
            t.attrSet("id", slug(plain, seen))
            if t.tag == "h1" and not title_parts:
                title_parts.append(plain)
            elif t.tag == "h2" and len(title_parts) == 1 and tokens[i - 1].type == "heading_close" and tokens[i - 1].tag == "h1" and len(title_parts[0]) < 20:
                title_parts.append(plain)
        if t.type == "inline" and t.children:
            for c in t.children:
                if c.type == "link_open":
                    c.attrSet("href", rewrite_href(c.attrGet("href"), src.parent, root, html_exists))

    rules = md.renderer.rules

    def fence(tokens_, idx, options, env):
        tok = tokens_[idx]
        body = html.escape(tok.content.rstrip("\n"))
        if BOX_CHARS.search(tok.content):
            return f'<div class="prompt figure"><pre><code>{body}</code></pre></div>\n'
        return ('<div class="prompt"><button type="button" class="copy">문장 복사</button>'
                f'<span role="status" aria-live="polite" class="copy-status"></span><pre><code>{body}</code></pre></div>\n')

    rules["fence"] = fence
    rules["code_block"] = fence
    default_table_open = rules.get("table_open")
    md.add_render_rule("table_open", lambda self, tk, i, o, e: '<div class="tablewrap"><table>\n')
    md.add_render_rule("table_close", lambda self, tk, i, o, e: "</table></div>\n")
    _ = default_table_open

    body = md.renderer.render(tokens, md.options, {})
    # 한국어 문장에서 「**“말”**이」처럼 문장부호 뒤에 조사가 붙으면 CommonMark 규칙상 굵게가 풀린다
    # (GitHub 화면도 별표가 그대로 보인다). 코드 밖의 남은 짝만 굵게로 바꾼다.
    parts = re.split(r"(<pre>.*?</pre>|<code>.*?</code>)", body, flags=re.S)
    for i in range(0, len(parts), 2):
        parts[i] = re.sub(r"\*\*([^*\n<>]{1,80}?)\*\*", r"<strong>\1</strong>", parts[i])
    body = "".join(parts)
    title = " — ".join(title_parts) or src.stem
    source = BLOB + quote(md_rel)
    page = (
        '<!doctype html>\n<html lang="ko"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>{html.escape(title)}</title><style>\n{CSS}\n</style></head><body><main>"
        f'<div class="top"><a href="{html.escape(back_href)}">{html.escape(back_text)}</a></div>\n'
        f"{body}"
        f'<hr><p class="source">이 페이지는 안내서 원문(<a href="{source}">Markdown</a>)을 읽기 쉽게 옮긴 것입니다. 내용이 다르면 원문이 기준입니다.</p>'
        f"</main><script>\n{SCRIPT}\n</script></body></html>\n"
    )
    out = src.with_suffix(".html")
    out.write_text(page, encoding="utf-8")
    return out


def main():
    root = Path(sys.argv[1])
    jobs = sys.argv[2:]
    planned = set()
    triples = []
    while jobs:
        md_rel, back_href, back_text, *jobs = jobs
        triples.append((md_rel, back_href, back_text))
        planned.add(md_rel[:-3] + ".html")

    def html_exists(rel):
        return rel in planned or (root / rel).exists()

    for md_rel, back_href, back_text in triples:
        print(render(root, md_rel, back_href, back_text, html_exists))


if __name__ == "__main__":
    main()
