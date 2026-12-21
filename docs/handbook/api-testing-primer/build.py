#!/usr/bin/env python3
"""Assemble the handbook HTML from per-chunk fragments and produce check/preview copies."""
from pathlib import Path
import re, sys

here = Path(__file__).resolve().parent
# Build the concise instructor-led edition. The original frag-*.html sources
# remain untouched as the long-form reference edition.
frags = [here / "teaching.html"]
pages = "\n".join(f.read_text(encoding="utf-8") for f in frags)

# Keep source ids stable for page-specific CSS, but derive printed folios from
# document order so inserting a chapter never leaves stale footers behind.
page_pattern = re.compile(r'<section class="page(?:\s[^"]*)?"[^>]*>.*?</section>', re.S)
n_pages = len(page_pattern.findall(pages))
page_no = 0

def renumber_page(match):
    global page_no
    page_no += 1
    section = match.group(0)
    folio = f'<span class="pn"><b>{page_no:02d}</b> / {n_pages}</span>'
    return re.sub(r'<span class="pn">.*?</span>', folio, section, count=1, flags=re.S)

pages = page_pattern.sub(renumber_page, pages)

head = """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>接口测试六步入门 · 讲师演示版</title>
<link rel="stylesheet" href="handbook.css">
</head>
<body>
<svg width="0" height="0" style="position:absolute" aria-hidden="true"><defs>
<marker id="ar" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M0,0 L10,5 L0,10 z" fill="#46535e"/></marker>
<marker id="arA" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M0,0 L10,5 L0,10 z" fill="#bd4a30"/></marker>
<marker id="arT" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M0,0 L10,5 L0,10 z" fill="#12636b"/></marker>
<marker id="arG" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M0,0 L10,5 L0,10 z" fill="#a77928"/></marker>
<marker id="arM" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M0,0 L10,5 L0,10 z" fill="#8a8f93"/></marker>
</defs></svg>
"""
tail = "\n</body>\n</html>\n"
html = head + pages + tail
(here / "handbook.html").write_text(html, encoding="utf-8")

# overflow checker copy: runs JS and replaces body with JSON report
check_script = """<script>
window.addEventListener('load', () => {
  const out = [];
  document.querySelectorAll('.page').forEach((p, i) => {
    const body = p.querySelector('.pb');
    if (!body) return;
    const pr = p.getBoundingClientRect();
    const br = body.getBoundingClientRect();
    let maxBottom = br.top, worst = null;
    body.querySelectorAll('*').forEach(el => {
      const r = el.getBoundingClientRect();
      if (r.height > 0 && r.bottom > maxBottom) {
        maxBottom = r.bottom;
        worst = (el.tagName + '.' + (el.className && el.className.baseVal !== undefined ? el.className.baseVal : (el.className || ''))).slice(0, 60);
      }
    });
    const overScroll = body.scrollHeight - body.clientHeight;
    const overBottom = Math.round((maxBottom - br.bottom) * 100) / 100;
    out.push({page: p.id || ('idx' + (i+1)), id: i+1, overScroll, overBottom, worst: worst || '', bodyH: Math.round(br.height*10)/10});
  });
  const pre = document.createElement('pre');
  pre.id = 'overflow-report';
  pre.textContent = JSON.stringify(out);
  document.body.innerHTML = '';
  document.body.appendChild(pre);
});
</script>"""
(here / "check.html").write_text(html.replace("</body>", check_script + "\n</body>"), encoding="utf-8")

# preview copy: show a single page selected by location.hash (#5)
preview_script = """<style>
body{background:#8c8a85;}
.page{display:none !important;margin:0 auto;box-shadow:0 8px 30px rgba(0,0,0,.25);}
.page.show{display:flex !important;}
</style>
<script>
window.addEventListener('load', () => {
  const n = (location.hash || '#1').slice(1);
  const el = document.querySelectorAll('.page')[Number(n)-1];
  if (el) el.classList.add('show');
});
</script>"""
(here / "preview.html").write_text(html.replace("</head>", preview_script + "\n</head>"), encoding="utf-8")

print(f"built handbook.html: {n_pages} pages, {len(html)} chars")
