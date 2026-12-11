// Monetary amounts and fees use the declared settlement currency.
// Funding is signed: a credit is positive. Quantity is base units for linear trades.
export const extras = [
  "notional",
  "margin",
  "leverage",
  "openFee",
  "closeFee",
  "funding",
  "actual",
];
const strings = [
  "asset",
  "market",
  "venue",
  "contract",
  "side",
  "currency",
  "entryAt",
  "exitAt",
  "strategy",
  "entryReason",
  "exitReason",
  "comment",
];
export function normalize(raw, now = Date.now()) {
  const t = {};
  if (!raw || typeof raw !== "object") throw Error("Некорректная запись");
  for (const k of strings) {
    if (raw[k] != null && typeof raw[k] !== "string")
      throw Error("Проверьте текстовые поля");
    t[k] = (raw[k] ?? "").trim();
    if (t[k].length > 1000) throw Error("Слишком длинное поле");
  }
  t.asset = t.asset.toUpperCase();
  t.currency = t.currency.toUpperCase();
  if (
    ![t.asset, t.currency].every((x) => /^[A-Z0-9]{1,14}$/.test(x)) ||
    !["Криптовалюта", "Золото"].includes(t.market) ||
    !["LONG", "SHORT"].includes(t.side) ||
    !["linear", "spot", "inverse", "other"].includes(t.contract) ||
    !t.venue
  )
    throw Error("Проверьте инструмент, площадку и тип контракта");
  const times = [t.entryAt, t.exitAt].map((stamp) => {
    const match = /^(\d{4})-(\d{2})-(\d{2})T(?:[01]\d|2[0-3]):[0-5]\d(?::[0-5]\d(?:\.\d{1,3})?)?(?:Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)$/.exec(stamp);
    if (!match) return NaN;
    const [,year,month,day] = match.map(Number);
    const validDay = new Date(Date.UTC(year,month-1,day)).toISOString().slice(0,10);
    return validDay === stamp.slice(0,10) ? Date.parse(stamp) : NaN;
  });
  if (!times.every(Number.isFinite) || times[0] > times[1] || times[1] > now)
    throw Error("Проверьте даты завершённой сделки");
  [t.entryAt, t.exitAt] = times.map((x) => new Date(x).toISOString());
  for (const k of ["entry", "exit", "qty", ...extras]) {
    const v = raw[k];
    if (v == null || v === "") {
      if (!extras.includes(k)) throw Error("Укажите обе цены и количество");
      t[k] = null;
      continue;
    }
    if (
      !["number", "string"].includes(typeof v) ||
      !/^[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?$/i.test(String(v)) ||
      !Number.isFinite(Number(v)) ||
      Math.abs(Number(v)) > 1e15
    )
      throw Error("Проверьте числовые поля");
    t[k] = Number(v);
    if (
      (["entry", "exit", "qty", "notional", "margin", "leverage"].includes(k) &&
        t[k] <= 0) ||
      (["openFee", "closeFee"].includes(k) && t[k] < 0)
    )
      throw Error("Недопустимый знак суммы");
  }
  return t;
}
export function result(t) {
  const gross = ["linear", "spot"].includes(t.contract)
    ? (t.exit - t.entry) * t.qty * (t.side === "LONG" ? 1 : -1)
    : null;
  const known = [t.openFee, t.closeFee, t.funding].every(Number.isFinite);
  return {
    gross,
    net:
      t.actual ??
      (gross !== null && known
        ? gross - t.openFee - t.closeFee + t.funding
        : null),
  };
}
export function statistics(rows) {
  const groups = {};
  for (const t of rows.toSorted((a, b) => a.exitAt.localeCompare(b.exitAt))) {
    const s = (groups[t.currency] ??= {
      count: 0,
      known: 0,
      net: 0,
      gains: 0,
      losses: 0,
      wins: 0,
      losers: 0,
      fees: 0,
      feeCount: 0,
      funding: 0,
      fundingCount: 0,
      grossCount: 0,
      grossGains: 0,
      grossLosses: 0,
      peak: 0,
      dd: 0,
      curve: [],
      byAsset: {},
      byStrategy: {},
      bySide: {},
      byHour: {},
      duration: 0,
      winStreak: 0,
      lossStreak: 0,
      run: 0,
    });
    s.count++;
    s.duration += (Date.parse(t.exitAt) - Date.parse(t.entryAt)) / 3600000;
    s.fees += (t.openFee ?? 0) + (t.closeFee ?? 0);
    s.funding += t.funding ?? 0;
    s.feeCount += Number(t.openFee != null) + Number(t.closeFee != null);
    s.fundingCount += Number(t.funding != null);
    const { net, gross } = result(t);
    if (gross != null) {
      s.grossCount++;
      s.grossGains += Math.max(0, gross);
      s.grossLosses += Math.min(0, gross);
    }
    if (net === null) {
      s.run = 0;
      continue;
    }
    s.known++;
    s.net += net;
    s.gains += Math.max(net, 0);
    s.losses += Math.min(net, 0);
    s.wins += Number(net > 0);
    s.losers += Number(net < 0);
    s.peak = Math.max(s.peak, s.net);
    s.dd = Math.max(s.dd, s.peak - s.net);
    s.run =
      net > 0 ? Math.max(s.run, 0) + 1 : net < 0 ? Math.min(s.run, 0) - 1 : 0;
    s.winStreak = Math.max(s.winStreak, s.run);
    s.lossStreak = Math.max(s.lossStreak, -s.run);
    s.curve.push([t.exitAt, s.net]);
    for (const [map, key] of [
      ["byAsset", t.asset],
      ["byStrategy", t.strategy || "Не указано"],
      ["bySide", t.side],
      ["byHour", t.entryAt.slice(11, 13)],
    ]) {
      if (!Object.hasOwn(s[map], key))
        Object.defineProperty(s[map], key, {
          value: 0,
          writable: true,
          enumerable: true,
        });
      s[map][key] += net;
    }
  }
  return groups;
}

// Descriptive manual cohorts. No portfolio mutations, tuning or promotion.
export function manualCohorts(records) {
  const groups = new Map();
  for (const { trade, analysis, result } of records) {
    if (!Number.isFinite(result.net)) continue;
    const key = [
      trade.currency,
      trade.strategy || "Стратегия не указана",
      analysis.before?.regime || "Режим неизвестен",
    ].join(" · ");
    const g = groups.get(key) ?? {
      key,
      count: 0,
      net: 0,
      losses: 0,
      flipped: 0,
    };
    g.count++;
    g.net += result.net;
    g.losses += Number(result.net < 0);
    g.flipped += Number(result.gross > 0 && result.net <= 0);
    groups.set(key, g);
  }
  return [...groups.values()].sort((a, b) => b.count - a.count);
}
