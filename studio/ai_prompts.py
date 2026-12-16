"""Shared AI Script Prompt generators tailored per Standup Studio screen, local audio engine & Virality/Humanizer skills."""
from .cinema_scenes import list_cinema_backgrounds
from .voxcpm_bridge import list_voxcpm_voices

_CONTENT_DIRECTOR_RULES = (
    "VIRALITY, RETENTION & HUMANIZER RULES (for scroll-stopping Reels & Movies):\n"
    "1. FIRST 3 SECONDS HOOK (Virality Rule): Line 1 MUST be <= 12 words and drop viewers straight into tension, an absurd problem, or a bold claim — NEVER start with 'Hi guys', 'Hello everyone', or 'Aaj hum baat karenge'.\n"
    "2. OPEN LOOP & RE-HOOK (Going Viral): Open an unsolved question/stakes in Turn 1, escalate with a mid-script twist (~halfway), hold the biggest punchline for the ending, and pay it off cleanly.\n"
    "3. HUMANIZER NATURAL SPEECH: Write crisp, spoken human comedy — zero AI clichés ('Let\\'s dive in', 'Here\\'s the thing', 'Not X, but Y', forced rule-of-three padding, or chatbot transitions).\n"
    "4. MUTE-FIRST PUNCH: Keep every caption beat short (6-14 words) and pair every spoken beat with a matching visual reaction, expression, or camera shot.\n"
)
_IG_POST_KIT_FOOTER = (
    "\nALSO PROVIDE BELOW (OUTSIDE the ```text block so one-click import stays clean):\n"
    "1. 3 A/B Hook Alternatives (under 10 words each + 3-word mute visual overlay)\n"
    "2. Instagram Caption (strong curiosity line 1 + 2 short lines + 1 clear CTA for @micd.own)\n"
    "3. First Comment: 12 tiered hashtags (3 broad, 5 mid, 4 niche) + 1 comment-bait question"
)

PROMPT_ENGINES = (
    ("en_kokoro", "English (Kokoro 82M)"),
    ("hi_kokoro", "Hindi / Hinglish (Kokoro Hindi)"),
    ("voxcpm_multi", "Hindi + English / Clones (VoxCPM)"),
    ("hi_piper", "Hindi Offline (Piper)"),
    ("all", "All Engines (Mixed)"),
)


def _voxcpm_list_str():
    vs = list_voxcpm_voices()
    return ", ".join(v["name"] for v in vs)


def _engine_voice_and_rules(engine):
    eng = (engine or "en_kokoro").lower().strip()
    vox_names = _voxcpm_list_str()

    if eng == "en_kokoro":
        voices = (
            "SELECTED AUDIO ENGINE — Kokoro 82M English ONLY:\n"
            "- Male: Kokoro Adam, Kokoro Michael, Kokoro Puck, Kokoro George\n"
            "- Female: Kokoro Heart, Kokoro Bella, Kokoro Emma"
        )
        rules = (
            "STRICT AUDIO & PRONUNCIATION RULES (Kokoro English):\n"
            "1. Write 100% pure spoken English ONLY. NEVER include Roman Hindi words (no 'yaar', 'bhai', 'kya', 'achha', 'mummy', 'arey').\n"
            "2. Spell out ALL numbers, times, symbols, and acronyms as spoken ('ten in the morning', 'fifteen minutes', 'two hundred dollars', 'H R', 'P D F' — NEVER '10 AM', '15', '$200', 'HR', 'lol', or emojis).\n"
            "3. Keep lines crisp (1–2 sentences) and use '...' or '[pause]' right before punchlines."
        )
        sample_lang = "English"
        sample_voices = ("Kokoro Adam", "Kokoro Heart")
    elif eng == "hi_kokoro":
        voices = (
            "SELECTED AUDIO ENGINE — Kokoro 82M Hindi ONLY:\n"
            "- Male: Kokoro Om, Kokoro Rishi\n"
            "- Female: Kokoro Ananya, Kokoro Kavya"
        )
        rules = (
            "STRICT AUDIO & PRONUNCIATION RULES (Kokoro Hindi):\n"
            "1. Write 100% of EVERY spoken word in PURE DEVANAGARI (हिंदी). Do NOT leave any English alphabet word inside spoken dialogue.\n"
            "2. Transliterate borrowed Hinglish/office/tech words phonetically in Devanagari: "
            "'office' -> 'ऑफ़िस', 'boss' -> 'बॉस', 'meeting' -> 'मीटिंग', 'laptop' -> 'लैपटॉप', 'salary' -> 'सैलरी', 'weekend' -> 'वीकेंड', 'bro' -> 'ब्रो', 'deadline' -> 'डेडलाइन'.\n"
            "3. Spell ALL numbers and acronyms in Devanagari words ('दस बजे', 'पाँच मिनट', 'सौ प्रतिशत', 'एच आर' — NEVER digits '10', '5', English letters, or emojis inside speech).\n"
            "4. Use Hindi danda '।' and '...' or '[pause]' for sharp comic timing; keep bracket tags in English ([smug], [shock], [laugh], [angry], [pause])."
        )
        sample_lang = "Hindi (Devanagari)"
        sample_voices = ("Kokoro Om", "Kokoro Ananya")
    elif eng == "voxcpm_multi":
        voices = (
            "SELECTED AUDIO ENGINE — Local VoxCPM2 / Cloned Voices (Multilingual Hindi + English):\n"
            f"- Available voices: {vox_names}"
        )
        rules = (
            "STRICT AUDIO & PRONUNCIATION RULES (VoxCPM2):\n"
            "1. Characters may speak pure English, pure Devanagari Hindi, OR natural mixed Hindi+English (write Hindi words in Devanagari 'अरे यार, मेरी morning meeting अभी तक ख़त्म नहीं हुई!' — never ambiguous Roman 'kya/bhai/tum').\n"
            "2. Spell out digits, times, and abbreviations naturally ('ten thirty in the morning', 'साढ़े दस बजे', NEVER '10:30 AM', 'HR', emojis, or hashtags).\n"
            "3. Keep each dialogue line concise (8 to 20 spoken words) with vivid emotional tags ([smug], [shock], [angry], [laugh], [sad]) so diffusion speech stays fast and expressive."
        )
        sample_lang = "Hindi + English"
        sample_voices = ("VoxCPM Expressive", "VoxCPM Natural")
    elif eng == "hi_piper":
        voices = (
            "SELECTED AUDIO ENGINE — Piper Offline Hindi ONLY:\n"
            "- Male: Rohan, Pratham | Female: Priyamvada"
        )
        rules = (
            "STRICT AUDIO & PRONUNCIATION RULES (Piper Hindi):\n"
            "1. Write 100% pure Devanagari Hindi in clean, grammatically complete sentences ending with '।' or '?'.\n"
            "2. NEVER put English letters, numbers/digits, emojis, or trailing '...' fragments — spell every number and borrowed word phonetically in Devanagari ('पंद्रह', 'फ़ोन', 'बॉस', 'ऑफ़िस').\n"
            "3. Limit each line to 1 clear sentence so Piper's steady pace sounds clean."
        )
        sample_lang = "Hindi (Devanagari)"
        sample_voices = ("Rohan", "Priyamvada")
    else:
        voices = (
            "AVAILABLE VOICES (pick exact voice matching language):\n"
            "- Pure English (Kokoro 82M): Kokoro Adam, Kokoro Michael, Kokoro Puck, Kokoro George (M) | Kokoro Heart, Kokoro Bella, Kokoro Emma (F)\n"
            "- Pure Devanagari Hindi (Kokoro 82M): Kokoro Om, Kokoro Rishi (M) | Kokoro Ananya, Kokoro Kavya (F)\n"
            f"- Multilingual / Cloned (Local VoxCPM): {vox_names}"
        )
        rules = (
            "STRICT TTS PRONUNCIATION RULES:\n"
            "1. Keep English voice characters in 100% spoken English, Hindi voice characters in 100% Devanagari Hindi (transliterate Hinglish like 'ऑफ़िस', 'बॉस'), or use VoxCPM voices for mixed Devanagari+English.\n"
            "2. Spell out ALL numbers, times, and acronyms as spoken ('ten in the morning', 'H R', 'दस बजे' — NEVER '10 AM', 'HR', emojis, or raw digits)."
        )
        sample_lang = "English"
        sample_voices = ("Kokoro Adam", "Kokoro Heart")

    return voices, rules, sample_lang, sample_voices


def build_standup_prompt(engine="en_kokoro", char_name="Mic Bhai"):
    """Prompt tailored for the Solo Create (#create) standup screen."""
    voices, rules, lang_label, (v1, _v2) = _engine_voice_and_rules(engine)
    if engine in ("hi_kokoro", "hi_piper"):
        ex = (
            "[deadpan] कल रात मैंने सोचा कि सुबह छह बजे उठकर दौड़ने जाऊँगा। [pause]\n"
            "[smug] फिर सुबह अलार्म बजा, और मैंने तय किया कि ज़िंदगी बहुत छोटी है। [laugh]\n"
            "[shock] सीधा ग्यारह बजे बॉस के फ़ोन से नींद खुली!"
        )
    elif engine == "voxcpm_multi":
        ex = (
            "[deadpan] अरे यार, मैंने आज सुबह office जल्दी पहुँचने का plan बनाया था। [pause]\n"
            "[shock] फिर Google Maps ने बोला, आज आपका रास्ता एक घंटे ज़्यादा लेगा!"
        )
    else:
        ex = (
            "[deadpan] Yesterday I set five alarms for six in the morning. [pause]\n"
            "[smug] I turned off four in my sleep and negotiated with the fifth like a hostage crisis. [laugh]\n"
            "[shock] Then I woke up at eleven to twelve missed calls from my manager!"
        )

    return f"""Write a punchy 45 to 75 second solo standup comedy monologue formatted for Standup Studio (Create screen).

CHARACTER: {char_name}
RECOMMENDED VOICE TO PICK IN CREATE SCREEN: {v1}
{voices}

SCREEN FORMAT RULES (IMPORTANT — SOLO REEL FORMAT):
- Output ONLY the monologue script inside ONE ```text code block (NO 'TITLE:', NO 'CAST:', NO 'SCENE' headers, and NO 'Speaker:' name prefixes!).
- Start sentences with expression tags in square brackets: [deadpan], [smug], [wink], [laugh], [shock], [angry], [confused], [shrug], [sad], [thinking], [point].
- Insert [pause] before key punchlines for comedic timing.

{rules}

{_CONTENT_DIRECTOR_RULES}
EXAMPLE OUTPUT FORMAT ({lang_label}):
```text
{ex}
```
{_IG_POST_KIT_FOOTER}

TOPIC: [Write your comedy bit topic here, e.g. "Work from home excuses" or "First day at the gym"]"""


def build_conversation_prompt(engine="en_kokoro", cast_names=None):
    """Prompt tailored for the Multi-Character Conversation (#conversation) screen."""
    voices, rules, lang_label, (v1, v2) = _engine_voice_and_rules(engine)
    names = [n.strip() for n in (cast_names or []) if n and n.strip()] or ["Mic Bhai", "Mic Didi", "Aryan"]
    c0, c1 = names[0], (names[1] if len(names) > 1 else names[0])

    if engine in ("hi_kokoro", "hi_piper"):
        ex = (
            f"{c0}: [smug] सुनो, आज मैंने बॉस से दो दिन की छुट्टी माँग ही ली। [pause]\n"
            f"{c1}: [shock] [cam: closeup] सच में? बॉस ने क्या जवाब दिया?\n"
            f"{c0}: [sad] [sfx: crickets] उन्होंने पूछा, तुम कल भी आए थे क्या?"
        )
    elif engine == "voxcpm_multi":
        ex = (
            f"{c0}: [smug] ब्रो, आज मैंने finally gym membership ले ली!\n"
            f"{c1}: [teasing] [cam: closeup] वाह, और तुम वहाँ जाओगे किस year में?\n"
            f"{c0}: [angry] [sfx: vine_boom] Monday से पक्का जा रहा हूँ!"
        )
    else:
        ex = (
            f"{c0}: [smug] I finally asked our boss for two days of leave this week. [pause]\n"
            f"{c1}: [shock] [cam: closeup] No way! What did he say?\n"
            f"{c0}: [sad] [sfx: crickets] He looked at me and asked if I even worked yesterday."
        )

    return f"""Write a fast-paced 60 to 90 second multi-character comedy conversation formatted for Standup Studio (Conversation screen).

SELECTED CAST ON SCREEN (use exact speaker prefixes before each line): {", ".join(names)}
SUGGESTED VOICES TO ASSIGN: {c0} -> {v1} | {c1} -> {v2}
{voices}

SCREEN FORMAT RULES (IMPORTANT — CONVERSATION SCREEN):
- Output ONLY dialogue lines inside ONE ```text code block (NO '=== SCENE ===' headers or 'CAST:' block — just Speaker: lines!).
- Every turn starts with `<Character Name>: [expression] ...`
- Allowed expressions: [deadpan], [smug], [teasing], [laugh], [shock], [angry], [confused], [shrug], [sad], [thinking], [point].
- Optional inline cues: [cam: wide|closeup|twoshot|shake], [enter: left|right], [sfx: phone_ring|ping|vine_boom|record_scratch|crickets], [pause].

{rules}

{_CONTENT_DIRECTOR_RULES}
EXAMPLE OUTPUT FORMAT ({lang_label}):
```text
{ex}
```
{_IG_POST_KIT_FOOTER}

TOPIC: [Write your conversation topic here, e.g. "Splitting a dinner bill among friends"]"""


def build_movie_prompt(engine="en_kokoro"):
    """Prompt tailored for Movie V1 (#movie) screen + chosen audio engine."""
    from .vector_char import list_movie_characters, load_movie_character

    voices, rules, lang_label, (v1, v2) = _engine_voice_and_rules(engine)
    mv_chars = []
    for cid in list_movie_characters():
        vs = load_movie_character(cid)
        mv_chars.append(f"- {vs['name']}: {vs.get('role') or 'Full-body 2D animated character'}")
    char_block = "\n".join(mv_chars)
    if engine in ("hi_kokoro", "hi_piper"):
        s1 = (
            "TITLE: सुबह की भागदौड़\n"
            "ASPECT: 16:9\n"
            "SUBTITLES: cinema\n"
            "END: Subscribe @micd.own for Part 2!\n\n"
            "CAST:\n"
            f"- Vikram | {v1} | normal\n"
            f"- Meera | {v2} | normal\n\n"
            "=== SCENE 1: घर का हॉल ===\n"
            "LOCATION: living_room\n"
            "TRANSITION: fade_black\n"
            "BGM: quirky\n"
            "LAYOUT: stage\n"
            "Vikram: [smug] [action: phone_hold] [sfx: phone_ring] आज मीटिंग में बिल्कुल समय से पहुँच जाऊँगा।\n"
            "Meera: [shock] [action: point] [cam: closeup] घड़ी देखो, दस बज चुके हैं और मीटिंग नौ बजे थी!"
        )
    elif engine == "voxcpm_multi":
        s1 = (
            "TITLE: Friday Office Escape\n"
            "ASPECT: 16:9\n"
            "SUBTITLES: cinema\n"
            "END: Subscribe @micd.own for Part 2!\n\n"
            "CAST:\n"
            f"- Vikram | {v1} | normal\n"
            f"- Meera | {v2} | normal\n\n"
            "=== SCENE 1: Office Desk ===\n"
            "LOCATION: office\n"
            "TRANSITION: crossfade\n"
            "BGM: quirky\n"
            "LAYOUT: stage\n"
            "Vikram: [smug] [action: typing] आज पांच बजे निकलते हैं, कोई extra work नहीं।\n"
            "Meera: [shock] [action: phone_hold] [sfx: ping] यार, manager ने अभी urgent meeting भेज दी!"
        )
    else:
        s1 = (
            "TITLE: Friday Office Escape\n"
            "ASPECT: 16:9\n"
            "SUBTITLES: cinema\n"
            "END: Subscribe @micd.own for Part 2!\n\n"
            "CAST:\n"
            f"- Vikram | {v1} | normal\n"
            f"- Meera | {v2} | normal\n\n"
            "=== SCENE 1: Office Panic ===\n"
            "LOCATION: office\n"
            "TRANSITION: crossfade\n"
            "BGM: quirky\n"
            "LAYOUT: stage\n"
            "Vikram: [smug] [action: typing] Five in the evening and zero tasks left. Time to vanish!\n"
            "Meera: [shock] [action: phone_hold] [sfx: ping] [cam: closeup] Our manager just booked a quick sync!"
        )

    return f"""Write a funny 2 to 4 minute multi-scene animated comedy script formatted for Standup Studio Movie V1 auto-import.

MOVIE VECTOR CHARACTERS (mic-free, full-body 2D animated cast — use exact names):
{char_block}

{voices}
- Speed: slow | normal | fast

AVAILABLE SCENE SETTINGS (Movie V1):
- LOCATION: living_room | office | cafe | street | phone_call | stage
- TRANSITION: crossfade | fade_black | whip_pan | cut
- BGM: quirky | upbeat | tense | emotional | none
- LAYOUT: stage | cutaway

INLINE CUES:
- Expressions: [deadpan], [smug], [sarcastic], [teasing], [laugh], [excited], [shock], [angry], [confused], [shrug], [sad], [thinking]
- Body Actions: [action: walk], [action: run], [action: clap], [action: wave], [action: point], [action: shrug], [action: laugh_hard], [action: facepalm], [action: sit], [action: dance], [action: jump], [action: cross_arms], [action: phone_hold], [action: typing]
- Camera/Blocking: [facing: left|right|front], [enter: left|right], [exit: left|right], [cam: wide|closeup|twoshot|pan_left|pan_right|shake]
- Sound Effects: [sfx: phone_ring|ping|door_slam|vine_boom|record_scratch|crickets|whoosh|footsteps]

{rules}

{_CONTENT_DIRECTOR_RULES}
REQUIRED OUTPUT FORMAT (put everything inside ONE ```text code block, {lang_label}):
```text
{s1}

=== SCENE 2: <Next Scene Title> ===
LOCATION: cafe
TRANSITION: whip_pan
BGM: upbeat
LAYOUT: stage
...
```

Create 3 to 5 connected comedy scenes (25–40 dialogue turns total).
{_IG_POST_KIT_FOOTER}
TOPIC: [Write your episode topic here]"""


def build_cinema_prompt(engine="en_kokoro", cast_ids=None, aspect="16:9"):
    """Prompt tailored for Cinema V2 (#cinema) screen — dynamic cast, expressions, SFX, camera & director plan."""
    from .cinema_parse import _VALID_CAMS
    from .cinema_rig import CINEMA_ACTIONS, CINEMA_ANGLES
    from .cinema_scenes import AMBIENT_FX
    from .config import load_tag_map
    from . import sfx
    from .vector_char import list_movie_characters, load_movie_character

    voices, rules, lang_label, (v1, v2) = _engine_voice_and_rules(engine)
    bgs = list_cinema_backgrounds()
    by_cat = {}
    for b in bgs:
        if b["custom"]:
            continue
        by_cat.setdefault(b.get("category") or "Other", []).append(
            f"{b['id']} ({b['label']}; auto-fx: {b.get('default_fx') or 'auto'})"
        )
    bg_cat_lines = "\n".join(f"- {cat}: " + ", ".join(items) for cat, items in by_cat.items())
    custom_entries = [f"{b['id']} ({b['label']})" for b in bgs if b["custom"]]
    custom_block = (
        "\n- Custom / AI Uploaded Backgrounds: " + ", ".join(custom_entries)
        if custom_entries else "\n- Custom Backgrounds: (none saved yet — emit BG_PROMPT if you invent a new location!)"
    )

    # Full live 2D vector library + selected cast on screen
    vec_ids = list_movie_characters()
    vec_set = set(vec_ids)
    all_vec_lines = []
    for cid in vec_ids:
        vs = load_movie_character(cid)
        all_vec_lines.append(f"- {vs['name']}: {vs.get('role') or 'Full-body 2D vector animated cast'}")

    chosen_ids = [cid.strip() for cid in (cast_ids or []) if cid and cid.strip()] or ["vikram", "meera", "kabir", "chintu"]
    cast_lines = []
    cast_names = []
    for cid in chosen_ids:
        if cid in vec_set:
            vs = load_movie_character(cid)
            cast_names.append(vs["name"])
            cast_lines.append(f"- {vs['name']}: {vs.get('role') or 'Full-body 2D vector animated cast'} (supports walking, running, sitting, sleeping, driving, hand gestures & angles).")
        else:
            from .character import Character
            try:
                ch = Character(cid)
                cast_names.append(ch.name)
                cast_lines.append(f"- {ch.name}: Pre-rendered comedy cutout sprite (supports expressions & 2.5D camera framing; avoid walking/running/sleeping actions).")
            except Exception:
                continue
    n0 = cast_names[0] if len(cast_names) > 0 else "Vikram"
    n1 = cast_names[1] if len(cast_names) > 1 else "Meera"
    aspect_norm = "9:16" if "9:16" in str(aspect or "") else "16:9"

    valid_tags = ", ".join(f"[{k}]" for k in sorted(load_tag_map().keys()))
    valid_actions = "|".join(CINEMA_ACTIONS)
    valid_angles = "|".join(CINEMA_ANGLES)
    valid_cams = "|".join(sorted(_VALID_CAMS))
    valid_sfx = "|".join(sorted(sfx.CLIP_FILES.keys()))
    valid_fx = "|".join(AMBIENT_FX)

    if engine in ("hi_kokoro", "hi_piper"):
        s_ex = (
            f"TITLE: सुबह की ट्रेन भागदौड़\n"
            f"ASPECT: {aspect_norm}\n"
            "SUBTITLES: cinema\n"
            "END: Subscribe @micd.own for Part 2!\n\n"
            "CAST:\n"
            f"- {n0} | {v1} | normal\n"
            f"- {n1} | {v2} | normal\n\n"
            "=== SCENE 1: देर से नींद खुली ===\n"
            "LOCATION: bedroom\n"
            "MOTION: static\n"
            "VEHICLE: none\n"
            "WEATHER: clear\n"
            "TRANSITION: fade_black\n"
            "BGM: quirky\n"
            "LAYOUT: stage\n"
            f"{n0}: [deadpan] [angle: side_right] [action: sleep] [cam: wide] पाँच मिनट और सोने दो। आज कोई काम नहीं है।\n"
            f"{n1}: [angry] [enter: left] [action: point] [sfx: door_slam] [cam: closeup] ग्यारह बज गए हैं और ट्रेन बीस मिनट में छूटने वाली है!\n\n"
            "=== SCENE 2: हाईवे पर ऑटो रेस ===\n"
            "LOCATION: highway_drive\n"
            "MOTION: drive_right\n"
            "VEHICLE: auto_rickshaw\n"
            "WEATHER: clear\n"
            "TRANSITION: whip_pan\n"
            "BGM: upbeat\n"
            "LAYOUT: stage\n"
            f"{n0}: [excited] [angle: side_right] [action: drive] [cam: medium] संभलकर बैठना, शॉर्टकट से अभी पहुँचते हैं!\n"
            f"{n1}: [shock] [angle: side_right] [action: sit_talk] [cam: reaction] यह शॉर्टकट नहीं, गलत लेन है!"
        )
    elif engine == "voxcpm_multi":
        s_ex = (
            "TITLE: Midnight Auto Chase\n"
            f"ASPECT: {aspect_norm}\n"
            "SUBTITLES: cinema\n"
            "END: Subscribe @micd.own for Part 2!\n\n"
            "CAST:\n"
            f"- {n0} | {v1} | normal\n"
            f"- {n1} | {v2} | normal\n\n"
            "=== SCENE 1: Bedroom Snooze ===\n"
            "LOCATION: bedroom\n"
            "MOTION: static\n"
            "VEHICLE: none\n"
            "WEATHER: clear\n"
            "TRANSITION: fade_black\n"
            "BGM: quirky\n"
            "LAYOUT: stage\n"
            f"{n0}: [deadpan] [angle: side_right] [action: sleep] [cam: wide] बस five minutes more... कोई early meeting नहीं है।\n"
            f"{n1}: [angry] [enter: left] [action: point] [sfx: door_slam] [cam: closeup] It is eleven in the morning! जल्दी उठो!\n\n"
            "=== SCENE 2: Highway Chase ===\n"
            "LOCATION: highway_drive\n"
            "MOTION: drive_right\n"
            "VEHICLE: car_sedan\n"
            "WEATHER: clear\n"
            "TRANSITION: whip_pan\n"
            "BGM: upbeat\n"
            "LAYOUT: stage\n"
            f"{n0}: [excited] [angle: side_right] [action: drive] [cam: medium] Hold tight! मैं shortcut ले रहा हूँ!\n"
            f"{n1}: [shock] [angle: side_right] [action: sit_talk] [cam: reaction] अरे यार, Google Maps भी confused हो गया है!"
        )
    else:
        s_ex = (
            "TITLE: Midnight Delay Disaster\n"
            f"ASPECT: {aspect_norm}\n"
            "SUBTITLES: cinema\n"
            "END: Subscribe @micd.own for Part 2!\n\n"
            "CAST:\n"
            f"- {n0} | {v1} | normal\n"
            f"- {n1} | {v2} | normal\n\n"
            "=== SCENE 1: Late Morning Wakeup ===\n"
            "LOCATION: bedroom\n"
            "MOTION: static\n"
            "VEHICLE: none\n"
            "WEATHER: clear\n"
            "TRANSITION: fade_black\n"
            "BGM: quirky\n"
            "LAYOUT: stage\n"
            "BG_PROMPT: Warm cluttered apartment bedroom with unmade bed, alarm clock, poster, empty 2D vector style, no people\n"
            f"{n0}: [confused] [angle: side_right] [action: sleep] [cam: wide] Five more minutes... zero meetings on Tuesday.\n"
            f"{n1}: [angry] [enter: left] [action: point] [sfx: door_slam] [cam: closeup] It is eleven in the morning and your boss is waiting!\n\n"
            "=== SCENE 2: Highway Chase ===\n"
            "LOCATION: highway_drive\n"
            "MOTION: drive_right\n"
            "VEHICLE: car_sedan\n"
            "WEATHER: clear\n"
            "TRANSITION: whip_pan\n"
            "BGM: upbeat\n"
            "LAYOUT: stage\n"
            f"{n0}: [shock] [angle: side_right] [action: drive] [cam: medium] Hold on! Taking the express shortcut right now!\n"
            f"{n1}: [deadpan] [angle: side_right] [action: sit_talk] [cam: reaction] You are stuck behind a tractor in a school zone!"
        )

    return f"""ROLE: You are an award-winning animated comedy writer and animation film director creating a 2D/2.5D movie for Standup Studio Cinema V2 ({aspect_norm}).

Do not write dialogue alone — direct the entire visual comedy step by step:
1. Open with a strong hook and establish the conflict immediately.
2. Build visual + verbal gags through distinct character personalities, escalating chaos, and a sharp comedic twist.
3. Vary camera framing purposefully across every scene: establish with [cam: wide], converse in [cam: medium] or [cam: twoshot], push in with [cam: closeup] or [cam: reaction] on punchlines — NEVER keep one static shot the whole scene.
4. Keep characters moving and reacting naturally; finish with a memorable punchline and subscriber outro.

SELECTED CAST ON SCREEN (use exact names in this script):
{chr(10).join(cast_lines)}

FULL 2D CHARACTER LIBRARY IN STANDUP STUDIO (any 2-4 may be cast in CAST:):
{chr(10).join(all_vec_lines)}

{voices}
- Speed: slow | normal | fast

AVAILABLE BACKGROUNDS BY CATEGORY (always match Location -> Story context; reuse from this library first):
{bg_cat_lines}{custom_block}

IF YOU NEED A NEW LOCATION NOT IN THE LIST:
Pick the closest fallback ID for LOCATION AND add:
BG_PROMPT: <detailed 2D flat-vector background prompt, 16:9 or 21:9 seamless panorama, empty scene with NO people or text>

SCENE WORLD CONTROLS (include under EVERY === SCENE N: Title ===):
- LOCATION: <any ID above>
- MOTION: static | walk_scroll | jog_scroll | run_scroll | sprint_scroll | drive_right | drive_left | train_right | train_left
- VEHICLE: none | car_sedan | car_suv | auto_rickshaw | bike | bus | train_cabin
- WEATHER: clear | rain | night | sunset
- FX: {valid_fx} (living small ambient details — butterflies, flying birds, fireflies, falling petals, rising chai/coffee steam, spinning ceiling fans/clocks/ECG, traffic lights, sparkles, leaves; `auto` picks scene defaults!)
- BG_SPEED: 1.0 (0.5 slow, 1.5 fast)
- TRANSITION: crossfade | fade_black | whip_pan | cut
- BGM: quirky | upbeat | tense | emotional | none
- LAYOUT: stage | cutaway

ONLY USE THESE SUPPORTED TAGS & CUES (never invent unsupported tags or actions):
- Expression tags: {valid_tags}
- Pause tag: [pause]
- Body & Camera Angles: [angle: {valid_angles}]
- Vector Actions: [action: {valid_actions}]
- Camera Shots: [cam: {valid_cams}]
- Living Micro-Animations: [fx: {valid_fx}] (use e.g. `[fx: butterflies]` in garden/park, `[fx: fireflies]` at night/dhaba, `[fx: sparkles]` / `[fx: petals]` at wedding, `[fx: steam]` at cafe/kitchen)
- Sound Effects: [sfx: {valid_sfx}]

{rules}

{_CONTENT_DIRECTOR_RULES}
FINAL SELF-REVIEW BEFORE OUTPUTTING:
- Separate scene metadata (`LOCATION:`, `MOTION:`, `VEHICLE:`, `TRANSITION:`), `<Speaker>:`, `[tags/cues]`, and spoken text cleanly.
- Zero stage directions inside spoken words, zero invalid tags, zero duplicate consecutive lines, and crisp 1-2 sentence dialogue lines ready to auto-import.

REQUIRED OUTPUT FORMAT (put everything inside ONE ```text code block, {lang_label}):
```text
{s_ex}
```

Create 3 to 5 connected comedy scenes (25–36 dialogue turns total).
{_IG_POST_KIT_FOOTER}
TOPIC: [Write your movie topic here]"""
