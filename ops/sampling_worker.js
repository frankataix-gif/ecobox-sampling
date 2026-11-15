/**
 * 取样 App 的独立托管 Worker：只做一件事 —— 从 R2 的 sampling/ 前缀读文件发出去。
 *
 * 与工作台（ecobox-ops）彻底隔离：工作台每次部署都会整版替换自己的脚本，
 * 取样路由如果寄生在它里面就会被抹掉（2026-11-15 就这么黑屏过一次）。
 * 这里通过更具体的 route（ops.ecoboxmine.com/sampling/*）挂在同一个域名下，
 * 用户看到的地��和 IndexedDB 都不变。
 */
import { handleApi } from "./sampling_api.js";

const PREFIX = "sampling/";
const DEFAULT_FILE = "sampling_helper.html";

const TYPES = {
  html: "text/html; charset=utf-8",
  js: "application/javascript; charset=utf-8",
  json: "application/json; charset=utf-8",
  txt: "text/plain; charset=utf-8",
  css: "text/css; charset=utf-8",
  png: "image/png",
  jpg: "image/jpeg",
  jpeg: "image/jpeg",
  webp: "image/webp",
  svg: "image/svg+xml",
  ico: "image/x-icon",
  webmanifest: "application/manifest+json",
  geojson: "application/geo+json",
  woff2: "font/woff2",
};

function plain(text, status, headers) {
  const h = new Headers({ "content-type": "text/plain; charset=utf-8", "cache-control": "no-store" });
  for (const [k, v] of Object.entries(headers || {})) h.set(k, v);
  return new Response(text, { status, headers: h });
}

async function readObject(env, rel) {
  try {
    return await env.PHOTOS.get(PREFIX + rel);
  } catch (e) {
    return null;
  }
}

export default {
  async fetch(req, env) {
    const url = new URL(req.url);

    // 上行接口：与工作台共用同一个 D1 / R2，但代码完全独立。
    // 挂在 /sampling/api/*（跨域时走这条）与 /api/*（sampling.ecoboxmine.com 上）两处入口。
    if (url.pathname === "/api" || url.pathname.startsWith("/api/") ||
        url.pathname === "/sampling/api" || url.pathname.startsWith("/sampling/api/")) {
      return handleApi(req, env, url);
    }

    if (req.method !== "GET" && req.method !== "HEAD") {
      return plain("method not allowed", 405, { allow: "GET, HEAD" });
    }

    const path = url.pathname;
    if (path === "/sampling") return Response.redirect(url.origin + "/sampling/", 302);
    let rel = path.startsWith("/sampling/") ? path.slice("/sampling/".length) : path.replace(/^\/+/, "");
    try {
      rel = decodeURIComponent(rel);
    } catch (e) {
      return plain("bad path", 400);
    }
    if (rel.includes("..")) return plain("bad path", 400);
    if (!rel || rel.endsWith("/")) rel = DEFAULT_FILE;

    // 探活：返回当前线上版本号，便于外部巡检
    if (rel === "_health") {
      const obj = await readObject(env, "version.txt");
      const version = obj ? (await obj.text()).trim() : "";
      return new Response(JSON.stringify({
        ok: !!obj, version, served_by: "ecobox-sampling", at: new Date().toISOString(),
      }), {
        status: obj ? 200 : 503,
        headers: {
          "content-type": "application/json; charset=utf-8",
          "cache-control": "no-store",
          "x-served-by": "ecobox-sampling",
        },
      });
    }

    const obj = await readObject(env, rel);
    if (!obj) return plain("404 " + rel, 404);

    const ext = (rel.split(".").pop() || "").toLowerCase();
    const h = new Headers();
    h.set("content-type", TYPES[ext] || "application/octet-stream");
    h.set("etag", obj.httpEtag);
    h.set("x-served-by", "ecobox-sampling");
    // 页面 / SW / 版本探针必须实时，否则「立即更新」永远拿不到新版
    h.set("cache-control", ext === "html" || ext === "js" || rel === "version.txt"
      ? "no-store" : "public, max-age=3600");
    h.set("x-content-type-options", "nosniff");
    if (ext === "html") h.set("content-security-policy", "frame-ancestors 'self'");

    if (req.headers.get("if-none-match") === obj.httpEtag) {
      return new Response(null, { status: 304, headers: h });
    }
    return new Response(req.method === "HEAD" ? null : obj.body, { headers: h });
  },
};
