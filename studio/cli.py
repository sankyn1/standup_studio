import argparse, os, time
from .pipeline import analyze
from .render import render_video
from .character import list_characters
from .config import OUT_DIR


def main():
    ap = argparse.ArgumentParser(description="Make a lip-synced Reel from audio + script")
    ap.add_argument("--audio", required=True)
    ap.add_argument("--script", required=True, help="text file with your script (ElevenLabs [tags] allowed)")
    ap.add_argument("--out", default=None)
    ap.add_argument("--character", default=(list_characters() or ["mic_bhai"])[0])
    ap.add_argument("--mode", choices=["pauses", "whisper"], default="pauses")
    ap.add_argument("--preview", type=float, default=None, help="render only the first N seconds")
    ap.add_argument("--workers", type=int, default=None)
    ap.add_argument("--end-text", default="Tag the friend who needs to hear this")
    ap.add_argument("--sign", default="ROAST NIGHT")
    ap.add_argument("--spoiler", default="")
    ap.add_argument("--no-stage-fx", action="store_true", help="disable moving stage lights and audience")
    ap.add_argument("--no-laugh", action="store_true", help="disable automatic crowd laughter and applause")
    ap.add_argument("--laugh-volume", type=float, default=0.42, help="crowd laughter volume (0.0 to 1.0)")
    ap.add_argument("--aspect", choices=["9:16", "16:9"], default="9:16", help="video aspect ratio (9:16 Reels or 16:9 YouTube)")
    ap.add_argument("--bg", choices=["brick", "curtain", "neon_brick", "minimal"], default="brick")
    ap.add_argument("--lighting", choices=["club", "warm", "neon", "none"], default=None)
    ap.add_argument("--audience", choices=["cheering", "subtle", "none"], default=None)
    ap.add_argument("--audience-pos", choices=["bottom", "sides", "low"], default="bottom")
    ap.add_argument("--no-watermark", action="store_true")
    ap.add_argument("--watermark-name", default="Mic Down")
    ap.add_argument("--watermark-handle", default="@micd.own")
    ap.add_argument("--watermark-pos", choices=["top-left", "top-right", "bottom-left", "bottom-right", "center-top"], default="top-right")
    a = ap.parse_args()
    text = open(a.script, encoding="utf-8").read()
    chunks, timing, notes, dur = analyze(a.audio, text, a.character, a.mode, log=print)
    for n in notes:
        print("NOTE:", n)
    for i, (c, t) in enumerate(zip(chunks, timing)):
        print(f"{i+1:3d} {t[0]:7.2f}-{t[1]:7.2f} {c['expr']:8s} {c['text']}")
    out = a.out or os.path.join(OUT_DIR, os.path.splitext(os.path.basename(a.audio))[0] + ".mp4")
    t0 = time.time()
    render_video(a.audio, chunks, timing, a.character, out, end_text=a.end_text, sign_text=a.sign, spoiler_text=a.spoiler,
                 preview_seconds=a.preview, workers=a.workers, stage_fx=not a.no_stage_fx,
                 auto_laugh=not a.no_laugh, laugh_volume=max(0.0, min(1.0, a.laugh_volume)), aspect=a.aspect,
                 bg_style=a.bg, lighting=a.lighting, audience_type=a.audience, audience_pos=a.audience_pos,
                 watermark_on=not a.no_watermark, watermark_name=a.watermark_name,
                 watermark_handle=a.watermark_handle, watermark_pos=a.watermark_pos,
                 progress=lambda f, m="": print(f"{f*100:5.1f}% {m}", flush=True) if m else None)
    print("Saved", out, f"in {time.time()-t0:.0f}s")


if __name__ == "__main__":
    main()
