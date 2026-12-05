// 閲庡鍙栨牱宸ュ叿 Service Worker
// 鍞竴鐩爣锛?*椤甸潰鏈綋涓€瀹氳鐣欏湪鏈満**锛屾柇缃戝喎鍚姩锛堝叧鎺夊啀鎵撳紑锛夊繀椤昏兘杩涖€?
// 鍋氭硶锛氬畨瑁呮椂鎶撲竴浠介〉闈㈠苟鏍￠獙鍐呭鍚庡啓杩?sampling-shell锛坅ctivate 涓嶆竻瀹冿級锛?
// 瀵艰埅璇锋眰缂撳瓨浼樺厛锛堜笉绛夌綉缁滐級锛屾柊缂撳瓨娌℃嬁鍒伴〉闈箣鍓嶇粷涓嶅垹闄ゆ棫缂撳瓨銆?
const CACHE = "sampling-v131";
const SHELL_CACHE = "sampling-shell"; // 鍙斁鏍￠獙杩囩殑椤甸潰鏈綋
const BASE = new URL(self.registration.scope).pathname; // /ecobox-sampling/
const BASE_ROOT = BASE.endsWith("/") ? BASE.slice(0, -1) : BASE;
const MAIN_PAGE = BASE + "sampling_helper.html";
const PAGES = [MAIN_PAGE, BASE + "sampling_history.html", BASE + "licences.html", BASE + "index.html", BASE + "clear.html"];
const STATIC = [BASE + "manifest.json", BASE + "icon.svg", BASE + "icon-192.png", BASE + "icon-512.png",
  BASE + "icon-maskable-512.png", BASE + "apple-touch-icon.png", BASE + "geo_1230se.jpg"];
// 鐭垮尯閰嶇疆锛氱綉缁滀紭鍏堬紝绂荤嚎鍥為€€缂撳瓨锛堟敼閰嶇疆鍒锋柊鍗崇敓鏁堬紝涓嶅繀绛夋柊鐗堟湰锛?
const CONFIG = [BASE + "areas.json", BASE + "licences.json", BASE + "records.json"];
const SHELL_MARKS = ['id="pg-form"', 'id="pg-list"', 'id="list_stat"'];
const abs = (p) => new URL(p, self.location.origin).href;

async function tryCache(c, f) {
  try {
    const r = await fetch(new Request(abs(f), { cache: "no-store" }));
    if (r.ok) await c.put(abs(f), r);
    return true;
  } catch (e) {
    return false; // 鍗曚釜鏂囦欢澶辫触涓嶉樆濉炲畨瑁?
  }
}

const looksLikeShell = (t) => !!t && SHELL_MARKS.every((m) => t.includes(m));

async function fetchShell() {
  for (let i = 0; i < 3; i++) {
    try {
      const r = await fetch(abs(MAIN_PAGE) + "?_sw=" + Date.now(), { cache: "no-store" });
      if (r.ok) {
        const t = await r.text();
        // 鍙鑷繁鐨勯〉闈細鐑偣鐧诲綍椤?/ 杩愯惀鍟嗗姭鎸侀〉涓嶈兘鍐欒繘缂撳瓨
        if (looksLikeShell(t)) return t;
      }
    } catch (e) { /* 绂荤嚎/鎶栧姩 鈫?閲嶈瘯 */ }
    await new Promise((s) => setTimeout(s, 600 * (i + 1)));
  }
  return null;
}

async function putShell(c, text) {
  const mk = () => new Response(text, {
    status: 200,
    headers: {
      "Content-Type": "text/html; charset=utf-8",
      "X-Cached-At": String(Date.now()),
    },
  });
  // 涓婚〉闈?+ 瑁哥洰褰曪紙/ecobox-sampling/锛夐兘瀛樹竴浠斤紝浠讳綍鍏ュ彛閮借兘鎵撳紑
  for (const key of [MAIN_PAGE, BASE]) await c.put(abs(key), mk());
}

self.addEventListener("install", (e) => {
  e.waitUntil((async () => {
    const c = await caches.open(CACHE);
    for (const f of PAGES) await tryCache(c, f);
    const t = await fetchShell();
    if (!t) throw new Error("shell-cache-failed"); // 椤甸潰娌℃姄鍒板氨鍒縺娲伙紝鏃х紦瀛樼户缁《鐫€
    await putShell(c, t);
    await putShell(await caches.open(SHELL_CACHE), t);
    Promise.all(STATIC.concat(CONFIG).map((f) => tryCache(c, f))); // 澶ф枃浠跺悗鍙拌ˉ
    await self.skipWaiting();
  })());
});

self.addEventListener("message", (e) => {
  const d = e.data;
  if (d === "SKIP_WAITING") self.skipWaiting();
  if (d === "CACHE_ALL") {
    e.waitUntil((async () => {
      const c = await caches.open(CACHE);
      for (const f of PAGES) await tryCache(c, f);
      const t = await fetchShell();
      if (t) {
        await putShell(c, t);
        await putShell(await caches.open(SHELL_CACHE), t);
      }
      await Promise.all(STATIC.concat(CONFIG).map((f) => tryCache(c, f)));
      const hit = await caches.match(abs(MAIN_PAGE), { ignoreSearch: true });
      const size = hit ? (await hit.clone().text()).length : 0;
      if (e.source && e.source.postMessage) e.source.postMessage({ type: "CACHE_ALL_DONE", ok: size > 20000, bytes: size });
    })());
  }
});

self.addEventListener("activate", (e) => {
  e.waitUntil((async () => {
    const ks = await caches.keys();
    // 鍙竻鏈簲鐢ㄧ殑鏃х増鏈紦瀛橈紱sampling-shell 鐣欑潃锛堥偅鏄绾夸繚鍛界殑閭ｄ唤锛?
    await Promise.all(ks.filter((k) => /^sampling-v\d+$/.test(k) && k !== CACHE).map((k) => caches.delete(k)));
    await self.clients.claim();
  })());
});

async function readCachedShell() {
  // 鍏堢敤褰撳墠鐗堟湰缂撳瓨锛堟渶鏂帮級锛屽啀鐢?sampling-shell 鍏滃簳锛堜繚鍛斤級
  for (const name of [CACHE, SHELL_CACHE]) {
    try {
      const c = await caches.open(name);
      const hit = (await c.match(abs(MAIN_PAGE), { ignoreSearch: true })) ||
                  (await c.match(abs(BASE), { ignoreSearch: true }));
      if (hit) return hit;
    } catch (e) { /* 缂撳瓨琚竻 鈫?璇曚笅涓€涓?*/ }
  }
  return null;
}

let refreshing = false, lastRefresh = 0;
const verOf = (t) => ((t || "").match(/const APP_VER="([^"]+)"/) || [])[1] || "";
async function refreshShell() {
  const t = await fetchShell();
  if (!t) return;
  const old = await readCachedShell().catch(() => null);
  const oldText = old ? await old.clone().text().catch(() => "") : "";
  await putShell(await caches.open(CACHE), t);
  await putShell(await caches.open(SHELL_CACHE), t);
  // 绗簩閬撲繚闄╋細SW 鑷繁鍙戠幇椤甸潰鍙樻柊浜嗗氨鍠婂墠鍙板脊鏇存柊鏉★紙version.txt 鎺㈤拡澶辨晥鏃朵篃鑳芥彁閱掞級
  const nv = verOf(t), ov = verOf(oldText);
  if (nv && nv !== ov) {
    const cs = await self.clients.matchAll({ includeUncontrolled: true });
    cs.forEach((c) => c.postMessage({ type: "NEW_VER", ver: nv }));
  }
}

const OFFLINE_HTML = `<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>绂荤嚎缂撳瓨鏈氨缁?/title>
<style>body{font-family:-apple-system,"PingFang SC",sans-serif;background:#f4f6f9;color:#1e293b;margin:0;
display:flex;align-items:center;justify-content:center;min-height:100vh;padding:24px;text-align:center}
.b{background:#fff;border-radius:14px;padding:26px 22px;max-width:340px;box-shadow:0 2px 10px rgba(0,0,0,.08)}
h1{font-size:18px;margin:0 0 10px}p{font-size:14px;color:#64748b;line-height:1.7;margin:0 0 18px}
button{border:none;border-radius:10px;padding:13px 22px;font-size:15px;background:#1668dc;color:#fff;width:100%}</style>
</head><body><div class="b"><h1>杩樻病瀛樺ソ绂荤嚎鍓湰</h1>
<p>杩欏彴鎵嬫満杩樻病鏈変笅杞藉埌椤甸潰鏈綋锛屾墍浠ョ幇鍦ㄦ柇缃戞墦涓嶅紑銆?br>璇疯繛涓婄綉缁滐紙鎵嬫満娴侀噺涔熻锛夋墦寮€涓€娆★紝绛夐〉闈㈡甯告樉绀哄悗鍋滅暀 30 绉掞紝鍐嶆柇缃戝氨涓€瀹氳兘鎵撳紑銆?/p>
<button onclick="location.reload()">閲嶆柊鍔犺浇</button></div></body></html>`;

const PAGE_OFFLINE_HTML = `<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>杩欎竴椤佃繕娌″瓨鍒版湰鏈?/title>
<style>body{font-family:-apple-system,"PingFang SC",sans-serif;background:#f4f6f9;color:#1e293b;margin:0;
display:flex;align-items:center;justify-content:center;min-height:100vh;padding:24px;text-align:center}
.b{background:#fff;border-radius:14px;padding:26px 22px;max-width:340px;box-shadow:0 2px 10px rgba(0,0,0,.08)}
h1{font-size:18px;margin:0 0 10px}p{font-size:14px;color:#64748b;line-height:1.7;margin:0 0 18px}
a{display:block;border-radius:10px;padding:13px 22px;font-size:15px;background:#1668dc;color:#fff;text-decoration:none}</style>
</head><body><div class="b"><h1>杩欎竴椤佃繕娌″瓨鍒版湰鏈?/h1>
<p>鐜板湪娌＄綉锛岃繖涓〉闈箣鍓嶄篃娌℃墦寮€杩囷紝鎵€浠ユ墦涓嶅紑銆?br>鑱旂綉鎵撳紑涓€娆′箣鍚庯紝鏂綉涔熻兘杩涙潵銆?/p>
<a href="sampling_helper.html">鍏堝洖璁板綍鏈?/a></div></body></html>`;

self.addEventListener("fetch", (e) => {
  const u = new URL(e.request.url);
  if (u.origin !== location.origin || e.request.method !== "GET") return;

  const isPage = PAGES.includes(u.pathname);
  const isStatic = STATIC.includes(u.pathname);
  const isCfg = CONFIG.includes(u.pathname);
  const isGeo = u.pathname.startsWith(BASE + "geo/") || u.pathname.startsWith(BASE + "roads_national/");
  const isNav = e.request.mode === "navigate" && (u.pathname === BASE_ROOT || u.pathname.startsWith(BASE));

  if (isGeo) {
    // 数据文件必须真是 JSON：任何一次坏响应（Worker 返回 HTML、代理插入的提示页）都不能被当数据缓存，
    // 否则之后每次解析都抛，这个设备上就永远没数据了。
    const isJson = (r) => {
      const ct = (r.headers.get("Content-Type") || "").toLowerCase();
      return r.ok && (!ct || ct.includes("json"));
    };
    const isCore = u.pathname.endsWith("/_index.json") || u.pathname.endsWith("/_major.json");
    e.respondWith((async () => {
      if (isCore) { // 只有这两个文件必须在线上取最新的；其余图幅缓存优先
        try {
          const r = await fetch(e.request);
          if (isJson(r)) {
            const copy = r.clone();
            caches.open(CACHE).then((c) => c.put(u.pathname, copy));
            return r;
          }
        } catch (err) { /* 离线 → 走缓存 */ }
        const hit = await caches.match(u.pathname);
        if (hit) return hit;
        return new Response("{}", { status: 503, headers: { "Content-Type": "application/json" } });
      }
      const hit = await caches.match(u.pathname);
      if (hit) {
        let bad = false;
        try { bad = (await hit.clone().text()).trim()[0] !== "{"; } catch (err) { bad = true; }
        if (!bad) {
          fetch(e.request).then((r) => {
            if (isJson(r)) caches.open(CACHE).then((c) => c.put(u.pathname, r.clone()));
          }).catch(() => {});
          return hit;
        }
        caches.open(CACHE).then((c) => c.delete(u.pathname)).catch(() => {});
      }
      try {
        const r = await fetch(e.request);
        if (isJson(r)) caches.open(CACHE).then((c) => c.put(u.pathname, r.clone()));
        return r;
      } catch (err) {
        return new Response("{}", { status: 503, headers: { "Content-Type": "application/json" } });
      }
    })());
    return;
  }
  if (!isPage && !isNav && !isStatic && !isCfg) return;

  // 鐭垮尯閰嶇疆锛氱綉缁滀紭鍏堬紝绂荤嚎鍥為€€缂撳瓨
  if (isCfg) {
    e.respondWith((async () => {
      try {
        const r = await fetch(e.request, { cache: "no-store" });
        if (r.ok) {
          const copy = r.clone();
          caches.open(CACHE).then((c) => c.put(u.pathname, copy));
          return r;
        }
      } catch (err) { /* 绂荤嚎 鈫?璧扮紦瀛?*/ }
      const hit = await caches.match(u.pathname);
      if (hit) return hit;
      return new Response("{}", { status: 503, headers: { "Content-Type": "application/json" } });
    })());
    return;
  }

  // 闈欐€佽祫婧愶細缂撳瓨浼樺厛锛岃仈缃戞垚鍔熼『鎵嬭ˉ缂撳瓨
  if (isStatic && !isNav) {
    e.respondWith((async () => {
      const hit = await caches.match(u.pathname);
      if (hit) return hit;
      try {
        const r = await fetch(e.request);
        if (r.ok) caches.open(CACHE).then((c) => c.put(u.pathname, r.clone()));
        return r;
      } catch (err) {
        return new Response("", { status: 404 });
      }
    })());
    return;
  }

  // 鍏跺畠鍐呴〉锛堢熆璇佽祫鏂欍€佹竻绌洪〉鈥︼級锛氬悇鑷嫭绔嬬紦瀛橈紝缃戠粶浼樺厛锛岀绾垮洖閫€鑷繁閭ｄ唤
  const isShellPath = u.pathname === MAIN_PAGE || u.pathname === BASE || u.pathname === BASE_ROOT;
  if (isPage && !isShellPath) {
    e.respondWith((async () => {
      try {
        const r = await fetch(e.request, { cache: "no-store" });
        if (r.ok) caches.open(CACHE).then((c) => c.put(abs(u.pathname), r.clone()));
        return r;
      } catch (err) { /* 绂荤嚎 鈫?璧拌繖涓€椤佃嚜宸辩殑缂撳瓨 */ }
      const hit = await caches.match(abs(u.pathname), { ignoreSearch: true });
      if (hit) return hit;
      return new Response(PAGE_OFFLINE_HTML, { status: 200, headers: { "Content-Type": "text/html; charset=utf-8" } });
    })());
    return;
  }

  // 涓婚〉闈?瑁哥洰褰?鍏跺畠瀵艰埅锛氱紦瀛樹紭鍏堬紙鏂綉绉掑紑锛夛紝鍚庡彴鎮勬倓鍒锋柊锛屽埛鏂版椂鏍￠獙鍐呭涓嶈鍔寔
  if (!refreshing && Date.now() - lastRefresh > 30000) {
    refreshing = true;
    lastRefresh = Date.now();
    e.waitUntil(refreshShell().catch(() => {}).finally(() => { refreshing = false; }));
  }
  e.respondWith((async () => {
    const hit = await readCachedShell();
    if (hit) return hit;
    try {
      const r = await fetch(e.request);
      if (r.ok) return r;
    } catch (err) { /* 娌＄綉涔熸病缂撳瓨 */ }
    return new Response(OFFLINE_HTML, { status: 200, headers: { "Content-Type": "text/html; charset=utf-8" } });
  })());
});
