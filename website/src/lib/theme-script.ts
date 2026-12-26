// Shared by the server layout (no "use client"), so the init script is a plain string there.
export const THEME_STORAGE_KEY = "pesaa_site_theme";

/** Runs before first paint (in <head>) so the page never flashes the wrong theme. Keep in step with applyTheme. */
export const THEME_INIT_SCRIPT = `(function(){try{var p=localStorage.getItem("${THEME_STORAGE_KEY}");var d=p==="dark"||(p!=="light"&&window.matchMedia("(prefers-color-scheme: dark)").matches);document.documentElement.classList.toggle("dark",d);}catch(e){}})();`;
