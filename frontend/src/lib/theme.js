import { useEffect, useState } from "react";

const KEY = "riq-theme";
export const getTheme = () => localStorage.getItem(KEY) || "dark";

export function applyTheme(t) {
  document.documentElement.classList.toggle("light", t === "light");
  localStorage.setItem(KEY, t);
  window.dispatchEvent(new Event("riq-theme"));
}

applyTheme(getTheme());

export function useTheme() {
  const [theme, setTheme] = useState(getTheme());
  useEffect(() => {
    const upd = () => setTheme(getTheme());
    window.addEventListener("riq-theme", upd);
    return () => window.removeEventListener("riq-theme", upd);
  }, []);
  return [theme, applyTheme];
}
