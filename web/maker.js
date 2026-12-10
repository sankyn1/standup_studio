"use strict";
/* The Characters screen. Uses $, api, el, state and reloadCharacters from app.js. */
(() => {
  const mk = { info: null, draft: null, step: 1, expr: "deadpan", handle: 0, drag: null, image: null, version: 0, uploadFor: null, busy: false };
  const canvas = $("mkCanvas");
  const ctx = canvas.getContext("2d");
  const url = (path = "") => `/api/maker/drafts/${mk.draft.id}${path}`;
  const json = (method, body) => ({ method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const has = (expr) => !!mk.draft.images[expr];
  const show = (text, ok = false) => {
    const node = $("mkMsg");
    if (ok === true && text) { node.hidden = true; node.textContent = ""; node.classList.remove("ok"); toast(text, "success"); return; }
    node.hidden = !text;
    node.textContent = text || "";
    node.classList.toggle("ok", ok === true);
    node.classList.toggle("msg-info", ok === "info");
    if (text) node.scrollIntoView({ block: "nearest" });
  };
  /* Changes go to the server one at a time so a slow one cannot overwrite a newer one. */
  let queue = Promise.resolve();
  function send(path, options) {
    const id = mk.draft.id;
    const run = queue.then(() => api(`/api/maker/drafts/${id}${path}`, options)).then((draft) => {
      if (mk.draft && mk.draft.id === id) mk.draft = draft;
      return draft;
    });
    queue = run.catch(() => {});
    return run;
  }

  /* ------------------------------------------------------------ home */
  async function home() {
    const left = mk.draft;
    mk.draft = null;
    if (left && !left.changed) {            // only looked at: leave nothing unfinished behind
      try { await queue; await api("/api/maker/drafts/" + left.id, { method: "DELETE" }); } catch { /* already gone */ }
    }
    $("mkEditor").hidden = true;
    $("mkHome").hidden = false;
    try {
      const [info, config] = await Promise.all([api("/api/maker/info"), api("/api/config")]);
      mk.info = info;
      $("mkChars").replaceChildren(...config.characters.map((c) => {
        const edit = el("button", { type: "button", className: "btn small", textContent: "Edit or add expressions" });
        edit.addEventListener("click", () => open({ source: c.id }));
        return el("li", {},
          el("img", { src: `/api/characters/${encodeURIComponent(c.id)}/${encodeURIComponent(c.expressions[0])}?v=${Date.now()}`, alt: "" }),
          el("div", {}, el("strong", { textContent: c.name }), el("small", { textContent: `${c.expressions.length} expressions` }), edit));
      }));
      $("mkDraftsBox").hidden = !info.drafts.length;
      $("mkDrafts").replaceChildren(...info.drafts.map((d) => {
        const go = el("button", { type: "button", className: "btn small", textContent: "Continue" });
        const drop = el("button", { type: "button", className: "btn small ghost", textContent: "Discard" });
        go.addEventListener("click", () => open({ id: d.id }));
        drop.addEventListener("click", async () => {
          if (!confirm(`Discard the unfinished work on "${d.name || "unnamed character"}"?`)) return;
          try { await api("/api/maker/drafts/" + d.id, { method: "DELETE" }); } catch (e) { show(e.message); }
          home();
        });
        return el("li", {}, el("span", { textContent: `${d.name || "Unnamed character"} - ${d.count} image(s)` }), go, drop);
      }));
    } catch (e) {
      show(e.message);
    }
  }

  async function open({ id, source }) {
    show("");
    try {
      mk.draft = id ? await api("/api/maker/drafts/" + id) : await api("/api/maker/drafts", json("POST", { source: source || null }));
      if (!mk.info) mk.info = await api("/api/maker/info");
    } catch (e) {
      show(e.message);
      return;
    }
    mk.expr = "deadpan";
    mk.version++;
    $("mkHome").hidden = true;
    $("mkEditor").hidden = false;
    $("mkName").value = mk.draft.name;
    $("mkDesc").value = mk.draft.description;
    $("mkKey").checked = mk.draft.key === "magenta";
    $("mkVideo").hidden = true;
    $("mkDescField").hidden = $("mkKeyField").hidden = !!mk.draft.source_character;
    title();
    go(source ? 3 : has("deadpan") ? 3 : 1);
  }
  const title = () => { $("mkTitle").textContent = mk.draft.name || "New character"; };

  function go(step) {
    if (step >= 4 && !has("deadpan")) { show("Upload the base (deadpan) image first (step 3)."); step = 3; } else show("");
    mk.step = step;
    document.querySelectorAll("[data-panel]").forEach((p) => { p.hidden = Number(p.dataset.panel) !== step; });
    document.querySelectorAll("#mkEditor [data-step]").forEach((b) => {
      if (Number(b.dataset.step) === step) b.setAttribute("aria-current", "step"); else b.removeAttribute("aria-current");
    });
    $("mkPrev").hidden = step === 1;
    $("mkNext").hidden = step === 5;
    if (step === 2) prompts();
    if (step === 3) slots();
    if (step === 4) face();
    if (step === 5) summary();
  }

  /* ------------------------------------------------------------ prompts */
  function promptFor(item) {
    const background = mk.draft.key === "magenta" ? "pure magenta (#FF00FF)" : "pure green (#00FF00)";
    if (item.name === "deadpan") {
      const who = mk.draft.description.trim() || "[describe your character here]";
      return `Flat 2D cartoon character of ${who}. Thick clean black outlines, flat colours, big head. Front view, facing the viewer, standing, shown from the top of the head to the thighs, centred, holding a microphone in one hand. Neutral deadpan expression with half-closed eyes. Draw no mouth and no lips at all - leave the skin below the nose blank. Plain solid ${background} background, no shadow, no text. Tall 9:16 image.`;
    }
    return `Edit the attached image. Keep the same character, outfit, art style, size, position and background. Change only ${item.change}. Draw no mouth and no lips.`;
  }
  async function copy(text) {
    try { await navigator.clipboard.writeText(text); return true; } catch { /* phones on plain http */ }
    const box = el("textarea", { value: text });
    document.body.append(box);
    box.select();
    const ok = document.execCommand("copy");
    box.remove();
    return ok;
  }
  function prompts() {
    const existing = !!mk.draft.source_character;
    $("mkExisting").hidden = !existing;
    if (existing) $("mkBaseDl").href = url("/images/deadpan");
    const items = mk.info.expressions.filter((i) => !(existing && i.name === "deadpan"));
    $("mkPrompts").replaceChildren(...items.map((item) => {
      const text = promptFor(item);
      const btn = el("button", { type: "button", className: "btn small", textContent: "Copy" });
      btn.setAttribute("aria-label", `Copy the ${item.name} prompt`);
      btn.addEventListener("click", async () => {
        btn.textContent = (await copy(text)) ? "Copied" : "Select the text and copy";
        setTimeout(() => { btn.textContent = "Copy"; }, 1800);
      });
      const label = item.name === "deadpan" ? "deadpan - the base image, make this first" : item.name + (has(item.name) ? " - already added" : "");
      return el("li", {}, el("header", {}, el("strong", { textContent: label }), btn), el("p", { textContent: text }));
    }));
  }

  /* ------------------------------------------------------------ images */
  function slots() {
    $("mkSlots").replaceChildren(...mk.info.expressions.map((item) => {
      const name = item.name;
      const entry = mk.draft.images[name];
      const locked = name !== "deadpan" && !has("deadpan");
      const pic = el("button", { type: "button", className: "pic" + (entry ? " mk-check" : ""), disabled: locked || mk.busy },
        entry ? el("img", { src: url(`/images/${name}?v=${mk.version}`), alt: `${name} image` }) : (locked ? "Add the base first" : "Choose image"));
      pic.setAttribute("aria-label", `${entry ? "Replace" : "Upload"} ${name} image`);
      pic.addEventListener("click", () => { mk.uploadFor = name; $("mkFile").value = ""; $("mkFile").click(); });
      let note = name === "deadpan" ? "Required. The base." : `Optional. Without it: ${item.fallback}.`;
      if (entry) note = entry.flag ? "Check this one in step 4." : "Added.";
      const li = el("li", { className: "mk-slot" + (entry && entry.flag ? " flag" : "") }, el("strong", { textContent: name }), pic, el("small", { textContent: note }));
      li.addEventListener("dragover", (e) => { e.preventDefault(); if (!locked) li.classList.add("over"); });
      li.addEventListener("dragleave", () => li.classList.remove("over"));
      li.addEventListener("drop", (e) => { e.preventDefault(); li.classList.remove("over"); if (!locked) upload(name, e.dataTransfer.files[0]); });
      return li;
    }));
  }
  async function upload(name, file) {
    if (!file || mk.busy) return;
    if (name === "deadpan" && Object.keys(mk.draft.images).length > 1 &&
        !confirm("Replace the base image? The other images will be lined up again and need checking.")) return;
    const form = new FormData();
    form.append("image", file);
    mk.busy = true;
    show("Removing the background and lining it up...", "info");
    slots();
    try {
      await send(`/images/${name}`, { method: "PUT", body: form });
      mk.version++;
      show("");
    } catch (e) {
      show(`${name}: ${e.message}`);
    }
    mk.busy = false;
    if (mk.draft && mk.step === 3) slots();
  }

  /* ------------------------------------------------------------ face marking */
  const marks = () => mk.draft.effective[mk.expr];

  function face() {
    if (!has(mk.expr)) mk.expr = "deadpan";
    $("mkExprTabs").replaceChildren(...mk.info.expressions.filter((i) => has(i.name)).map((item) => {
      const b = el("button", { type: "button", textContent: item.name, className: mk.draft.images[item.name].flag ? "flag" : "" });
      b.setAttribute("aria-pressed", String(item.name === mk.expr));
      b.addEventListener("click", async () => {
        mk.expr = item.name;
        face();
      });
      return b;
    }));
    const base = mk.expr === "deadpan";
    $("mkHeadLegend").hidden = !base;
    $("mkReset").hidden = base || !mk.draft.images[mk.expr].adjusted;
    $("mkBlink").checked = marks().blink;
    $("mkOpen").value = mk.draft.mouth_open;
    $("mkOpenOut").textContent = mk.draft.mouth_open;
    $("mkSwatch").style.background = `rgb(${marks().skin.join(",")})`;
    mk.handle = 0;
    const expr = mk.expr;
    const img = new Image();
    img.onload = () => {
      if (expr !== mk.expr) return;
      mk.image = img;
      zoom(true);
      draw();
      /* opening a flagged picture counts as checking it */
      if (mk.draft.images[expr].flag) {
        send("", json("PATCH", { checked: expr })).then(() => {
          const tab = [...$("mkExprTabs").children].find((b) => b.textContent === expr);
          if (tab) tab.classList.remove("flag");
        }).catch((e) => show(e.message));
      }
    };
    img.src = url(`/images/${expr}?v=${mk.version}`);
    preview();
  }

  function preview() {
    $("mkPreview").src = url(`/preview/${mk.expr}?v=${Date.now()}`);
  }

  function zoom(recentre) {
    const box = $("mkScroll");
    if (!box.clientWidth) return;
    const z = Number($("mkZoom").value);
    const width = Math.round(box.clientWidth * z);
    canvas.style.width = width + "px";
    if (recentre) {
      const k = width / 768;
      const [x, y, w, h] = mk.draft.head;
      box.scrollLeft = (x + w / 2) * k - box.clientWidth / 2;
      box.scrollTop = (y + h * 0.65) * k - box.clientHeight / 2;
    }
  }

  /* every draggable dot: [x, y, colour, move(x, y)] */
  function handles() {
    const m = marks();
    const list = m.mouth.map((p) => [p[0], p[1], "#ffb84d", (x, y) => { p[0] = x; p[1] = y; }]);
    m.eyes.forEach((e) => {
      list.push([e[0] + e[2] / 2, e[1] + e[3] / 2, "#3dd7ff", (x, y) => { e[0] = x - e[2] / 2; e[1] = y - e[3] / 2; }]);
      list.push([e[0] + e[2], e[1] + e[3], "#3dd7ff", (x, y) => {
        const cx = e[0] + e[2] / 2, cy = e[1] + e[3] / 2;
        e[2] = Math.max(8, (x - cx) * 2); e[3] = Math.max(8, (y - cy) * 2);
        e[0] = cx - e[2] / 2; e[1] = cy - e[3] / 2;
      }]);
    });
    if (mk.expr === "deadpan") {
      const h = mk.draft.head;
      list.push([h[0], h[1], "#3ddc97", (x, y) => { h[2] = Math.max(100, h[2] + h[0] - x); h[3] = Math.max(100, h[3] + h[1] - y); h[0] = x; h[1] = y; }]);
      list.push([h[0] + h[2], h[1] + h[3], "#3ddc97", (x, y) => { h[2] = Math.max(100, x - h[0]); h[3] = Math.max(100, y - h[1]); }]);
    }
    return list;
  }

  /* quadratic through the three mouth points, the same shape the video uses */
  function mouthY(p, x) {
    return p.reduce((sum, [xi, yi], i) => sum + yi * p.reduce((f, [xj], j) => (i === j ? f : f * (x - xj) / (xi - xj || 1)), 1), 0);
  }

  const pixel = () => 768 / (canvas.clientWidth || 768);   // image pixels per screen pixel

  function draw() {
    if (!mk.image) return;
    const m = marks(), u = pixel();
    ctx.clearRect(0, 0, 768, 1376);
    ctx.drawImage(mk.image, 0, 0);
    ctx.lineWidth = 2 * u;
    if (mk.expr === "deadpan") {
      ctx.strokeStyle = "#3ddc97";
      ctx.setLineDash([8 * u, 6 * u]);
      ctx.strokeRect(...mk.draft.head);
      ctx.setLineDash([]);
    }
    ctx.strokeStyle = "#3dd7ff";
    m.eyes.forEach(([x, y, w, h]) => { ctx.beginPath(); ctx.ellipse(x + w / 2, y + h / 2, w / 2, h / 2, 0, 0, Math.PI * 2); ctx.stroke(); });
    ctx.strokeStyle = "#ffb84d";
    ctx.lineWidth = 3 * u;
    ctx.beginPath();
    for (let x = m.mouth[0][0]; x <= m.mouth[2][0]; x += 2) ctx.lineTo(x, mouthY(m.mouth, x));
    ctx.stroke();
    handles().forEach(([x, y, colour], i) => {
      ctx.beginPath();
      ctx.arc(x, y, 6 * u, 0, Math.PI * 2);
      ctx.fillStyle = colour;
      ctx.fill();
      ctx.lineWidth = 2 * u;
      ctx.strokeStyle = i === mk.handle && document.activeElement === canvas ? "#fff" : "#000";
      ctx.stroke();
    });
  }

  function point(e) {
    const r = canvas.getBoundingClientRect();
    return [Math.round((e.clientX - r.left) * pixel()), Math.round((e.clientY - r.top) * pixel())];
  }
  function move(i, x, y) {
    handles()[i][3](Math.max(0, Math.min(767, Math.round(x))), Math.max(0, Math.min(1375, Math.round(y))));
    draw();
  }

  /* send what changed: the head box and/or this expression's marks */
  async function commit(isHead, expr = mk.expr, value = marks()) {
    try {
      if (isHead) {
        await send("", json("PATCH", { head: mk.draft.head }));
        mk.version++;
      } else {
        await send(`/marks/${expr}`, json("PUT", { marks: value }));
      }
      show("");
      $("mkReset").hidden = mk.expr === "deadpan" || !mk.draft.images[mk.expr].adjusted;
      preview();
    } catch (e) {
      show(e.message);
      try { mk.draft = await api(url()); } catch { /* keep what we have */ }
    }
    draw();
  }
  const isHeadHandle = (i) => mk.expr === "deadpan" && i >= 7;

  canvas.addEventListener("pointerdown", (e) => {
    const [x, y] = point(e);
    canvas.focus({ preventScroll: true });
    if ($("mkPick").getAttribute("aria-pressed") === "true") {
      const data = ctx.getImageData(x, y, 1, 1).data;
      $("mkPick").setAttribute("aria-pressed", "false");
      draw();
      if (data[3] < 200) { show("Click on the skin, not the background."); return; }
      marks().skin = [data[0], data[1], data[2]];
      $("mkSwatch").style.background = `rgb(${marks().skin.join(",")})`;
      commit(false);
      return;
    }
    const near = handles().map(([hx, hy], i) => [Math.hypot(hx - x, hy - y), i]).sort((a, b) => a[0] - b[0])[0];
    if (near[0] > 18 * pixel()) return;
    mk.handle = mk.drag = near[1];
    canvas.setPointerCapture(e.pointerId);
    draw();
  });
  canvas.addEventListener("pointermove", (e) => { if (mk.drag !== null) move(mk.drag, ...point(e)); });
  const release = () => {
    if (mk.drag === null) return;
    const i = mk.drag;
    mk.drag = null;
    commit(isHeadHandle(i));
  };
  canvas.addEventListener("pointerup", release);
  canvas.addEventListener("pointercancel", release);
  let nudge = null;
  canvas.addEventListener("keydown", (e) => {
    const step = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key];
    if (e.key === "n" || e.key === "N") { mk.handle = (mk.handle + 1) % handles().length; draw(); return; }
    if (!step) return;
    e.preventDefault();
    const [x, y] = handles()[mk.handle];
    const by = e.shiftKey ? 8 : 1;
    move(mk.handle, x + step[0] * by, y + step[1] * by);
    clearTimeout(nudge);
    const head = isHeadHandle(mk.handle), expr = mk.expr, value = marks();
    nudge = setTimeout(() => commit(head, expr, value), 400);
  });
  canvas.addEventListener("focus", draw);
  canvas.addEventListener("blur", draw);

  $("mkZoom").addEventListener("input", () => { zoom(true); draw(); });
  $("mkPick").addEventListener("click", () => $("mkPick").setAttribute("aria-pressed", String($("mkPick").getAttribute("aria-pressed") !== "true")));
  $("mkBlink").addEventListener("change", () => { marks().blink = $("mkBlink").checked; commit(false); });
  $("mkOpen").addEventListener("input", () => { $("mkOpenOut").textContent = $("mkOpen").value; });
  $("mkOpen").addEventListener("change", () => {
    send("", json("PATCH", { mouth_open: Number($("mkOpen").value) })).then(preview).catch((e) => show(e.message));
  });
  $("mkReset").addEventListener("click", () => {
    send(`/marks/${mk.expr}`, json("PUT", { marks: null })).then(face).catch((e) => show(e.message));
  });

  /* ------------------------------------------------------------ test and save */
  function summary() {
    const names = Object.keys(mk.draft.images);
    const flagged = names.filter((n) => mk.draft.images[n].flag);
    $("mkSummary").textContent = `${names.length} of ${mk.info.expressions.length} expressions added.` +
      (flagged.length ? ` Still to check in step 4: ${flagged.join(", ")}.` : "");
  }
  $("mkTest").addEventListener("click", async () => {
    const btn = $("mkTest");
    const id = mk.draft.id;
    btn.disabled = true;
    btn.classList.add("busy");
    btn.textContent = "Making the test video, this can take a minute...";
    show("");
    try {
      await queue;
      await api(`/api/maker/drafts/${id}/test`, { method: "POST" });
      if (mk.draft && mk.draft.id === id) {
        $("mkVideo").src = url("/test.mp4?v=" + Date.now());
        $("mkVideo").hidden = false;
      }
    } catch (e) {
      show(e.message);
    }
    btn.disabled = false;
    btn.classList.remove("busy");
    btn.textContent = "Make a test video";
  });
  $("mkSave").addEventListener("click", async () => {
    $("mkSave").disabled = true;
    try {
      await queue;
      const { id } = await api(url("/save"), { method: "POST" });
      await reloadCharacters(id);
      await home();
      show("Saved. It is now selected on the Create page.", true);
    } catch (e) {
      show(e.message);
    }
    $("mkSave").disabled = false;
  });

  /* ------------------------------------------------------------ wiring */
  $("mkNew").addEventListener("click", () => open({}));
  $("mkBack").addEventListener("click", () => { show(""); home(); });
  $("mkPrev").addEventListener("click", () => go(mk.step - 1));
  $("mkNext").addEventListener("click", () => go(mk.step + 1));
  document.querySelectorAll("#mkEditor [data-step]").forEach((b) => b.addEventListener("click", () => go(Number(b.dataset.step))));
  $("mkFile").addEventListener("change", (e) => upload(mk.uploadFor, e.target.files[0]));
  const describe = () => {
    const values = { name: $("mkName").value.trim(), description: $("mkDesc").value, key: $("mkKey").checked ? "magenta" : "green" };
    Object.assign(mk.draft, values, { changed: true });   // the prompts are drawn before the server answers
    title();
    send("", json("PATCH", values)).catch((e) => show(e.message));
  };
  ["mkName", "mkDesc", "mkKey"].forEach((id) => $(id).addEventListener("change", describe));

  const enter = (tab) => { if (tab === "characters" && !mk.draft) home(); };
  document.addEventListener("tab", (e) => enter(e.detail));
  if (location.hash === "#characters") enter("characters");
})();
