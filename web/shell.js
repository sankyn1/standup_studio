/* More sheet for the bottom bar. Navigation highlighting itself lives in route() (app.js). */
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
  document.addEventListener("tab", (e) => {
    const inMore = ["stage", "characters", "library"].includes(e.detail);
    if (inMore) more.setAttribute("aria-current", "page"); else more.removeAttribute("aria-current");
  });
  window.matchMedia("(min-width: 768px)").addEventListener("change", (m) => { if (m.matches && sheet.open) sheet.close(); });
})();
