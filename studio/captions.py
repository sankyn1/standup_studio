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
.cap-wrap{display:flex;flex-direction:column;align-items:center;gap:8px;max-width:940px}
.spk{font-family:P,D,'DejaVu Sans',sans-serif;font-weight:800;font-size:28px;letter-spacing:.6px;
     color:#130812;padding:4px 18px;border-radius:999px;box-shadow:0 3px 10px rgba(0,0,0,.45)}
.c{font-family:P,D,'DejaVu Sans',sans-serif;font-weight:800;font-size:58px;line-height:1.3;color:#fff;text-align:center;
   max-width:940px;padding:16px 34px;border-radius:26px;background:rgba(10,8,8,.64);text-shadow:0 3px 0 #000,0 0 12px #000}
.c.hook{color:#ffd24c;border:3px solid rgba(255,204,51,.55);background:rgba(12,8,8,.78)}
.cinema{font-family:P,D,'DejaVu Sans',sans-serif;font-weight:800;font-size:38px;line-height:1.35;color:#fff;text-align:center;
   max-width:980px;padding:10px 26px;border-radius:14px;background:rgba(8,8,12,.76);text-shadow:0 2px 4px #000}
.cinema.hook{color:#ffd24c;border:2px solid rgba(255,204,51,.50)}
.cinema b{font-weight:800;margin-right:8px}
.s{font-family:P,D,'DejaVu Sans',sans-serif;font-weight:800;font-size:66px;letter-spacing:8px;color:#ffe9f2;
   text-shadow:0 0 8px #ff4fa3,0 0 22px #ff4fa3,0 0 46px #ff2f8f;border:6px solid #ffd0e6;border-radius:18px;padding:10px 34px;
   box-shadow:0 0 14px #ff4fa3,inset 0 0 14px #ff4fa3}
.r{font-family:P,D,'DejaVu Sans',sans-serif;font-weight:800;font-size:44px;letter-spacing:5px;color:#fff0ea;
   text-shadow:0 0 8px #ff3b2f,0 0 24px #ff3b2f;border:5px solid #ff8a7a;border-radius:14px;padding:6px 28px;
   background:rgba(60,8,6,.55);box-shadow:0 0 14px #ff3b2f}
.wm{display:inline-flex;align-items:center;gap:12px;padding:10px 20px;border-radius:999px;
    background:rgba(12,8,14,.62);border:2px solid rgba(255,255,255,.22);
    box-shadow:0 4px 18px rgba(0,0,0,.45);font-family:P,D,'DejaVu Sans',sans-serif;color:#fff;white-space:nowrap}
.wm-ig{width:28px;height:28px;flex:none}
.wm-txt{display:flex;align-items:baseline;gap:10px;line-height:1.1}
.wm-name{font-size:25px;font-weight:800;letter-spacing:.3px;color:#fff}
.wm-id{font-size:22px;font-weight:800;color:#ff8ec7}
"""

_IG_SVG = (
    "<svg class='wm-ig' viewBox='0 0 24 24' fill='none' xmlns='http://www.w3.org/2000/svg'>"
    "<defs><linearGradient id='ig' x1='0' y1='24' x2='24' y2='0' gradientUnits='userSpaceOnUse'>"
    "<stop offset='0%' stop-color='#ffb84d'/><stop offset='50%' stop-color='#ff4fa3'/><stop offset='100%' stop-color='#8a5cff'/>"
    "</linearGradient></defs>"
    "<rect x='2' y='2' width='20' height='20' rx='6' stroke='url(#ig)' stroke-width='2.4'/>"
    "<circle cx='12' cy='12' r='4.6' stroke='url(#ig)' stroke-width='2.2'/>"
    "<circle cx='17.5' cy='6.5' r='1.3' fill='#ff8ec7'/>"
    "</svg>"
)


def render_images(out_dir, chunk_texts, end_text="", sign_text="", spoiler_text="",
                  watermark_name="", watermark_handle="", chunk_speakers=None, subtitle_style="reel",
                  hook_emphasis=True):
    """Writes c0.png.. c{n-1}.png (+ end.png, sign.png, spoiler.png when text given) into out_dir."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as e:
        raise RuntimeError("Playwright is not installed. Run: pip install playwright && playwright install chromium") from e
    os.makedirs(out_dir, exist_ok=True)
    cap_cls = "cinema" if subtitle_style == "cinema" else "c"
    items = []
    for i, t in enumerate(chunk_texts):
        spk = chunk_speakers[i] if chunk_speakers and i < len(chunk_speakers) else None
        cls_i = f"{cap_cls} hook" if (hook_emphasis and i == 0) else cap_cls
        items.append((f"c{i}", cls_i, t, spk))
    if end_text.strip():
        items.append(("end", cap_cls, end_text, None))
    if sign_text.strip():
        items.append(("sign", "s", sign_text, None))
    if spoiler_text.strip():
        items.append(("spoiler", "r", spoiler_text, None))
    css = CSS % {"p": _b64("Poppins-ExtraBold.woff2"), "d": _b64("NotoSansDevanagari-ExtraBold.woff2")}
    with sync_playwright() as pw:
        try:
            browser = pw.chromium.launch()
        except Exception as e:
            raise RuntimeError("Chromium is missing. Run once: playwright install chromium") from e
        page = browser.new_page(viewport={"width": 1080, "height": 400}, device_scale_factor=1)
        for name, cls, text, spk in items:
            if cls.startswith("cinema") and spk:
                sname, scol = spk
                body = (f"<div class='{cls}'><b style='color:{html.escape(scol)}'>"
                        f"{html.escape(sname)}:</b>{html.escape(text)}</div>")
            elif spk:
                sname, scol = spk
                body = (f"<div class='cap-wrap'><div class='spk' style='background:{html.escape(scol)}'>"
                        f"{html.escape(sname)}</div><div class='{cls}'>{html.escape(text)}</div></div>")
            else:
                body = f"<div class='{cls}'>{html.escape(text)}</div>"
            page.set_content(f"<style>{css}</style><div id=w>{body}</div>")
            page.wait_for_timeout(60)
            page.screenshot(path=os.path.join(out_dir, name + ".png"), omit_background=True)
        wm_n = (watermark_name or "").strip()
        wm_h = (watermark_handle or "").strip()
        if wm_n or wm_h:
            if wm_h and not wm_h.startswith("@"):
                wm_h = "@" + wm_h
            n_html = f"<span class='wm-name'>{html.escape(wm_n)}</span>" if wm_n else ""
            h_html = f"<span class='wm-id'>{html.escape(wm_h)}</span>" if wm_h else ""
            page.set_content(f"<style>{css}</style><div class='wm'>{_IG_SVG}<span class='wm-txt'>{n_html}{h_html}</span></div>")
            page.wait_for_timeout(60)
            page.locator(".wm").screenshot(path=os.path.join(out_dir, "watermark.png"), omit_background=True)
        browser.close()
