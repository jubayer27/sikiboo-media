"""Render Sikiboo-branded post graphics (1080x1350) and Reel slides (1080x1920).

usage: python3 render.py spec.json OUT_DIR
spec.json = {
  "posts": [ {"name": "s1_topic", "brand": "sikiboo"|"uniapply", "tag": "IELTS WRITING",
              "title_html": "The perfect<br><span>4-paragraph</span> structure",   # <span> = purple gradient
              "sub": "Bangla/English subtitle",
              "items": [["1","Title","Bangla/English detail"], ...],               # 3-4 items
              "note": "optional tip line (HTML allowed)"} ],
  "reels": [ {"name": "r1_topic", "slides": [                                     # exactly 5 slides
              {"tag": "IELTS LISTENING", "title_html": "...", "sub": "..."},        # intro
              {"big": "01", "title_html": "...", "sub": "...", "note": "..."},     # points
              ...,
              {"title_html": "Save this &amp;<br><span>practise</span> daily ✅", "sub": "...", "note": "..."} ]} ]
}
Reel slide images are written as NAME_0.png .. NAME_4.png; then run make_reel.sh.
"""
import asyncio, os, sys
from playwright.async_api import async_playwright


CSS = """
*{margin:0;padding:0;box-sizing:border-box}
body{width:%(w)dpx;height:%(h)dpx;font-family:'Poppins','Hind Siliguri',sans-serif;
 background:#f5f2ff;color:#14063d;position:relative;overflow:hidden}
.bg1{position:absolute;width:900px;height:900px;border-radius:50%%;background:linear-gradient(135deg,#1a0a7a,#6a00ff);opacity:.10;right:-380px;top:-380px}
.bg2{position:absolute;width:520px;height:520px;border-radius:50%%;background:#6a00ff;opacity:.07;left:-220px;bottom:-220px}
.wm{position:absolute;right:64px;top:%(pad)dpx;height:120px;opacity:1}
.wrap{position:relative;padding:%(pad)dpx 80px;height:100%%;display:flex;flex-direction:column}
.tag{display:inline-block;background:linear-gradient(90deg,#1a0a7a,#6a00ff);color:#fff;font-weight:700;font-size:30px;
 padding:10px 26px;border-radius:40px;align-self:flex-start;letter-spacing:1px}
h1{font-size:%(h1)dpx;line-height:1.12;font-weight:800;margin:28px 0 14px;color:#14063d}
h1 span{background:linear-gradient(90deg,#2a0aa8,#7a1bff);-webkit-background-clip:text;background-clip:text;color:transparent}
.sub{font-family:'Hind Siliguri';font-size:36px;color:#4a4270;margin-bottom:30px;line-height:1.4}
.items{display:flex;flex-direction:column;gap:%(gap)dpx}
.item{background:#fff;color:#14063d;border-radius:28px;padding:20px 30px;display:flex;gap:26px;align-items:center;
 box-shadow:0 6px 24px rgba(60,20,160,.10);border:2px solid #ebe4ff}
.num{flex:none;width:78px;height:78px;border-radius:50%%;background:linear-gradient(135deg,#1a0a7a,#6a00ff);color:#fff;
 font-weight:800;font-size:34px;display:flex;align-items:center;justify-content:center}
.t{font-weight:700;font-size:38px;line-height:1.15}
.d{font-family:'Hind Siliguri';font-size:31px;color:#4a4270;line-height:1.35;margin-top:4px}
.note{font-family:'Hind Siliguri';font-size:31px;background:#ece5ff;border-left:8px solid #6a00ff;color:#14063d;
 padding:18px 24px;border-radius:12px;margin-top:24px;line-height:1.4}
.foot{display:flex;justify-content:space-between;align-items:center;margin-top:auto;padding-top:24px;font-size:30px;color:#4a4270}
.foot img{height:78px}
.big{font-size:150px;font-weight:800;line-height:1;background:linear-gradient(90deg,#2a0aa8,#7a1bff);-webkit-background-clip:text;background-clip:text;color:transparent}
"""

def page(w, h, body, pad=64, h1=68, gap=18):
    return f"<html><head><style>{CSS % dict(w=w,h=h,pad=pad,h1=h1,gap=gap)}</style></head><body><div class=bg1></div><div class=bg2></div><img class=wm src='file:///home/claude/sikiboo-media/tools/logo_icon_t.png'><div class=wrap>{body}</div></body></html>"

def items(lst):
    return "<div class=items>" + "".join(
        f"<div class=item><div class=num>{n}</div><div><div class=t>{t}</div><div class=d>{d}</div></div></div>"
        for n, t, d in lst) + "</div>"

def foot(brand):
    if brand == "sikiboo":
        b = "<img src='file:///home/claude/sikiboo-media/tools/logo_word_t.png'><div>IELTS tips every day 📚</div>"
    else:
        b = "<img src='file:///home/claude/sikiboo-media/tools/logo_word_t.png'><div><b>Uniapply Online</b> · Study in Malaysia 🇲🇾</div>"
    return f"<div class=foot>{b}</div>"


def post_html(p):
    body = f"<div class=tag>{p['tag']}</div><h1>{p['title_html']}</h1>"
    if p.get("sub"): body += f"<div class=sub>{p['sub']}</div>"
    body += items(p["items"])
    if p.get("note"): body += f"<div class=note>{p['note']}</div>"
    return page(1080, 1350, body + foot(p.get("brand", "sikiboo")))

def slide_html(sl):
    b = ""
    if sl.get("tag"): b += f"<div class=tag>{sl['tag']}</div>"
    if sl.get("big"): b += f"<div class=big>{sl['big']}</div>"
    b += f"<h1 style='font-size:{sl.get('size', 100)}px'>{sl['title_html']}</h1>"
    if sl.get("sub"): b += f"<div class=sub style='font-size:46px'>{sl['sub']}</div>"
    if sl.get("note"): b += f"<div class=note style='font-size:42px'>{sl['note']}</div>"
    return page(1080, 1920, f"<div style='flex:1;display:flex;flex-direction:column;justify-content:center'>{b}</div>" + foot("sikiboo"), pad=140, h1=96)

async def main(spec, out):
    os.makedirs(out, exist_ok=True)
    jobs = [(p["name"], post_html(p), 1080, 1350) for p in spec.get("posts", [])]
    for r in spec.get("reels", []):
        jobs += [(f"{r['name']}_{i}", slide_html(sl), 1080, 1920) for i, sl in enumerate(r["slides"])]
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
        pg = None; size = None
        for name, html, w, h in jobs:
            if size != (w, h):
                pg = await b.new_page(viewport={"width": w, "height": h}); size = (w, h)
            await pg.goto("file:///home/claude/sikiboo-media/tools/blank.html")
            await pg.set_content(html, wait_until="networkidle")
            await pg.evaluate("document.fonts.ready")
            await pg.screenshot(path=f"{out}/{name}.png")
            print("rendered", name)
        await b.close()

if __name__ == "__main__":
    import json
    asyncio.run(main(json.load(open(sys.argv[1])), sys.argv[2]))
