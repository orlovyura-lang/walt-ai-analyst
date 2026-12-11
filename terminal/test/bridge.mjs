// Local test only. No real Telegram credentials or financial records.
import { createInterface } from "node:readline";
import worker from "../dist/worker.mjs";
import { env, launch } from "./db.mjs";
const e = env(),
  now = Date.now();
const panels = {
  start: 30,
  balance: 30,
  day: 0,
  week: 0,
  month: 0,
  opening: 30,
  daily: [],
  timezone: "Europe/Moscow",
  experiments: 0,
};
e.DB.prepare("INSERT INTO panel VALUES(1,?)")
  .bind(
    JSON.stringify({
      updated: new Date().toISOString(),
      views: { best: "NO TRADE" },
      terminal: panels,
    }),
  )
  .run();
globalThis.fetch = async (input) => {
  const url = new URL(input);
  if (url.pathname.endsWith("/history-candles")) {
    const step = 900000,
      t = Math.floor(now / step) * step;
    return Response.json({
      data: Array.from({ length: 80 }, (_, i) => [
        t - (80 - i) * step,
        100,
        105,
        98,
        101,
        2,
        0,
        0,
        "1",
      ]),
    });
  }
  if (url.pathname.endsWith("/tickers")) return Response.json({ data: [] });
  return new Response(null, { status: 503 });
};
for await (const line of createInterface({ input: process.stdin })) {
  const m = JSON.parse(line);
  if (m.sdk) {
    console.log(
      JSON.stringify({
        text:
          "window.Telegram={WebApp:{initData:" +
          JSON.stringify(launch(e)) +
          ",ready(){},expand(){},onEvent(){}}};",
      }),
    );
    continue;
  }
  const r = await worker.fetch(
    new Request(m.url, {
      method: m.method,
      headers: m.headers,
      body: m.body || undefined,
    }),
    e,
  );
  console.log(
    JSON.stringify({
      status: r.status,
      headers: Object.fromEntries(r.headers),
      text: await r.text(),
    }),
  );
}
