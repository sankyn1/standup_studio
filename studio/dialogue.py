"""Parse multi-character dialogue scripts and infer listener reactions."""
import re

from .character import Character
from .expressions import resolve
from .script_parse import parse_script

CAST_COLORS = ["#ff4fa3", "#3dd7ff", "#ffb84d", "#3ddc97"]
_PREFIX_RE = re.compile(r"^\s*([A-Za-z0-9_ .-]{1,40}):\s*(.*)$")

_REACT_TABLE = {
    "laughing": ("laughing", "smirk", "wink"),
    "wink": ("smirk", "laughing", "deadpan"),
    "shocked": ("shocked", "confused", "smirk"),
    "point": ("shocked", "confused", "thinking"),
    "angry": ("shocked", "confused", "deadpan"),
    "sad": ("sad", "thinking", "deadpan"),
    "confused": ("thinking", "smirk", "confused"),
    "shrug": ("smirk", "thinking", "deadpan"),
    "thinking": ("thinking", "deadpan", "confused"),
    "smirk": ("deadpan", "thinking", "smirk"),
    "deadpan": ("thinking", "deadpan", "smirk"),
}


def _norm(s):
    return re.sub(r"[\s_]+", " ", (s or "").strip().lower())


def infer_reactions(speaker_expr, speaker_text, listener_ids, valid_by_char, turn_idx=0):
    """Choose varied, natural reaction expressions for non-speaking cast members."""
    key = speaker_expr
    if key in ("deadpan", "smirk") and (speaker_text or "").rstrip().endswith("!"):
        key = "shocked"
    palette = _REACT_TABLE.get(key, ("deadpan", "thinking", "smirk"))
    out = {}
    for pos, cid in enumerate(listener_ids):
        want = palette[(pos + turn_idx) % len(palette)]
        out[cid] = resolve(want, valid_by_char[cid])
    return out


def parse_dialogue(script_text, cast, tag_map, max_chars=46, breaks=True):
    """Parse `Speaker: [tag] line` dialogue into timed caption chunks with speaker & reactions.

    `cast` is a list of dicts with at least `char` (character id) and optional `name`/`expressions`.
    """
    if not cast or len(cast) < 2 or len(cast) > 4:
        raise ValueError("Pick between 2 and 4 characters for a conversation.")

    cast_ids = [c["char"] for c in cast]
    if len(set(cast_ids)) != len(cast_ids):
        raise ValueError("Each slot in the cast must be a different character.")

    valid_by_char = {}
    aliases = {}
    for idx, c in enumerate(cast):
        cid = c["char"]
        exprs = set(c["expressions"]) if c.get("expressions") else set(Character(cid).names())
        name = c.get("name") or Character(cid).name
        valid_by_char[cid] = exprs
        aliases[_norm(cid)] = cid
        aliases[_norm(name)] = cid
        aliases[f"speaker {idx + 1}"] = cid
        aliases[f"char {idx + 1}"] = cid

    lines = [ln for ln in (script_text or "").splitlines() if ln.strip()]
    if not lines:
        raise ValueError("The dialogue script is empty.")

    # Group consecutive lines belonging to the same speaker before splitting into caption chunks
    turns = []
    cur_speaker = cast_ids[0]
    for ln in lines:
        m = _PREFIX_RE.match(ln)
        body = ln.strip()
        if m:
            cand = _norm(m.group(1))
            if cand in aliases:
                cur_speaker = aliases[cand]
                body = m.group(2).strip()
        if not body:
            continue
        if turns and turns[-1][0] == cur_speaker:
            turns[-1][1] += "\n" + body
        else:
            turns.append([cur_speaker, body])

    chunks = []
    for turn_idx, (speaker, body) in enumerate(turns):
        parsed = parse_script(body, tag_map, valid_by_char[speaker], max_chars=max_chars, breaks=breaks)
        listeners = [cid for cid in cast_ids if cid != speaker]
        for ci, ch in enumerate(parsed):
            ch["speaker"] = speaker
            ch["reactions"] = infer_reactions(ch["expr"], ch["text"], listeners, valid_by_char, turn_idx + ci)
            chunks.append(ch)
        if breaks and parsed and turn_idx < len(turns) - 1:
            if chunks[-1].get("gap") != "pause":
                chunks[-1]["gap"] = "turn"

    if not chunks:
        raise ValueError("The dialogue script has no spoken lines.")
    return chunks
