import { build } from "esbuild";
import { readFile, mkdir } from "node:fs/promises";
import { fileURLToPath } from "node:url";
process.chdir(fileURLToPath(new URL(".", import.meta.url)));
const read = (path) => readFile(path, "utf8");
const client = await build({
  absWorkingDir: process.cwd(),
  entryPoints: ["app.mjs"],
  bundle: true,
  format: "esm",
  target: "safari17",
  write: false,

});
const assets = {
  "/app/": ["text/html", await read("index.html")],
  "/app/style.css": ["text/css", await read("style.css")],
  "/app/app.mjs": ["text/javascript", client.outputFiles[0].text],
  "/app/charts.js": [
    "text/javascript",
    await read(
      "node_modules/lightweight-charts/dist/lightweight-charts.standalone.production.js",
    ),
  ],
  "/app/license.txt": [
    "text/plain",
    await read("node_modules/lightweight-charts/LICENSE"),
  ],
};
await mkdir("dist", { recursive: true });
await build({
  absWorkingDir: process.cwd(),
  entryPoints: ["../worker/terminal-entry.mjs"],
  bundle: true,
  format: "esm",
  target: "es2022",
  outfile: "dist/worker.mjs",
  plugins: [
    {
      name: "local-assets",
      setup(b) {
        b.onResolve({ filter: /^terminal-assets$/ }, () => ({
          path: "terminal-assets",
          namespace: "assets",
        }));
        b.onLoad({ filter: /.*/, namespace: "assets" }, () => ({
          contents: "export default " + JSON.stringify(assets),
          loader: "js",
        }));
      },
    },
  ],
});
