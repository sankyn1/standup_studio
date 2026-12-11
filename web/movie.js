/* Multi-Scene Movie Studio UI (#movie) */
(() => {
  const MV_COLORS = ["#ff4fa3", "#3dd7ff", "#ffb84d", "#3ddc97"];
  const SPEED_OPTS = [["slow", "Slow"], ["normal", "Normal"], ["fast", "Fast"]];
  const LOCATIONS = [
    ["living_room", "Living Room"],
    ["office", "Office Desk"],
    ["cafe", "Cozy Cafe"],
    ["street", "Street / Park"],
    ["phone_call", "Split-Screen Call"],
    ["stage", "Standup Stage"],
  ];
  const TRANSITIONS = [
    ["crossfade", "Crossfade"],
    ["fade_black", "Fade to Black"],
    ["whip_pan", "Whip Pan"],
    ["cut", "Hard Cut"],
  ];
  const BGMS = [
    ["none", "No BGM"],
    ["quirky", "Quirky Comedy"],
    ["upbeat", "Upbeat Groove"],
    ["tense", "Tense / Awkward"],
    ["emotional", "Emotional Warm"],
  ];
  const CUE_CHIPS = [
    ["Close-Up", "[cam: closeup] "],
    ["Wide", "[cam: wide] "],
    ["Shake", "[cam: shake] "],
    ["Walk", "[action: walk] "],
    ["Run", "[action: run] "],
    ["Clap", "[action: clap] "],
    ["Wave", "[action: wave] "],
    ["Point", "[action: point] "],
    ["Dance", "[action: dance] "],
    ["Sit", "[action: sit] "],
    ["Jump", "[action: jump] "],
    ["Shrug", "[action: shrug] "],
    ["Walk In L", "[enter: left] "],
    ["Walk In R", "[enter: right] "],
    ["Ping SFX", "[sfx: ping] "],
    ["Phone Ring", "[sfx: phone_ring] "],
    ["Door Slam", "[sfx: door_slam] "],
    ["Boom", "[sfx: vine_boom] "],
  ];

  const mv = {
    id: "",
    chars: [],
    selected: [],
    byChar: {},
    scenes: [],
    job: null,
  };

  const charById = (id) => mv.chars.find((c) => c.id === id) || state.characters.find((c) => c.id === id);

  function defaultEnVoice(charId, idx) {
    const voices = state.voices || [];
    if (!voices.length) return "";
    const pref = {
      vikram: ["kokoro:am_adam", "kokoro:am_michael"],
      meera: ["kokoro:af_heart", "kokoro:af_bella"],
      kabir: ["kokoro:am_puck", "kokoro:am_adam"],
      chintu: ["kokoro:bm_george", "kokoro:am_michael"],
      mic_bhai: ["kokoro:am_adam", "kokoro:am_michael"],
      mic_didi: ["kokoro:af_heart", "kokoro:af_bella"],
      new_character: ["kokoro:am_puck", "kokoro:am_adam"],
      stick_bhai: ["kokoro:bm_george", "kokoro:am_michael"],
    }[charId] || [];
    for (const pid of pref) {
      if (voices.some((v) => v.id === pid)) return pid;
    }
    return voices[idx % voices.length].id;
  }

  function ensureCastDefaults() {
    const chars = mv.chars.length ? mv.chars : (state.characters || []);
    if (mv.selected.length < 2 && chars.length) {
      mv.selected = chars.slice(0, Math.min(4, chars.length)).map((c) => c.id);
    }
    chars.forEach((c, idx) => {
      const cur = mv.byChar[c.id] || {};
      const ok = (state.voices || []).some((v) => v.id === cur.voice);
      mv.byChar[c.id] = {
        voice: ok ? cur.voice : defaultEnVoice(c.id, idx),
        speed: SPEED_OPTS.some(([s]) => s === cur.speed) ? cur.speed : "normal",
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

  function renderCast() {
    const grid = $("mvCastGrid");
    if (!grid) return;
    const chars = mv.chars.length ? mv.chars : (state.characters || []);
    const voices = state.voices || [];

    grid.replaceChildren(
      ...chars.map((c) => {
        const idx = mv.selected.indexOf(c.id);
        const on = idx >= 0;
        const cfg = mv.byChar[c.id] || { voice: voices[0]?.id || "", speed: "normal" };
        const dotColor = on ? MV_COLORS[idx % MV_COLORS.length] : "var(--border)";

        const cb = el("input", { type: "checkbox" });
        cb.checked = on;
        cb.addEventListener("change", () => {
          say("mvCastMsg", "");
          if (cb.checked) {
            if (mv.selected.length >= 4) {
              cb.checked = false;
              say("mvCastMsg", "Up to 4 characters per movie.");
              return;
            }
            mv.selected.push(c.id);
          } else {
            if (mv.selected.length <= 2) {
              cb.checked = true;
              say("mvCastMsg", "Keep at least 2 characters in the cast.");
              return;
            }
            mv.selected = mv.selected.filter((id) => id !== c.id);
          }
          renderCast();
          renderScenes();
        });

        const vSel = el(
          "select",
          { "aria-label": `${c.name} voice` },
          ...voices.map((v) => el("option", { value: v.id, textContent: v.name }))
        );
        vSel.value = cfg.voice;
        vSel.addEventListener("change", () => { mv.byChar[c.id].voice = vSel.value; });

        const sSel = el(
          "select",
          { "aria-label": `${c.name} speed` },
          ...SPEED_OPTS.map(([v, lbl]) => el("option", { value: v, textContent: lbl }))
        );
        sSel.value = cfg.speed;
        sSel.addEventListener("change", () => { mv.byChar[c.id].speed = sSel.value; });

        const thumbSrc = c.thumb || imageUrl(c.id, c.expressions?.[0] || "deadpan");
        return el(
          "div",
          { className: `conv-card${on ? " on" : ""}` },
          el(
            "label",
            { className: "conv-card-head" },
            cb,
            el("img", { src: thumbSrc, alt: "" }),
            el(
              "div",
              { className: "conv-card-title" },
              el("strong", {}, el("span", { className: "conv-dot", style: `background:${dotColor}` }), c.name),
              el("small", { textContent: on ? `Vector Actor ${idx + 1}` : "2D Vector" })
            )
          ),
          el("div", { className: "conv-card-controls" }, vSel, sSel)
        );
      })
    );
  }

  function renderScenes() {
    const box = $("mvScenes");
    if (!box) return;
    if (!mv.scenes.length) {
      mv.scenes.push({
        name: "Scene 1",
        location: "living_room",
        transition: "crossfade",
        bgm: "quirky",
        layout: "stage",
        bgm_volume: 0.22,
        sfx_volume: 0.45,
        script: "",
      });
    }

    box.replaceChildren(
      ...mv.scenes.map((sc, i) => {
        const titleIn = el("input", { type: "text", value: sc.name || `Scene ${i + 1}`, maxlength: 40 });
        titleIn.addEventListener("input", () => { sc.name = titleIn.value; });

        const up = el("button", { type: "button", className: "btn small ghost", textContent: "Up", disabled: i === 0 });
        up.addEventListener("click", () => {
          [mv.scenes[i - 1], mv.scenes[i]] = [mv.scenes[i], mv.scenes[i - 1]];
          renderScenes();
        });
        const dn = el("button", { type: "button", className: "btn small ghost", textContent: "Down", disabled: i === mv.scenes.length - 1 });
        dn.addEventListener("click", () => {
          [mv.scenes[i + 1], mv.scenes[i]] = [mv.scenes[i], mv.scenes[i + 1]];
          renderScenes();
        });
        const del = el("button", { type: "button", className: "btn small ghost", textContent: "Remove", disabled: mv.scenes.length <= 1 });
        del.addEventListener("click", () => {
          mv.scenes.splice(i, 1);
          renderScenes();
        });

        const locSel = el("select", {}, ...LOCATIONS.map(([v, l]) => el("option", { value: v, textContent: l })));
        locSel.value = sc.location || "living_room";
        locSel.addEventListener("change", () => { sc.location = locSel.value; });

        const trSel = el("select", {}, ...TRANSITIONS.map(([v, l]) => el("option", { value: v, textContent: l })));
        trSel.value = sc.transition || "crossfade";
        trSel.addEventListener("change", () => { sc.transition = trSel.value; });

        const bgmSel = el("select", {}, ...BGMS.map(([v, l]) => el("option", { value: v, textContent: l })));
        bgmSel.value = sc.bgm || "none";
        bgmSel.addEventListener("change", () => { sc.bgm = bgmSel.value; });

        const laySel = el("select", {}, el("option", { value: "stage", textContent: "Stage Group" }), el("option", { value: "cutaway", textContent: "Cutaway Solo" }));
        laySel.value = sc.layout || "stage";
        laySel.addEventListener("change", () => { sc.layout = laySel.value; });

        const ta = el("textarea", {
          rows: 5,
          placeholder: "Speaker: [smug] [cam: closeup] Write scene lines...",
        });
        ta.value = sc.script || "";
        ta.addEventListener("input", () => { sc.script = ta.value; });

        const spkChips = mv.selected.map((cid, ci) => {
          const name = charById(cid)?.name || cid;
          const b = el(
            "button",
            { type: "button", className: "conv-chip" },
            el("span", { className: "conv-dot", style: `background:${MV_COLORS[ci % MV_COLORS.length]}` }),
            name
          );
          b.addEventListener("click", () => {
            const p = ta.selectionStart ?? ta.value.length;
            const prefix = p > 0 && ta.value[p - 1] !== "\n" ? `\n${name}: ` : `${name}: `;
            insertAtCursor(ta, prefix);
            sc.script = ta.value;
          });
          return b;
        });

        const cueBtns = CUE_CHIPS.map(([lbl, code]) => {
          const b = el("button", { type: "button", className: "mv-cue", textContent: `+ ${lbl}` });
          b.addEventListener("click", () => {
            insertAtCursor(ta, code);
            sc.script = ta.value;
          });
          return b;
        });

        return el(
          "div",
          { className: "mv-scene" },
          el(
            "div",
            { className: "mv-scene-head" },
            el("div", { className: "mv-scene-title" }, el("span", { className: "num", textContent: String(i + 1) }), titleIn),
            el("div", { className: "mv-scene-btns" }, up, dn, del)
          ),
          el(
            "div",
            { className: "grid2" },
            el("label", { className: "field" }, el("span", { textContent: "Location" }), locSel),
            el("label", { className: "field" }, el("span", { textContent: "Scene transition" }), trSel),
            el("label", { className: "field" }, el("span", { textContent: "Background music" }), bgmSel),
            el("label", { className: "field" }, el("span", { textContent: "Camera framing" }), laySel)
          ),
          el("div", { className: "conv-chips" }, ...spkChips),
          el("div", { className: "mv-cues" }, ...cueBtns),
          ta
        );
      })
    );
  }

  function loadSampleMovie() {
    const names = mv.selected.map((id) => charById(id)?.name || id);
    const n0 = names[0] || "Vikram";
    const n1 = names[1] || "Meera";
    const n2 = names[2] || n0;
    const n3 = names[3] || n1;

    $("mvTitle").value = "Friday Office Escape Episode";
    mv.scenes = [
      {
        name: "Scene 1 — Morning Panic",
        location: "living_room",
        transition: "crossfade",
        bgm: "quirky",
        layout: "stage",
        bgm_volume: 0.22,
        sfx_volume: 0.45,
        script: [
          `${n0}: [smug] [action: phone_hold] [sfx: phone_ring] Guys, fifteen missed calls from mom before breakfast.`,
          `${n1}: [shock] [action: jump] [cam: closeup] Wait... did you tell her comedy is your career?`,
          `${n2}: [laugh] [action: laugh_hard] Nobody in this house is brave enough for that call!`,
        ].join("\n"),
      },
      {
        name: "Scene 2 — Office Rescue",
        location: "office",
        transition: "fade_black",
        bgm: "tense",
        layout: "stage",
        bgm_volume: 0.22,
        sfx_volume: 0.48,
        script: [
          `${n3}: [enter: right] [action: run] [sfx: door_slam] Emergency! The manager saw our comedy video on his laptop!`,
          `${n0}: [shock] [action: facepalm] [cam: shake] Wait what? I told him it was a serious workshop!`,
          `${n1}: [teasing] [action: point] [sfx: crickets] Good luck explaining why he is the punchline.`,
        ].join("\n"),
      },
      {
        name: "Scene 3 — Friday Celebration",
        location: "cafe",
        transition: "whip_pan",
        bgm: "upbeat",
        layout: "stage",
        bgm_volume: 0.20,
        sfx_volume: 0.48,
        script: [
          `${n0}: [excited] [action: clap] Turns out he loved the joke and bought us coffee!`,
          `${n2}: [laugh] [action: dance] [cam: closeup] Even our tough critics cannot stop cheering!`,
        ].join("\n"),
      },
    ];
    renderScenes();
    say("mvProjMsg", "Loaded 3-scene comedy sample. Ready to render a 720p draft!", true);
  }

  function buildPayload(draft) {
    return {
      id: mv.id || "",
      title: $("mvTitle").value.trim() || "My Comedy Episode",
      cast: mv.selected.map((id) => ({
        char: id,
        voice: mv.byChar[id]?.voice || (state.voices[0]?.id || ""),
        speed: mv.byChar[id]?.speed || "normal",
      })),
      scenes: mv.scenes,
      aspect: $("mvAspect").value,
      quality: draft ? "draft" : "hd",
      fps: Number($("mvFps").value || 60),
      subtitle_style: $("mvSubStyle").value,
      cinema_cam: $("mvCinemaCam").checked,
      face_each_other: $("mvFaceEachOther").checked,
      max_chars: 52,
      workers: Number($("workers").value || 2),
      draft,
      sign: $("sign").value,
      end_text: $("mvEndText").value.trim(),
      watermark_on: $("wmOn").checked,
      watermark_name: $("wmName").value.trim(),
      watermark_handle: $("wmHandle").value.trim(),
      watermark_pos: radio("wmPos") || "top-right",
      watermark_opacity: Number($("wmOpacity").value || 0.78),
    };
  }

  async function refreshProjects() {
    try {
      const { projects } = await api("/api/movie/projects");
      const sel = $("mvProjSelect");
      sel.replaceChildren(
        el("option", { value: "", textContent: "Current / New project" }),
        ...projects.map((p) => el("option", { value: p.id, textContent: `${p.title} (${p.scenes} scenes)` }))
      );
      if (mv.id && projects.some((p) => p.id === mv.id)) sel.value = mv.id;
    } catch { /* ignore */ }
  }

  async function saveProject() {
    say("mvProjMsg", "");
    try {
      const saved = await api("/api/movie/projects", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(buildPayload(false)),
      });
      mv.id = saved.id;
      await refreshProjects();
      say("mvProjMsg", `Saved "${saved.title}" cleanly.`, true);
    } catch (e) {
      say("mvProjMsg", e.message);
    }
  }

  async function loadProject(pid) {
    if (!pid) return;
    say("mvProjMsg", "");
    try {
      const p = await api("/api/movie/projects/" + encodeURIComponent(pid));
      mv.id = p.id || pid;
      $("mvTitle").value = p.title || pid;
      mv.selected = (p.cast || []).map((c) => c.char).filter((id) => charById(id));
      (p.cast || []).forEach((c) => {
        if (charById(c.char)) mv.byChar[c.char] = { voice: c.voice, speed: c.speed || "normal" };
      });
      ensureCastDefaults();
      mv.scenes = p.scenes || [];
      if (p.aspect) $("mvAspect").value = p.aspect;
      if (p.fps) $("mvFps").value = String(p.fps);
      if (p.subtitle_style) $("mvSubStyle").value = p.subtitle_style;
      $("mvCinemaCam").checked = p.cinema_cam !== false;
      $("mvFaceEachOther").checked = p.face_each_other !== false;
      $("mvEndText").value = p.end_text || "";
      renderCast();
      renderScenes();
      say("mvProjMsg", `Loaded "${p.title}".`, true);
    } catch (e) {
      say("mvProjMsg", e.message);
    }
  }

  function updateMvButtons() {
    const busy = !!mv.job;
    $("mvBtnDraft").disabled = $("mvBtnFull").disabled = busy;
  }

  function setMvProgress(job) {
    const pct = Math.round((job.progress || 0) * 100);
    $("mvBarFill").style.transform = `scaleX(${job.progress || 0})`;
    $("mvProgressPct").textContent = formatJobPct(job);
    $("mvBarFill").parentElement.setAttribute("aria-valuenow", pct);
    $("mvProgressMsg").textContent = job.message || "Working";
  }

  async function startMovieRender(draft) {
    say("mvRenderMsg", "");
    mv.job = "starting";
    updateMvButtons();
    try {
      const job = await api("/api/movie/render", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(buildPayload(draft)),
      });
      mv.job = job.id;
      $("mvBtnDownload").hidden = true;
      $("mvProgress").hidden = false;
      setMvProgress(job);
      let failures = 0;
      let cur = job;
      while (cur.status === "queued" || cur.status === "running") {
        await new Promise((r) => setTimeout(r, 900));
        try {
          cur = await api("/api/jobs/" + cur.id);
          failures = 0;
          setMvProgress(cur);
        } catch (e) {
          if (e.status === 404 || ++failures > 10) { cur = { status: "error", message: e.message }; break; }
        }
      }
      mv.job = null;
      $("mvProgress").hidden = true;
      updateMvButtons();
      if (cur.status === "done") {
        const url = "/videos/" + encodeURIComponent(cur.file);
        $("mvPlaceholder").hidden = true;
        const vid = $("mvVideo");
        vid.src = url;
        vid.hidden = false;
        const dl = $("mvBtnDownload");
        dl.href = url + "?download=1";
        dl.hidden = false;
        say("mvRenderMsg", `Movie ready in ${cur.seconds}s! Also saved in Library.`, true);
        if (typeof loadVideos === "function") loadVideos();
        refreshProjects();
      } else {
        say("mvRenderMsg", cur.message || "Movie render failed.");
      }
    } catch (e) {
      mv.job = null;
      updateMvButtons();
      say("mvRenderMsg", e.message);
    }
  }

  async function copyMoviePrompt() {
    say("mvImportMsg", "");
    try {
      const eng = $("mvPromptEngine")?.value || "all";
      const { prompt } = await api(`/api/movie/prompt?engine=${encodeURIComponent(eng)}`);
      if (navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(prompt);
        say("mvImportMsg", "Copied AI Movie Prompt for selected audio model! Paste it into ChatGPT/Claude/Gemini.", true);
      } else {
        $("mvImportText").value = prompt;
        $("mvImportText").select();
        say("mvImportMsg", "Prompt placed in the box above (press Ctrl+C to copy).", true);
      }
    } catch (e) {
      say("mvImportMsg", e.message);
    }
  }

  async function autoImportScript() {
    say("mvImportMsg", "");
    const raw = $("mvImportText").value.trim();
    if (!raw) {
      say("mvImportMsg", "Paste a formatted AI script first (click 'Copy AI Prompt' to get the template).");
      return;
    }
    try {
      const data = await api("/api/movie/import", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ script: raw }),
      });
      mv.id = "";
      $("mvTitle").value = data.title || "My Comedy Episode";
      if (data.aspect) $("mvAspect").value = data.aspect;
      if (data.subtitle_style) $("mvSubStyle").value = data.subtitle_style;
      if (typeof data.end_text === "string") $("mvEndText").value = data.end_text;
      $("mvStageBox").classList.toggle("wide", $("mvAspect").value === "16:9");

      mv.selected = (data.cast || []).map((c) => c.char).filter((id) => charById(id));
      (data.cast || []).forEach((c) => {
        if (charById(c.char)) mv.byChar[c.char] = { voice: c.voice, speed: c.speed || "normal" };
      });
      ensureCastDefaults();
      mv.scenes = data.scenes || [];
      renderCast();
      renderScenes();
      const warn = (data.warnings || []).join(" ");
      say("mvImportMsg", `Built ${mv.scenes.length} scene(s) and assigned ${mv.selected.length} cast voices automatically! ${warn}`.trim(), warn ? "info" : true);
    } catch (e) {
      say("mvImportMsg", e.message);
    }
  }

  function wire() {
    $("mvBtnPrompt")?.addEventListener("click", copyMoviePrompt);
    $("mvBtnImport")?.addEventListener("click", autoImportScript);
    $("mvBtnAddScene")?.addEventListener("click", () => {
      mv.scenes.push({
        name: `Scene ${mv.scenes.length + 1}`,
        location: "cafe",
        transition: "crossfade",
        bgm: "quirky",
        layout: "stage",
        bgm_volume: 0.22,
        sfx_volume: 0.45,
        script: "",
      });
      renderScenes();
    });
    $("mvBtnSample")?.addEventListener("click", loadSampleMovie);
    $("mvBtnSave")?.addEventListener("click", saveProject);
    $("mvProjSelect")?.addEventListener("change", (e) => loadProject(e.target.value));
    $("mvBtnDraft")?.addEventListener("click", () => startMovieRender(true));
    $("mvBtnFull")?.addEventListener("click", () => startMovieRender(false));
    $("mvAspect")?.addEventListener("change", () => {
      $("mvStageBox").classList.toggle("wide", $("mvAspect").value === "16:9");
    });

    document.addEventListener("voices-updated", () => renderCast());
    document.addEventListener("config-ready", async () => {
      try {
        const res = await api("/api/movie/characters");
        mv.chars = res.characters || [];
      } catch { mv.chars = []; }
      ensureCastDefaults();
      renderCast();
      renderScenes();
      refreshProjects();
    });
  }

  wire();
})();
