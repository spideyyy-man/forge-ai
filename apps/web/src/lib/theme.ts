export type Theme = "light" | "dark";

const KEY = "forge-theme";

/** Runs before first paint so a dark choice never flashes white. Light unless the user chose dark. */
export const THEME_SCRIPT = `try{document.documentElement.dataset.theme=localStorage.getItem("${KEY}")==="dark"?"dark":"light"}catch{}`;

export const currentTheme = (): Theme => (document.documentElement.dataset.theme === "dark" ? "dark" : "light");

export function setTheme(theme: Theme) {
  document.documentElement.dataset.theme = theme;
  try {
    localStorage.setItem(KEY, theme);
  } catch {
    /* Private windows may refuse storage; the choice then lasts until reload. */
  }
}
