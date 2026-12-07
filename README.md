# 🎤 Standup Studio: AI Comedy Reel Maker with Lip-Synced Cartoon Characters

[![GitHub stars](https://img.shields.io/github/stars/sankyn1/standup_studio?style=social)](https://github.com/sankyn1/standup_studio/stargazers)

**Standup Studio turns a comedy script into a vertical 1080x1920 video for Instagram Reels, YouTube Shorts
and TikTok**, with a talking cartoon comedian, automatic lip sync and Hindi / Hinglish captions.
Use your own audio (for example from ElevenLabs) or let the built-in Hindi text-to-speech read the script.
It runs on your own Windows, Mac or Linux computer, with no account and no API key.

[About](#about-standup-studio) · [Quick start](#quick-start) · [Make a video](#make-your-first-video) ·
[Characters](#characters) · [FAQ](#faq) · [Troubleshooting](#troubleshooting)

<p align="center">
  <img src="docs/images/preview.jpg" width="300" alt="Standup Studio Reel: lip-synced cartoon stand-up comedian with a Hinglish caption on a brick-wall stage">
</p>

> ⭐ **If Standup Studio saves you some editing time, please [star the repo](https://github.com/sankyn1/standup_studio).**
> It helps other creators find it, and tells us to keep building.

## About Standup Studio
Standup Studio is a local video maker for stand-up comedy, roasts and voice-over skits. Editing a talking-character
video by hand means matching every caption, mouth movement and reaction to the audio. This app does that from your
script: you check the captions, fix what you want, and render.

It is made for:
* **Comedy writers** who want to publish jokes without appearing on camera
* **Reels and Shorts creators** who make Hindi or Hinglish content
* **Meme and faceless channels** that need a recurring cartoon host
* **Developers** who want a Python lip-sync and caption rendering project to build on

Your audio and videos stay on your computer. The internet is needed to install, and the first time you use a
voice or Whisper timing.

## Features
* Lip sync, blinking and 11 expressions driven by `[tags]` in your script
* Captions in Hindi (देवनागरी) and Hinglish, editable line by line before you render
* Built-in Hindi voices ([Piper](https://github.com/OHF-Voice/piper1-gpl)) if you have no audio
* A character maker for your own comedians
* A video library, 12-second previews, and a phone-friendly web page
* No account and no API key

## Quick start
You need **[Python 3.10 or newer](https://www.python.org/downloads/)** (on Windows tick "Add Python to PATH")
and an internet connection for the first run.

```bash
git clone https://github.com/sankyn1/standup_studio.git
cd standup_studio
```

No Git? Click **Code > Download ZIP** on GitHub and unzip it.

| System | Start the app |
| --- | --- |
| Windows | double-click `run.bat` |
| Mac / Linux | `./run.sh` |

The first run creates a `.venv`, installs the libraries and a small browser engine (Chromium, used only to draw
captions). It takes a few minutes. After that the same file starts the app in seconds and opens
**http://localhost:7860** in your browser.

<details>
<summary>Prefer to install by hand?</summary>

```bash
python -m venv .venv
# Windows:      .venv\Scripts\activate
# Mac / Linux:  source .venv/bin/activate
pip install -r requirements.txt
python -m playwright install chromium
python app.py
```
</details>

## Make your first video
1. Generate the audio in ElevenLabs (or any tool) and download the mp3.
2. On the **Create** page, add the audio and paste the **same script** you used (keep the `[tags]`, they pick the expressions).
3. Pick a character and click **Create captions**. Each line has its text, start, end and face.
4. Fix anything that looks off. Press the play button on a line to hear just that part.
   Use **Shift all** if everything is a little early or late. Clear a line's text to drop it.
5. Click **Render 12-second preview** to check, then **Render full video**.

Just want to try it? The [examples](examples/) folder has scripts and matching audio.

## No audio? Make it from the script
On the **Create** page choose **Make it from my script**, pick a voice and speed, paste the script and click
**Make voice and captions**. The caption timing is exact, because the app made the audio.

* **Write Hindi in देवनागरी.** The voices are Hindi; Hindi typed in Roman letters is read as if it were English.
* `[pause]` and new lines add a pause. The other tags change the face only: the voice does not laugh or act.
* To change what is said, edit the script and make the voice again. Editing a caption changes only the text on screen.
* Each voice is about 60 MB. It is downloaded into the `voices` folder the first time you use it.

> ⚠️ **Check voice licences before earning money from a video.** Pratham and Priyamvada are CC BY-NC-SA 4.0
> (non-commercial). Rohan was trained on IIT Madras Indic TTS data, which has its own
> [licence](https://www.iitm.ac.in/donlab/indictts/downloads/license.pdf); read it first.

## How the expressions are picked
| Tag in your script | Face |
| --- | --- |
| `[deadpan]` `[serious]` `[calm]` `[tired]` | deadpan |
| `[sarcastic]` `[smug]` `[amused]` | smirk |
| `[teasing]` `[playful]` `[exaggerated]` | wink |
| `[energetic]` `[dramatic]` `[excited]` | point |
| `[sighs]` `[relieved]` | shrug |
| `[laughs]` `[chuckles]` `[giggles]` | laughing |
| `[disbelief]` `[shocked]` | shocked |
| `[annoyed]` `[frustrated]` `[angry]` | angry |
| `[sad]` `[confused]` `[thinking]` | the same name |

A face the character does not have is replaced by the closest one it does have.
Lines with no tag use the punctuation: `?` -> point, `!` -> wink, `...` -> deadpan, otherwise a mix.
Change the mapping in [tag_map.json](tag_map.json) (any text inside a tag that contains the key word matches).

## Characters
The **Characters** page makes new comedians, or adds expressions to one you have:
1. **Describe** the character.
2. **Copy the prompts** into an AI image tool. Make the base (deadpan) image first, then attach it for every other expression.
3. **Upload** the pictures. The plain green background is removed and each head is lined up with the base.
4. **Mark the face** on the base: head box, mouth and eyes. The others copy it; check each one.
5. Make a **test video**, then **Save**.

Only deadpan is required. There are 11 expressions: deadpan, smirk, wink, point, shrug, angry, shocked, laughing,
sad, confused, thinking. Unfinished work is kept in the `drafts` folder.
To delete a character, delete its folder in `characters`.

## Library
The **Library** page lists every video in the `output` folder, newest first. Click a picture to watch it,
or **Download** to save a copy (for example on your phone).

## Caption timing
* **Pauses (default):** matches captions to the natural pauses in the audio. No extra install. Usually close,
  sometimes off by a moment, which is why the table is editable.
* **Whisper (more exact):** install once with `pip install faster-whisper` inside the app's `.venv`.
  It listens to the audio and times each word. The first use downloads a speech model.
  If it is not available the app falls back to Pauses and tells you.

## Speed
Rendering uses several CPU cores at once. A 2-minute video takes roughly 3 to 12 minutes depending on the computer.
Raise **Parallel workers** in Video options if you have plenty of RAM (each worker uses about 1 GB), lower it if
the computer struggles.

## Command line (optional)
```bash
python -m studio.cli --audio my.mp3 --script my.txt --out output/my.mp4 [--mode whisper] [--preview 12]
```

## Use from your phone
> The app has **no login**: anyone who can reach it can make, watch and download videos.

* **Home Wi-Fi:** run `run.bat` / `run.sh`; the console prints a phone URL (`http://<ip>:7860`).
  Only use this on a network you trust.
* **Away from home (recommended):** install [Tailscale](https://tailscale.com/) on the laptop and phone and open
  `http://<laptop's tailscale ip>:7860`. Only your own devices can reach it.
* **Public link (not recommended):** `start_remote.bat` / `start_remote.sh` open an [ngrok](https://ngrok.com/)
  tunnel. Anyone with the link can use the app, so the script asks you to confirm first. Close it when you are done.

To change the port, copy `.env.example` to `.env` and set `STUDIO_PORT`.

## Troubleshooting
* *Install failed part-way and the app will not start:* delete the `.venv` folder and run the launcher again.
* *"Chromium is missing":* run `python -m playwright install chromium` inside the app's `.venv`.
* *"The voice engine is not installed":* run `pip install -r requirements.txt` inside the app's `.venv`.
* *Captions look cut or in a box on 3 lines:* lower **Max characters per caption** and click Analyze again.
* *A caption is early or late:* edit its Start/End in the table, or use Shift all captions.
* *Out of memory or very slow:* set Parallel workers to 1 or 2.
* *The mouth moves too much or too little:* it follows the loudness of the audio, so a very quiet or very noisy mp3
  changes it. Re-export the audio at normal volume.

## FAQ
**How do I make a lip-sync cartoon video from audio?**
Add your mp3, paste the script, click **Create captions**, then **Render full video**.

**Can I make a video without recording my voice?**
Yes. Choose **Make it from my script** and a built-in Hindi voice reads it.

**Do I need an ElevenLabs account or an API key?**
No. ElevenLabs is one way to make audio; any mp3 or wav works, and the built-in voices need no account.

**Does it work in English?**
The captions show the text you paste, so English scripts work with your own audio. The built-in voices are Hindi.

**Can I use my own character?**
Yes. The [Characters](#characters) page builds one from images you make in an AI image tool.

**What video format does it export?**
Vertical MP4, 1080x1920 at 30 fps.

## Project layout
```
app.py          local web server (FastAPI)
studio/         alignment, captions, rendering, voices, character maker
web/            the browser interface
characters/     one folder per comedian
examples/       sample scripts and audio
assets/         caption fonts
tests/          unit tests
tag_map.json    script tag -> expression
```

## Contributing
Bug reports, ideas, new characters and pull requests are welcome. Open an
[issue](https://github.com/sankyn1/standup_studio/issues), and run the tests before you send a change:

```bash
python -m unittest discover -s tests -t .
```

---

⭐ **Made a Reel with it? [Star the repo](https://github.com/sankyn1/standup_studio) and share it with a friend who writes jokes.**
