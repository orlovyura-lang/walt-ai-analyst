const frames = {
  "5m": ["5m", 300],
  "15m": ["15m", 900],
  "30m": ["30m", 1800],
  "1h": ["1H", 3600],
  "4h": ["4H", 14400],
  "1d": ["1Dutc", 86400],
};
async function publicData(url) {
  const r = await fetch(url, {
    redirect: "error",
    signal: AbortSignal.timeout(6000),
    cf: { cacheTtl: 45, cacheEverything: true },
  });
  if (!r.ok) throw Error("Нет ответа источника");
  return r.json();
}
export async function universe() {
  const data = await publicData(
    "https://www.okx.com/api/v5/market/tickers?instType=SWAP",
  );
  const rows = data.data
    .filter(
      (x) =>
        /^[A-Z0-9]{1,14}-USDT-SWAP$/.test(x.instId) &&
        Number(x.last) > 0 &&
        Number(x.open24h) > 0 &&
        Date.now() - Number(x.ts) < 180000 &&
        Number(x.ts) <= Date.now(),
    )
    .map((x) => ({
      asset: x.instId.split("-")[0],
      price: +x.last,
      change: +x.last / +x.open24h - 1,
      turnover: +x.volCcy24h * +x.last,
      time: +x.ts,
    }))
    .filter((x) => Number.isFinite(x.turnover) && x.turnover > 0);
  return rows.sort((a, b) => b.turnover - a.turnover).slice(0, 100);
}
export async function quotes(asset, frame, until = Date.now(), venue = "OKX") {
  if (
    !/^[A-Z0-9]{1,14}$/.test(asset) ||
    !Object.hasOwn(frames, frame) ||
    !Number.isFinite(until) ||
    until < 1262304000000 ||
    until > Date.now() + 1000
  )
    throw Error("Недопустимый интервал");
  const [bar, seconds] = frames[frame],
    step = seconds * 1000;
  let rows;
  if (venue === "OKX") {
    const p = await publicData(
      "https://www.okx.com/api/v5/market/history-candles?instId=" +
        asset +
        "-USDT-SWAP&bar=" +
        bar +
        "&after=" +
        Math.floor(until) +
        "&limit=100",
    );
    rows = p.data
      .filter((x) => x[8] === "1")
      .map((x) => x.slice(0, 6).map(Number));
  } else if (venue === "Binance") {
    const p = await publicData(
      "https://fapi.binance.com/fapi/v1/klines?symbol=" +
        asset +
        "USDT&interval=" +
        frame +
        "&endTime=" +
        Math.floor(until) +
        "&limit=100",
    );
    rows = p.map((x) => x.slice(0, 6).map(Number));
  } else throw Error("Неизвестный источник");
  rows = rows.filter((x) => x[0] + step <= until).sort((a, b) => a[0] - b[0]);
  if (
    !rows.length ||
    rows.some(
      ([ts, o, h, l, c, v], i) =>
        ![ts, o, h, l, c, v].every(Number.isFinite) ||
        !Number.isSafeInteger(ts) ||
        l <= 0 ||
        Math.min(o, c) < l ||
        Math.max(o, c) > h ||
        v < 0 ||
        (i && ts - rows[i - 1][0] !== step),
    )
  )
    throw Error("Неполные свечи");
  return {
    asset,
    frame,
    venue,
    seconds,
    rows,
    stale: until - (rows.at(-1)[0] + step) >= step,
  };
}
export function indicators(rows) {
  let fast, slow, signal, ema, atr, up, down;
  return rows.map(([time, o, h, l, c, v], i) => {
    const prev = i ? rows[i - 1][4] : c,
      move = c - prev;
    const avg = (a, b, n) =>
      a === undefined ? b : a + ((b - a) * 2) / (1 + n);
    fast = avg(fast, c, 12);
    slow = avg(slow, c, 26);
    ema = avg(ema, c, 20);
    signal = avg(signal, fast - slow, 9);
    const tr = Math.max(h - l, Math.abs(h - prev), Math.abs(l - prev));
    const wilder = (a, x) => (i <= 14 ? (a ?? 0) + x / 14 : (13 * a + x) / 14);
    if (i) {
      atr = wilder(atr, tr);
      up = wilder(up, Math.max(move, 0));
      down = wilder(down, Math.max(-move, 0));
    }
    const prior = rows.slice(Math.max(0, i - 20), i);
    return {
      time: time / 1000,
      close: c,
      ema: i >= 19 ? ema : null,
      rsi:
        i < 14
          ? null
          : down === 0
            ? up === 0
              ? 50
              : 100
            : 100 - 100 / (1 + up / down),
      macd: i >= 25 ? fast - slow : null,
      signal: i >= 33 ? signal : null,
      atr: i >= 14 ? atr : null,
      volume: v,
      support: i >= 20 ? Math.min(...prior.map((x) => x[3])) : null,
      resistance: i >= 20 ? Math.max(...prior.map((x) => x[2])) : null,
      regime:
        i < 33
          ? "Недостаточно данных"
          : Math.abs(c - ema) < atr
            ? "Боковой"
            : c > ema
              ? "Восходящий"
              : "Нисходящий",
    };
  });
}
export async function contextFor(t) {
  const report = {
    version: "manual-1",
    source: "Ручной журнал",
    created: new Date().toISOString(),
    before: null,
    after: null,
    news: null,
    openInterest: null,
    fundingRate: null,
  };
  // Only an explicitly matching USDT perpetual can use these futures candles.
  if (
    t.market !== "Криптовалюта" ||
    t.contract !== "linear" ||
    t.currency !== "USDT" ||
    !["OKX", "Binance"].includes(t.venue)
  )
    return report;
  await Promise.all(
    [
      ["before", t.entryAt],
      ["after", t.exitAt],
    ].map(async ([key, stamp]) => {
      try {
        const q = await quotes(t.asset, "1h", Date.parse(stamp), t.venue);
        if (!q.stale && q.rows.length >= 34)
          report[key] = {
            ...indicators(q.rows).at(-1),
            venue: t.venue,
            frame: "1h",
            ...(await historicalDerivatives(t, stamp)),
          };
      } catch {
        /* Missing archives are a recorded coverage gap. */
      }
    }),
  );
  report.strategyCheck = compareReason(t, report.before);
  return report;
}

export function compareReason(t, before) {
  if (!before) return "До входа недостаточно данных.";
  const label = (t.strategy ?? "").trim().toLowerCase(),
    side = t.side === "LONG" ? 1 : -1;
  let match;
  if (["trend", "trend following", "по тренду"].includes(label))
    match = side * (before.close - before.ema) > 0;
  if (["rsi reversal", "разворот rsi"].includes(label))
    match = side === 1 ? before.rsi < 30 : before.rsi > 70;
  if (["breakout", "пробой"].includes(label))
    match =
      side === 1
        ? before.close > before.resistance
        : before.close < before.support;
  return match === undefined
    ? "Для указанного названия нет формализованной проверки."
    : (match ? "Совпадает" : "Расходится") +
        " с базовым часовым условием " +
        t.strategy +
        ". Остальные условия стратегии не проверялись.";
}
async function historicalDerivatives(t, at) {
  const end = Date.parse(at),
    out = { fundingRate: null, openInterest: null };
  // Funding archive has limited retention on OKX. Never substitute the live rate.
  try {
    if (t.venue === "Binance") {
      const rows = await publicData(
        "https://fapi.binance.com/fapi/v1/fundingRate?symbol=" +
          t.asset +
          "USDT&startTime=" +
          (end - 86400000) +
          "&endTime=" +
          end +
          "&limit=10",
      );
      const p = rows
        .filter(
          (x) =>
            x.symbol === t.asset + "USDT" &&
            +x.fundingTime <= end &&
            +x.fundingTime > end - 86400000,
        )
        .at(-1);
      if (p && Number.isFinite(+p.fundingRate))
        out.fundingRate = { time: +p.fundingTime, rate: +p.fundingRate };
    } else {
      const data = await publicData(
        "https://www.okx.com/api/v5/public/funding-rate-history?instId=" +
          t.asset +
          "-USDT-SWAP&after=" +
          (end + 1) +
          "&limit=1",
      );
      const p = data.data[0];
      if (
        p?.instId === t.asset + "-USDT-SWAP" &&
        +p.fundingTime <= end &&
        +p.fundingTime > end - 86400000 &&
        p.realizedRate &&
        Number.isFinite(+p.realizedRate)
      )
        out.fundingRate = { time: +p.fundingTime, rate: +p.realizedRate };
    }
  } catch {}
  if (t.venue === "Binance" && Date.now() - end < 29 * 86400000) {
    try {
      const rows = await publicData(
        "https://fapi.binance.com/futures/data/openInterestHist?symbol=" +
          t.asset +
          "USDT&period=1h&startTime=" +
          (end - 7200000) +
          "&endTime=" +
          end +
          "&limit=3",
      );
      const p = rows
        .filter(
          (x) =>
            x.symbol === t.asset + "USDT" &&
            +x.timestamp <= end &&
            +x.timestamp > end - 7200000,
        )
        .at(-1);
      if (p && +p.sumOpenInterest > 0 && Number.isFinite(+p.sumOpenInterest))
        out.openInterest = { time: +p.timestamp, quantity: +p.sumOpenInterest };
    } catch {}
  }
  return out;
}
