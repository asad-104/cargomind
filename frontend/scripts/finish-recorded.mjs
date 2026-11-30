// After `vite build --mode recorded` (make demo-build): make dist-recorded/ a GitHub Pages
// site. Pages serves 404.html for any unknown path, so a deep link (e.g. /shipments/<id>)
// loads the app, whose router renders that path. .nojekyll serves files as they are. The
// favicon comes from public/ (the recorded build's public dir holds only the snapshots).
import { copyFileSync, existsSync, writeFileSync } from "node:fs";

const out = new URL("../dist-recorded/", import.meta.url);
if (!existsSync(new URL("index.html", out))) {
  console.error("dist-recorded/index.html is missing: run the recorded build first");
  process.exit(1);
}
copyFileSync(new URL("index.html", out), new URL("404.html", out));
copyFileSync(new URL("../public/favicon.svg", import.meta.url), new URL("favicon.svg", out));
writeFileSync(new URL(".nojekyll", out), "");
console.log("dist-recorded: 404.html (routing fallback), favicon.svg, .nojekyll");
