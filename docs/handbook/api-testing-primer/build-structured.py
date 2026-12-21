#!/usr/bin/env python3
"""Build the 35-page structured edition from s-*.html fragments."""
from pathlib import Path
import re

here = Path(__file__).resolve().parent
files = ["s-1.html", "s-2.html", "s-3.html", "s-4.html", "s-5.html"]
pages = "\n".join((here / f).read_text(encoding="utf-8") for f in files)

page_pattern = re.compile(r'<section class="page(?:\s[^"]*)?"[^>]*>.*?</section>', re.S)
n_pages = len(page_pattern.findall(pages))
page_no = 0

def renumber(m):
    global page_no
    page_no += 1
    sec = m.group(0)
    folio = f'<span class="pn"><b>{page_no:02d}</b> / {n_pages}</span>'
    return re.sub(r'<span class="pn">.*?</span>', folio, sec, count=1, flags=re.S)

pages = page_pattern.sub(renumber, pages)

head = """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>接口测试入门：从一次 HTTP 请求到可复用的测试平台（结构化版）</title>
<link rel="stylesheet" href="handbook.css">
<link rel="stylesheet" href="structured.css">
</head>
<body>
<svg width="0" height="0" style="position:absolute" aria-hidden="true"><defs>
<marker id="ar" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M0,0 L10,5 L0,10 z" fill="#46535e"/></marker>
<marker id="arA" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M0,0 L10,5 L0,10 z" fill="#bd4a30"/></marker>
<marker id="arT" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M0,0 L10,5 L0,10 z" fill="#12636b"/></marker>
<marker id="arG" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M0,0 L10,5 L0,10 z" fill="#a77928"/></marker>
</defs></svg>
"""
html = head + pages + "\n</body>\n</html>\n"
(here / "structured.html").write_text(html, encoding="utf-8")

check_script = """<script>
window.addEventListener('load', () => {
  const out = [];
  document.querySelectorAll('.page').forEach((p, i) => {
    const body = p.querySelector('.pb');
    if (!body) return;
    const br = body.getBoundingClientRect();
    let maxBottom = br.top, worst = null;
    body.querySelectorAll('*').forEach(el => {
      const r = el.getBoundingClientRect();
      if (r.height > 0 && r.bottom > maxBottom) {
        maxBottom = r.bottom;
        worst = (el.tagName + '.' + (el.className && el.className.baseVal !== undefined ? el.className.baseVal : (el.className || ''))).slice(0, 60);
      }
    });
    out.push({id: i+1, page: p.id || '', overScroll: body.scrollHeight - body.clientHeight, overBottom: Math.round((maxBottom - br.bottom)*100)/100, worst: worst || ''});
  });
  const pre = document.createElement('pre'); pre.id = 'overflow-report';
  pre.textContent = JSON.stringify(out); document.body.innerHTML = ''; document.body.appendChild(pre);
});
</script>"""
(here / "s-check.html").write_text(html.replace("</body>", check_script + "\n</body>"), encoding="utf-8")
print(f"built structured.html: {n_pages} pages, {len(html)} chars")
