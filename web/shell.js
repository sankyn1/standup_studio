/* More sheet for the bottom bar. Navigation highlighting itself lives in route() (app.js). */
/* Theme toggle: saved in localStorage; the inline script in <head> applies it (or the system setting) before first paint. */
(() => {
  const root = document.documentElement;
  const buttons = document.querySelectorAll(".theme-toggle");
  const sync = () => buttons.forEach((b) => b.setAttribute("aria-pressed", root.dataset.theme === "light"));
  buttons.forEach((b) => b.addEventListener("click", () => {
    root.dataset.theme = root.dataset.theme === "light" ? "dark" : "light";
    try { localStorage.setItem("theme", root.dataset.theme); } catch { /* private mode: keep for this visit only */ }
    sync();
  }));
  sync();
})();

(() => {
  const sheet = document.getElementById("moreSheet");
  const more = document.getElementById("btnMore");
  if (!sheet || !more) return;
  more.addEventListener("click", () => { if (!sheet.open) sheet.showModal(); });
  document.getElementById("moreClose").addEventListener("click", () => sheet.close());
  sheet.addEventListener("click", (e) => { if (e.target === sheet) sheet.close(); });
  sheet.querySelectorAll("a").forEach((a) => a.addEventListener("click", () => sheet.close()));
  document.getElementById("btnMoreVoices").addEventListener("click", () => {
    sheet.close();
    document.getElementById("btnVoxcpmOpen").click();
  });
  sheet.addEventListener("close", () => more.focus({ preventScroll: true }));
  const syncMore = () => {
    const inMore = !!sheet.querySelector('a[aria-current="page"]');
    if (inMore) more.setAttribute("aria-current", "page"); else more.removeAttribute("aria-current");
  };
  /* route() already ran before this script loaded, so sync once now and on later tab events */
  document.addEventListener("tab", syncMore);
  syncMore();
  window.matchMedia("(min-width: 768px)").addEventListener("change", (m) => { if (m.matches && sheet.open) sheet.close(); });
})();
