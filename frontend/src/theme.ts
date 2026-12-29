export type Theme = "auto" | "light" | "dark";
const KEY = "attendance-theme";

export const currentTheme = () => (localStorage.getItem(KEY) as Theme | null) ?? "auto";

export function applyTheme(theme: Theme = currentTheme()) {
  localStorage.setItem(KEY, theme);
  const dark =
    theme === "dark" || (theme === "auto" && matchMedia("(prefers-color-scheme: dark)").matches);
  document.documentElement.dataset.theme = dark ? "dark" : "light";
}

matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => applyTheme());
