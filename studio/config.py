import os, json

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONT_DIR = os.path.join(ROOT, "assets", "fonts")
SFX_DIR = os.path.join(ROOT, "assets", "sfx")
MUSIC_DIR = os.path.join(ROOT, "assets", "music")
BG_DIR = os.path.join(ROOT, "backgrounds")
CHAR_DIR = os.path.join(ROOT, "characters")
OUT_DIR = os.path.join(ROOT, "output")
DRAFT_DIR = os.path.join(ROOT, "drafts")
TTS_CACHE_DIR = os.path.join(DRAFT_DIR, "tts_cache")
CINEMA_PROJECT_DIR = os.path.join(ROOT, "cinema_projects")
CINEMA_CACHE_DIR = os.path.join(ROOT, "drafts", "cinema_cache")
VOICE_DIR = os.path.join(ROOT, "voices")
W, H, FPS = 1080, 1920, 30

# ElevenLabs-style [tags] in your script -> which expression image to show.
# Edit tag_map.json in the app folder to change this without touching code.
DEFAULT_TAG_MAP = {
    "deadpan": "deadpan",
    "serious": "deadpan",
    "calm": "deadpan",
    "tired": "deadpan",
    "flat": "deadpan",
    "conversational": "deadpan",
    "whisper": "deadpan",
    "sarcastic": "smirk",
    "smug": "smirk",
    "amused": "smirk",
    "annoyed": "angry",
    "frustrated": "angry",
    "sly": "smirk",
    "laugh": "laughing",
    "chuckle": "laughing",
    "giggle": "laughing",
    "teasing": "wink",
    "playful": "wink",
    "exaggerated": "wink",
    "cheeky": "wink",
    "energetic": "point",
    "dramatic": "point",
    "excited": "point",
    "shout": "point",
    "disbelief": "shocked",
    "shock": "shocked",
    "intense": "point",
    "sigh": "shrug",
    "exhale": "shrug",
    "relieved": "shrug",
    "confused": "confused",
    "shrug": "shrug",
    "sad": "sad",
    "angry": "angry",
    "thinking": "thinking",
    "curious": "thinking",
    "hmm": "thinking",
}


def load_tag_map():
    path = os.path.join(ROOT, "tag_map.json")
    if os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as f:
                return {k.lower(): v for k, v in json.load(f).items()}
        except Exception:
            pass
    return dict(DEFAULT_TAG_MAP)
