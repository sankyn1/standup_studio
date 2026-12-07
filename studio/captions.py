"""Render caption / sign / end-card images with Chromium (handles Hindi conjuncts correctly)."""
import os, base64, html
from .config import FONT_DIR


def _b64(name):
    p = os.path.join(FONT_DIR, name)
    with open(p, "rb") as f:
        return base64.b64encode(f.read()).decode()


CSS = """
@font-face{font-family:P;src:url(data:font/woff2;base64,%(p)s);font-weight:800}
@font-face{font-family:D;src:url(data:font/woff2;base64,%(d)s);font-weight:800}
html,body{margin:0;background:transparent}
#w{width:1080px;height:400px;display:flex;align-items:center;justify-content:center}
.c{font-family:P,D,'DejaVu Sans',sans-serif;font-weight:800;font-size:58px;line-height:1.3;color:#fff;text-align:center;
   max-width:940px;padding:16px 34px;border-radius:26px;background:rgba(10,8,8,.64);text-shadow:0 3px 0 #000,0 0 12px #000}
.s{font-family:P,D,'DejaVu Sans',sans-serif;font-weight:800;font-size:66px;letter-spacing:8px;color:#ffe9f2;
   text-shadow:0 0 8px #ff4fa3,0 0 22px #ff4fa3,0 0 46px #ff2f8f;border:6px solid #ffd0e6;border-radius:18px;padding:10px 34px;
   box-shadow:0 0 14px #ff4fa3,inset 0 0 14px #ff4fa3}
.r{font-family:P,D,'DejaVu Sans',sans-serif;font-weight:800;font-size:44px;letter-spacing:5px;color:#fff0ea;
   text-shadow:0 0 8px #ff3b2f,0 0 24px #ff3b2f;border:5px solid #ff8a7a;border-radius:14px;padding:6px 28px;
   background:rgba(60,8,6,.55);box-shadow:0 0 14px #ff3b2f}
"""


def render_images(out_dir, chunk_texts, end_text="", sign_text="", spoiler_text=""):
    """Writes c0.png.. c{n-1}.png (+ end.png, sign.png, spoiler.png when text given) into out_dir."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as e:
        raise RuntimeError("Playwright is not installed. Run: pip install playwright && playwright install chromium") from e
    os.makedirs(out_dir, exist_ok=True)
    items = [(f"c{i}", "c", t) for i, t in enumerate(chunk_texts)]
    if end_text.strip():
        items.append(("end", "c", end_text))
    if sign_text.strip():
        items.append(("sign", "s", sign_text))
    if spoiler_text.strip():
        items.append(("spoiler", "r", spoiler_text))
    css = CSS % {"p": _b64("Poppins-ExtraBold.woff2"), "d": _b64("NotoSansDevanagari-ExtraBold.woff2")}
    with sync_playwright() as pw:
        try:
            browser = pw.chromium.launch()
        except Exception as e:
            raise RuntimeError("Chromium is missing. Run once: playwright install chromium") from e
        page = browser.new_page(viewport={"width": 1080, "height": 400}, device_scale_factor=1)
        for name, cls, text in items:
            page.set_content(f"<style>{css}</style><div id=w><div class='{cls}'>{html.escape(text)}</div></div>")
            page.wait_for_timeout(60)
            page.screenshot(path=os.path.join(out_dir, name + ".png"), omit_background=True)
        browser.close()
