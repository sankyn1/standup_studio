"""Turn a script (with optional ElevenLabs [tags]) into caption chunks + an expression per chunk."""
import re
from .expressions import resolve

TAG_RE = re.compile(r"\[([^\]]+)\]")
END_RE = re.compile(r"(?<=[\.\!\?।…])\s+|(?<=,)\s+|(?<=—)\s*|(?<=\.\.\.)\s+")
ROTATE = ["smirk", "deadpan", "shrug", "smirk"]


def extract_emotion_and_spoken(text, tag_map=None):
    """Separate bracketed `[emotion]` tags from spoken dialogue text so tags are never read aloud.

    Returns `(emotion_or_none, clean_spoken_text)`.
    """
    raw = text or ""
    emotion = None
    for m in TAG_RE.finditer(raw):
        tag = m.group(1).strip().lower()
        if "pause" in tag or ":" in tag:
            continue
        if tag_map:
            for key, mapped in tag_map.items():
                if key in tag:
                    emotion = mapped
                    break
        else:
            emotion = tag
        if emotion:
            break
    spoken = re.sub(r"\s+", " ", TAG_RE.sub("", raw)).strip()
    return emotion, spoken


def _tag_to_expr(tag, tag_map, valid):
    t = tag.lower()
    for key, expr in tag_map.items():
        if key in t:
            if expr == "thinking" and expr not in valid:     # no stand-in: let punctuation decide
                continue
            return resolve(expr, valid)
    return None


def _split_text(text, max_chars, min_chars=14):
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return []
    parts = [p.strip() for p in END_RE.split(text) if p and p.strip()]
    out, cur = [], ""
    for p in parts:
        if not cur:
            cur = p
        elif len(cur) < min_chars or (len(cur) + 1 + len(p) <= max_chars and len(p) < min_chars):
            cur = cur + " " + p
        else:
            out.append(cur)
            cur = p
    if cur:
        if out and len(cur) < min_chars and len(out[-1]) + 1 + len(cur) <= max_chars * 1.3:
            out[-1] += " " + cur
        else:
            out.append(cur)
    final = []
    for c in out:   # break very long pieces near the middle at a space
        while len(c) > max_chars * 1.4:
            mid = len(c) // 2
            sp = [m.start() for m in re.finditer(" ", c)]
            if not sp:
                break
            cut = min(sp, key=lambda i: abs(i - mid))
            final.append(c[:cut].strip())
            c = c[cut:].strip()
        final.append(c)
    return final


def parse_script(text, tag_map, valid_exprs, max_chars=46, breaks=False):
    chunks = []   # dicts: text, expr (+ gap: "pause"/"para" after the line, when breaks=True)
    paragraphs = [p for p in re.split(r"\n\s*\n|\n", text.strip()) if p.strip()]
    for para in paragraphs:
        cur_expr = None
        pos = 0
        pieces = []   # (text, expr)
        pauses = set()   # indexes of pieces followed by a [pause]
        for m in TAG_RE.finditer(para):
            seg = para[pos:m.start()]
            if seg.strip():
                pieces.append((seg, cur_expr))
            if "pause" in m.group(1).lower() and pieces:
                pauses.add(len(pieces) - 1)
            e = _tag_to_expr(m.group(1), tag_map, valid_exprs)
            if e:
                cur_expr = e
            pos = m.end()
        tail = para[pos:]
        if tail.strip():
            pieces.append((tail, cur_expr))
        before = len(chunks)
        for n, (seg, expr) in enumerate(pieces):
            for c in _split_text(seg, max_chars):
                chunks.append({"text": c, "expr": expr})
            if breaks and n in pauses:
                chunks[-1]["gap"] = "pause"
        if breaks and len(chunks) > before:
            chunks[-1].setdefault("gap", "para")
    # fill the ones without a tag using punctuation, avoiding long repeats
    k = 0
    for i, c in enumerate(chunks):
        if c["expr"] is None:
            t = c["text"].rstrip("”\" ")
            if t.endswith("?"):
                e = "point"
            elif t.endswith("!"):
                e = "wink"
            elif t.endswith(("...", "…", "—")):
                e = "deadpan"
            else:
                e = ROTATE[k % len(ROTATE)]
                k += 1
            c["expr"] = resolve(e, valid_exprs)
        # no more than 3 identical expressions in a row
        if i >= 3 and all(chunks[j]["expr"] == c["expr"] for j in range(i - 3, i)):
            alts = [e for e in ("smirk", "deadpan", "wink", "point", "shrug") if e in valid_exprs and e != c["expr"]]
            if alts:
                c["expr"] = alts[i % len(alts)]
    return chunks
