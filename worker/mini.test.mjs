import test from "node:test";
import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { env, launch } from "../terminal/test/db.mjs";
import {
  identity,
  miniApi,
  openRecord,
  seal,
  reportSettings,
} from "./mini.mjs";
import { normalize, result, statistics } from "../terminal/journal.mjs";
import { quotes, contextFor, indicators } from "./quotes.mjs";
const trade = {
  asset: "XAU",
  venue: "Journal",
  market: "Золото",
  contract: "linear",
  side: "LONG",
  currency: "USD",
  entry: 50,
  exit: 60,
  qty: 2,
  entryAt: "2025-01-02T10:00:00Z",
  exitAt: "2025-01-03T10:00:00Z",
  openFee: 1,
  closeFee: 2,
  funding: -1,
};
test("Authenticate signed owner only and reject stale, duplicate or corrupted launch data", async () => {
  const e = env(),
    raw = launch(e);
  assert.ok((await identity(raw, e)).owner);
  for (const bad of [
    launch(e, 321),
    launch(e, 123, Date.now() / 1000 - 301),
    launch(e, 123, Date.now() / 1000 + 5),
    raw + "&user=x",
    raw.replace("123", "124"),
  ])
    await assert.rejects(() => identity(bad, e));
});
test("Linear, inverse, unknown costs, signed funding and settlement currency segregation", () => {
  const t = normalize(trade);
  assert.equal(result(t).net, 16);
  assert.equal(result({ ...t, side: "SHORT" }).net, -24);
  assert.equal(result({ ...t, openFee: null }).net, null);
  assert.equal(result({ ...t, contract: "inverse" }).gross, null);
  assert.equal(result({ ...t, contract: "inverse", actual: 9 }).net, 9);
  assert.equal(
    statistics([t, { ...t, currency: "USDT", side: "SHORT" }]).USDT.dd,
    24,
  );
  for (const patch of [
    { qty: 0 },
    { entry: "NaN" },
    { openFee: -2 },
    { exitAt: "2100-01-01T00:00:00Z" },
    { entryAt: "2024-01-01" },
    { entryAt: "2024-02-31T12:00:00Z" },
    { entryAt: "2025-04-04T00:00:00Z" },
  ])
    assert.throws(() => normalize({ ...t, ...patch }));
});
test("Ciphertext authenticated for record, revision and key", async () => {
  const e = env(),
    s = await seal(e, "owner/id/1", trade);
  assert.ok(!s.includes("Journal"));
  assert.deepEqual(await openRecord(e, "owner/id/1", s), trade);
  await assert.rejects(() => openRecord(e, "owner/id/2", s));
  await assert.rejects(() => openRecord(env(), "owner/id/1", s));
});
test("SQLite-backed API lifecycle, replay protection, audit, backup and restoration", async () => {
  const e = env(),
    id = randomUUID();
  let session,
    notices = 0;
  async function call(path, b, nonce = randomUUID()) {
    const headers = {
      Origin: "https://w.example",
      "Content-Type": "application/json",
      "X-Request-ID": nonce,
    };
    if (session) headers.Authorization = "Bearer " + session;
    const r = await miniApi(
      new Request("https://w.example/api/" + path, {
        method: b ? "POST" : "GET",
        headers,
        body: b ? JSON.stringify(b) : null,
      }),
      e,
      async () => {
        notices++;
      },
    );
    return { status: r.status, ...(await r.json()) };
  }
  assert.equal((await call("journal")).status, 401);
  const raw = launch(e);
  session = (await call("session", { initData: raw })).session;
  assert.ok(session);
  assert.equal((await call("session", { initData: raw })).status, 401);
  const pref = await call("preferences");
  const n = randomUUID();
  const b = { alerts: pref.alerts, silent: true, journal_alert: true };
  assert.equal((await call("preferences", b, n)).status, 200);
  assert.equal((await call("preferences", b, n)).status, 409);
  assert.equal((await call("journal", { id, revision: 0, trade })).status, 200);
  assert.equal(notices, 1);
  assert.equal((await call("journal", { id, revision: 0, trade })).status, 409);
  assert.equal(
    (
      await call("journal", {
        id,
        revision: 1,
        trade: { ...trade, actual: 17 },
      })
    ).revision,
    2,
  );
  const records = (await call("journal")).records;
  assert.equal(records[0].result.net, 17);
  assert.equal(records[0].analysis.before, null);
  const backup = (await call("backup")).records[0];
  assert.ok(backup.sealed);
  assert.equal(
    (await reportSettings(e, "2025-01-03", "Europe/Moscow")).manual.USD.net,
    17,
  );
  assert.equal((await call("delete", { id, revision: 2 })).status, 200);
  assert.equal((await call("journal")).records.length, 0);
  assert.equal(
    (
      await call("restore", {
        id,
        revision: 0,
        sourceRevision: backup.revision,
        sealed: backup.sealed,
      })
    ).status,
    200,
  );
  assert.equal((await call("journal")).records[0].result.net, 17);
  const csrf = await miniApi(
    new Request("https://w.example/api/delete", { method: "POST" }),
    e,
  );
  assert.equal(csrf.status, 403);
  e.DB.prepare("UPDATE mini_sessions SET expires=0").run();
  assert.equal((await call("journal")).status, 401);
});
test("Historical context only uses fully closed bars and rejects gaps", async (t) => {
  const end = Date.UTC(2025, 0, 20),
    hour = 3600000;
  const rows = Array.from({ length: 61 }, (_, i) => [
    end - (60 - i) * hour,
    9,
    12,
    8,
    10 + i / 100,
    4,
    0,
    0,
    "1",
  ]);
  t.mock.method(globalThis, "fetch", async () => Response.json({ data: rows }));
  const q = await quotes("BTC", "1h", end);
  assert.equal(q.rows.at(-1)[0] + hour, end);
  assert.equal(indicators(q.rows).length, 60);
  const manual = await contextFor({
    ...trade,
    market: "Криптовалюта",
    venue: "OKX",
    asset: "BTC",
    currency: "USDT",
    entryAt: new Date(end).toISOString(),
    exitAt: new Date(end).toISOString(),
  });
  assert.equal(manual.before.time * 1000, end - hour);
  rows.splice(40, 1);
  await assert.rejects(() => quotes("BTC", "1h", end));
});
test("Session budget, isolation after owner change and confirmed erasure", async () => {
  const e = env(),
    raw = launch(e),
    url = "https://w.example/api/";
  async function run(path, token, b) {
    return miniApi(
      new Request(url + path, {
        method: b ? "POST" : "GET",
        headers: {
          Origin: "https://w.example",
          "Content-Type": "application/json",
          "X-Request-ID": randomUUID(),
          Authorization: "Bearer " + token,
        },
        body: b ? JSON.stringify(b) : null,
      }),
      e,
    );
  }
  const token = (await (await run("session", "", { initData: raw })).json())
    .session;
  e.TELEGRAM_CHAT_ID = "456";
  assert.equal((await run("journal", token)).status, 401);
  e.TELEGRAM_CHAT_ID = "123";
  assert.equal((await run("erase", token, { confirm: "no" })).status, 400);
  e.DB.prepare("UPDATE mini_sessions SET minute=?,hits=60")
    .bind(Math.floor(Date.now() / 60000))
    .run();
  assert.equal((await run("panel", token)).status, 429);
  e.DB.prepare("UPDATE mini_sessions SET hits=0").run();
  await run("journal", token, { id: randomUUID(), revision: 0, trade });
  assert.equal((await run("erase", token, { confirm: "УДАЛИТЬ" })).status, 200);
  assert.equal(
    e.DB.prepare("SELECT COUNT(*) AS n FROM mini_journal").first().n,
    0,
  );
  assert.equal((await run("panel", token)).status, 401);
  assert.equal((await run("session", "", { initData: raw })).status, 401);
});
