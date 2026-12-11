/* Conversation Mode UI — multi-character dialogue cast, script, reactions & render */
(() => {
  const CONV_COLORS = ["#ff4fa3", "#3dd7ff", "#ffb84d", "#3ddc97"];
  const SPEED_OPTS = [
    ["slow", "Slow"],
    ["normal", "Normal"],
    ["fast", "Fast"],
  ];
  const CAM_OPTS = [
    ["", "Auto"],
    ["wide", "Wide"],
    ["closeup", "Close-Up"],
    ["twoshot", "Two-Shot"],
    ["pan_left", "Pan Left"],
    ["pan_right", "Pan Right"],
    ["shake", "Shake"],
    ["cut", "Hard Cut"],
  ];
  const MOTION_OPTS = [
    ["", "Standing"],
    ["enter_left", "Walk In L"],
    ["enter_right", "Walk In R"],
    ["exit_left", "Exit L"],
    ["exit_right", "Exit R"],
  ];

  const conv = {
    selected: [],
    byChar: {},
    layout: "stage",
    audioId: null,
    rows: [],
    job: null,
    stopAt: null,
    activeRow: -1,
  };

  const charById = (id) => state.characters.find((c) => c.id === id);
  const convLayout = () =>
    document.querySelector('input[name="convLayout"]:checked')?.value || "stage";
  const convRowOffset = () => Number($("convOffset")?.value || 0);

  function resolveExpr(charId, expr) {
    const ch = charById(charId);
    if (!ch || !ch.expressions.length) return expr || "deadpan";
    let cur = expr;
    let guard = 0;
    while (cur && !ch.expressions.includes(cur) && guard++ < 8) {
      cur = (state.fallback || {})[cur];
    }
    return ch.expressions.includes(cur) ? cur : ch.expressions[0];
  }

  function saveConv() {
    try {
      localStorage.setItem(
        "studio_conv",
        JSON.stringify({
          selected: conv.selected,
          byChar: conv.byChar,
          layout: convLayout(),
          script: $("convScript").value,
          maxChars: $("convMaxChars").value,
          offset: $("convOffset").value,
        })
      );
    } catch { /* private mode */ }
  }

  function restoreConv() {
    try {
      const saved = JSON.parse(localStorage.getItem("studio_conv") || "{}");
      if (saved.byChar && typeof saved.byChar === "object") conv.byChar = saved.byChar;
      if (Array.isArray(saved.selected)) {
        const validIds = new Set(state.characters.map((c) => c.id));
        conv.selected = saved.selected.filter((id) => validIds.has(id)).slice(0, 4);
      }
      if (saved.layout === "stage" || saved.layout === "cutaway") {
        const inp = document.querySelector(`input[name="convLayout"][value="${saved.layout}"]`);
        if (inp) inp.checked = true;
      }
      if (typeof saved.script === "string" && saved.script) $("convScript").value = saved.script;
      if (saved.maxChars) $("convMaxChars").value = saved.maxChars;
      if (saved.offset !== undefined) $("convOffset").value = saved.offset;
    } catch { /* ignore */ }
  }

  function defaultVoiceFor(charId, index) {
    const voices = state.voices || [];
    if (!voices.length) return "";
    const pref = {
      mic_didi: ["kokoro_hf_alpha", "kokoro_af_heart", "hi_f_pratham"],
      new_character: ["kokoro_am_adam", "kokoro_hm_omega", "en_us_ryan"],
      stick_bhai: ["kokoro_af_bella", "kokoro_am_michael", "hi_m_rohan"],
      mic_bhai: ["kokoro_hm_omega", "hi_m_rohan", "kokoro_am_michael"],
    }[charId] || [];
    for (const pid of pref) {
      if (voices.some((v) => v.id === pid)) return pid;
    }
    return voices[index % voices.length].id;
  }

  function ensureDefaults() {
    const chars = state.characters || [];
    if (conv.selected.length < 2 && chars.length) {
      conv.selected = chars.slice(0, Math.min(4, chars.length)).map((c) => c.id);
    }
    chars.forEach((c, idx) => {
      const entry = conv.byChar[c.id] || {};
      const hasVoice = (state.voices || []).some((v) => v.id === entry.voice);
      conv.byChar[c.id] = {
        voice: hasVoice ? entry.voice : defaultVoiceFor(c.id, idx),
        speed: SPEED_OPTS.some(([s]) => s === entry.speed) ? entry.speed : "normal",
      };
    });
  }

  function castList() {
    return conv.selected.map((id) => ({
      char: id,
      voice: conv.byChar[id]?.voice || (state.voices[0]?.id || ""),
      speed: conv.byChar[id]?.speed || "normal",
    }));
  }

  function colorFor(charId) {
    const idx = conv.selected.indexOf(charId);
    return CONV_COLORS[(idx >= 0 ? idx : 0) % CONV_COLORS.length];
  }

  function renderCast() {
    const grid = $("convCastGrid");
    if (!grid) return;
    const chars = state.characters || [];
    const voices = state.voices || [];

    grid.replaceChildren(
      ...chars.map((c) => {
        const idx = conv.selected.indexOf(c.id);
        const on = idx >= 0;
        const cfg = conv.byChar[c.id] || { voice: voices[0]?.id || "", speed: "normal" };
        const dotColor = on ? CONV_COLORS[idx % CONV_COLORS.length] : "var(--border)";

        const cb = el("input", { type: "checkbox" });
        cb.checked = on;
        cb.addEventListener("change", () => {
          say("convCastMsg", "");
          if (cb.checked) {
            if (conv.selected.length >= 4) {
              cb.checked = false;
              say("convCastMsg", "Up to 4 characters can share the stage.");
              return;
            }
            conv.selected.push(c.id);
          } else {
            if (conv.selected.length <= 2) {
              cb.checked = true;
              say("convCastMsg", "Keep at least 2 characters in a conversation.");
              return;
            }
            conv.selected = conv.selected.filter((id) => id !== c.id);
          }
          markStale();
          renderCast();
          renderChips();
          renderConvStage();
          saveConv();
        });

        const voiceSel = el(
          "select",
          { "aria-label": `${c.name} voice` },
          ...voices.map((v) => el("option", { value: v.id, textContent: v.name }))
        );
        voiceSel.value = cfg.voice;
        voiceSel.addEventListener("change", () => {
          conv.byChar[c.id].voice = voiceSel.value;
          markStale();
          saveConv();
        });

        const speedSel = el(
          "select",
          { "aria-label": `${c.name} speed` },
          ...SPEED_OPTS.map(([val, label]) => el("option", { value: val, textContent: label }))
        );
        speedSel.value = cfg.speed;
        speedSel.addEventListener("change", () => {
          conv.byChar[c.id].speed = speedSel.value;
          markStale();
          saveConv();
        });

        const head = el(
          "label",
          { className: "conv-card-head" },
          cb,
          el("img", { src: imageUrl(c.id, c.expressions[0]), alt: "" }),
          el(
            "div",
            { className: "conv-card-title" },
            el(
              "strong",
              {},
              el("span", { className: "conv-dot", style: `background:${dotColor}` }),
              c.name
            ),
            el("small", {
              textContent: on ? `Slot ${idx + 1} in cast` : `${c.expressions.length} expressions`,
            })
          )
        );

        return el(
          "div",
          { className: `conv-card${on ? " on" : ""}` },
          head,
          el("div", { className: "conv-card-controls" }, voiceSel, speedSel)
        );
      })
    );

    $("convCastCount").textContent = `${conv.selected.length} of 4 selected`;
    $("convN1").classList.toggle("done", conv.selected.length >= 2);
  }

  function renderChips() {
    const box = $("convChips");
    if (!box) return;
    box.replaceChildren(
      ...conv.selected.map((id, i) => {
        const ch = charById(id);
        const name = ch ? ch.name : id;
        const btn = el(
          "button",
          { type: "button", className: "conv-chip" },
          el("span", {
            className: "conv-dot",
            style: `background:${CONV_COLORS[i % CONV_COLORS.length]}`,
          }),
          name
        );
        btn.addEventListener("click", () => insertSpeakerPrefix(name));
        return btn;
      })
    );
  }

  function insertSpeakerPrefix(name) {
    const ta = $("convScript");
    const val = ta.value;
    const pos = ta.selectionStart ?? val.length;
    const prefix = pos > 0 && val[pos - 1] !== "\n" ? `\n${name}: ` : `${name}: `;
    ta.value = val.slice(0, pos) + prefix + val.slice(ta.selectionEnd ?? pos);
    const next = pos + prefix.length;
    ta.focus();
    ta.setSelectionRange(next, next);
    markStale();
    saveConv();
  }

  function loadSampleScript() {
    const names = conv.selected.map((id) => charById(id)?.name || id);
    if (names.length < 2) return;
    const n0 = names[0];
    const n1 = names[1];
    const n2 = names[2] || n0;
    const n3 = names[3] || n1;
    const lines = [
      `${n0}: [smug] Yaar, mummy ne subah se pandrah missed calls maare hain.`,
      `${n1}: [shock] Wait... tune unhe bataya ki standup comedy career hai?`,
      `${n2}: [laugh] Bhai ne bol diya hoga main podcast host hoon!`,
      `${n3}: [point] Galat! Seedha bolna tha main LinkedIn influencer ban gaya hoon.`,
      `${n0}: [shrug] Ab kya fark padta hai, shaadi ka rishta toh waise bhi cancel ho gaya.`,
    ];
    $("convScript").value = lines.join("\n");
    $("convN2").classList.add("done");
    markStale();
    saveConv();
  }

  function markStale() {
    $("convN2").classList.toggle("done", !!$("convScript").value.trim());
    if (conv.audioId) $("convStaleHint").hidden = false;
  }

  function syncConvChrome() {
    renderStagePreview("convPhone", "convBeams", "convCrowd", "convWm", "convNeon");
    const wmLabel = $("wmOn").checked
      ? $("wmHandle").value.trim() || $("wmName").value.trim() || "On"
      : "Off";
    $("convStageSummary").textContent =
      `${radio("bgStyle")} · ${radio("lighting")} · ${radio("audienceType")} · Watermark: ${wmLabel}`;
    $("convMaxOut").textContent = $("convMaxChars").value;
    const off = Number($("convOffset").value);
    $("convOffsetOut").textContent = (off > 0 ? "+" : "") + off.toFixed(2) + "s";
  }

  function renderConvStage(rowIdx = conv.activeRow) {
    syncConvChrome();
    const stage = $("convCastStage");
    if (!stage) return;
    const layout = convLayout();
    const wide = $("aspect").value === "16:9";
    const row = rowIdx >= 0 && conv.rows[rowIdx] && conv.rows[rowIdx].text.trim() ? conv.rows[rowIdx] : null;
    const ids = conv.selected;
    if (!ids.length) {
      stage.replaceChildren();
      return;
    }

    if (layout === "cutaway") {
      const spk = row?.speaker && ids.includes(row.speaker) ? row.speaker : ids[0];
      const expr = resolveExpr(spk, row?.expr);
      const cls = `conv-actor ${wide ? "wide-solo" : "solo"}`;
      stage.replaceChildren(
        el("img", { className: cls, src: imageUrl(spk, expr), alt: `${charById(spk)?.name || spk} ${expr}` })
      );
    } else {
      const prefix = wide ? `wide${ids.length}-` : `row${ids.length}-`;
      stage.replaceChildren(
        ...ids.map((cid, i) => {
          const isSpk = row && row.speaker === cid;
          const expr = row
            ? resolveExpr(cid, isSpk ? row.expr : row.reactions?.[cid] || "deadpan")
            : resolveExpr(cid, "deadpan");
          const dim = row && !isSpk ? " dim" : "";
          return el("img", {
            className: `conv-actor ${prefix}${i}${dim}`,
            src: imageUrl(cid, expr),
            alt: `${charById(cid)?.name || cid} ${expr}`,
          });
        })
      );
    }

    const spkPill = $("convCapSpk");
    const capTxt = $("convCapTxt");
    if (row) {
      const spkName = charById(row.speaker)?.name || row.speaker;
      spkPill.hidden = false;
      spkPill.textContent = spkName;
      spkPill.style.background = colorFor(row.speaker);
      capTxt.textContent = row.text;
    } else {
      spkPill.hidden = true;
      capTxt.textContent = "Dialogue captions show here";
    }
  }

  function validateConvRows() {
    let ok = true;
    const ol = $("convCaps");
    conv.rows.forEach((row, i) => {
      let error = "";
      if (row.text.trim() === "") error = "";
      else if (Number.isNaN(row.start) || Number.isNaN(row.end)) error = "Enter both a start and an end time.";
      else if (row.end <= row.start) error = "End must be after Start.";
      else if (i > 0 && row.start < conv.rows[i - 1].start) error = "Starts before line above.";
      const li = ol.children[i];
      if (!li) return;
      li.classList.toggle("bad", !!error);
      const p = li.querySelector(".cap-err");
      p.hidden = !error;
      p.textContent = error;
      if (error) ok = false;
    });
    return ok;
  }

  function updateConvButtons() {
    const ready = !!conv.audioId && conv.rows.length > 0 && conv.selected.length >= 2 && !conv.job;
    $("convBtnFull").disabled = $("convBtnPreview").disabled = !ready;
    $("convRenderHint").textContent = conv.job
      ? "Rendering in background — keep this page open or check Library later."
      : ready
      ? "Try the 12-second preview first, then render the full conversation."
      : "Generate conversation audio & captions to unlock rendering.";
  }

  function renderConvRows() {
    const spoken = conv.rows.filter((r) => r.text.trim());
    $("convCapStats").textContent = `${spoken.length} caption${spoken.length === 1 ? "" : "s"}`;
    $("convCapBox").hidden = !conv.rows.length;

    const ol = $("convCaps");
    ol.replaceChildren(
      ...conv.rows.map((row, i) => {
        const play = el("button", { type: "button", className: "icon-btn cap-play", "aria-label": "Play turn" }, icon("play"));
        play.addEventListener("click", () => {
          const player = $("convPlayer");
          conv.stopAt = Number.isNaN(row.end) ? null : row.end;
          player.currentTime = Math.max(0, Number.isNaN(row.start) ? 0 : row.start);
          player.play();
          conv.activeRow = i;
          renderConvStage(i);
        });

        const text = el("textarea", { rows: 1 });
        text.value = row.text;
        text.addEventListener("input", () => {
          row.text = text.value;
          validateConvRows();
          renderConvStage(i);
        });

        const startIn = el("input", { type: "number", step: "0.05", "data-key": "start" });
        startIn.value = Number.isNaN(row.start) ? "" : row.start;
        startIn.addEventListener("input", () => editConvTime(i, "start", startIn.value));

        const endIn = el("input", { type: "number", step: "0.05", "data-key": "end" });
        endIn.value = Number.isNaN(row.end) ? "" : row.end;
        endIn.addEventListener("input", () => editConvTime(i, "end", endIn.value));

        const spkSel = el(
          "select",
          {},
          ...conv.selected.map((cid) =>
            el("option", { value: cid, textContent: charById(cid)?.name || cid })
          )
        );
        spkSel.value = conv.selected.includes(row.speaker) ? row.speaker : conv.selected[0];
        spkSel.addEventListener("change", () => {
          row.speaker = spkSel.value;
          const exprs = charById(row.speaker)?.expressions || [];
          exprSel.replaceChildren(...exprs.map((e) => el("option", { value: e, textContent: e })));
          row.expr = resolveExpr(row.speaker, row.expr);
          exprSel.value = row.expr;
          renderConvStage(i);
        });

        const spkExprs = charById(spkSel.value)?.expressions || ["deadpan"];
        const exprSel = el("select", {}, ...spkExprs.map((e) => el("option", { value: e, textContent: e })));
        exprSel.value = resolveExpr(spkSel.value, row.expr);
        row.expr = exprSel.value;
        exprSel.addEventListener("change", () => {
          row.expr = exprSel.value;
          renderConvStage(i);
        });

        const reactOpts = ["auto", "deadpan", "shocked", "laughing", "confused", "smirk", "thinking", "angry", "sad"];
        const firstOther = conv.selected.find((c) => c !== row.speaker);
        const curReact = (firstOther && row.reactions?.[firstOther]) || "deadpan";
        const reactSel = el(
          "select",
          {},
          ...reactOpts.map((e) => el("option", { value: e, textContent: e === "auto" ? "Auto" : e }))
        );
        reactSel.value = reactOpts.includes(curReact) ? curReact : "deadpan";
        reactSel.addEventListener("change", () => {
          const val = reactSel.value;
          row.reactions = row.reactions || {};
          conv.selected.forEach((cid) => {
            if (cid !== row.speaker) {
              row.reactions[cid] = val === "auto" ? "deadpan" : val;
            }
          });
          renderConvStage(i);
        });

        const err = el("p", { className: "cap-err", hidden: true });
        const camSel = el(
          "select",
          {},
          ...CAM_OPTS.map(([v, lbl]) => el("option", { value: v, textContent: lbl }))
        );
        camSel.value = row.cam || "";
        camSel.addEventListener("change", () => { row.cam = camSel.value || null; });

        const motSel = el(
          "select",
          {},
          ...MOTION_OPTS.map(([v, lbl]) => el("option", { value: v, textContent: lbl }))
        );
        motSel.value = row.motion || "";
        motSel.addEventListener("change", () => { row.motion = motSel.value || null; });

        return el(
          "li",
          { className: "cap", style: `border-left: 4px solid ${colorFor(spkSel.value)}` },
          play,
          el(
            "div",
            {},
            text,
            el(
              "div",
              { className: "cap-meta" },
              el("label", {}, "Speaker", spkSel),
              el("label", {}, "Start", startIn),
              el("label", {}, "End", endIn),
              el("label", {}, "Face", exprSel),
              el("label", {}, "Listeners", reactSel),
              el("label", {}, "Shot", camSel),
              el("label", {}, "Move", motSel)
            )
          ),
          err
        );
      })
    );
    validateConvRows();
  }

  function editConvTime(i, key, value) {
    const v = value === "" ? NaN : Number(value);
    conv.rows[i][key] = v;
    const j = key === "start" ? i - 1 : i + 1;
    const other = key === "start" ? "end" : "start";
    if (conv.rows[j] && !Number.isNaN(v)) {
      conv.rows[j][other] = v;
      const inp = $("convCaps").children[j]?.querySelector(`[data-key="${other}"]`);
      if (inp) inp.value = v;
    }
    validateConvRows();
  }

  async function generateConversation() {
    say("convSpeakMsg", "");
    if (conv.selected.length < 2) {
      say("convSpeakMsg", "Select at least 2 characters in Step 1.");
      return;
    }
    const script = $("convScript").value.trim();
    if (!script) {
      say("convSpeakMsg", "Write a conversation script or click 'Load sample conversation'.");
      return;
    }

    const btn = $("convBtnSpeak");
    btn.disabled = true;
    btn.classList.add("busy");
    const setConvAudioProgress = (job) => {
      const pct = Math.round((job.progress || 0) * 100);
      $("convAudioBarFill").style.transform = `scaleX(${job.progress || 0})`;
      $("convAudioProgressPct").textContent = formatJobPct(job);
      $("convAudioBarFill").parentElement.setAttribute("aria-valuenow", pct);
      $("convAudioProgressMsg").textContent = job.message || "Generating cast voices...";
    };
    $("convAudioProgress").hidden = false;
    setConvAudioProgress({ progress: 0, status: "queued", message: "Starting conversation audio..." });
    try {
      const startJob = await api("/api/dialogue/speak/job", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          cast: castList(),
          script,
          max_chars: Number($("convMaxChars").value),
        }),
      });
      const doneJob = await pollJob(startJob, setConvAudioProgress, 350);
      const data = doneJob.result;
      conv.audioId = data.audio_id;
      conv.rows = data.rows || [];
      conv.activeRow = 0;
      $("convStaleHint").hidden = true;
      const player = $("convPlayer");
      player.src = "/api/audio/" + data.audio_id;
      player.hidden = false;
      renderConvRows();
      renderConvStage(0);
      $("convN3").classList.add("done");
      $("convVideo").pause();
      $("convVideo").hidden = true;
      const notes = (data.notes || []).join(" ");
      if (notes) say("convSpeakMsg", `Ready (${data.duration}s audio). ${notes}`.trim(), "info");
      else say("convSpeakMsg", `Ready (${data.duration}s audio).`, true);
      updateConvButtons();
    } catch (e) {
      $("convAudioProgress").hidden = true;
      say("convSpeakMsg", e.message);
    } finally {
      btn.disabled = false;
      btn.classList.remove("busy");
    }
  }

  function setConvProgress(job) {
    const pct = Math.round((job.progress || 0) * 100);
    $("convBarFill").style.transform = `scaleX(${job.progress || 0})`;
    $("convProgressPct").textContent = formatJobPct(job);
    $("convBarFill").parentElement.setAttribute("aria-valuenow", pct);
    $("convProgressMsg").textContent = job.message || "Working";
  }

  async function startConvRender(preview) {
    say("convRenderMsg", "");
    if (!validateConvRows()) {
      say("convRenderMsg", "Fix the caption times marked in red.");
      return;
    }
    const castNames = conv.selected.map((id) => charById(id)?.name || id).join(", ");
    const body = {
      audio_id: conv.audioId,
      audio_name: `Conversation (${castNames})`,
      character: conv.selected[0],
      cast: conv.selected,
      layout: convLayout(),
      preview,
      rows: conv.rows.map((r) => ({
        text: r.text,
        start: Number.isNaN(r.start) ? 0 : r.start,
        end: Number.isNaN(r.end) ? 0 : r.end,
        expr: r.expr,
        speaker: r.speaker,
        reactions: r.reactions || {},
        cam: r.cam || null,
        motion: r.motion || null,
      })),
      sign: $("sign").value,
      end_text: $("endText").value,
      spoiler: $("spoilerOn").checked ? $("spoilerText").value : "",
      tail: Number($("tail").value),
      offset: convRowOffset(),
      workers: Number($("workers").value),
      stage_fx: $("stageFx").checked,
      auto_laugh: $("autoLaugh").checked,
      laugh_volume: Number($("laughVol").value),
      aspect: $("aspect").value,
      quality: $("convQuality")?.value || "hd",
      fps: Number($("convFps")?.value || 30),
      cinema_cam: !!$("convCinemaCam")?.checked,
      face_each_other: !!$("convFaceEachOther")?.checked,
      bg_style: radio("bgStyle") || "brick",
      lighting: $("stageFx").checked ? (radio("lighting") || "club") : "none",
      audience_type: $("stageFx").checked ? (radio("audienceType") || "cheering") : "none",
      audience_pos: radio("audiencePos") || "bottom",
      watermark_on: $("wmOn").checked,
      watermark_name: $("wmName").value.trim(),
      watermark_handle: $("wmHandle").value.trim(),
      watermark_pos: radio("wmPos") || "top-right",
      watermark_opacity: Number($("wmOpacity").value),
    };

    conv.job = "starting";
    updateConvButtons();
    try {
      const job = await api("/api/render", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      await followConv(job);
    } catch (e) {
      conv.job = null;
      say("convRenderMsg", e.message);
      updateConvButtons();
    }
  }

  async function followConv(job) {
    conv.job = job.id;
    updateConvButtons();
    $("convBtnDownload").hidden = true;
    $("convProgress").hidden = false;
    setConvProgress(job);
    let failures = 0;
    while (job.status === "queued" || job.status === "running") {
      await new Promise((r) => setTimeout(r, 800));
      try {
        job = await api("/api/jobs/" + job.id);
        failures = 0;
        say("convRenderMsg", "");
        setConvProgress(job);
      } catch (e) {
        if (e.status === 404 || ++failures > 10) {
          job = { status: "error", message: e.message };
          break;
        }
        say("convRenderMsg", "Lost contact with the app. Retrying...");
      }
    }
    conv.job = null;
    $("convProgress").hidden = true;
    updateConvButtons();
    if (job.status === "done") {
      const url = "/videos/" + encodeURIComponent(job.file);
      const vid = $("convVideo");
      vid.src = url;
      vid.hidden = false;
      const dl = $("convBtnDownload");
      dl.href = url + "?download=1";
      dl.hidden = false;
      say("convRenderMsg", `${job.preview ? "Preview" : "Video"} ready in ${job.seconds}s. Saved in your Library.`, true);
      if (typeof loadVideos === "function") loadVideos();
    } else {
      say("convRenderMsg", job.message || "Render failed.");
    }
  }

  function wire() {
    $("convBtnSample")?.addEventListener("click", loadSampleScript);
    $("convBtnSpeak")?.addEventListener("click", generateConversation);
    $("convBtnFull")?.addEventListener("click", () => startConvRender(false));
    $("convBtnPreview")?.addEventListener("click", () => startConvRender(true));

    $("convScript")?.addEventListener("input", () => {
      markStale();
      saveConv();
    });
    $("convMaxChars")?.addEventListener("input", () => {
      markStale();
      syncConvChrome();
      saveConv();
    });
    $("convOffset")?.addEventListener("input", () => {
      syncConvChrome();
      saveConv();
    });
    document.querySelectorAll('input[name="convLayout"]').forEach((r) =>
      r.addEventListener("change", () => {
        renderConvStage();
        saveConv();
      })
    );

    $("convPlayer")?.addEventListener("timeupdate", () => {
      const player = $("convPlayer");
      if (conv.stopAt !== null && player.currentTime >= conv.stopAt) {
        conv.stopAt = null;
        player.pause();
      }
      const t = player.currentTime - convRowOffset();
      const idx = conv.rows.findIndex((r) => r.text.trim() && t >= r.start && t <= r.end);
      [...$("convCaps").children].forEach((li, i) => li.classList.toggle("active", i === idx));
      if (idx !== conv.activeRow && idx >= 0) {
        conv.activeRow = idx;
        renderConvStage(idx);
      }
    });

    document.addEventListener("stage-sync", () => renderConvStage());
    document.addEventListener("config-ready", initConv);
    document.addEventListener("voices-updated", () => renderCast());
    $("convBtnPrompt")?.addEventListener("click", async () => {
      try {
        const eng = $("convPromptEngine")?.value || "en_kokoro";
        const names = conv.selected.map((id) => charById(id)?.name || id).join(",");
        const { prompt } = await api(`/api/prompts?screen=conversation&engine=${encodeURIComponent(eng)}&cast=${encodeURIComponent(names)}`);
        if (navigator.clipboard?.writeText) {
          await navigator.clipboard.writeText(prompt);
          say("convSpeakMsg", "Copied AI Conversation Prompt! Paste into ChatGPT/Claude/Gemini with your topic.", true);
        } else {
          $("convScript").value = prompt;
          say("convSpeakMsg", "Prompt placed in script box.", true);
        }
      } catch (e) {
        say("convSpeakMsg", e.message);
      }
    });
    document.addEventListener("tab", (e) => {
      if (e.detail === "conversation") renderConvStage();
    });
  }

  function initConv() {
    restoreConv();
    ensureDefaults();
    renderCast();
    renderChips();
    syncConvChrome();
    renderConvStage();
    updateConvButtons();
    $("convN2").classList.toggle("done", !!$("convScript").value.trim());
  }

  wire();
})();
