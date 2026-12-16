"""Render caption / sign / end-card images with Chromium (handles Hindi conjuncts correctly)."""
import os, base64, html, json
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
.c.pop-all .w{color:#ffd24c;text-shadow:0 3px 0 #000,0 0 12px rgba(255,210,76,.55)}
.c.hook.pop-all .w{color:#fff;text-shadow:0 3px 0 #000,0 0 12px rgba(255,210,76,.85)}
.cinema{font-family:P,D,'DejaVu Sans',sans-serif;font-weight:800;font-size:38px;line-height:1.35;color:#fff;text-align:center;
   max-width:980px;padding:10px 26px;border-radius:14px;background:rgba(8,8,12,.76);text-shadow:0 2px 4px #000}
.cinema.hook{color:#ffd24c;border:2px solid rgba(255,204,51,.50)}
.cinema.pop-all .w{color:#ffd24c;text-shadow:0 2px 4px #000,0 0 10px rgba(255,210,76,.55)}
.cinema.hook.pop-all .w{color:#fff;text-shadow:0 2px 4px #000,0 0 10px rgba(255,210,76,.85)}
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
.cover-card{display:inline-flex;flex-direction:column;align-items:center;gap:6px;padding:14px 28px;border-radius:20px;
  background:rgba(10,8,14,.84);border:3px solid #ffd24c;box-shadow:0 8px 26px rgba(0,0,0,.62);max-width:920px;text-align:center}
.cover-eyebrow{font-family:P,D,'DejaVu Sans',sans-serif;font-weight:800;font-size:22px;letter-spacing:1.4px;text-transform:uppercase;color:#ff8ec7}
.cover-title{font-family:P,D,'DejaVu Sans',sans-serif;font-weight:800;font-size:50px;line-height:1.15;color:#ffd24c;text-shadow:0 3px 0 #000}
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


def word_schedule(text, t0, t1):
    """Map spoken words in `text` onto `(start, end)` intervals across `[t0, t1]`."""
    words = (text or "").split()
    n = len(words)
    if n <= 1 or t1 <= t0:
        return [(float(t0), float(t1))]
    weights = [max(2.0, float(sum(ch.isalnum() for ch in w)) + 0.8) for w in words]
    tot = sum(weights)
    dur = float(t1) - float(t0)
    out = []
    cur = float(t0)
    for idx, wt in enumerate(weights):
        nxt = float(t1) if idx == n - 1 else cur + dur * (wt / tot)
        out.append((cur, nxt))
        cur = nxt
    return out


def _cap_html(cls, text, spk=None, wrap_words=False):
    words = (text or "").split()
    if wrap_words and len(words) >= 2:
        spans = " ".join(f"<span class='w'>{html.escape(w)}</span>" for w in words)
    else:
        spans = html.escape(text or "")
    if cls.startswith("cinema") and spk:
        sname, scol = spk
        return f"<div class='{cls}'><b style='color:{html.escape(scol)}'>{html.escape(sname)}:</b>{spans}</div>"
    if spk:
        sname, scol = spk
        return (
            f"<div class='cap-wrap'><div class='spk' style='background:{html.escape(scol)}'>"
            f"{html.escape(sname)}</div><div class='{cls}'>{spans}</div></div>"
        )
    return f"<div class='{cls}'>{spans}</div>"


def render_images(out_dir, chunk_texts, end_text="", sign_text="", spoiler_text="",
                  watermark_name="", watermark_handle="", chunk_speakers=None, subtitle_style="reel",
                  hook_emphasis=True, word_pop=True):
    """Writes c0.png.. c{n-1}.png (+ optional c{i}_pop.png & word_boxes.json for karaoke pop, end/sign/spoiler)."""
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
        want_pop = bool(word_pop and 2 <= len((t or "").split()) <= 16)
        items.append((f"c{i}", _cap_html(cls_i, t, spk, wrap_words=want_pop), want_pop))
    if end_text.strip():
        items.append(("end", _cap_html(cap_cls, end_text), False))
    if sign_text.strip():
        items.append(("sign", _cap_html("s", sign_text), False))
    if spoiler_text.strip():
        items.append(("spoiler", _cap_html("r", spoiler_text), False))

    wm_n = (watermark_name or "").strip()
    wm_h = (watermark_handle or "").strip()
    has_wm = bool(wm_n or wm_h)
    if has_wm:
        if wm_h and not wm_h.startswith("@"):
            wm_h = "@" + wm_h
        n_html = f"<span class='wm-name'>{html.escape(wm_n)}</span>" if wm_n else ""
        h_html = f"<span class='wm-id'>{html.escape(wm_h)}</span>" if wm_h else ""
        wm_inner = f"<div class='wm'>{_IG_SVG}<span class='wm-txt'>{n_html}{h_html}</span></div>"
    else:
        wm_inner = ""

    css = CSS % {"p": _b64("Poppins-ExtraBold.woff2"), "d": _b64("NotoSansDevanagari-ExtraBold.woff2")}
    shell = f"<!doctype html><html><head><style>{css}</style></head><body><div id='w'></div></body></html>"
    word_boxes = {}

    with sync_playwright() as pw:
        try:
            browser = pw.chromium.launch()
        except Exception as e:
            raise RuntimeError("Chromium is missing. Run once: playwright install chromium") from e
        page = browser.new_page(viewport={"width": 1080, "height": 400}, device_scale_factor=1)
        page.set_content(shell, wait_until="load")
        page.evaluate("() => document.fonts.ready")
        for name, body, want_pop in items:
            page.evaluate("b => { document.getElementById('w').innerHTML = b; }", body)
            page.screenshot(path=os.path.join(out_dir, name + ".png"), omit_background=True, animations="disabled")
            if want_pop:
                boxes = page.evaluate("""() => {
                    const els = [...document.querySelectorAll('#w .w')];
                    const raw = els.map(el => {
                        const r = el.getBoundingClientRect();
                        return {x0: r.left, y0: r.top, x1: r.right, y1: r.bottom};
                    });
                    return raw.map((b, idx) => {
                        let x0 = Math.floor(b.x0) - 2, x1 = Math.ceil(b.x1) + 2;
                        if (idx > 0 && Math.abs(raw[idx-1].y0 - b.y0) < 12)
                            x0 = Math.max(x0, Math.floor((raw[idx-1].x1 + b.x0) * 0.5));
                        if (idx + 1 < raw.length && Math.abs(raw[idx+1].y0 - b.y0) < 12)
                            x1 = Math.min(x1, Math.ceil((b.x1 + raw[idx+1].x0) * 0.5));
                        return [Math.max(0, x0), Math.max(0, Math.floor(b.y0) - 4), Math.min(1080, x1), Math.min(400, Math.ceil(b.y1) + 4)];
                    });
                }""")
                page.evaluate("() => { const el = document.querySelector('#w .c, #w .cinema'); if (el) el.classList.add('pop-all'); }")
                page.screenshot(path=os.path.join(out_dir, name + "_pop.png"), omit_background=True, animations="disabled")
                word_boxes[name] = boxes
        if has_wm:
            page.evaluate("b => { document.getElementById('w').innerHTML = b; }", wm_inner)
            page.locator("#w > .wm").screenshot(path=os.path.join(out_dir, "watermark.png"), omit_background=True, animations="disabled")
        browser.close()


def render_cover_badge(out_png, title_text, eyebrow="NEW EPISODE"):
    """Render a transparent high-contrast cover title card PNG (`Poppins` + `Devanagari`) for grid thumbnails."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as e:
        raise RuntimeError("Playwright is not installed.") from e
    os.makedirs(os.path.dirname(os.path.abspath(out_png)), exist_ok=True)
    clean_title = (title_text or "Comedy Short").strip()[:72]
    clean_eye = (eyebrow or "").strip()[:36]
    eye_html = f"<div class='cover-eyebrow'>{html.escape(clean_eye)}</div>" if clean_eye else ""
    body = f"<div class='cover-card'>{eye_html}<div class='cover-title'>{html.escape(clean_title)}</div></div>"
    css = CSS % {"p": _b64("Poppins-ExtraBold.woff2"), "d": _b64("NotoSansDevanagari-ExtraBold.woff2")}
    doc = f"<!doctype html><html><head><style>{css}</style></head><body><div id='w'>{body}</div></body></html>"
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1080, "height": 400}, device_scale_factor=1)
        page.set_content(doc, wait_until="load")
        page.evaluate("() => document.fonts.ready")
        page.locator("#w > .cover-card").screenshot(path=out_png, omit_background=True, animations="disabled")
        browser.close()
    return out_png
    if word_boxes:
        with open(os.path.join(out_dir, "word_boxes.json"), "w", encoding="utf-8") as f:
            json.dump(word_boxes, f)


def load_word_variants(caps_dir, chunk_idx, text, t0, t1, scale_fn=None):
    """Build in-memory `(word_end_t, rgba_arr)` frames from `c{i}.png`, `c{i}_pop.png` & `word_boxes.json`."""
    import numpy as np
    from PIL import Image

    meta_p = os.path.join(caps_dir, "word_boxes.json")
    pop_p = os.path.join(caps_dir, f"c{chunk_idx}_pop.png")
    base_p = os.path.join(caps_dir, f"c{chunk_idx}.png")
    if not (os.path.isfile(meta_p) and os.path.isfile(pop_p) and os.path.isfile(base_p)):
        return []
    with open(meta_p, encoding="utf-8") as f:
        boxes = json.load(f).get(f"c{chunk_idx}") or []
    if not boxes:
        return []
    base = np.array(Image.open(base_p).convert("RGBA"))
    pop = np.array(Image.open(pop_p).convert("RGBA"))
    sched = word_schedule(text, t0, t1)
    n = min(len(boxes), len(sched))
    out = []
    for wi in range(n):
        x0, y0, x1, y1 = [int(v) for v in boxes[wi]]
        frame_im = base.copy()
        if x1 > x0 and y1 > y0:
            frame_im[y0:y1, x0:x1] = pop[y0:y1, x0:x1]
        if scale_fn is not None:
            frame_im = scale_fn(frame_im)
        out.append((sched[wi][1], frame_im))
    return out
