import inter400 from "@fontsource/inter/files/inter-latin-400-normal.woff2?url";
import inter600 from "@fontsource/inter/files/inter-latin-600-normal.woff2?url";

/**
 * Self-hosted Inter (OFL-1.1, bundled by Vite; no external requests). The app renders after the
 * two weights are loaded (or after a short timeout), so text never reflows when fonts arrive.
 */
export async function loadFonts(timeoutMs = 1500): Promise<void> {
  if (typeof FontFace === "undefined") return;
  const faces = [
    new FontFace("Inter", `url(${inter400}) format("woff2")`, { weight: "400", display: "block" }),
    new FontFace("Inter", `url(${inter600}) format("woff2")`, { weight: "600", display: "block" }),
  ];
  const load = Promise.all(
    faces.map(async (f) => {
      document.fonts.add(await f.load());
    }),
  );
  await Promise.race([load, new Promise((r) => setTimeout(r, timeoutMs))]);
}
