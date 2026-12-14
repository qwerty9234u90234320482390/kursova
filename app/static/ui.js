// Spotlight: блік на краях карток слідує за курсором
document.querySelectorAll(".cards > div, .kpis > div, .panel, .auth").forEach((el) => {
  el.classList.add("spot");
  el.addEventListener("pointermove", (e) => {
    const r = el.getBoundingClientRect();
    el.style.setProperty("--mx", e.clientX - r.left + "px");
    el.style.setProperty("--my", e.clientY - r.top + "px");
  });
});

// Режим презентації: ховає фільтри та навігацію; вихід — кнопка Esc
const presentBtn = document.getElementById("present-btn");
if (presentBtn) {
  const set = (on) => document.body.classList.toggle("present", on);
  presentBtn.addEventListener("click", () => {
    set(true);
    document.documentElement.requestFullscreen?.().catch(() => {});
  });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") set(false); });
  document.addEventListener("fullscreenchange", () => { if (!document.fullscreenElement) set(false); });
}

// Тема: авто (як на пристрої) → світла → темна; вибір зберігається в localStorage
(() => {
  const root = document.documentElement, btn = document.getElementById("theme-btn");
  const mq = matchMedia("(prefers-color-scheme: light)"), ORDER = ["auto", "light", "dark"];
  const LABEL = { auto: "◐ авто", light: "☀ світла", dark: "☾ темна" };
  const get = () => { try { return localStorage.getItem("theme") || "auto"; } catch (e) { return "auto"; } };
  const apply = (mode, reload) => {
    const eff = mode === "auto" ? (mq.matches ? "light" : "dark") : mode;
    const changed = root.dataset.theme !== eff;
    root.dataset.theme = eff; root.dataset.mode = mode;
    if (btn) { btn.textContent = LABEL[mode]; btn.title = "Тема: " + LABEL[mode]; }
    if (reload && changed && document.getElementById("chart-flow")) location.reload();  // графіки беруть кольори з CSS
  };
  apply(get(), false);
  btn?.addEventListener("click", () => {
    const next = ORDER[(ORDER.indexOf(get()) + 1) % 3];
    try { localStorage.setItem("theme", next); } catch (e) {}
    apply(next, true);
  });
  mq.addEventListener?.("change", () => get() === "auto" && apply("auto", true));
})();
