/* Cinema V2 Studio UI (#cinema): parallax worlds, custom AI BGs, multi-angle cues & inline mic voice studio */
(() => {
  const CIN_COLORS = ["#ff4fa3", "#3dd7ff", "#ffb84d", "#3ddc97"];
  const SPEED_OPTS = [["slow", "Slow"], ["normal", "Normal"], ["fast", "Fast"]];
  const MOTIONS = [
    ["static", "Static Camera"],
    ["walk_scroll", "Walk Scroll"],
    ["jog_scroll", "Jog Scroll"],
    ["run_scroll", "Run Scroll"],
    ["sprint_scroll", "Sprint Fast Scroll"],
    ["drive_right", "Driving Right →"],
    ["drive_left", "← Driving Left"],
    ["train_right", "Train Fast Right →"],
    ["train_left", "← Train Fast Left"],
  ];
  const VEHICLES = [
    ["none", "No Vehicle"],
    ["car_sedan", "Car (Sedan)"],
    ["car_suv", "SUV"],
    ["auto_rickshaw", "Auto Rickshaw"],
    ["bike", "Motorbike"],
    ["bus", "City Bus"],
    ["train_cabin", "Train Cabin"],
  ];
  const WEATHERS = [
    ["clear", "Clear Day"],
    ["sunset", "Golden Sunset"],
    ["night", "Night Grade"],
    ["rain", "Rainy + Streaks"],
  ];
  const FX_OPTS = [
    ["auto", "Auto Living FX"],
    ["butterflies", "Butterflies"],
    ["butterflies,birds", "Butterflies + Birds"],
    ["birds", "Flying Birds"],
    ["fireflies", "Night Fireflies"],
    ["petals,sparkles", "Petals + Sparkles"],
    ["petals", "Falling Petals"],
    ["steam", "Hot Tea/Coffee Steam"],
    ["dust_fan", "Fan, Clock & Dust Motes"],
    ["city_life", "Traffic Signal & City"],
    ["sparkles", "Warm Sparkles"],
    ["leaves", "Drifting Leaves"],
    ["none", "None (Off)"],
  ];
  const TRANSITIONS = [
    ["crossfade", "Crossfade"],
    ["fade_black", "Fade Black"],
    ["whip_pan", "Whip Pan"],
    ["cut", "Hard Cut"],
  ];
  const BGMS = [
    ["none", "No BGM"],
    ["quirky", "Quirky Comedy"],
    ["upbeat", "Upbeat Groove"],
    ["tense", "Tense / Suspense"],
    ["emotional", "Warm Emotional"],
  ];
  const CUE_CHIPS = [
    ["Run", "[action: run] "],
    ["Jog", "[action: jog] "],
    ["Walk", "[action: walk] "],
    ["Sit", "[action: sit] "],
    ["Sleep", "[action: sleep] "],
    ["Drive", "[action: drive] "],
    ["Train Sit", "[action: ride_train] "],
    ["Side R", "[angle: side_right] "],
    ["Side L", "[angle: side_left] "],
    ["3/4", "[angle: three_quarter_right] "],
    ["Back/OTS", "[angle: back] "],
    ["Front", "[angle: front] "],
    ["Medium", "[cam: medium] "],
    ["Reaction", "[cam: reaction] "],
    ["Close-Up", "[cam: closeup] "],
    ["OTS Shot", "[cam: ots_right] "],
    ["Tracking", "[cam: tracking] "],
    ["Rain", "[weather: rain] "],
    ["Butterflies", "[fx: butterflies] "],
    ["Fireflies", "[fx: fireflies] "],
    ["Petals", "[fx: petals] "],
    ["Phone SFX", "[sfx: phone_ring] "],
    ["Ping", "[sfx: ping] "],
  ];

  const cin = {
    id: "",
    chars: [],
    selected: [],
    byChar: {},
    backgrounds: [],
    scenes: [],
    recordings: {},
    job: null,
    recState: null, // active { sceneIdx, turnIdx, recorder, chunks, stream, ctx, raf, t0 }
    parseTimers: {},
  };

  function slugTitle(t) {
    return (t || "untitled_cinema").trim().toLowerCase().replace(/[^a-z0-9_-]+/g, "_").replace(/^[_-]+|[_-]+$/g, "") || "cinema_movie";
  }

  function currentPid() {
    if (!cin.id) cin.id = slugTitle($("cinTitle")?.value);
    return cin.id;
  }

  const charById = (id) => cin.chars.find((c) => c.id === id) || state.characters.find((c) => c.id === id);

  function defaultEnVoice(charId, idx) {
    const voices = state.voices || [];
    if (!voices.length) return "";
    const pref = {
      vikram: ["kokoro:am_adam", "kokoro:am_michael"],
      meera: ["kokoro:af_heart", "kokoro:af_bella"],
      kabir: ["kokoro:am_puck", "kokoro:am_adam"],
      chintu: ["kokoro:bm_george", "kokoro:am_michael"],
    }[charId] || [];
    for (const pid of pref) {
      if (voices.some((v) => v.id === pid)) return pid;
    }
    return voices[idx % voices.length].id;
  }

  function ensureCastDefaults() {
    const chars = cin.chars.length ? cin.chars : (state.characters || []);
    if (cin.selected.length < 2 && chars.length) {
      cin.selected = chars.slice(0, Math.min(4, chars.length)).map((c) => c.id);
    }
    chars.forEach((c, idx) => {
      const cur = cin.byChar[c.id] || {};
      const ok = (state.voices || []).some((v) => v.id === cur.voice);
      cin.byChar[c.id] = {
        voice: ok ? cur.voice : defaultEnVoice(c.id, idx),
        speed: SPEED_OPTS.some(([s]) => s === cur.speed) ? cur.speed : "normal",
        voice_mode: cur.voice_mode === "recorded" ? "recorded" : "auto",
      };
    });
  }

  function insertAtCursor(ta, snippet) {
    const val = ta.value;
    const pos = ta.selectionStart ?? val.length;
    ta.value = val.slice(0, pos) + snippet + val.slice(ta.selectionEnd ?? pos);
    const next = pos + snippet.length;
    ta.focus();
    ta.setSelectionRange(next, next);
  }

  function buildPayload(draft = false) {
    ensureCastDefaults();
    const cast = cin.selected.map((cid, i) => {
      const cfg = cin.byChar[cid] || {};
      const cobj = charById(cid);
      return {
        char: cid,
        voice: cfg.voice || "kokoro:am_adam",
        speed: cfg.speed || "normal",
        voice_mode: cfg.voice_mode || "auto",
        vector: Boolean(cobj && cobj.vector),
        color: CIN_COLORS[i % CIN_COLORS.length],
      };
    });
    return {
      id: currentPid(),
      title: ($("cinTitle").value || "Cinema V2 Episode").trim(),
      cast,
      scenes: cin.scenes.map((s) => ({
        name: s.name || "Scene",
        location: s.location || "city_street",
        motion: s.motion || "static",
        vehicle: s.vehicle || "none",
        weather: s.weather || "clear",
        fx: s.fx || "auto",
        bg_speed: Number(s.bg_speed || 1.0),
        bg_prompt: s.bg_prompt || "",
        transition: s.transition || "crossfade",
        bgm: s.bgm || "quirky",
        layout: s.layout || "stage",
        bgm_volume: Number(s.bgm_volume ?? 0.22),
        sfx_volume: Number(s.sfx_volume ?? 0.45),
        voice_overrides: s.voice_overrides || {},
        script: s.script || "",
      })),
      aspect: $("cinAspect").value,
      quality: draft ? "draft" : "hd",
      fps: Number($("cinFps").value || 30),
      subtitle_style: $("cinSubStyle").value,
      cinema_cam: $("cinCam").checked,
      face_each_other: $("cinFaceEachOther").checked,
      end_text: $("cinEndText").value.trim(),
      draft,
      watermark_on: $("wmOn")?.checked ?? true,
      watermark_name: $("wmName")?.value ?? "Mic Down",
      watermark_handle: $("wmHandle")?.value ?? "@micd.own",
      watermark_pos: radio("wmPos") || "top-right",
      watermark_opacity: Number($("wmOpacity")?.value || 0.78),
    };
  }

  function bgMeta(id) {
    return cin.backgrounds.find((b) => b.id === id);
  }

  function renderBgGallery() {
    const gal = $("cinBgGallery");
    if (!gal) return;
    gal.replaceChildren();
    cin.backgrounds.forEach((b) => {
      const card = el("button", { type: "button", className: "cin-bg-thumb" + (b.custom ? " custom" : "") });
      const img = el("img", { src: `/api/cinema/backgrounds/${encodeURIComponent(b.id)}/preview?v=1`, alt: b.label, loading: "lazy" });
      const lbl = el("span", { textContent: `${b.custom ? "★ " : ""}${b.label}` });
      card.append(img, lbl);
      card.addEventListener("click", () => {
        if (cin.scenes.length) {
          cin.scenes[0].location = b.id;
          if (b.default_motion) cin.scenes[0].motion = b.default_motion;
          if (b.default_vehicle) cin.scenes[0].vehicle = b.default_vehicle;
          renderScenes();
        }
      });
      gal.append(card);
    });
  }

  async function refreshBackgrounds() {
    try {
      const data = await api("/api/cinema/backgrounds");
      cin.backgrounds = data.backgrounds || [];
      renderBgGallery();
      renderScenes();
    } catch { /* ignore */ }
  }

  function renderCastGrid() {
    const grid = $("cinCastGrid");
    if (!grid) return;
    ensureCastDefaults();
    grid.replaceChildren();
    const list = cin.chars.length ? cin.chars : (state.characters || []);
    const voices = state.voices || [];

    list.forEach((c) => {
      const slotIdx = cin.selected.indexOf(c.id);
      const active = slotIdx >= 0;
      const cfg = cin.byChar[c.id] || {};
      const card = el("div", { className: "conv-member" + (active ? " active" : "") });
      card.style.setProperty("--slot-color", CIN_COLORS[(active ? slotIdx : 0) % CIN_COLORS.length]);

      const head = el("button", { type: "button", className: "conv-pick" });
      head.setAttribute("aria-pressed", active ? "true" : "false");
      head.append(
        el("img", { src: c.thumb || imageUrl(c.id, "smirk"), alt: "" }),
        el("span", { className: "conv-meta" },
          el("strong", { textContent: c.name }),
          el("small", { textContent: active ? `Seat ${slotIdx + 1} • Vector 2D` : "Click to add" })),
      );
      head.addEventListener("click", () => {
        const i = cin.selected.indexOf(c.id);
        if (i >= 0) {
          if (cin.selected.length <= 2) {
            say("cinCastMsg", "Keep at least 2 characters in the scene.");
            return;
          }
          cin.selected.splice(i, 1);
        } else {
          if (cin.selected.length >= 4) {
            say("cinCastMsg", "Maximum 4 characters per scene.");
            return;
          }
          cin.selected.push(c.id);
        }
        say("cinCastMsg", "");
        renderCastGrid();
        cin.scenes.forEach((_, idx) => scheduleParseLines(idx));
      });

      const vSel = el("select", { "aria-label": `${c.name} voice`, disabled: !active });
      voices.forEach((v) => vSel.append(el("option", { value: v.id, textContent: v.name })));
      vSel.value = cfg.voice;
      vSel.addEventListener("change", () => { cin.byChar[c.id].voice = vSel.value; });

      const sSel = el("select", { "aria-label": `${c.name} speed`, disabled: !active });
      SPEED_OPTS.forEach(([val, lbl]) => sSel.append(el("option", { value: val, textContent: lbl })));
      sSel.value = cfg.speed;
      sSel.addEventListener("change", () => { cin.byChar[c.id].speed = sSel.value; });

      const mSel = el("select", { "aria-label": `${c.name} voice source`, disabled: !active });
      [["auto", "Auto AI Voice"], ["recorded", "Record My Voice"]].forEach(([val, lbl]) => mSel.append(el("option", { value: val, textContent: lbl })));
      mSel.value = cfg.voice_mode || "auto";
      mSel.addEventListener("change", () => {
        cin.byChar[c.id].voice_mode = mSel.value;
        cin.scenes.forEach((_, idx) => scheduleParseLines(idx));
      });

      const ctrls = el("div", { className: "conv-ctrl" }, vSel, sSel, mSel);
      card.append(head, ctrls);
      grid.append(card);
    });
  }

  async function stopActiveRecording() {
    const r = cin.recState;
    if (!r) return;
    if (r.raf) cancelAnimationFrame(r.raf);
    if (r.recorder && r.recorder.state !== "inactive") r.recorder.stop();
    if (r.stream) r.stream.getTracks().forEach((tr) => tr.stop());
    if (r.ctx) await r.ctx.close().catch(() => {});
    cin.recState = null;
  }

  async function startLineRecording(sceneIdx, turnIdx, meterFillEl, recBtnEl, statusEl) {
    if (cin.recState) {
      const same = cin.recState.sceneIdx === sceneIdx && cin.recState.turnIdx === turnIdx;
      await stopActiveRecording();
      if (same) return;
    }
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      say("cinCastMsg", "Microphone recording needs localhost or HTTPS browser permissions.");
      return;
    }
    let stream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch {
      say("cinCastMsg", "Could not access microphone. Allow mic permission in browser and retry.");
      return;
    }

    // Ensure project exists cleanly before saving recording WAVs
    const pid = currentPid();
    const mime = MediaRecorder.isTypeSupported("audio/webm;codecs=opus") ? "audio/webm;codecs=opus" : "";
    const recorder = mime ? new MediaRecorder(stream, { mimeType: mime }) : new MediaRecorder(stream);
    const chunks = [];
    const ctx = new (window.AudioContext || window.webkitAudioContext)();
    const src = ctx.createMediaStreamSource(stream);
    const analyser = ctx.createAnalyser();
    analyser.fftSize = 256;
    src.connect(analyser);
    const buf = new Uint8Array(analyser.frequencyBinCount);

    recorder.ondataavailable = (e) => { if (e.data && e.data.size) chunks.push(e.data); };
    recorder.onstop = async () => {
      if (r.raf) cancelAnimationFrame(r.raf);
      stream.getTracks().forEach((tr) => tr.stop());
      await ctx.close().catch(() => {});
      cin.recState = null;
      recBtnEl.classList.remove("recording");
      recBtnEl.textContent = "Record";
      if (meterFillEl) meterFillEl.style.width = "0%";
      const blob = new Blob(chunks, { type: recorder.mimeType || "audio/webm" });
      if (blob.size < 200) return;
      statusEl.textContent = "Uploading & normalizing...";
      const fd = new FormData();
      fd.append("file", blob, `s${sceneIdx}_t${turnIdx}.webm`);
      try {
        const res = await fetch(`/api/cinema/projects/${encodeURIComponent(pid)}/recordings/${sceneIdx}/${turnIdx}`, { method: "POST", body: fd });
        const info = await res.json();
        if (!res.ok) throw new Error(info.detail || "Upload failed");
        cin.recordings[info.key] = info;
        // Automatically switch this line to recorded voice mode once recorded!
        if (!cin.scenes[sceneIdx].voice_overrides) cin.scenes[sceneIdx].voice_overrides = {};
        cin.scenes[sceneIdx].voice_overrides[String(turnIdx)] = "recorded";
        await api("/api/cinema/projects", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(buildPayload(false)) }).catch(() => {});
        renderLineStudio(sceneIdx);
      } catch (err) {
        statusEl.textContent = err.message;
      }
    };

    const r = { sceneIdx, turnIdx, recorder, chunks, stream, ctx, raf: null, t0: performance.now() };
    cin.recState = r;
    recBtnEl.classList.add("recording");
    recBtnEl.textContent = "Stop recording";
    const tick = () => {
      analyser.getByteTimeDomainData(buf);
      let peak = 0;
      for (let i = 0; i < buf.length; i++) peak = Math.max(peak, Math.abs(buf[i] - 128) / 128);
      if (meterFillEl) meterFillEl.style.width = Math.min(100, Math.round(peak * 180)) + "%";
      statusEl.textContent = `Rec ${((performance.now() - r.t0) / 1000).toFixed(1)}s`;
      r.raf = requestAnimationFrame(tick);
    };
    tick();
    recorder.start();
  }

  async function renderLineStudio(sceneIdx) {
    const box = document.getElementById(`cinVoiceBox_${sceneIdx}`);
    const sc = cin.scenes[sceneIdx];
    if (!box || !sc) return;
    ensureCastDefaults();
    const castPayload = cin.selected.map((cid) => ({ char: cid, vector: Boolean(charById(cid)?.vector) }));
    let data;
    try {
      data = await api("/api/cinema/parse-lines", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ script: sc.script || "", cast: castPayload }),
      });
    } catch {
      return;
    }
    const listEl = box.querySelector(".cin-voice-lines");
    if (!listEl) return;
    listEl.replaceChildren();
    const lines = data.lines || [];
    if (!lines.length) {
      listEl.append(el("span", { className: "hint", textContent: "Write dialogue lines above to see teleprompter & mic controls." }));
      return;
    }
    const pid = currentPid();
    lines.forEach((ln) => {
      const ovMap = sc.voice_overrides || {};
      const charDef = (cin.byChar[ln.speaker] && cin.byChar[ln.speaker].voice_mode) || "auto";
      const effMode = ovMap[String(ln.turn_idx)] || charDef;
      const recKey = `s${sceneIdx}_t${ln.turn_idx}`;
      const recInfo = cin.recordings[recKey];

      const row = el("div", { className: "cin-line-row" });
      const spkTag = el("span", { className: "badge", textContent: ln.speaker_name });
      spkTag.style.position = "static";
      spkTag.style.color = "#fff";
      const textEl = el("div", { className: "cin-line-text", textContent: `"${ln.spoken_text}"` });

      const modeSel = el("select", { title: "Voice source for this line" });
      [["auto", "Auto AI"], ["recorded", "My Voice"]].forEach(([v, lbl]) => modeSel.append(el("option", { value: v, textContent: lbl })));
      modeSel.value = effMode;
      modeSel.addEventListener("change", () => {
        if (!sc.voice_overrides) sc.voice_overrides = {};
        sc.voice_overrides[String(ln.turn_idx)] = modeSel.value;
      });

      const recBtn = el("button", { type: "button", className: "btn small cin-rec-btn", textContent: "Record" });
      const meter = el("span", { className: "cin-rec-meter" }, el("i", {}));
      const stat = el("small", { className: "hint", textContent: recInfo ? `${recInfo.duration}s saved` : (effMode === "recorded" ? "Needs recording" : "Auto TTS") });
      recBtn.addEventListener("click", () => startLineRecording(sceneIdx, ln.turn_idx, meter.firstChild, recBtn, stat));

      const ctrl = el("div", { className: "cin-line-ctrl" }, modeSel, recBtn, meter, stat);

      if (recInfo) {
        const playBtn = el("button", { type: "button", className: "btn small ghost", textContent: "▶" });
        const au = new Audio(`/api/cinema/projects/${encodeURIComponent(pid)}/recordings/${sceneIdx}/${ln.turn_idx}?v=${Math.round(recInfo.mtime || 1)}`);
        playBtn.addEventListener("click", () => { au.currentTime = 0; au.play(); });

        const delBtn = el("button", { type: "button", className: "btn small ghost", textContent: "↺ AI" });
        delBtn.addEventListener("click", async () => {
          await api(`/api/cinema/projects/${encodeURIComponent(pid)}/recordings/${sceneIdx}/${ln.turn_idx}`, { method: "DELETE" }).catch(() => {});
          delete cin.recordings[recKey];
          if (sc.voice_overrides) sc.voice_overrides[String(ln.turn_idx)] = "auto";
          renderLineStudio(sceneIdx);
        });
        ctrl.append(playBtn, delBtn);
      }

      row.append(spkTag, textEl, ctrl);
      listEl.append(row);
    });
  }

  function scheduleParseLines(sceneIdx) {
    clearTimeout(cin.parseTimers[sceneIdx]);
    cin.parseTimers[sceneIdx] = setTimeout(() => renderLineStudio(sceneIdx), 260);
  }

  function renderScenes() {
    const wrap = $("cinScenes");
    if (!wrap) return;
    wrap.replaceChildren();
    const bgList = cin.backgrounds.length ? cin.backgrounds : [{ id: "city_street", label: "City Street" }];

    cin.scenes.forEach((sc, idx) => {
      const card = el("div", { className: "mv-scene" });

      const previewImg = el("img", {
        className: "cin-scene-preview",
        src: `/api/cinema/backgrounds/${encodeURIComponent(sc.location || "city_street")}/preview?vehicle=${encodeURIComponent(sc.vehicle || "none")}&weather=${encodeURIComponent(sc.weather || "clear")}&fx=${encodeURIComponent(sc.fx || "auto")}`,
        alt: sc.location || "Scene preview",
      });
      const updatePreview = () => {
        previewImg.src = `/api/cinema/backgrounds/${encodeURIComponent(sc.location || "city_street")}/preview?vehicle=${encodeURIComponent(sc.vehicle || "none")}&weather=${encodeURIComponent(sc.weather || "clear")}&fx=${encodeURIComponent(sc.fx || "auto")}`;
      };

      const titleIn = el("input", { type: "text", value: sc.name || `Scene ${idx + 1}`, maxlength: 40 });
      titleIn.addEventListener("input", () => { sc.name = titleIn.value; });

      const upBtn = el("button", { type: "button", className: "btn small ghost", textContent: "↑", disabled: idx === 0 });
      upBtn.addEventListener("click", () => {
        [cin.scenes[idx - 1], cin.scenes[idx]] = [cin.scenes[idx], cin.scenes[idx - 1]];
        renderScenes();
      });
      const downBtn = el("button", { type: "button", className: "btn small ghost", textContent: "↓", disabled: idx === cin.scenes.length - 1 });
      downBtn.addEventListener("click", () => {
        [cin.scenes[idx], cin.scenes[idx + 1]] = [cin.scenes[idx + 1], cin.scenes[idx]];
        renderScenes();
      });
      const delBtn = el("button", { type: "button", className: "btn small ghost", textContent: "Remove", disabled: cin.scenes.length <= 1 });
      delBtn.addEventListener("click", () => {
        if (cin.scenes.length > 1) { cin.scenes.splice(idx, 1); renderScenes(); }
      });

      const hdr = el("div", { className: "mv-scene-head" },
        previewImg,
        el("span", { className: "num", textContent: String(idx + 1) }),
        titleIn,
        el("div", { className: "mv-scene-btns" }, upBtn, downBtn, delBtn),
      );

      // Location, Motion, Vehicle, Weather
      const locSel = el("select");
      bgList.forEach((b) => locSel.append(el("option", { value: b.id, textContent: `${b.custom ? "★ " : ""}${b.label}` })));
      if (!bgList.some((b) => b.id === sc.location)) locSel.append(el("option", { value: sc.location, textContent: sc.location }));
      locSel.value = sc.location || "city_street";
      locSel.addEventListener("change", () => {
        sc.location = locSel.value;
        const m = bgMeta(sc.location);
        if (m) {
          sc.motion = m.default_motion || "static";
          sc.vehicle = m.default_vehicle || "none";
          sc.weather = m.default_weather || "clear";
          motSel.value = sc.motion;
          vehSel.value = sc.vehicle;
          weaSel.value = sc.weather;
        }
        updatePreview();
      });

      const motSel = el("select");
      MOTIONS.forEach(([v, lbl]) => motSel.append(el("option", { value: v, textContent: lbl })));
      motSel.value = sc.motion || "static";
      motSel.addEventListener("change", () => { sc.motion = motSel.value; });

      const vehSel = el("select");
      VEHICLES.forEach(([v, lbl]) => vehSel.append(el("option", { value: v, textContent: lbl })));
      vehSel.value = sc.vehicle || "none";
      vehSel.addEventListener("change", () => { sc.vehicle = vehSel.value; updatePreview(); });

      const weaSel = el("select");
      WEATHERS.forEach(([v, lbl]) => weaSel.append(el("option", { value: v, textContent: lbl })));
      weaSel.value = sc.weather || "clear";
      weaSel.addEventListener("change", () => { sc.weather = weaSel.value; updatePreview(); });

      const fxSel = el("select");
      FX_OPTS.forEach(([v, lbl]) => fxSel.append(el("option", { value: v, textContent: lbl })));
      if (!FX_OPTS.some(([v]) => v === (sc.fx || "auto"))) fxSel.append(el("option", { value: sc.fx, textContent: sc.fx }));
      fxSel.value = sc.fx || "auto";
      fxSel.addEventListener("change", () => { sc.fx = fxSel.value; updatePreview(); });

      const spdSel = el("select");
      [["0.5", "0.5x Slow"], ["1", "1.0x Normal"], ["1.5", "1.5x Fast"], ["2", "2.0x Frantic"]].forEach(([v, l]) => spdSel.append(el("option", { value: v, textContent: l })));
      spdSel.value = String(sc.bg_speed || 1);
      spdSel.addEventListener("change", () => { sc.bg_speed = Number(spdSel.value); });

      const bgmSel = el("select");
      BGMS.forEach(([v, lbl]) => bgmSel.append(el("option", { value: v, textContent: lbl })));
      bgmSel.value = sc.bgm || "quirky";
      bgmSel.addEventListener("change", () => { sc.bgm = bgmSel.value; });

      const trSel = el("select");
      TRANSITIONS.forEach(([v, lbl]) => trSel.append(el("option", { value: v, textContent: lbl })));
      trSel.value = sc.transition || "crossfade";
      trSel.addEventListener("change", () => { sc.transition = trSel.value; });

      const laySel = el("select");
      [["stage", "Full Cast Staging"], ["cutaway", "Reaction Cutaway"]].forEach(([v, lbl]) => laySel.append(el("option", { value: v, textContent: lbl })));
      laySel.value = sc.layout || "stage";
      laySel.addEventListener("change", () => { sc.layout = laySel.value; });

      const rowMeta = el("div", { className: "mv-scene-meta" },
        el("label", { className: "field" }, el("span", { textContent: "Background" }), locSel),
        el("label", { className: "field" }, el("span", { textContent: "World Motion" }), motSel),
        el("label", { className: "field" }, el("span", { textContent: "Vehicle" }), vehSel),
        el("label", { className: "field" }, el("span", { textContent: "Weather" }), weaSel),
      );
      const rowMeta2 = el("div", { className: "mv-scene-meta" },
        el("label", { className: "field" }, el("span", { textContent: "Living FX" }), fxSel),
        el("label", { className: "field" }, el("span", { textContent: "Scroll Speed" }), spdSel),
        el("label", { className: "field" }, el("span", { textContent: "Music (BGM)" }), bgmSel),
        el("label", { className: "field" }, el("span", { textContent: "Transition" }), trSel),
        el("label", { className: "field" }, el("span", { textContent: "Camera Layout" }), laySel),
      );

      card.append(hdr, rowMeta, rowMeta2);

      // AI BG Prompt box if scene has a suggested custom background prompt
      if (sc.bg_prompt) {
        const bgBox = el("div", { className: "cin-bg-prompt-box" });
        const copyBgBtn = el("button", { type: "button", className: "btn small primary", textContent: "Copy Scene AI BG Prompt" });
        copyBgBtn.addEventListener("click", async () => {
          await navigator.clipboard.writeText(sc.bg_prompt);
          copyBgBtn.textContent = "Copied!";
          setTimeout(() => { copyBgBtn.textContent = "Copy Scene AI BG Prompt"; }, 1800);
        });
        const sendToStudioBtn = el("button", { type: "button", className: "btn small ghost", textContent: "Open Upload Studio" });
        sendToStudioBtn.addEventListener("click", () => {
          $("cinBgStudio").hidden = false;
          $("cinBtnToggleBgStudio").setAttribute("aria-expanded", "true");
          $("cinBgDesc").value = sc.bg_prompt;
          $("cinBgUpName").value = sc.name || `Scene ${idx + 1}`;
          $("cinBgStudio").scrollIntoView({ behavior: "smooth", block: "nearest" });
        });
        bgBox.append(
          el("strong", { textContent: "AI Suggested Custom Background Prompt:" }),
          el("span", { textContent: sc.bg_prompt }),
          el("div", { className: "cap-bar" }, copyBgBtn, sendToStudioBtn),
        );
        card.append(bgBox);
      }

      const ta = el("textarea", { rows: 6, value: sc.script || "", placeholder: "Vikram: [action: drive] [angle: side_right] Why is traffic frozen at eleven?!" });
      ta.addEventListener("input", () => {
        sc.script = ta.value;
        scheduleParseLines(idx);
      });

      const chips = el("div", { className: "conv-chips" });
      CUE_CHIPS.forEach(([label, snip]) => {
        const b = el("button", { type: "button", className: "chip", textContent: "+ " + label });
        b.addEventListener("click", () => {
          insertAtCursor(ta, snip);
          sc.script = ta.value;
          scheduleParseLines(idx);
        });
        chips.append(b);
      });

      // Inline Voice Studio box right under script!
      const vBox = el("div", { className: "cin-voice-studio", id: `cinVoiceBox_${idx}` },
        el("div", { className: "cin-voice-hdr" },
          el("strong", { textContent: "Line-by-Line Teleprompter & Voice Studio" }),
          el("span", { textContent: "Record your own mic voice per line OR keep Auto AI TTS" }),
        ),
        el("div", { className: "cin-voice-lines" }),
      );

      card.append(chips, ta, vBox);
      wrap.append(card);
      scheduleParseLines(idx);
    });
  }

  function applyProjectData(data, msg) {
    cin.id = data.id || slugTitle(data.title);
    $("cinTitle").value = data.title || "Cinema V2 Episode";
    $("cinAspect").value = data.aspect || "16:9";
    $("cinFps").value = String(data.fps || 30);
    $("cinSubStyle").value = data.subtitle_style || "cinema";
    $("cinEndText").value = data.end_text || "";
    $("cinCam").checked = data.cinema_cam !== false;
    $("cinFaceEachOther").checked = data.face_each_other !== false;
    cin.selected = (data.cast || []).map((c) => c.char);
    (data.cast || []).forEach((c) => {
      cin.byChar[c.char] = {
        voice: c.voice,
        speed: c.speed || "normal",
        voice_mode: c.voice_mode || "auto",
      };
    });
    cin.scenes = (data.scenes || []).map((s) => ({ ...s, voice_overrides: s.voice_overrides || {} }));
    renderCastGrid();
    renderScenes();
    if (msg) say("cinImportMsg", msg, true);
  }

  function loadSample() {
    applyProjectData({
      id: "midnight_delay_cinema",
      title: "Midnight Delay Disaster",
      aspect: "16:9",
      fps: 30,
      subtitle_style: "cinema",
      end_text: "Subscribe @micd.own for Part 2!",
      cast: [
        { char: "vikram", voice: defaultEnVoice("vikram", 0), speed: "normal", voice_mode: "auto" },
        { char: "meera", voice: defaultEnVoice("meera", 1), speed: "normal", voice_mode: "auto" },
        { char: "kabir", voice: defaultEnVoice("kabir", 2), speed: "fast", voice_mode: "auto" },
      ],
      scenes: [
        {
          name: "Bedroom Panic",
          location: "bedroom",
          motion: "static",
          vehicle: "none",
          weather: "clear",
          bg_speed: 1.0,
          transition: "fade_black",
          bgm: "quirky",
          layout: "stage",
          script: [
            "Vikram: [deadpan] [angle: side_right] [action: sleep] Five more minutes... zero meetings on Tuesday.",
            "Meera: [angry] [enter: left] [action: point] [sfx: door_slam] [cam: closeup] Wake up! Our train leaves in twenty minutes!",
            "Vikram: [shock] [action: jump] [sfx: vine_boom] Why didn't you throw cold water earlier?!",
          ].join("\n"),
        },
        {
          name: "Highway Auto Chase",
          location: "highway_drive",
          motion: "drive_right",
          vehicle: "auto_rickshaw",
          weather: "clear",
          bg_speed: 1.4,
          transition: "whip_pan",
          bgm: "upbeat",
          layout: "stage",
          script: [
            "Vikram: [excited] [angle: side_right] [action: drive] [cam: wide] Hold your coffee, weaving between two delivery vans!",
            "Meera: [shock] [angle: side_right] [action: sit_talk] [cam: ots_right] That is literally an ambulance behind us!",
            "Kabir: [laugh] [angle: side_right] [action: sit_talk] Relax, even Google Maps gave up on us.",
          ].join("\n"),
        },
        {
          name: "Inside Express Train",
          location: "train_window",
          motion: "train_right",
          vehicle: "train_cabin",
          weather: "clear",
          bg_speed: 1.2,
          transition: "crossfade",
          bgm: "quirky",
          layout: "stage",
          script: [
            "Meera: [shrug] [action: ride_train] [cam: twoshot] Well, at least nobody can disturb us on this train.",
            "Kabir: [shock] [action: phone_hold] [sfx: ping] Wait... why did you put our boss on speakerphone?!",
          ].join("\n"),
        },
        {
          name: "Sunset Jog Escape",
          location: "park_jog",
          motion: "jog_scroll",
          vehicle: "none",
          weather: "sunset",
          bg_speed: 1.1,
          transition: "whip_pan",
          bgm: "upbeat",
          layout: "stage",
          script: [
            "Kabir: [confused] [action: jog] [angle: side_right] Why are we jogging home from the wrong station?!",
            "Vikram: [smug] [action: run] [angle: side_right] [cam: tracking] Step count targets wait for no man! Run faster!",
          ].join("\n"),
        },
      ],
    }, "Loaded 4-scene Cinema V2 sample! Try hitting Record on any line or rendering a Draft.");
  }

  async function refreshProjectList() {
    try {
      const data = await api("/api/cinema/projects");
      const sel = $("cinProjSelect");
      if (!sel) return;
      sel.replaceChildren(el("option", { value: "", textContent: "Current unsaved" }));
      (data.projects || []).forEach((p) => {
        sel.append(el("option", { value: p.id, textContent: `${p.title} (${p.scenes} scenes)` }));
      });
      if (cin.id) sel.value = cin.id;
    } catch { /* ignore */ }
  }

  async function refreshRecordings(pid) {
    if (!pid) return;
    try {
      const data = await api(`/api/cinema/projects/${encodeURIComponent(pid)}/recordings`);
      cin.recordings = data.recordings || {};
      cin.scenes.forEach((_, idx) => renderLineStudio(idx));
    } catch { /* ignore */ }
  }

  async function _runRenderRequest(endpoint, bodyObj, draft, busyLabel) {
    const setCinProgress = (st) => {
      const p = Math.max(0.02, st.progress || 0);
      const pct = Math.round((st.progress || 0) * 100);
      $("cinBarFill").style.transform = `scaleX(${st.status === "done" ? 1 : p})`;
      $("cinBarFill").parentElement.setAttribute("aria-valuenow", pct);
      $("cinProgressPct").textContent = formatJobPct(st);
      $("cinProgressMsg").textContent = st.message || st.status || busyLabel;
    };
    $("cinProgress").hidden = false;
    setCinProgress({ progress: 0.02, status: "queued", message: busyLabel });
    $("cinBtnDraft").disabled = true;
    $("cinBtnFull").disabled = true;
    if ($("cinBtnHookB")) $("cinBtnHookB").disabled = true;
    say("cinRenderMsg", "");

    try {
      const job = await api(endpoint, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(bodyObj),
      });
      cin.job = job;
      const doneJob = await pollJob(job, setCinProgress, 650);
      const url = `/videos/${encodeURIComponent(doneJob.file)}?v=${Date.now()}`;
      const vid = $("cinVideo");
      vid.src = url;
      vid.hidden = false;
      $("cinPlaceholder").hidden = true;
      const dl = $("cinBtnDownload");
      dl.href = `/videos/${encodeURIComponent(doneJob.file)}?download=1`;
      dl.download = doneJob.file;
      dl.hidden = false;
      const cov = $("cinBtnCover");
      if (cov) {
        if (doneJob.cover_file) {
          cov.href = `/covers/${encodeURIComponent(doneJob.cover_file)}?download=1`;
          cov.download = doneJob.cover_file;
          cov.hidden = false;
        } else {
          cov.hidden = true;
        }
      }
      refreshProjectList();
      if (typeof loadVideos === "function") loadVideos();
    } catch (err) {
      say("cinRenderMsg", err.message);
    } finally {
      $("cinProgress").hidden = true;
      $("cinBtnDraft").disabled = false;
      $("cinBtnFull").disabled = false;
      if ($("cinBtnHookB")) $("cinBtnHookB").disabled = false;
    }
  }

  async function renderCinema(draft) {
    if (cin.selected.length < 2) {
      say("cinCastMsg", "Select at least 2 characters.");
      return;
    }
    const payload = buildPayload(draft);
    if (!payload.scenes.some((s) => s.script.trim())) {
      say("cinRenderMsg", "Add dialogue lines in at least one scene.");
      return;
    }
    await _runRenderRequest("/api/cinema/render", payload, draft, draft ? "Starting 720p Draft" : "Starting 1080p Cinema Master");
  }

  async function renderHookB() {
    if (cin.selected.length < 2) {
      say("cinCastMsg", "Select at least 2 characters.");
      return;
    }
    const hookB = ($("cinHookB")?.value || "").trim();
    if (!hookB) {
      say("cinRenderMsg", "Enter a Hook B opening line first.");
      return;
    }
    const payload = buildPayload(true);
    if (!payload.scenes.some((s) => s.script.trim())) {
      say("cinRenderMsg", "Add dialogue lines in at least one scene.");
      return;
    }
    await _runRenderRequest("/api/cinema/ab-hook", { proj: payload, hook_b: hookB }, true, "Rendering Hook B (Reusing Scenes 2+)");
  }

  function wire() {
    if (!$("view-cinema")) return;

    $("cinBtnPrompt").addEventListener("click", async () => {
      try {
        const eng = $("cinPromptEngine")?.value || "en_kokoro";
        const castParam = encodeURIComponent((cin.selected || []).join(","));
        const aspectParam = encodeURIComponent($("cinAspect")?.value || "16:9");
        const d = await api(`/api/cinema/prompt?engine=${encodeURIComponent(eng)}&cast=${castParam}&aspect=${aspectParam}`);
        await navigator.clipboard.writeText(d.prompt);
        say("cinImportMsg", "Copied Cinema AI Director Prompt (matched to cast, aspect, engine & backgrounds)!", true);
      } catch (e) {
        say("cinImportMsg", e.message);
      }
    });

    async function runAudit() {
      say("cinRenderMsg", "");
      try {
        const res = await api("/api/cinema/audit", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(buildPayload(false)),
        });
        const box = $("cinAuditBox");
        box.hidden = false;
        const s = res.summary || {};
        $("cinAuditScore").textContent = `${s.score ?? 100}/100`;
        $("cinAuditSummary").textContent = `${s.critical || 0} critical · ${s.warning || 0} warning(s) · ${s.suggestion || 0} suggestion(s) · Est. ~${s.est_duration_s || 0}s`;
        const chkList = $("cinAuditChecks");
        chkList.replaceChildren();
        (res.checks || []).forEach((c) => {
          const li = el("li", { "data-st": c.status }, el("span", { textContent: c.name }), el("b", { textContent: c.status.toUpperCase() }));
          li.title = c.detail || "";
          chkList.append(li);
        });
        const issList = $("cinAuditIssues");
        issList.replaceChildren();
        (res.issues || []).forEach((it) => {
          const li = el("li", { "data-sev": it.severity }, `[${it.severity.toUpperCase()}] ${it.message}${it.fix_hint ? " — " + it.fix_hint : ""}`);
          issList.append(li);
        });
        const dirty = (res.cleaned_scenes || []).some((cln, idx) => cin.scenes[idx] && cln !== (cin.scenes[idx].script || "").trim());
        $("cinBtnClean").hidden = !dirty;
        $("cinBtnClean").onclick = () => {
          (res.cleaned_scenes || []).forEach((cln, idx) => {
            if (cin.scenes[idx] && cln) cin.scenes[idx].script = cln;
          });
          renderScenes();
          runAudit();
        };
      } catch (e) {
        say("cinRenderMsg", e.message);
      }
    }
    $("cinBtnAudit")?.addEventListener("click", runAudit);

    $("cinBtnToggleBgStudio").addEventListener("click", () => {
      $("cinBgStudio").hidden = !$("cinBgStudio").hidden;
      $("cinBtnToggleBgStudio").setAttribute("aria-expanded", String(!$("cinBgStudio").hidden));
      if (!$("cinBgStudio").hidden) renderBgGallery();
    });

    $("cinBtnCopyBgPrompt").addEventListener("click", async () => {
      try {
        const d = await api("/api/cinema/backgrounds/prompt", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            description: $("cinBgDesc").value,
            mood: $("cinBgMood").value,
            indoor_outdoor: $("cinBgEnv").value,
            seamless: $("cinBgSeamless").checked,
            aspect: $("cinAspect").value,
          }),
        });
        await navigator.clipboard.writeText(d.prompt);
        $("cinBgPromptOut").hidden = false;
        $("cinBgPromptOut").textContent = "Copied AI Image Prompt! Paste into ChatGPT/Gemini, then upload here.";
      } catch (e) {
        say("cinBgMsg", e.message);
      }
    });

    $("cinBtnUploadBg").addEventListener("click", async () => {
      const f = $("cinBgUpFile").files && $("cinBgUpFile").files[0];
      if (!f) { say("cinBgMsg", "Choose a PNG, JPG or WebP image file first."); return; }
      const fd = new FormData();
      fd.append("file", f);
      fd.append("name", $("cinBgUpName").value || f.name.replace(/\.[^.]+$/, ""));
      fd.append("seamless", $("cinBgSeamless").checked ? "true" : "false");
      fd.append("prompt", $("cinBgDesc").value || "");
      fd.append("default_motion", $("cinBgUpMotion").value || "static");
      try {
        const added = await fetch("/api/cinema/backgrounds/upload", { method: "POST", body: fd }).then(async (r) => {
          const j = await r.json();
          if (!r.ok) throw new Error(j.detail || "Upload failed");
          return j;
        });
        say("cinBgMsg", `Added background '${added.label}' (${added.id})! Available in all scene dropdowns & AI prompts.`, true);
        $("cinBgUpFile").value = "";
        await refreshBackgrounds();
      } catch (e) {
        say("cinBgMsg", e.message);
      }
    });

    $("cinBtnImport").addEventListener("click", async () => {
      try {
        const imported = await api("/api/cinema/import", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ script: $("cinImportText").value }),
        });
        applyProjectData(imported, `Imported "${imported.title}" with ${imported.scenes.length} scene(s)!`);
      } catch (e) {
        say("cinImportMsg", e.message);
      }
    });

    $("cinBtnSample").addEventListener("click", loadSample);

    $("cinBtnAddScene").addEventListener("click", () => {
      cin.scenes.push({
        name: `Scene ${cin.scenes.length + 1}`,
        location: "city_street",
        motion: "static",
        vehicle: "none",
        weather: "clear",
        bg_speed: 1.0,
        transition: "crossfade",
        bgm: "quirky",
        layout: "stage",
        voice_overrides: {},
        script: "Vikram: [smug] [angle: three_quarter_right] Scene two starts right here!\nMeera: [laugh] [action: wave] Let's go!",
      });
      renderScenes();
    });

    $("cinBtnSave").addEventListener("click", async () => {
      try {
        const saved = await api("/api/cinema/projects", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(buildPayload(false)),
        });
        cin.id = saved.id;
        await refreshProjectList();
        say("cinProjMsg", `Saved Cinema project '${saved.title}'.`, true);
      } catch (e) {
        say("cinProjMsg", e.message);
      }
    });

    $("cinProjSelect").addEventListener("change", async () => {
      const pid = $("cinProjSelect").value;
      if (!pid) return;
      try {
        const data = await api(`/api/cinema/projects/${encodeURIComponent(pid)}`);
        applyProjectData(data, `Loaded "${data.title}".`);
        await refreshRecordings(pid);
      } catch (e) {
        say("cinProjMsg", e.message);
      }
    });

    $("cinBtnDraft").addEventListener("click", () => renderCinema(true));
    $("cinBtnFull").addEventListener("click", () => renderCinema(false));
    $("cinBtnHookB")?.addEventListener("click", renderHookB);
  }

  document.addEventListener("voices-updated", () => renderCastGrid());
  document.addEventListener("tab", async (e) => {
    if (e.detail !== "cinema") return;
    if (!cin.chars.length) {
      try {
        const mc = await api("/api/cinema/characters");
        cin.chars = (mc.characters || []).concat(state.characters || []);
      } catch {
        cin.chars = state.characters || [];
      }
    }
    if (!cin.backgrounds.length) await refreshBackgrounds();
    if (!cin.scenes.length) loadSample();
    else { renderCastGrid(); renderScenes(); }
    refreshProjectList();
    if (cin.id) refreshRecordings(cin.id);
  });

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", wire);
  else wire();
})();
