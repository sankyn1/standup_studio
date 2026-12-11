import os, tempfile
from .config import load_tag_map
from .character import Character
from . import audio as A
from . import script_parse as SP
from . import align as AL
from . import dialogue as DL
from . import tts


def _hindi_share(script_text):
    """Fraction of the spoken letters (tags left out) that are Devanagari."""
    letters = [c for c in SP.TAG_RE.sub("", script_text) if c.isalpha() or "\u0900" <= c <= "\u097f"]
    return sum("\u0900" <= c <= "\u097f" for c in letters) / max(1, len(letters))


def _captions(script_text, char_name, max_chars, breaks=False):
    ch = Character(char_name)
    if _hindi_share(script_text) > 0.3:
        max_chars = int(max_chars * 0.8)          # Hindi script is wider on screen
    chunks = SP.parse_script(script_text, load_tag_map(), set(ch.names()), max_chars=max_chars, breaks=breaks)
    if not chunks:
        raise ValueError("The script is empty. Paste the words to be spoken.")
    return chunks


def speak(script_text, char_name, voice_id, speed, out_path, max_chars=46, progress=None):
    """Make the audio from the script. Returns (chunks, timing, notes, duration)."""
    if progress:
        progress(0.02, "Preparing voice model...")
    chunks = _captions(script_text, char_name, max_chars, breaks=True)
    rate, say = tts.speaker(voice_id, speed)
    def _on_chunk(done, total, msg):
        if progress:
            progress(0.05 + 0.90 * (done / max(total, 1)), msg)
    timing, dur = tts.synthesize(chunks, rate, say, out_path, progress=_on_chunk)
    notes = []
    if tts.voice_lang(voice_id).startswith("hi") and _hindi_share(script_text) < 0.5:
        notes.append("These voices are Hindi: words typed in Roman letters are read as if they were English. "
                     "For a natural sound, write the Hindi in \u0926\u0947\u0935\u0928\u093e\u0917\u0930\u0940.")
    return chunks, timing, notes, dur


def speak_dialogue(script_text, cast, out_path, max_chars=46, progress=None):
    """Synthesize a multi-character conversation. Returns (chunks, timing, notes, duration)."""
    if progress:
        progress(0.02, "Preparing cast voices...")
    chunks = DL.parse_dialogue(script_text, cast, load_tag_map(), max_chars=max_chars, breaks=True)
    speakers = {c["char"]: tts.speaker(c["voice"], c.get("speed", "normal")) for c in cast}
    def _on_chunk(done, total, msg):
        if progress:
            progress(0.05 + 0.90 * (done / max(total, 1)), msg)
    timing, dur = tts.synthesize_dialogue(chunks, speakers, out_path, progress=_on_chunk)
    notes = []
    hindi_chars = {c["char"] for c in cast if tts.voice_lang(c["voice"]).startswith("hi")}
    if hindi_chars:
        hi_text = " ".join(ch["text"] for ch in chunks if ch["speaker"] in hindi_chars)
        if hi_text and _hindi_share(hi_text) < 0.5:
            notes.append("Hindi voices read Roman letters as English. Write Hindi lines in \u0926\u0947\u0935\u0928\u093e\u0917\u0930\u0940 for natural pronunciation.")
    return chunks, timing, notes, dur


def analyze(audio_path, script_text, char_name, mode="pauses", max_chars=46, whisper_model="small", language="hi", log=None):
    """Returns (chunks, timing, notes). chunks=[{'text','expr'}], timing=[[start,end],...]."""
    log = log or (lambda m: None)
    chunks = _captions(script_text, char_name, max_chars)
    x = A.decode_mono16k(audio_path)
    dur = len(x) / 16000.0
    st, en = A.silences(audio_path)
    notes = []
    timing = None
    if mode == "whisper":
        try:
            log("Listening with Whisper (first run downloads the model)...")
            wav = os.path.join(tempfile.gettempdir(), "standup_tmp16k.wav")
            A.write_wav16k(audio_path, wav)
            words = AL.whisper_words(wav, whisper_model, language)
            timing = AL.align_whisper(chunks, words, st, en, dur)
            if timing is None:
                notes.append("Whisper heard fewer words than the script has, so pause matching was used instead.")
        except Exception as e:
            notes.append(f"Whisper was not available ({type(e).__name__}: {e}). Pause matching was used instead.")
    if timing is None:
        log("Matching captions to pauses...")
        timing = AL.align_pauses(chunks, st, en, dur)
    return chunks, timing, notes, dur
