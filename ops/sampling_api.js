/**
 * 野外取样的服务端接口。由 sampling_worker.js 在 /api/* 上调用。
 *
 * 设计约束（用户 2026-11 定的）：
 * - 手机端零门槛：不登录、不填身份，也能立刻开始取样；device_id 由手机自己生成。
 * - 数据落到工作台同一个 D1 / 同一个 R2，但这段代码与工作台 Worker 完全隔离，
 *   工作台怎么部署都影响不到这里。
 * - GPS / 采样时间不可修改；只能追加备注、化验结果、照片。
 */
const SAMPLE_FIELDS_IMMUTABLE = ["latitude", "longitude", "sample_time"];

export const SCHEMA = [
  `CREATE TABLE IF NOT EXISTS samp_devices(
     device_id TEXT PRIMARY KEY,
     label TEXT,
     user_label TEXT,
     ua TEXT,
     token_hash TEXT NOT NULL,
     created_at TEXT NOT NULL,
     last_seen_at TEXT NOT NULL,
     revoked INTEGER NOT NULL DEFAULT 0)`,
  `CREATE TABLE IF NOT EXISTS samp_samples(
     sample_id TEXT PRIMARY KEY,
     device_id TEXT NOT NULL,
     payload TEXT NOT NULL,
     recorded_at TEXT,
     lat REAL, lon REAL, alt REAL, acc REAL,
     kind TEXT, sample_type TEXT,
     area_id TEXT, area_name TEXT,
     description TEXT, remark TEXT, recorder TEXT,
     rev INTEGER NOT NULL DEFAULT 1,
     status TEXT NOT NULL DEFAULT 'synced',
     deleted_at TEXT,
     created_at TEXT NOT NULL,
     updated_at TEXT NOT NULL,
     server_updated_at TEXT NOT NULL)`,
  `CREATE INDEX IF NOT EXISTS samp_samples_device ON samp_samples(device_id, created_at)`,
  `CREATE INDEX IF NOT EXISTS samp_samples_time ON samp_samples(recorded_at)`,
  `CREATE TABLE IF NOT EXISTS samp_photos(
     sample_id TEXT NOT NULL,
     idx INTEGER NOT NULL,
     key TEXT NOT NULL,
     url TEXT,
     size INTEGER,
     sha TEXT,
     name TEXT,
     kind TEXT,
     uploaded_at TEXT NOT NULL,
     PRIMARY KEY(sample_id, idx))`,
  `CREATE TABLE IF NOT EXISTS samp_trips(
     trip_id TEXT PRIMARY KEY,
     device_id TEXT,
     started_at TEXT,
     ended_at TEXT,
     payload TEXT,
     rev INTEGER NOT NULL DEFAULT 1,
     created_at TEXT NOT NULL,
     updated_at TEXT NOT NULL)`,
  `CREATE TABLE IF NOT EXISTS samp_trip_points(
     trip_id TEXT NOT NULL,
     seq INTEGER NOT NULL,
     lat REAL, lon REAL, alt REAL, acc REAL,
     ts TEXT,
     src TEXT NOT NULL DEFAULT 'app',
     PRIMARY KEY(trip_id, seq))`,
  `CREATE TABLE IF NOT EXISTS samp_revisions(
     id INTEGER PRIMARY KEY AUTOINCREMENT,
     sample_id TEXT,
     device_id TEXT,
     rev INTEGER,
     changed TEXT,
     at TEXT NOT NULL)`,
  `CREATE TABLE IF NOT EXISTS samp_geo_packs(
     pack_id TEXT PRIMARY KEY,
     area TEXT,
     title TEXT,
     version TEXT,
     size INTEGER,
     manifest_key TEXT,
     updated_at TEXT NOT NULL)`,
  `CREATE TABLE IF NOT EXISTS samp_geo_catalog(
     sheet_id TEXT PRIMARY KEY,
     pack_id TEXT,
     title TEXT,
     kind TEXT,
     scale TEXT,
     bbox TEXT,
     raster_key TEXT,
     units_key TEXT,
     version TEXT,
     size INTEGER,
     sha TEXT,
     published INTEGER NOT NULL DEFAULT 1,
     updated_at TEXT NOT NULL)`,
  `CREATE TABLE IF NOT EXISTS samp_migrations(
     id TEXT PRIMARY KEY,
     applied_at TEXT NOT NULL)`,
];

async function sha256hex(text) {
  const buf = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return [...new Uint8Array(buf)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

function json(body, status = 200, headers) {
  return new Response(JSON.stringify(body), {
    status,
    headers: Object.assign({
      "content-type": "application/json; charset=utf-8",
      "cache-control": "no-store",
    }, headers || {}),
  });
}

function nowIso() {
  return new Date().toISOString();
}

let schemaReady = false;

export async function ensureSchema(env) {
  if (schemaReady) return;
  await env.DB.batch(SCHEMA.map((sql) => env.DB.prepare(sql)));
  schemaReady = true;
}

function newToken() {
  const b = new Uint8Array(32);
  crypto.getRandomValues(b);
  return [...b].map((x) => x.toString(16).padStart(2, "0")).join("");
}

async function authDevice(req, env) {
  const h = req.headers.get("authorization") || "";
  const token = (h.toLowerCase().startsWith("bearer ") ? h.slice(7) : "") ||
    req.headers.get("x-app-token") || "";
  if (!token) return null;
  const hash = await sha256hex(token);
  const row = await env.DB.prepare(
    "SELECT device_id, label, user_label, revoked FROM samp_devices WHERE token_hash=?").bind(hash).first();
  if (!row || row.revoked) return null;
  return row;
}

function pickImmutable(s) {
  return {
    lat: Number.isFinite(+s.latitude) ? +s.latitude : null,
    lon: Number.isFinite(+s.longitude) ? +s.longitude : null,
    recorded_at: s.sample_time || null,
  };
}

async function upsertSample(env, deviceId, s) {
  const id = String(s.sample_id || "").trim();
  if (!id) return { ok: false, error: "sample_id_required" };
  if (s.latitude == null || s.longitude == null) return { ok: false, error: "gps_required", sample_id: id };

  const imm = pickImmutable(s);
  const photos = Array.isArray(s.photos) ? s.photos.filter((p) => p && p.key) : [];
  const existing = await env.DB.prepare("SELECT * FROM samp_samples WHERE sample_id=?").bind(id).first();
  const at = nowIso();

  if (existing) {
    // 坐标与采样时间一旦落库就不可改：现场可能按错，但事后改坐标等于伪造数据。
    const moved = existing.lat != null && (
      Math.abs(existing.lat - imm.lat) > 1e-7 || Math.abs(existing.lon - imm.lon) > 1e-7);
    if (moved) return { ok: false, error: "immutable_gps", sample_id: id, rev: existing.rev };
    if (existing.recorded_at && imm.recorded_at && existing.recorded_at !== imm.recorded_at) {
      return { ok: false, error: "immutable_time", sample_id: id, rev: existing.rev };
    }
  }

  const payload = JSON.stringify({ ...s, photos });
  await env.DB.prepare(
    `INSERT INTO samp_samples(sample_id, device_id, payload, recorded_at, lat, lon, alt, acc,
        kind, sample_type, area_id, area_name, description, remark, recorder,
        rev, status, created_at, updated_at, server_updated_at)
     VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1,'synced',?,?,?)
     ON CONFLICT(sample_id) DO UPDATE SET
        payload=excluded.payload, alt=excluded.alt, acc=excluded.acc,
        description=excluded.description, remark=excluded.remark,
        area_id=excluded.area_id, area_name=excluded.area_name,
        rev=samp_samples.rev+1, updated_at=excluded.updated_at,
        server_updated_at=excluded.server_updated_at`
  ).bind(id, deviceId, payload, imm.recorded_at, imm.lat, imm.lon,
    s.altitude ?? null, s.gps_accuracy ?? null,
    s.kind || "sample", s.sample_type || "",
    s.area_id || "", s.area_name || "",
    s.description || "", s.remark || "", s.recorder || "",
    existing ? existing.created_at : (s.created_at || at), at, at).run();

  for (const p of photos) {
    const idx = Number.isFinite(+p.idx) ? +p.idx : 0;
    await env.DB.prepare(
      `INSERT INTO samp_photos(sample_id, idx, key, url, size, sha, name, kind, uploaded_at)
       VALUES(?,?,?,?,?,?,?,?,?)
       ON CONFLICT(sample_id, idx) DO UPDATE SET
         key=excluded.key, url=excluded.url, size=excluded.size, sha=excluded.sha,
         name=excluded.name, kind=excluded.kind, uploaded_at=excluded.uploaded_at`
    ).bind(id, idx, p.key, p.url || "", p.size || null, p.sha || null,
      p.name || "", p.kind || "", at).run();
  }

  const rev = existing ? existing.rev + 1 : 1;
  await env.DB.prepare(
    "INSERT INTO samp_revisions(sample_id, device_id, rev, changed, at) VALUES(?,?,?,?,?)"
  ).bind(id, deviceId, rev, existing ? "update" : "create", at).run();

  return { ok: true, sample_id: id, rev, status: "synced" };
}

async function upsertTrip(env, deviceId, t) {
  const id = String(t.trip_id || "").trim();
  if (!id) return { ok: false, error: "trip_id_required" };
  const at = nowIso();
  const pts = Array.isArray(t.points) ? t.points : [];
  await env.DB.prepare(
    `INSERT INTO samp_trips(trip_id, device_id, started_at, ended_at, payload, rev, created_at, updated_at)
     VALUES(?,?,?,?,?,1,?,?)
     ON CONFLICT(trip_id) DO UPDATE SET
       ended_at=excluded.ended_at, payload=excluded.payload,
       rev=samp_trips.rev+1, updated_at=excluded.updated_at`
  ).bind(id, deviceId, t.started_at || null, t.ended_at || null,
    JSON.stringify({ ...t, points: undefined, n_points: pts.length }), at, at).run();

  if (pts.length) {
    const stmt = env.DB.prepare(
      `INSERT INTO samp_trip_points(trip_id, seq, lat, lon, alt, acc, ts, src)
       VALUES(?,?,?,?,?,?,?,?)
       ON CONFLICT(trip_id, seq) DO UPDATE SET
         lat=excluded.lat, lon=excluded.lon, alt=excluded.alt, acc=excluded.acc,
         ts=excluded.ts, src=excluded.src`);
    await env.DB.batch(pts.map((p, i) => stmt.bind(
      id, Number.isFinite(+p.seq) ? +p.seq : i, +p.lat, +p.lon,
      p.alt ?? null, p.acc ?? null, p.ts || null, p.src || "app")));
  }
  return { ok: true, trip_id: id, n_points: pts.length };
}

async function handleRegister(req, env) {
  const body = await req.json().catch(() => null);
  if (!body || !body.device_id) return json({ ok: false, error: "device_id_required" }, 400);
  const id = String(body.device_id).slice(0, 64);
  const at = nowIso();
  const row = await env.DB.prepare("SELECT device_id FROM samp_devices WHERE device_id=?").bind(id).first();
  if (row) return json({ ok: false, error: "device_exists" }, 409);
  const token = newToken();
  await env.DB.prepare(
    `INSERT INTO samp_devices(device_id, label, ua, token_hash, created_at, last_seen_at)
     VALUES(?,?,?,?,?,?)`
  ).bind(id, (body.label || "").slice(0, 80), (req.headers.get("user-agent") || "").slice(0, 200),
    await sha256hex(token), at, at).run();
  return json({ ok: true, device_id: id, token, server_time: at });
}

async function handleSync(req, env, device) {
  const body = await req.json().catch(() => null);
  if (!body) return json({ ok: false, error: "bad_json" }, 400);
  const samples = Array.isArray(body.samples) ? body.samples.slice(0, 200) : [];
  const trips = Array.isArray(body.trips) ? body.trips.slice(0, 20) : [];
  const results = [];
  for (const s of samples) {
    try {
      results.push(await upsertSample(env, device.device_id, s));
    } catch (e) {
      results.push({ ok: false, sample_id: s && s.sample_id, error: String(e && e.message || e).slice(0, 200) });
    }
  }
  const tripResults = [];
  for (const t of trips) {
    try {
      tripResults.push(await upsertTrip(env, device.device_id, t));
    } catch (e) {
      tripResults.push({ ok: false, trip_id: t && t.trip_id, error: String(e && e.message || e).slice(0, 200) });
    }
  }
  await env.DB.prepare("UPDATE samp_devices SET last_seen_at=? WHERE device_id=?")
    .bind(nowIso(), device.device_id).run();
  return json({ ok: true, samples: results, trips: tripResults, server_time: nowIso() });
}

async function handlePhoto(req, env, device, sid, idx) {
  const buf = await req.arrayBuffer();
  if (!buf.byteLength) return json({ ok: false, error: "empty_body" }, 400);
  if (buf.byteLength > 12 * 1024 * 1024) return json({ ok: false, error: "too_large" }, 413);
  const key = `sampling/photos/${sid}/${String(idx).padStart(2, "0")}.jpg`;
  await env.PHOTOS.put(key, buf, {
    httpMetadata: { contentType: req.headers.get("content-type") || "image/jpeg" },
  });
  const at = nowIso();
  await env.DB.prepare(
    `INSERT INTO samp_photos(sample_id, idx, key, url, size, name, kind, uploaded_at)
     VALUES(?,?,?,?,?,?,?,?)
     ON CONFLICT(sample_id, idx) DO UPDATE SET
       key=excluded.key, size=excluded.size, name=excluded.name, kind=excluded.kind,
       uploaded_at=excluded.uploaded_at`
  ).bind(sid, idx, key, "", buf.byteLength,
    (req.headers.get("x-photo-name") || "").slice(0, 120),
    (req.headers.get("x-photo-kind") || "").slice(0, 40), at).run();
  return json({ ok: true, sample_id: sid, idx, key, size: buf.byteLength, photo_url: "/" + key });
}

async function handleStatus(env, url) {
  const since = url.searchParams.get("since") || "";
  const rows = await env.DB.prepare(
    `SELECT sample_id, rev, server_updated_at, status FROM samp_samples
     WHERE server_updated_at > ? ORDER BY server_updated_at DESC LIMIT 500`).bind(since).all();
  return json({ ok: true, items: rows.results || [], server_time: nowIso() });
}

/* 下行：since 之后的记录（含照片地址）。<img> 带不上 Authorization，照片单独走公开 GET。 */
async function handlePull(env, url) {
  const since = url.searchParams.get("since") || "";
  const base = url.pathname.startsWith("/sampling/api") ? "/sampling/api" : "/api";
  const limit = Math.max(1, Math.min(200, +(url.searchParams.get("limit") || 100)));
  const rows = await env.DB.prepare(
    `SELECT sample_id, device_id, payload, rev, status, server_updated_at, deleted_at
     FROM samp_samples WHERE server_updated_at > ? ORDER BY server_updated_at ASC LIMIT ?`
  ).bind(since, limit).all();
  const list = rows.results || [];
  // 照片一次批量取回：一条一条查是 N+1，200 条要跑 30 秒以上，手机上等于同步卡住
  const bySid = new Map();
  const ids = list.map((r) => r.sample_id);
  for (let i = 0; i < ids.length; i += 90) { // D1 单条语句最多 100 个绑定参数
    const chunk = ids.slice(i, i + 90);
    const ph = await env.DB.prepare(
      `SELECT sample_id, idx, key, size, name, kind FROM samp_photos
       WHERE sample_id IN (${chunk.map(() => "?").join(",")}) ORDER BY sample_id, idx`
    ).bind(...chunk).all();
    for (const p of ph.results || []) {
      if (!bySid.has(p.sample_id)) bySid.set(p.sample_id, []);
      bySid.get(p.sample_id).push(p);
    }
  }
  const items = [];
  for (const r of list) {
    let payload = {};
    try { payload = JSON.parse(r.payload || "{}"); } catch (e) {}
    items.push({
      ...payload,
      sample_id: r.sample_id,
      rev: r.rev,
      deleted: !!r.deleted_at,
      device_id: r.device_id,
      server_updated_at: r.server_updated_at,
      photos: (bySid.get(r.sample_id) || []).map((p) => ({
        idx: p.idx, key: p.key, size: p.size, name: p.name, kind: p.kind,
        url: base + "/photo/" + encodeURIComponent(r.sample_id) + "/" + p.idx,
      })),
    });
  }
  return json({ ok: true, items, count: items.length, server_time: nowIso() });
}

/* 公开：某个样品已经传了哪些照片。记录表 / 取样 App 靠它发现新照片（照片本身本来就公开）。 */
async function handlePhotoList(env, url, sid) {
  const base = url.pathname.startsWith("/sampling/api") ? "/sampling/api" : "/api";
  const rows = await env.DB.prepare(
    `SELECT idx, size, name, kind, uploaded_at FROM samp_photos WHERE sample_id=? ORDER BY idx LIMIT 60`
  ).bind(sid).all();
  return json({
    ok: true,
    sample_id: sid,
    photos: (rows.results || []).map((p) => ({
      idx: p.idx, size: p.size, name: p.name, kind: p.kind, uploaded_at: p.uploaded_at,
      url: base + "/photo/" + encodeURIComponent(sid) + "/" + p.idx,
    })),
  });
}

async function handlePhotoGet(env, sid, idx) {
  const row = await env.DB.prepare(
    "SELECT key FROM samp_photos WHERE sample_id=? AND idx=?").bind(sid, idx).first();
  if (!row || !row.key) return new Response("not found", { status: 404 });
  const obj = await env.PHOTOS.get(row.key);
  if (!obj) return new Response("not found", { status: 404 });
  return new Response(obj.body, {
    headers: {
      "Content-Type": (obj.httpMetadata && obj.httpMetadata.contentType) || "image/jpeg",
      "Cache-Control": "public, max-age=31536000, immutable",
    },
  });
}

async function handleDelete(env, device, sid) {
  const row = await env.DB.prepare(
    "SELECT sample_id, device_id FROM samp_samples WHERE sample_id=?").bind(sid).first();
  if (!row) return json({ ok: false, error: "not_found" }, 404);
  if (row.device_id !== device.device_id) return json({ ok: false, error: "not_owner" }, 403);
  const at = nowIso();
  await env.DB.prepare(
    "UPDATE samp_samples SET deleted_at=?, status='deleted', server_updated_at=? WHERE sample_id=?"
  ).bind(at, at, sid).run();
  await env.DB.prepare(
    "INSERT INTO samp_revisions(sample_id, device_id, rev, changed, at) VALUES(?,?,?,?,?)"
  ).bind(sid, device.device_id, 0, "delete", at).run();
  return json({ ok: true, sample_id: sid, deleted: true });
}

export async function handleApi(req, env, url) {
  const path = url.pathname
    .replace(/^\/sampling\/api\/?/, "")
    .replace(/^\/api\/?/, "");
  const method = req.method;

  if (path === "health" || path === "ping") {
    let counts = {};
    try {
      await ensureSchema(env);
      const q = async (sql) => (await env.DB.prepare(sql).first()) || {};
      counts = {
        samples: (await q("SELECT COUNT(*) AS n FROM samp_samples")).n,
        photos: (await q("SELECT COUNT(*) AS n FROM samp_photos")).n,
        trips: (await q("SELECT COUNT(*) AS n FROM samp_trips")).n,
        devices: (await q("SELECT COUNT(*) AS n FROM samp_devices")).n,
      };
    } catch (e) {
      return json({ ok: false, error: String(e && e.message || e).slice(0, 200) }, 500);
    }
    return json({ ok: true, service: "ecobox-sampling-api", version: 1, db: "workbench", counts, server_time: nowIso() });
  }

  try {
    await ensureSchema(env);
  } catch (e) {
    return json({ ok: false, error: "schema_failed", detail: String(e && e.message || e).slice(0, 200) }, 500);
  }

  if (path === "device" && method === "POST") return handleRegister(req, env);

  const photoGet = path.match(/^photo\/([^/]+)\/(\d+)$/);
  if (photoGet && method === "GET") return handlePhotoGet(env, decodeURIComponent(photoGet[1]), +photoGet[2]);

  const photoList = path.match(/^photos\/([^/]+)$/);
  if (photoList && method === "GET") return handlePhotoList(env, url, decodeURIComponent(photoList[1]));

  const device = await authDevice(req, env);
  if (!device) return json({ ok: false, error: "unauthorized" }, 401);

  if (path === "sync" && method === "POST") return handleSync(req, env, device);
  if (path === "status" && method === "GET") return handleStatus(env, url);
  if (path === "samples" && method === "GET") return handlePull(env, url);

  if (path === "device/label" && method === "POST") {
    const body = await req.json().catch(() => ({}));
    const label = String(body.label || "").slice(0, 40);
    await env.DB.prepare("UPDATE samp_devices SET label=? WHERE device_id=?")
      .bind(label, device.device_id).run();
    return json({ ok: true, device_id: device.device_id, label });
  }

  const m = path.match(/^photo\/([^/]+)\/(\d+)$/);
  if (m && method === "PUT") return handlePhoto(req, env, device, m[1], +m[2]);

  const ms = path.match(/^sample\/([^/]+)$/);
  if (ms && method === "DELETE") return handleDelete(env, device, decodeURIComponent(ms[1]));

  return json({ ok: false, error: "not_found", path }, 404);
}
