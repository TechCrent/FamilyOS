// Serves a built web version on this computer the way the live site will: same security headers, and the API on the
// same address. For trying it out only. Usage: npm run web:build, then npm run web:serve
import { createReadStream, existsSync, readFileSync, statSync } from "node:fs";
import http from "node:http";
import path from "node:path";

const root = path.resolve(process.argv[2] || "dist");
const port = Number(process.argv[3] || 8082);
const api = new URL(process.argv[4] || "http://localhost:8000");
const headers = JSON.parse(readFileSync(new URL("./headers.json", import.meta.url), "utf8"));
const types = {
  ".html": "text/html; charset=utf-8", ".js": "text/javascript", ".json": "application/json", ".png": "image/png",
  ".ico": "image/x-icon", ".ttf": "font/ttf", ".css": "text/css", ".webmanifest": "application/manifest+json",
};

function toApi(req, res) {
  const options = { hostname: api.hostname, port: api.port, path: req.url, method: req.method, headers: { ...req.headers, host: api.host } };
  const up = http.request(options, (answer) => {
    res.writeHead(answer.statusCode, answer.headers);
    answer.pipe(res);
  });
  up.on("error", () => {
    if (!res.headersSent) res.writeHead(502);
    res.end();
  });
  req.pipe(up);
}

http.createServer((req, res) => {
  if (req.url.startsWith("/api/v1/")) return toApi(req, res);
  let file = path.join(root, decodeURIComponent(req.url.split("?")[0]));
  const found = file.startsWith(root + path.sep) && existsSync(file) && statSync(file).isFile();
  if (!found) file = path.join(root, "index.html");
  res.writeHead(200, { ...headers, "Content-Type": types[path.extname(file)] || "application/octet-stream", "Cache-Control": "no-store" });
  createReadStream(file).pipe(res);
}).listen(port, "127.0.0.1", () => process.stdout.write(`http://localhost:${port}\n`));
