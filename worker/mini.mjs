import { normalize, result } from "../terminal/journal.mjs";
import { contextFor, quotes, universe } from "./quotes.mjs";

const enc = new TextEncoder(),
  dec = new TextDecoder();
const hex = (b) =>
  Array.from(new Uint8Array(b), (v) => v.toString(16).padStart(2, "0")).join(
    "",
  );
const bytes = (h) => Uint8Array.from(h.match(/../g), (v) => parseInt(v, 16));
const digest = async (s) =>
  hex(await crypto.subtle.digest("SHA-256", enc.encode(s)));
const random = () => hex(crypto.getRandomValues(new Uint8Array(32)));
class Problem extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}
const reject = (s, m) => {
  throw new Problem(s, m);
};
const reply = (body, status = 200) =>
  Response.json(body, {
    status,
    headers: {
      "Cache-Control": "private, no-store",
      "X-Content-Type-Options": "nosniff",
    },
  });
async function hmacKey(data) {
  return crypto.subtle.importKey(
    "raw",
    data,
    { name: "HMAC", hash: "SHA-256" },
    false,
    ["sign", "verify"],
  );
}
export async function identity(raw, env, now = Date.now()) {
  const invalid = () =>
    reject(
      401,
      "Закройте терминал и снова откройте его кнопкой в личном чате.",
    );
  if (
    typeof raw !== "string" ||
    raw.length > 8192 ||
    !env.TELEGRAM_BOT_TOKEN ||
    !env.TELEGRAM_CHAT_ID
  )
    invalid();
  const p = new URLSearchParams(raw),
    hash = p.get("hash");
  if (
    new Set(p.keys()).size !== p.size ||
    !hash ||
    !/^[a-f0-9]{64}$/.test(hash)
  )
    invalid();
  p.delete("hash");
  p.sort();
  const token = env.TELEGRAM_BOT_TOKEN.trim();
  const secret = await crypto.subtle.sign(
    "HMAC",
    await hmacKey(enc.encode("WebAppData")),
    enc.encode(token),
  );
  const ok = await crypto.subtle.verify(
    "HMAC",
    await hmacKey(secret),
    bytes(hash),
    enc.encode([...p].map(([k, v]) => k + "=" + v).join("\n")),
  );
  const age = now / 1000 - Number(p.get("auth_date"));
  if (!ok || !Number.isFinite(age) || age < 0 || age > 300) invalid();
  let user;
  try {
    user = JSON.parse(p.get("user"));
  } catch {
    invalid();
  }
  if (
    !Number.isSafeInteger(user?.id) ||
    String(user.id) !== env.TELEGRAM_CHAT_ID
  )
    invalid();
  return { launch: hash, owner: await digest("terminal-owner/" + user.id) };
}
async function body(req, limit = 16384) {
  if (!req.headers.get("Content-Type")?.startsWith("application/json"))
    reject(415, "Требуется JSON");
  const reader = req.body?.getReader();
  if (!reader) reject(400, "Пустой запрос");
  let size = 0,
    raw = "";
  const decoder = new TextDecoder();
  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    size += value.length;
    if (size > limit) {
      await reader.cancel();
      reject(413, "Запрос слишком велик");
    }
    raw += decoder.decode(value, { stream: true });
  }
  try {
    return JSON.parse(raw + decoder.decode());
  } catch {
    reject(400, "Некорректный JSON");
  }
}
async function journalKey(env) {
  if (!/^[a-f0-9]{64}$/i.test(env.JOURNAL_KEY ?? ""))
    reject(503, "Для журнала требуется отдельный ключ JOURNAL_KEY");
  return crypto.subtle.importKey(
    "raw",
    bytes(env.JOURNAL_KEY),
    "AES-GCM",
    false,
    ["encrypt", "decrypt"],
  );
}
export async function seal(env, scope, data) {
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const encrypted = await crypto.subtle.encrypt(
    { name: "AES-GCM", iv, additionalData: enc.encode(scope) },
    await journalKey(env),
    enc.encode(JSON.stringify(data)),
  );
  return (
    hex(iv) + "." + btoa(String.fromCharCode(...new Uint8Array(encrypted)))
  );
}
export async function openRecord(env, scope, data) {
  const [iv, cipher] = data.split(".");
  const plain = await crypto.subtle.decrypt(
    { name: "AES-GCM", iv: bytes(iv), additionalData: enc.encode(scope) },
    await journalKey(env),
    Uint8Array.from(atob(cipher), (c) => c.charCodeAt(0)),
  );
  return JSON.parse(dec.decode(plain));
}
const uuid = (s) =>
  typeof s === "string" &&
  /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/.test(s);
const current =
  "SELECT id,MAX(revision) AS revision,sealed,updated FROM mini_journal WHERE owner=? GROUP BY id";
const categories = [
  "signals",
  "positions",
  "strategy",
  "model",
  "news",
  "calendar",
  "sources",
  "reports",
];
async function settings(db, owner) {
  const basic = (await db
    .prepare("SELECT silent,journal_alert FROM mini_preferences WHERE owner=?")
    .bind(owner)
    .first()) ?? { silent: 0, journal_alert: 0 };
  const row = await db
    .prepare("SELECT settings FROM mini_alerts WHERE owner=?")
    .bind(owner)
    .first();
  return {
    ...basic,
    alerts: Object.assign(
      Object.fromEntries(categories.map((c) => [c, true])),
      row ? JSON.parse(row.settings) : {},
    ),
    categories,
  };
}
export async function reportSettings(env, day, zone) {
  const owner = await digest("terminal-owner/" + env.TELEGRAM_CHAT_ID),
    prefs = await settings(env.DB, owner);
  if (!day) return prefs;
  const formatter = new Intl.DateTimeFormat("sv-SE", {
    timeZone: zone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  });
  const sums = new Map();
  for (const r of (
    await env.DB.prepare(current + " HAVING sealed IS NOT NULL")
      .bind(owner)
      .all()
  ).results) {
    const { trade, result } = await openRecord(
      env,
      owner + "/" + r.id + "/" + r.revision,
      r.sealed,
    );
    if (formatter.format(new Date(trade.exitAt)) !== day) continue;
    const g = sums.get(trade.currency) ?? { count: 0, known: 0, net: 0 };
    g.count++;
    if (Number.isFinite(result.net)) {
      g.known++;
      g.net += result.net;
    }
    sums.set(trade.currency, g);
  }
  return { ...prefs, manual: Object.fromEntries(sums) };
}
export async function miniApi(req, env, notify) {
  try {
    const url = new URL(req.url),
      path = url.pathname.slice(5),
      db = env.DB;
    if (req.method !== "GET" && req.headers.get("Origin") !== url.origin)
      reject(403, "Недопустимый источник запроса");
    const now = Date.now();
    if (path === "session" && req.method === "POST") {
      const { owner, launch } = await identity(
          (await body(req)).initData,
          env,
          now,
        ),
        session = random();
      await db.batch([
        db.prepare("DELETE FROM mini_sessions WHERE expires<=?").bind(now),
        db.prepare("DELETE FROM mini_requests WHERE expires<=?").bind(now),
      ]);
      const res = await db
        .prepare(
          "INSERT OR IGNORE INTO mini_sessions(token,launch,owner,expires) VALUES(?,?,?,?)",
        )
        .bind(await digest(session), launch, owner, now + 1800000)
        .run();
      if (!res.meta.changes)
        reject(401, "Открытие уже использовано. Откройте приложение заново.");
      return reply({ session });
    }
    const token = (req.headers.get("Authorization") ?? "").replace(
      /^Bearer /,
      "",
    );
    if (!/^[0-9a-f]{64}$/.test(token))
      reject(401, "Откройте терминал в Telegram");
    const owner = await digest("terminal-owner/" + env.TELEGRAM_CHAT_ID),
      hash = await digest(token),
      minute = Math.floor(now / 60000);
    const session = await db
      .prepare(
        "UPDATE mini_sessions SET hits=CASE WHEN minute=? THEN hits+1 ELSE 1 END,minute=? WHERE token=? AND owner=? AND expires>? RETURNING hits",
      )
      .bind(minute, minute, hash, owner, now)
      .first();
    if (!session) reject(401, "Сессия истекла. Откройте приложение заново.");
    if (session.hits > 60)
      reject(429, "Слишком много запросов. Повторите через минуту.");
    if (req.method === "GET") {
      if (path === "panel") {
        const row = await db
          .prepare("SELECT body FROM panel WHERE id=1")
          .first();
        if (!row) return reply({ views: {}, updated: null });
        const { views, updated, terminal } = JSON.parse(row.body);
        if (
          !Number.isFinite(Date.parse(updated)) ||
          now - Date.parse(updated) > 1800000 ||
          Math.floor(now / 3600000) !==
            Math.floor(Date.parse(updated) / 3600000)
        ) {
          for (const k of ["active", "signals"])
            views[k] = "NO SIGNAL · требуется свежий снимок";
          views.best = "NO TRADE · требуется свежий снимок";
        }
        return reply({ views, updated, terminal });
      }
      if (path === "assets" || path === "candles") {
        try {
          return reply(
            path === "assets"
              ? await universe()
              : await quotes(
                  url.searchParams.get("asset"),
                  url.searchParams.get("frame"),
                  now,
                  url.searchParams.get("venue") ?? "OKX",
                ),
          );
        } catch {
          reject(503, "Источник не предоставил проверенных данных");
        }
      }
      if (path === "preferences") return reply(await settings(db, owner));
      if (path === "journal" || path === "backup") {
        const after = url.searchParams.get("after") ?? "";
        if (after && !uuid(after)) reject(400, "Некорректная страница");
        const sql =
          current.replace(" GROUP BY", " AND id>? GROUP BY") +
          " HAVING sealed IS NOT NULL ORDER BY id LIMIT 25";
        const rows = (await db.prepare(sql).bind(owner, after).all()).results;
        const next = rows.length === 25 ? rows.at(-1).id : null;
        if (path === "backup")
          return reply({ format: "walt-journal-1", records: rows, next });
        const records = await Promise.all(
          rows.map(async (r) => ({
            id: r.id,
            revision: r.revision,
            ...(await openRecord(
              env,
              owner + "/" + r.id + "/" + r.revision,
              r.sealed,
            )),
          })),
        );
        return reply({ records, next });
      }
      if (path === "audit" && uuid(url.searchParams.get("id")))
        return reply(
          (
            await db
              .prepare(
                "SELECT revision,updated FROM mini_journal WHERE owner=? AND id=? ORDER BY revision DESC",
              )
              .bind(owner, url.searchParams.get("id"))
              .all()
          ).results,
        );
    }
    if (req.method === "POST") {
      const nonce = req.headers.get("X-Request-ID");
      if (!uuid(nonce)) reject(400, "Требуется идентификатор запроса");
      const claimed = await db
        .prepare("INSERT OR IGNORE INTO mini_requests VALUES(?,?,?)")
        .bind(hash, nonce, now + 1800000)
        .run();
      if (!claimed.meta.changes) reject(409, "Запрос уже обработан");
      const b = await body(req, path === "restore" ? 128000 : 32000);
      if (path === "erase") {
        if (b.confirm !== "УДАЛИТЬ") reject(400, "Требуется подтверждение");
        await db.batch([
          db
            .prepare(
              "DELETE FROM mini_requests WHERE session IN (SELECT token FROM mini_sessions WHERE owner=?)",
            )
            .bind(owner),
          ...["mini_journal", "mini_alerts", "mini_preferences"].map((table) =>
            db.prepare("DELETE FROM " + table + " WHERE owner=?").bind(owner),
          ),
          db
            .prepare(
              "UPDATE mini_sessions SET token=lower(hex(randomblob(32))) WHERE owner=?",
            )
            .bind(owner),
        ]);
        return reply({ ok: true });
      }
      if (path === "preferences") {
        if (
          typeof b.silent !== "boolean" ||
          typeof b.journal_alert !== "boolean"
        )
          reject(400, "Неверные настройки");
        if (
          !b.alerts ||
          categories.some((c) => typeof b.alerts[c] !== "boolean")
        )
          reject(400, "Проверьте категории");
        await db.batch([
          db
            .prepare(
              "INSERT OR REPLACE INTO mini_preferences(owner,silent,journal_alert) VALUES(?,?,?)",
            )
            .bind(owner, +b.silent, +b.journal_alert),
          db
            .prepare("INSERT OR REPLACE INTO mini_alerts VALUES(?,?)")
            .bind(
              owner,
              JSON.stringify(
                Object.fromEntries(categories.map((c) => [c, b.alerts[c]])),
              ),
            ),
        ]);
        return reply({ ok: true });
      }
      if (!["journal", "delete", "restore"].includes(path))
        reject(404, "Неизвестный раздел");
      if (!uuid(b.id) || !Number.isSafeInteger(b.revision) || b.revision < 0)
        reject(400, "Некорректная версия записи");
      const previous = await db
        .prepare(
          "SELECT revision,sealed FROM mini_journal WHERE owner=? AND id=? ORDER BY revision DESC LIMIT 1",
        )
        .bind(owner, b.id)
        .first();
      const recovering =
        path === "restore" && previous?.sealed === null && b.revision === 0;
      if (
        !recovering &&
        ((previous?.revision ?? 0) !== b.revision || previous?.sealed === null)
      )
        reject(409, "Запись изменилась. Обновите журнал.");
      const rev = (previous?.revision ?? 0) + 1,
        scope = owner + "/" + b.id + "/";
      let record = null;
      if (path === "restore") {
        if (
          (previous && !recovering) ||
          !Number.isSafeInteger(b.sourceRevision) ||
          b.sourceRevision < 1 ||
          typeof b.sealed !== "string"
        )
          reject(400, "Некорректная копия");
        try {
          record = await openRecord(env, scope + b.sourceRevision, b.sealed);
        } catch {
          reject(400, "Копия не принадлежит этому журналу или повреждена");
        }
      } else if (path === "journal") {
        let trade;
        try {
          trade = normalize(b.trade);
        } catch (e) {
          reject(422, e.message);
        }
        const analysis = await contextFor(trade);
        const panel = await db
          .prepare(
            "SELECT json_extract(body,'$.terminal.news') AS news FROM panel WHERE id=1",
          )
          .first();
        const news = JSON.parse(panel?.news ?? "null");
        if (Array.isArray(news)) {
          for (const [key, ts] of [
            ["beforeNews", trade.entryAt],
            ["afterNews", trade.exitAt],
          ]) {
            const end = Date.parse(ts) / 1000;
            analysis[key] = news
              .filter(
                (n) =>
                  Number.isFinite(n.observed) &&
                  n.observed <= end &&
                  n.published <= n.observed &&
                  n.published > end - 86400 &&
                  (!n.assets?.length || n.assets.includes(trade.asset)),
              )
              .map((n) => ({
                source: n.source,
                title: n.title,
                link: n.link,
                published: n.published,
              }));
          }
        }
        record = { trade, result: result(trade), analysis };
      } else if (!previous) reject(404, "Запись отсутствует");
      const sealed = record ? await seal(env, scope + rev, record) : null;
      const insert = db
        .prepare("INSERT OR IGNORE INTO mini_journal VALUES(?,?,?,?,?)")
        .bind(owner, b.id, rev, sealed, now);
      const batch = [insert];
      // Erase old ciphertext only when this delete won the revision race.
      if (!record)
        batch.push(
          db
            .prepare(
              "UPDATE mini_journal SET sealed=NULL WHERE owner=? AND id=? AND revision<? AND EXISTS(SELECT 1 FROM mini_journal WHERE owner=? AND id=? AND revision=? AND sealed IS NULL)",
            )
            .bind(owner, b.id, rev, owner, b.id, rev),
        );
      const [saved] = await db.batch(batch);
      if (!saved.meta.changes)
        reject(409, "Запись уже обработана. Обновите журнал.");
      let delivered = null;
      if (record && path === "journal") {
        const pref = await db
          .prepare("SELECT * FROM mini_preferences WHERE owner=?")
          .bind(owner)
          .first();
        if (pref?.journal_alert)
          try {
            await notify(Boolean(pref.silent));
            delivered = true;
          } catch {
            delivered = false;
          }
      }
      return reply({ id: b.id, revision: rev, delivered });
    }
    reject(404, "Неизвестный раздел");
  } catch (e) {
    return reply(
      {
        error:
          e instanceof Problem
            ? e.message
            : "Сервис временно недоступен. Проверьте привязку DB и миграцию.",
      },
      e instanceof Problem ? e.status : 503,
    );
  }
}
