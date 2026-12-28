import { useEffect } from "react";

/** Keeps the app inside what the browser leaves visible: its bars come and go, and the keyboard covers the page
 *  (public/index.html uses the two values). `background` also colours the space around the app. */
export function useFitScreen(background: string): void {
  useEffect(() => {
    document.documentElement.style.backgroundColor = background;
  }, [background]);

  useEffect(() => {
    const view = window.visualViewport;
    if (!view) return;
    const page = document.documentElement.style;
    const fit = () => {
      if (Math.abs(view.scale - 1) > 0.01) {
        // Someone is zooming in to read: leave the page as it is.
        page.removeProperty("--app-height");
        page.removeProperty("--app-top");
        return;
      }
      page.setProperty("--app-height", `${view.height}px`);
      page.setProperty("--app-top", `${view.offsetTop}px`);
    };
    fit();
    view.addEventListener("resize", fit);
    view.addEventListener("scroll", fit);
    return () => {
      view.removeEventListener("resize", fit);
      view.removeEventListener("scroll", fit);
    };
  }, []);
}
