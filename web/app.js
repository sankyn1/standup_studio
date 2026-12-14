"use strict";
const $ = (id) => document.getElementById(id);
const state = {
  characters: [], character: null, expr: null, file: null, audioId: null, audioUrl: null,
  rows: [], expressions: [], fallback: {}, exampleScript: "", exampleHindi: "", voices: [], job: null, videos: [],
  filter: "all", stopAt: null,
};
const SAVED = ["script", "sign", "endText", "spoilerText", "tail", "workers", "maxChars", "voice", "speed", "laughVol", "aspect", "wmName", "wmHandle", "wmOpacity"];
const RADIOS = ["bgStyle", "lighting", "audienceType", "audiencePos", "wmPos"];
const radio = (name) => document.querySelector(`input[name="${name}"]:checked`)?.value;
const setRadio = (name, val) => {
  const el = document.querySelector(`input[name="${name}"][value="${val}"]`);
  if (el) el.checked = true;
};
/* Changing any of these after the voice is made means the audio no longer matches. */
const VOICE_INPUTS = ["script", "voice", "speed", "maxChars"];
const source = () => document.querySelector('input[name="source"]:checked').value;
const idleLabel = () => (source() === "voice" ? "Make voice and captions" : "Create captions")
  + (state.rows.length ? " again" : "");

/* ---------------------------------------------------------------- helpers */
async function api(url, options) {
  let res;
  try { res = await fetch(url, options); }
  catch { throw new Error("Cannot reach the app. Check that it is still running, then try again."); }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const error = new Error(typeof data.detail === "string" ? data.detail : "Something went wrong. Check your entries and try again.");
    error.status = res.status;
    throw error;
  }
  return data;
}
function formatDuration(sec) {
  const s = Math.max(0, Math.round(Number(sec) || 0));
  if (s < 60) return `${s}s`;
  const m = Math.floor(s / 60);
  const rem = s % 60;
  if (m < 60) return `${m}m ${String(rem).padStart(2, "0")}s`;
  const h = Math.floor(m / 60);
  return `${h}h ${m % 60}m`;
}
function formatJobPct(job) {
  const pct = Math.round((job?.progress || 0) * 100);
  if (!job) return `${pct}%`;
  if (job.status === "done") {
    const took = job.seconds ?? job.elapsed_seconds;
    return took != null ? `${pct}% · Done in ${formatDuration(took)}` : `${pct}%`;
  }
  if (job.status === "running") {
    if (job.eta_seconds != null && job.eta_seconds > 0) {
      return `${pct}% · ~${formatDuration(job.eta_seconds)} left`;
    }
    if ((job.elapsed_seconds || 0) >= 1) {
      return `${pct}% · ${formatDuration(job.elapsed_seconds)} elapsed`;
    }
  }
  return `${pct}%`;
}
async function pollJob(job, onUpdate, intervalMs = 450) {
  onUpdate(job);
  let failures = 0;
  while (job.status === "queued" || job.status === "running") {
    await new Promise((r) => setTimeout(r, intervalMs));
    try {
      job = await api("/api/jobs/" + encodeURIComponent(job.id));
      failures = 0;
      onUpdate(job);
    } catch (e) {
      if (e.status === 404 || ++failures >= 6) throw e;
    }
  }
  if (job.status === "error") throw new Error(job.message || "Job failed");
  return job;
}
function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k in node && k !== "list") node[k] = v; else node.setAttribute(k, v);
  }
  node.append(...children.filter((c) => c !== null && c !== undefined));
  return node;
}
function icon(name) {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("class", "ic");
  svg.setAttribute("aria-hidden", "true");
  const use = document.createElementNS(ns, "use");
  use.setAttribute("href", "#i-" + name);
  svg.append(use);
  return svg;
}
/* Toasts: transient success notes. aria-live polite, auto-dismiss, never move focus. */
function toast(text, kind = "success") {
  const region = $("toastRegion");
  if (!region || !text) return;
  while (region.children.length >= 3) region.firstElementChild.remove();
  const node = el("div", { className: "toast " + kind });
  const close = el("button", { className: "icon-btn", type: "button" }, icon("close"));
  close.setAttribute("aria-label", "Dismiss notification");
  const remove = () => { clearTimeout(timer); node.remove(); };
  const timer = setTimeout(remove, 4500);
  close.addEventListener("click", remove);
  node.append(el("span", { className: "toast-body", textContent: text }), close);
  region.appendChild(node);
}
/* Errors stay inline next to the field (role="alert"). Success notes (ok === true) become a toast,
   except inside a dialog (its top layer would cover the toast) and for the VoxCPM connection status line. */
function say(id, text, ok = false) {
  const node = $(id);
  const asToast = ok === true && !!text && !node.closest("dialog") && id !== "voxStatusMsg";
  node.hidden = !text || asToast;
  node.textContent = asToast ? "" : text || "";
  node.classList.toggle("ok", ok === true);
  node.classList.toggle("msg-info", ok === "info"); // neutral note, not an error
  if (asToast) toast(text, "success");
}
const imageUrl = (charId, expr) => `/api/characters/${encodeURIComponent(charId)}/${encodeURIComponent(expr)}?v=${state.version || 0}`;
const current = () => state.characters.find((c) => c.id === state.character);

/* ---------------------------------------------------------------- navigation */
let routed = false;
function route() {
  /* After the first route, #s-... (stepper) and #main (skip link) only scroll within the page.
     If the #s- card belongs to another screen (Back into an old stepper entry), show that screen instead. */
  const id = location.hash.slice(1);
  let owner = null;
  if (id.startsWith("s-") || (routed && id === "main")) {
    const target = document.getElementById(id);
    const view = target?.closest('[id^="view-"]');
    if (routed && (!view || !view.hidden)) { if (id !== "main") target?.scrollIntoView(); return; }
    if (view) owner = view.id.slice(5);
  }
  routed = true;
  const tab = owner || (["#conversation", "#movie", "#cinema", "#stage", "#library", "#characters"].includes(location.hash) ? location.hash.slice(1) : "create");
  ["create", "conversation", "movie", "cinema", "stage", "library", "characters"].forEach((v) => { $("view-" + v).hidden = tab !== v; });
  document.querySelectorAll("[data-tab]").forEach((a) => {
    if (a.dataset.tab === tab) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
  });
  if (tab !== "create") { $("player").pause(); $("stageVideo").pause(); }
  if (tab !== "conversation") { $("convPlayer").pause(); $("convVideo").pause(); }
  if (tab !== "movie") { const mv = $("mvVideo"); if (mv) mv.pause(); }
  if (tab !== "cinema") { const cv = $("cinVideo"); if (cv) cv.pause(); }
  if (tab === "library") loadVideos();
  document.dispatchEvent(new CustomEvent("tab", { detail: tab }));
  window.scrollTo(0, 0);
  if (owner) document.getElementById(id)?.scrollIntoView();
}

/* ---------------------------------------------------------------- audio */
function applySource() {
  const voice = source() === "voice";
  $("voiceOpts").hidden = !voice;
  $("drop").hidden = voice;
  $("timingField").hidden = voice;
  $("whisperOpts").hidden = voice || document.querySelector('input[name="mode"]:checked').value !== "whisper";
  $("scriptLabel").textContent = voice ? "Script to read aloud" : "Script you used";
  $("player").pause();
  if (!voice && state.audioUrl) $("player").src = state.audioUrl;
  else $("player").removeAttribute("src");
  $("player").hidden = voice || !state.audioUrl;
  $("n1").classList.toggle("done", voice ? !!$("script").value.trim() : !!state.file);
  say("analyzeMsg", "");
  clearCaptions();
}
function showVoiceNote() {
  const v = state.voices.find((x) => x.id === $("voice").value);
  if (!v) { $("voiceNote").textContent = ""; return; }
  if (v.engine === "voxcpm") {
    $("voiceNote").textContent = v.ready ? "Local VoxCPM server online." : "Start VoxCPM server (click 'VoxCPM' in top bar).";
    return;
  }
  $("voiceNote").textContent = !v.ready ? `Downloads about ${v.size_mb || 60} MB the first time.` : "";
}
function setAudio(file) {
  if (!file || source() !== "file") return;
  state.file = file;
  if (state.audioUrl) URL.revokeObjectURL(state.audioUrl);
  state.audioUrl = URL.createObjectURL(file);
  $("player").src = state.audioUrl;
  $("player").hidden = false;
  $("drop").classList.add("has");
  $("dropTitle").textContent = file.name;
  $("dropSub").textContent = "Click or drop to replace";
  $("n1").classList.add("done");
  clearCaptions();
}
function clearCaptions() {
  state.audioId = null;
  state.rows = [];
  $("caps").replaceChildren();
  $("capArea").hidden = true;
  $("n3").classList.remove("done");
  $("btnAnalyze").textContent = idleLabel();
  $("staleHint").hidden = true;
  updateButtons();
}

async function useExample() {
  const btn = $("btnExample");
  if (source() === "voice") {
    $("script").value = state.exampleHindi;
    save();
    $("n1").classList.add("done");
    clearCaptions();
    return;
  }
  btn.disabled = true;
  try {
    const res = await fetch("/api/example-audio");
    if (!res.ok) throw new Error();
    $("script").value = state.exampleScript;
    save();
    setAudio(new File([await res.blob()], "panchayat_notice_period.mp3", { type: "audio/mpeg" }));
  } catch {
    say("analyzeMsg", "The example could not be loaded.");
  }
  btn.disabled = false;
}

/* ---------------------------------------------------------------- character */
function renderCharacters() {
  $("chars").replaceChildren(...state.characters.map((c) => {
    const btn = el("button", { type: "button", className: "char", role: "radio" },
      el("img", { src: imageUrl(c.id, c.expressions[0]), alt: "" }), el("span", { textContent: c.name }));
    btn.setAttribute("aria-checked", String(c.id === state.character));
    btn.addEventListener("click", () => selectCharacter(c.id));
    return btn;
  }));
}
function selectCharacter(id) {
  state.character = id;
  const c = current();
  state.expressions = c.expressions;
  state.rows.forEach((r) => {
    while (r.expr && !c.expressions.includes(r.expr)) r.expr = state.fallback[r.expr];
    r.expr = r.expr || c.expressions[0];
  });
  renderCharacters();
  $("exprStrip").replaceChildren(...c.expressions.map((name) => {
    const btn = el("button", { type: "button" }, el("img", { src: imageUrl(id, name), alt: "" }), name);
    btn.dataset.expr = name;
    btn.addEventListener("click", () => showStage(name));
    return el("li", {}, btn);
  }));
  $("n2").classList.add("done");
  showStage(c.expressions[0]);
  if (state.rows.length) renderRows();
}
function showStage(expr, caption) {
  state.expr = expr;
  $("stageVideo").pause();
  $("stageVideo").hidden = true;
  const src = imageUrl(state.character, expr);
  $("stageImg").src = src;
  $("stageImg").alt = `${current().name}, ${expr} expression`;
  if ($("stagePreviewImg")) {
    $("stagePreviewImg").src = src;
    $("stagePreviewImg").alt = `${current().name}, ${expr} expression`;
  }
  if (caption !== undefined) $("stageCap").textContent = caption || "Your caption shows here";
  document.querySelectorAll("#exprStrip button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.expr === expr)));
}

/* Called after the Characters screen saves, so the new one shows up without a reload. */
async function reloadCharacters(selectId) {
  const config = await api("/api/config");
  state.characters = config.characters;
  state.version = Date.now();
  const id = selectId || state.character;
  if (state.characters.length) selectCharacter(state.characters.some((c) => c.id === id) ? id : state.characters[0].id);
}

/* ---------------------------------------------------------------- captions */
async function createCaptions() {
  say("analyzeMsg", "");
  const voice = source() === "voice";
  if (!voice && !state.file) { say("analyzeMsg", "Add your audio first (step 1)."); $("audioInput").focus(); return; }
  if (!$("script").value.trim()) {
    say("analyzeMsg", voice ? "Type or paste the script to read (step 1)." : "Paste the script you used (step 1).");
    $("script").focus();
    return;
  }
  if (state.rows.length && !confirm("Create the captions again? Your edits to them will be replaced.")) return;
  const form = new FormData();
  form.append("script", $("script").value);
  form.append("character", state.character);
  form.append("max_chars", $("maxChars").value);
  if (voice) {
    form.append("voice", $("voice").value);
    form.append("speed", $("speed").value);
  } else {
    form.append("audio", state.file);
    form.append("mode", document.querySelector('input[name="mode"]:checked').value);
    form.append("whisper_model", $("wmodel").value);
    form.append("language", $("lang").value);
  }
  const btn = $("btnAnalyze");
  const file = state.file;
  const asked = VOICE_INPUTS.map((id) => $(id).value);
  btn.disabled = true;
  btn.classList.add("busy");
  btn.textContent = voice ? "Reading your script..." : "Listening to the audio...";
  const setAudioProgress = (job) => {
    const pct = Math.round((job.progress || 0) * 100);
    $("audioBarFill").style.transform = `scaleX(${job.progress || 0})`;
    $("audioProgressPct").textContent = formatJobPct(job);
    $("audioBarFill").parentElement.setAttribute("aria-valuenow", pct);
    $("audioProgressMsg").textContent = job.message || "Generating audio...";
  };
  if (voice) {
    $("audioProgress").hidden = false;
    setAudioProgress({ progress: 0, status: "queued", message: "Starting audio model..." });
  } else {
    $("audioProgress").hidden = true;
  }
  try {
    let data;
    if (voice) {
      const startJob = await api("/api/speak/job", { method: "POST", body: form });
      const doneJob = await pollJob(startJob, setAudioProgress, 350);
      data = doneJob.result;
    } else {
      data = await api("/api/analyze", { method: "POST", body: form });
    }
    if (voice !== (source() === "voice") || (!voice && file !== state.file)) return;   // changed while we waited
    state.audioId = data.audio_id;
    state.rows = data.rows;
    state.expressions = current().expressions;
    if (voice) {
      $("player").src = "/api/audio/" + data.audio_id;
      $("player").hidden = false;
      const made = state.voices.find((v) => v.id === asked[1]);
      if (made) made.ready = true;
      showVoiceNote();
      $("staleHint").hidden = VOICE_INPUTS.every((id, i) => $(id).value === asked[i]);
    }
    $("capArea").hidden = false;
    $("capSummary").textContent = `${data.rows.length} captions, ${data.duration.toFixed(1)}s of audio. Press play on a line to check it.`
      + (voice ? " Editing a caption changes the words on screen, not the voice." : "");
    renderRows();
    $("n3").classList.add("done");
    if (data.notes.length) say("analyzeMsg", data.notes.join(" "), "info");
    if (data.rows.length) showStage(data.rows[0].expr, data.rows[0].text);
  } catch (e) {
    if (voice) $("audioProgress").hidden = true;
    say("analyzeMsg", e.message);
  } finally {
    btn.disabled = false;
    btn.classList.remove("busy");
    btn.textContent = idleLabel();
    updateButtons();
  }
}

function renderRows() {
  $("caps").replaceChildren(...state.rows.map((row, i) => {
    const n = i + 1;
    const text = el("textarea", { rows: 2, value: row.text });
    text.setAttribute("aria-label", `Caption ${n} text`);
    const num = (key, label) => {
      const input = el("input", { type: "number", step: "0.05", min: "0", value: row[key] });
      input.dataset.key = key;
      input.addEventListener("input", () => editTime(i, key, input.value));
      return el("label", {}, label, input);
    };
    const select = el("select", {}, ...state.expressions.map((x) => el("option", { value: x, textContent: x })));
    select.value = row.expr;
    const play = el("button", { type: "button", className: "icon-btn cap-play" }, icon("play"));
    play.setAttribute("aria-label", `Play caption ${n}`);
    const li = el("li", { className: "cap" }, play,
      el("div", {}, text, el("div", { className: "cap-meta" }, num("start", "Start"), num("end", "End"), el("label", {}, "Face", select))),
      el("p", { className: "cap-err", hidden: true }));
    const show = () => {
      document.querySelectorAll(".cap.active").forEach((c) => c.classList.remove("active"));
      li.classList.add("active");
      showStage(row.expr, row.text);
    };
    li.addEventListener("focusin", show);
    text.addEventListener("input", () => { row.text = text.value; $("stageCap").textContent = row.text; });
    select.addEventListener("change", () => { row.expr = select.value; show(); });
    play.addEventListener("click", () => {
      show();
      const player = $("player");
      const offset = Number($("offset").value);
      state.stopAt = row.end + offset;
      player.currentTime = Math.max(0, row.start + offset);
      player.play();
    });
    return li;
  }));
  validateRows();
}

/* Captions run back to back, so one boundary is shared by two neighbouring lines. */
function editTime(i, key, value) {
  const v = value === "" ? NaN : Number(value);
  state.rows[i][key] = v;
  const j = key === "start" ? i - 1 : i + 1;
  const other = key === "start" ? "end" : "start";
  if (state.rows[j] && !Number.isNaN(v)) {
    state.rows[j][other] = v;
    $("caps").children[j].querySelector(`[data-key="${other}"]`).value = v;
  }
  validateRows();
}
function validateRows() {
  let ok = true;
  state.rows.forEach((row, i) => {
    let error = "";
    if (row.text.trim() === "") error = "";
    else if (Number.isNaN(row.start) || Number.isNaN(row.end)) error = "Enter both a start and an end time.";
    else if (row.end <= row.start) error = "End must be after Start.";
    else if (i > 0 && row.start < state.rows[i - 1].start) error = "This starts before the line above it.";
    const li = $("caps").children[i];
    li.classList.toggle("bad", !!error);
    const p = li.querySelector(".cap-err");
    p.hidden = !error;
    p.textContent = error;
    if (error) ok = false;
  });
  return ok;
}

/* ---------------------------------------------------------------- render */
function updateButtons() {
  const ready = !!state.audioId && state.rows.length > 0 && !state.job;
  $("btnFull").disabled = $("btnPreview").disabled = !ready;
  $("renderHint").textContent = state.job ? "You can keep this page open or check the Library later."
    : ready ? "Try the preview first, then render the full video." : "Create captions to unlock rendering.";
}

async function startRender(preview) {
  say("renderMsg", "");
  if (!validateRows()) { say("renderMsg", "Fix the caption times marked in red."); return; }
  const body = {
    audio_id: state.audioId,
    audio_name: source() === "voice" ? $("voice").selectedOptions[0].dataset.name + " voice" : state.file.name,
    character: state.character, preview,
    rows: state.rows.map((r) => ({ ...r, start: Number.isNaN(r.start) ? 0 : r.start, end: Number.isNaN(r.end) ? 0 : r.end })),
    sign: $("sign").value, end_text: $("endText").value, spoiler: $("spoilerOn").checked ? $("spoilerText").value : "",
    tail: Number($("tail").value), offset: Number($("offset").value), workers: Number($("workers").value),
    stage_fx: $("stageFx").checked, auto_laugh: $("autoLaugh").checked, laugh_volume: Number($("laughVol").value),
    aspect: $("aspect").value,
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
  $("btnFull").disabled = $("btnPreview").disabled = true;
  try {
    follow(await api("/api/render", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }));
  } catch (e) {
    say("renderMsg", e.message);
    updateButtons();
  }
}

function setProgress(job) {
  const pct = Math.round((job.progress || 0) * 100);
  $("barFill").style.transform = `scaleX(${job.progress || 0})`;
  $("progressPct").textContent = formatJobPct(job);
  $("barFill").parentElement.setAttribute("aria-valuenow", pct);
  $("progressMsg").textContent = job.message || "Working";
}

async function follow(job) {
  state.job = job.id;
  updateButtons();
  $("btnDownload").hidden = true;
  $("progress").hidden = false;
  setProgress(job);
  let failures = 0;
  while (job.status === "queued" || job.status === "running") {
    await new Promise((r) => setTimeout(r, 800));
    try {
      job = await api("/api/jobs/" + job.id);
      failures = 0;
      say("renderMsg", "");
      setProgress(job);
    } catch (e) {
      if (e.status === 404 || ++failures > 10) { job = { status: "error", message: e.message }; break; }
      say("renderMsg", "Lost contact with the app. Retrying...");
    }
  }
  state.job = null;
  $("progress").hidden = true;
  updateButtons();
  if (job.status === "done") {
    const url = "/videos/" + encodeURIComponent(job.file);
    $("stageVideo").src = url;
    $("stageVideo").hidden = false;
    const dl = $("btnDownload");
    dl.href = url + "?download=1";
    dl.hidden = false;
    say("renderMsg", `${job.preview ? "Preview" : "Video"} ready in ${job.seconds}s. It is also saved in your Library.`, true);
    loadVideos();
  } else {
    say("renderMsg", job.message);
  }
}

/* ---------------------------------------------------------------- library */
const clock = (s) => s ? `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}` : "";

async function loadVideos() {
  try {
    state.videos = (await api("/api/videos")).videos;
    say("libMsg", "");
    renderLibrary();
  } catch (e) {
    say("libMsg", e.message);
  }
}
function renderLibrary() {
  const list = state.videos.filter((v) => state.filter === "all" || (state.filter === "preview") === v.preview);
  $("libCount").hidden = !state.videos.length;
  $("libCount").textContent = state.videos.length;
  $("libEmpty").hidden = list.length > 0;
  $("emptyTitle").textContent = state.videos.length ? "Nothing in this filter" : "No videos yet";
  $("library").replaceChildren(...list.map((v) => {
    const url = "/videos/" + encodeURIComponent(v.name);
    const thumb = el("button", { type: "button", className: "thumb" },
      el("img", { src: `/api/videos/${encodeURIComponent(v.name)}/thumb`, alt: "", loading: "lazy" }),
      el("span", { className: "play" }, icon("play")),
      v.preview ? el("span", { className: "badge kind", textContent: "Preview" }) : null,
      v.duration ? el("span", { className: "badge time", textContent: clock(v.duration) }) : null);
    thumb.setAttribute("aria-label", "Play " + v.title);
    thumb.addEventListener("click", () => openViewer(v, url));
    const date = new Date(v.created * 1000).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
    const dl = el("a", { className: "btn small block", href: url + "?download=1" }, icon("download"), "Download");
    dl.setAttribute("aria-label", `Download ${v.title}, ${date}`);
    return el("li", { className: "video" }, thumb,
      el("div", { className: "video-info" },
        el("h3", { textContent: v.title }),
        el("p", { textContent: date }),
        el("p", { textContent: [v.character, (v.size / 1048576).toFixed(1) + " MB"].filter(Boolean).join(" · ") }),
        dl));
  }));
}
function openViewer(v, url) {
  $("viewerTitle").textContent = v.title;
  $("viewerVideo").src = url;
  $("viewerDownload").href = url + "?download=1";
  $("viewer").showModal();
  $("viewerVideo").play().catch(() => {});
}

/* ---------------------------------------------------------------- settings */
function crowdSvg(type, pos) {
  if (type === "none") return "";
  const seats = pos === "sides"
    ? [28, 72, 228, 272]
    : [26, 68, 114, 186, 232, 274];
  const dy = pos === "low" ? 16 : 0;
  const shapes = seats.map((cx, i) => {
    const raise = type === "cheering" && (cx < 90 || cx > 210);
    const hands = raise
      ? `<path d="M${cx - 12} ${48 + dy} Q${cx - 18} ${30 + dy} ${cx - 14} ${14 + dy} M${cx + 12} ${48 + dy} Q${cx + 18} ${30 + dy} ${cx + 14} ${14 + dy}" stroke="#120c10" stroke-width="5" stroke-linecap="round" fill="none"/>`
      : "";
    return `${hands}<ellipse cx="${cx}" cy="${66 + dy}" rx="19" ry="22" fill="#120c10" stroke="#424a62" stroke-width="1.2"/><circle cx="${cx}" cy="${36 + dy + (i % 2) * 3}" r="9.5" fill="#120c10" stroke="#424a62" stroke-width="1.2"/>`;
  }).join("");
  return `url("data:image/svg+xml,${encodeURIComponent(`<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 300 72' preserveAspectRatio='none'>${shapes}</svg>`)}")`;
}

function renderStagePreview(phoneId, beamsId, crowdId, wmId, neonId) {
  const phone = $(phoneId);
  if (!phone) return;
  const fx = $("stageFx").checked;
  const bg = radio("bgStyle") || "brick";
  const lit = fx ? (radio("lighting") || "club") : "none";
  const aud = fx ? (radio("audienceType") || "cheering") : "none";
  const audPos = radio("audiencePos") || "bottom";
  const wide = $("aspect").value === "16:9";
  phone.className = `phone bg-${bg}${wide ? " wide" : ""}`;
  $(beamsId).className = `stage-beams lit-${lit}`;
  $(crowdId).style.backgroundImage = crowdSvg(aud, audPos);

  const wm = $(wmId);
  const wmOn = $("wmOn").checked;
  const wName = $("wmName").value.trim();
  const wHandleRaw = $("wmHandle").value.trim();
  const wHandle = wHandleRaw ? (wHandleRaw.startsWith("@") ? wHandleRaw : "@" + wHandleRaw) : "";
  if (wmOn && (wName || wHandle)) {
    wm.hidden = false;
    wm.className = `wm-badge pos-${radio("wmPos") || "top-right"}`;
    wm.style.opacity = $("wmOpacity").value;
    wm.replaceChildren();
    const dot = el("span", { textContent: "●", style: "color:#ff4fa3" });
    wm.append(dot);
    if (wName) wm.append(el("span", { textContent: wName }));
    if (wHandle) wm.append(el("b", { textContent: wHandle }));
  } else {
    wm.hidden = true;
  }
  const signTxt = $("sign").value;
  $(neonId).textContent = signTxt;
  $(neonId).hidden = !signTxt.trim();
}

function save() {
  try {
    const entries = [...SAVED.map((id) => [id, $(id).value]), ["source", source()],
                     ["stageFx", $("stageFx").checked], ["autoLaugh", $("autoLaugh").checked],
                     ["wmOn", $("wmOn").checked], ...RADIOS.map((n) => [n, radio(n)])];
    localStorage.setItem("studio", JSON.stringify(Object.fromEntries(entries)));
  } catch { /* private mode */ }
}
function restore() {
  try {
    const data = JSON.parse(localStorage.getItem("studio") || "{}");
    SAVED.forEach((id) => { if (data[id] !== undefined) $(id).value = data[id]; });
    RADIOS.forEach((n) => { if (data[n]) setRadio(n, data[n]); });
    if (typeof data.stageFx === "boolean") $("stageFx").checked = data.stageFx;
    if (typeof data.autoLaugh === "boolean") $("autoLaugh").checked = data.autoLaugh;
    if (typeof data.wmOn === "boolean") $("wmOn").checked = data.wmOn;
    if (data.source === "voice") document.querySelector('input[name="source"][value="voice"]').checked = true;
    if (!$("voice").value) $("voice").selectedIndex = 0;
  } catch { /* ignore a bad saved value */ }
}
function syncOutputs() {
  $("maxOut").textContent = $("maxChars").value;
  $("tailOut").textContent = Number($("tail").value).toFixed(1) + "s";
  $("workersOut").textContent = $("workers").value;
  $("laughVolOut").textContent = Math.round(Number($("laughVol").value) * 100) + "%";
  $("laughVolField").hidden = !$("autoLaugh").checked;
  $("wmOpacityOut").textContent = Math.round(Number($("wmOpacity").value) * 100) + "%";
  $("wmFields").hidden = !$("wmOn").checked;
  $("audPosField").hidden = radio("audienceType") === "none";
  renderStagePreview("createPhone", "createBeams", "createCrowd", "createWm", "neon");
  renderStagePreview("stagePreviewPhone", "stagePreviewBeams", "stagePreviewCrowd", "stagePreviewWm", "stagePreviewNeon");
  const wmLabel = $("wmOn").checked ? ($("wmHandle").value.trim() || $("wmName").value.trim() || "On") : "Off";
  $("stageSummary").textContent = `${radio("bgStyle")} · ${radio("lighting")} · ${radio("audienceType")} (${radio("audiencePos")}) · Watermark: ${wmLabel}`;
  const off = Number($("offset").value);
  $("offsetOut").textContent = (off > 0 ? "+" : "") + off.toFixed(2) + "s";
  $("spoilerField").hidden = !$("spoilerOn").checked;
  $("whisperOpts").hidden = source() === "voice" || document.querySelector('input[name="mode"]:checked').value !== "whisper";
  document.dispatchEvent(new CustomEvent("stage-sync"));
}

/* ---------------------------------------------------------------- start */
async function init() {
  window.addEventListener("hashchange", route);
  $("audioInput").addEventListener("change", (e) => setAudio(e.target.files[0]));
  const drop = $("drop");
  ["dragenter", "dragover"].forEach((t) => drop.addEventListener(t, (e) => { e.preventDefault(); drop.classList.add("over"); }));
  ["dragleave", "drop"].forEach((t) => drop.addEventListener(t, (e) => { e.preventDefault(); drop.classList.remove("over"); }));
  drop.addEventListener("drop", (e) => setAudio(e.dataTransfer.files[0]));
  // A file dropped beside the box must not navigate away from the page
  ["dragover", "drop"].forEach((t) => window.addEventListener(t, (e) => e.preventDefault()));
  $("player").addEventListener("timeupdate", () => {
    if (state.stopAt !== null && $("player").currentTime >= state.stopAt) { state.stopAt = null; $("player").pause(); }
  });
  $("btnExample").addEventListener("click", useExample);
  $("createBtnPrompt")?.addEventListener("click", async () => {
    try {
      const eng = $("createPromptEngine")?.value || "en_kokoro";
      const ch = current()?.name || "Mic Bhai";
      const { prompt } = await api(`/api/prompts?screen=standup&engine=${encodeURIComponent(eng)}&char_name=${encodeURIComponent(ch)}`);
      if (navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(prompt);
        say("analyzeMsg", "Copied AI Standup Prompt! Paste into ChatGPT/Claude/Gemini with your topic.", true);
      } else {
        $("script").value = prompt;
        say("analyzeMsg", "Prompt placed in Script box.", true);
      }
    } catch (e) {
      say("analyzeMsg", e.message);
    }
  });
  document.querySelectorAll('input[name="source"]').forEach((r) => r.addEventListener("change", () => { applySource(); save(); }));
  $("voice").addEventListener("change", () => {
    showVoiceNote();
    const v = state.voices.find((x) => x.id === $("voice").value);
    const sel = $("createPromptEngine");
    if (v && sel) {
      if (v.engine === "voxcpm") sel.value = "voxcpm_multi";
      else if (v.lang && v.lang.startsWith("hi")) sel.value = v.engine === "kokoro" ? "hi_kokoro" : "hi_piper";
      else sel.value = "en_kokoro";
    }
  });
  VOICE_INPUTS.forEach((id) => $(id).addEventListener("input", () => {
    if (source() !== "voice") return;
    $("n1").classList.toggle("done", !!$("script").value.trim());
    if (state.audioId) $("staleHint").hidden = false;
  }));
  $("btnAnalyze").addEventListener("click", createCaptions);
  $("btnFull").addEventListener("click", () => startRender(false));
  $("btnPreview").addEventListener("click", () => startRender(true));
  document.addEventListener("input", () => { syncOutputs(); save(); });
  document.addEventListener("change", () => { syncOutputs(); save(); });
  document.querySelectorAll("[data-filter]").forEach((b) => b.addEventListener("click", () => {
    state.filter = b.dataset.filter;
    document.querySelectorAll("[data-filter]").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
    renderLibrary();
  }));
  $("viewerClose").addEventListener("click", () => $("viewer").close());
  $("viewer").addEventListener("click", (e) => { if (e.target === $("viewer")) $("viewer").close(); });
  $("viewer").addEventListener("close", () => { $("viewerVideo").pause(); $("viewerVideo").removeAttribute("src"); $("viewerVideo").load(); });

  route();
  try {
    const config = await api("/api/config");
    $("workers").value = config.default_workers;
    state.voices = config.voices;
    state.exampleHindi = config.example_hindi;
    function populateVoiceDropdown() {
      const prev = $("voice").value;
      $("voice").replaceChildren(...state.voices.map((v) => {
        const option = el("option", { value: v.id, textContent: `${v.name} (${v.note})` });
        option.dataset.name = v.name;
        return option;
      }));
      if (prev && state.voices.some((v) => v.id === prev)) $("voice").value = prev;
      showVoiceNote();
    }
    populateVoiceDropdown();
    if (config.voxcpm) {
      $("voxUrl").value = config.voxcpm.url || "http://127.0.0.1:7865";
      $("voxModel").value = config.voxcpm.model || "openbmb/VoxCPM2";
      if ($("voxSteps") && config.voxcpm.steps) $("voxSteps").value = String(config.voxcpm.steps);
      $("voxDot")?.classList.toggle("online", !!config.voxcpm.ready);
      say("voxStatusMsg", config.voxcpm.ready ? `Connected to VoxCPM server at ${config.voxcpm.url}` : `Server offline at ${config.voxcpm.url} (CPU note: VoxCPM runs fastest on CUDA or LAN GPU).`, !!config.voxcpm.ready);
    }
    $("btnVoxcpmOpen")?.addEventListener("click", async () => {
      $("voxcpmDlg")?.showModal();
      try {
        const st = await api("/api/voices/voxcpm");
        $("voxUrl").value = st.url || "http://127.0.0.1:7865";
        $("voxModel").value = st.model || "openbmb/VoxCPM2";
        if ($("voxSteps") && st.steps) $("voxSteps").value = String(st.steps);
        $("voxDot")?.classList.toggle("online", !!st.ready);
        say("voxStatusMsg", st.ready ? `Connected to VoxCPM server at ${st.url}` : `Server offline at ${st.url}. Run run_voxcpm_server.bat first.`, !!st.ready);
      } catch { /* ignore */ }
    });
    $("voxcpmClose")?.addEventListener("click", () => $("voxcpmDlg")?.close());
    $("voxBtnSaveCfg")?.addEventListener("click", async () => {
      try {
        const st = await api("/api/voices/voxcpm", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            url: $("voxUrl").value,
            model: $("voxModel").value,
            steps: Number($("voxSteps")?.value || 6),
          }),
        });
        $("voxDot")?.classList.toggle("online", !!st.ready);
        state.voices.forEach((v) => { if (v.engine === "voxcpm") v.ready = !!st.ready; });
        showVoiceNote();
        say("voxStatusMsg", st.ready ? `Connected to VoxCPM server at ${st.url}` : `Saved ${st.url}, but server did not respond yet.`, !!st.ready);
      } catch (e) {
        say("voxStatusMsg", e.message);
      }
    });
    $("voxBtnClone")?.addEventListener("click", async () => {
      const f = $("voxCloneFile")?.files?.[0];
      if (!f) { say("voxCloneMsg", "Choose a reference WAV or MP3 clip first."); return; }
      const fd = new FormData();
      fd.append("file", f);
      fd.append("name", $("voxCloneName")?.value || "Custom Clone");
      fd.append("prompt_text", $("voxCloneText")?.value || "");
      try {
        const res = await fetch("/api/voices/voxcpm/clone", { method: "POST", body: fd }).then(async (r) => {
          const j = await r.json();
          if (!r.ok) throw new Error(j.detail || "Clone failed");
          return j;
        });
        state.voices = res.voices;
        populateVoiceDropdown();
        $("voice").value = res.created.id;
        showVoiceNote();
        document.dispatchEvent(new CustomEvent("voices-updated"));
        say("voxCloneMsg", `Added '${res.created.name}' to all screens (Create, Conversation, Movie & Cinema V2)!`, true);
      } catch (e) {
        say("voxCloneMsg", e.message);
      }
    });
    restore();
    applySource();
    showVoiceNote();
    state.characters = config.characters;
    state.exampleScript = config.example_script;
    state.fallback = config.fallback;
    $("btnExample").hidden = !config.has_example;
    if (state.characters.length) selectCharacter(state.characters[0].id);
    else say("analyzeMsg", "No characters found in the characters folder.");
    syncOutputs();
    document.dispatchEvent(new CustomEvent("config-ready"));
    loadVideos();
    const { job } = await api("/api/jobs/active");
    if (job) follow(job);
  } catch (e) {
    if (voice) $("audioProgress").hidden = true;
    say("analyzeMsg", e.message);
  }
}
init();
