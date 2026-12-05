#!/usr/bin/env node
// Serves ./www like the app's webview does (static files, "/" -> index.html), for checking a
// build in a desktop browser:  PORT=8812 npm run serve:www   then open http://127.0.0.1:8812/
// The backend must list this origin in BTB_CORS_ORIGINS (e.g. http://127.0.0.1:8812).
import { createReadStream, existsSync, statSync } from "node:fs";
import { createServer } from "node:http";
import { dirname, extname, join, normalize, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const WWW = process.env.BTB_WWW_DIR ? resolve(process.env.BTB_WWW_DIR) : resolve(dirname(fileURLToPath(import.meta.url)), "../www");
const PORT = Number(process.env.PORT || 8812);
const TYPES = { ".html": "text/html; charset=utf-8", ".js": "text/javascript", ".css": "text/css", ".json": "application/json",
  ".webmanifest": "application/manifest+json", ".svg": "image/svg+xml", ".png": "image/png", ".webp": "image/webp" };

createServer((req, res) => {
  let path = decodeURIComponent(new URL(req.url, "http://x").pathname);
  if (path === "/") path = "/index.html";
  const file = normalize(join(WWW, path));
  if (!file.startsWith(WWW) || !existsSync(file) || !statSync(file).isFile()) {
    res.writeHead(404, { "Content-Type": "text/plain" }).end("not found");
    return;
  }
  res.writeHead(200, { "Content-Type": TYPES[extname(file)] || "application/octet-stream" });
  createReadStream(file).pipe(res);
}).listen(PORT, "127.0.0.1", () => console.log(`serving ${WWW} on http://127.0.0.1:${PORT}/`));
