// This blocking file runs before React paints, including under nginx's self-only script policy.
(() => {
  let saved;
  try {
    saved = localStorage.getItem("afa_theme");
  } catch {}
  const system = window.matchMedia?.("(prefers-color-scheme: dark)").matches;
  document.documentElement.dataset.theme = ["light", "dark"].includes(saved)
    ? saved
    : system
      ? "dark"
      : "light";
})();
