"use client";

import { useEffect, useLayoutEffect, useState } from "react";
import { THEME_STORAGE_KEY, type UiTheme } from "@/lib/theme";

function readTheme(): UiTheme {
  if (typeof window === "undefined") return "classic";
  return localStorage.getItem(THEME_STORAGE_KEY) === "glass" ? "glass" : "classic";
}

function applyTheme(theme: UiTheme): void {
  document.documentElement.setAttribute("data-theme", theme);
}

/** Sidebar switch between the classic design and Liquid Glass. Choice is saved per browser. */
export default function ThemeToggle() {
  // Lazy initializer reads the same source as THEME_INIT_SCRIPT, so state matches the DOM.
  // (The sidebar only renders after the client-side auth check, never during SSR.)
  const [theme, setTheme] = useState<UiTheme>(readTheme);

  // Re-apply after React's dev remount resets <html> attributes; no-op in production.
  useLayoutEffect(() => {
    applyTheme(readTheme());
  }, []);

  // Liquid Glass: feed the cursor position to CSS (--mx/--my) so a soft light follows it.
  useEffect(() => {
    if (theme !== "glass" || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const root = document.documentElement;
    let frame = 0;
    const onMove = (e: PointerEvent) => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => {
        root.style.setProperty("--mx", `${e.clientX}px`);
        root.style.setProperty("--my", `${e.clientY}px`);
      });
    };
    window.addEventListener("pointermove", onMove, { passive: true });
    return () => {
      window.removeEventListener("pointermove", onMove);
      cancelAnimationFrame(frame);
      root.style.removeProperty("--mx");
      root.style.removeProperty("--my");
    };
  }, [theme]);

  const toggle = () => {
    const next: UiTheme = theme === "glass" ? "classic" : "glass";
    localStorage.setItem(THEME_STORAGE_KEY, next);
    applyTheme(next);
    setTheme(next);
  };

  const isGlass = theme === "glass";

  return (
    <button
      type="button"
      onClick={toggle}
      role="switch"
      aria-checked={isGlass}
      title={isGlass ? "Klassik dizaynga qaytish" : "Liquid Glass dizaynini yoqish"}
      className="w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm font-medium text-slate-600 hover:bg-slate-100 hover:text-slate-900 transition-all text-left cursor-pointer"
    >
      <span className="text-base w-5 text-center">{isGlass ? "🫧" : "🎨"}</span>
      <span className="flex flex-1 items-center justify-between gap-2 whitespace-nowrap md:opacity-0 md:invisible transition-[opacity,visibility] duration-300 ease-out md:group-hover:delay-150 md:group-hover:opacity-100 md:group-hover:visible">
        <span>Liquid Glass</span>
        <span
          className={`relative inline-flex h-5 w-9 shrink-0 items-center rounded-full transition-colors ${
            isGlass ? "bg-indigo-600" : "bg-slate-300"
          }`}
        >
          <span
            className={`inline-block h-4 w-4 rounded-full bg-white shadow transition-transform ${
              isGlass ? "translate-x-4" : "translate-x-0.5"
            }`}
          />
        </span>
      </span>
    </button>
  );
}
