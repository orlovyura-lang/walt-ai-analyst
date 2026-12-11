import {
  normalize,
  result,
  statistics,
  extras,
  manualCohorts,
} from "./journal.mjs";
import { indicators } from "../worker/quotes.mjs";

const $ = (s) => document.querySelector(s),
  web = window.Telegram?.WebApp,
  content = $("#content"),
  modal = $("#modal");
const sections = {
  home: "Главная",
  market: "Рынок",
  charts: "Графики",
  journal: "Мои сделки",
  positions: "Виртуальные позиции",
  signals: "Учебные сигналы",
  strategies: "Стратегии",
  research: "Исследовательский агент",
  learning: "Обучение",
  errors: "Анализ ошибок",
  news: "Новости",
  calendar: "Экономический календарь",
  stats: "Статистика",
  notifications: "Уведомления",
  settings: "Настройки",
  gold: "Золото",
  more: "Разделы",
};
let page = "home",
  panel = {},
  records = [],
  prefs = {},
  asset = "BTC",
  frame = "15m",
  venue = "OKX",
  epoch = 0,
  charts = [],
  journalError = "",
  session = sessionStorage.getItem("miniSession");
function node(tag, text, cls) {
  const n = document.createElement(tag);
  if (text != null) n.textContent = text;
  if (cls) n.className = cls;
  return n;
}
function add(parent, tag, text, cls) {
  const n = node(tag, text, cls);
  parent.append(n);
  return n;
}
function button(p, text, fn, cls) {
  const b = add(p, "button", text, cls);
  b.type = "button";
  b.onclick = async () => {
    try {
      await fn();
    } catch (e) {
      status(e.message, true);
      if ($("#dialog").open) modal.prepend(node("p", e.message, "error"));
    }
  };
  return b;
}
function card(p, title, text, cls = "") {
  const c = add(p, "article", null, "card " + cls);
  add(c, "h2", title);
  if (text != null) add(c, "p", text);
  return c;
}
function status(text, bad = false) {
  $("#status").textContent = text;
  $("#status").className = bad ? "error" : "";
}
function select(p, items, chosen, onChange) {
  const s = add(p, "select");
  for (const [v, label] of items) {
    const o = add(s, "option", label);
    o.value = v;
  }
  s.value = chosen;
  s.onchange = () => onChange(s.value);
  return s;
}
function date(t) {
  return t
    ? new Date(t).toLocaleString("ru-RU", {
        timeZone: panel.terminal?.timezone || "Europe/Moscow",
      })
    : "—";
}
const fmt = (x) =>
  Number.isFinite(x)
    ? x.toLocaleString("ru-RU", { maximumFractionDigits: 5 })
    : "—";
function metric(p, title, value, sign = false) {
  const c = add(p, "article", null, "card");
  add(c, "small", title);
  add(
    c,
    "div",
    typeof value === "number" ? fmt(value) : value,
    "value " +
      (sign && value !== 0 ? (value > 0 ? "positive" : "negative") : ""),
  );
}
async function api(path, data) {
  const r = await fetch("/api/" + path, {
    method: data ? "POST" : "GET",
    cache: "no-store",
    credentials: "omit",
    headers: {
      ...(data
        ? {
            "Content-Type": "application/json",
            "X-Request-ID": crypto.randomUUID(),
          }
        : {}),
      ...(session ? { Authorization: "Bearer " + session } : {}),
    },
    body: data ? JSON.stringify(data) : undefined,
  });
  let b;
  try {
    b = await r.json();
  } catch {
    throw Error("Сервер не вернул данные. Повторите позже.");
  }
  if (!r.ok) {
    if (r.status === 401) {
      session = null;
      sessionStorage.removeItem("miniSession");
    }
    throw Error(b.error || "Ошибка сервера");
  }
  return b;
}
async function pages(path) {
  const all = [];
  let cursor = "";
  do {
    const page = await api(path + "?after=" + cursor);
    all.push(...page.records);
    cursor = page.next;
  } while (cursor);
  return all;
}
function theme(v = localStorage.getItem("theme") || "auto") {
  document.documentElement.classList.toggle(
    "light",
    v === "light" ||
      (v === "auto" &&
        (web?.colorScheme === "light" ||
          (!web && matchMedia("(prefers-color-scheme:light)").matches))),
  );
}
async function load() {
  status("Загрузка…");
  try {
    if (!session) {
      if (!web?.initData)
        throw Error(
          "Откройте аналитический терминал кнопкой в личном чате бота.",
        );
      session = (await api("session", { initData: web.initData })).session;
      sessionStorage.setItem("miniSession", session);
    }
    panel = await api("panel");
    try {
      records = await pages("journal");
      journalError = "";
    } catch (e) {
      records = [];
      journalError = e.message;
    }
    prefs = await api("preferences");
    await show(page);
  } catch (e) {
    content.replaceChildren();
    status(e.message, true);
  }
}
function plot(p, title, points, type = "line") {
  const box = card(p, title);
  if (!points.length) {
    add(box, "small", "Пока нет наблюдений");
    return;
  }
  const holder = add(box, "div", null, "plot"),
    chart = chartAt(holder, 190);
  const line = chart.addSeries(
    type === "line"
      ? LightweightCharts.LineSeries
      : LightweightCharts.HistogramSeries,
    { color: "#6399ed", priceLineVisible: false },
  );
  line.setData(points);
  chart.timeScale().fitContent();
}
function chartAt(el, height) {
  const css = getComputedStyle(document.documentElement);
  const chart = LightweightCharts.createChart(el, {
    autoSize: true,
    height,
    layout: {
      background: { color: css.getPropertyValue("--card").trim() },
      textColor: css.getPropertyValue("--mute").trim(),
      attributionLogo: true,
    },
    grid: {
      vertLines: { color: "#77889920" },
      horzLines: { color: "#77889920" },
    },
    timeScale: { timeVisible: true },
    rightPriceScale: { borderVisible: false },
  });
  charts.push(chart);
  return chart;
}
function view(p, key, title = sections[key]) {
  card(p, title, panel.views?.[key] || "Ожидается снимок анализатора");
}
function paperCharts(p, t) {
  const daily = t.daily || [];
  let cash = t.opening,
    peak = cash;
  const balance = [],
    dd = [],
    weeks = {},
    months = {};
  for (const [time, v] of daily) {
    cash += v;
    peak = Math.max(peak, cash);
    balance.push({ time, value: cash });
    dd.push({ time, value: cash - peak });
    const d = new Date(time + "T00:00:00Z");
    d.setUTCDate(d.getUTCDate() - ((d.getUTCDay() + 6) % 7));
    const w = d.toISOString().slice(0, 10);
    weeks[w] = (weeks[w] || 0) + v;
    const m = time.slice(0, 7) + "-01";
    months[m] = (months[m] || 0) + v;
  }
  plot(p, "Виртуальный баланс по закрытиям · USDT", balance);
  if (page === "stats") {
    for (const [title, entries] of [
      ["Дневной PnL", daily],
      ["Недельный PnL", Object.entries(weeks)],
      ["Месячный PnL", Object.entries(months)],
    ])
      plot(
        p,
        title,
        entries.map(([time, value]) => ({ time, value })),
        "bars",
      );
    plot(p, "Просадка за показанный период · USDT", dd);
  }
}
function dashboard(t) {
  const hero = card(content, "Виртуальный баланс", null, "hero");
  add(hero, "b", fmt(t.balance));
  add(hero, "span", "  USDT");
  add(hero, "p", "Начальный баланс · " + fmt(t.start) + " USDT");
  const grid = add(content, "div", null, "grid");
  for (const [k, l] of [
    ["day", "Сегодня"],
    ["week", "За неделю"],
    ["month", "За месяц"],
  ])
    metric(grid, l + " · USDT", t[k] ?? "—", true);
  metric(
    grid,
    "Открытые позиции",
    t.start == null ? "—" : Number(Boolean(t.position)),
  );
  metric(grid, "Закрытия экспериментов", t.experiments ?? "—");
  metric(grid, "Записи журнала", journalError ? "—" : records.length);
  const sums = statistics(records.map((x) => x.trade));
  card(
    content,
    "Личный журнал",
    journalError ||
      Object.entries(sums)
        .map(
          ([k, s]) =>
            k +
            " · " +
            (s.known ? fmt(s.net) : "нет результата") +
            " по " +
            s.known +
            " из " +
            s.count,
        )
        .join("\n") ||
      "Завершённых ручных записей пока нет",
  );
  paperCharts(content, t);
  view(content, "best", "Допуск стратегии");
  view(content, "regime", "Режим рынка");
  view(content, "learning");
  newsCards(content, (t.news || []).slice(0, 2));
}
function newsCards(p, rows) {
  if (!rows.length) {
    card(p, "Новости", "Свежие публикации недоступны");
    return;
  }
  for (const n of rows) {
    const c = card(p, n.title || n.original || n.category);
    add(c, "small", n.source + " · " + date(n.published * 1000));
    if (n.original !== n.title) add(c, "p", n.original);
    add(
      c,
      "p",
      [
        n.category,
        n.importance,
        n.summary,
        n.tone,
        n.uncertainty,
        (n.assets || []).join(", "),
      ]
        .filter(Boolean)
        .join(" · "),
    );
    if (/^https:\/\//.test(n.link)) {
      const a = add(c, "a", "Публикация источника");
      a.href = n.link;
      a.target = "_blank";
      a.rel = "noopener noreferrer";
    }
  }
}
async function candles(p, generation) {
  const tools = add(p, "div", null, "toolbar");
  select(
    tools,
    [
      ...new Set([
        asset,
        "BTC",
        "ETH",
        "SOL",
        "TON",
        "BNB",
        "XRP",
        "DOGE",
        "ADA",
        "AVAX",
        "LINK",
        "LTC",
      ]),
    ].map((s) => [s, s]),
    asset,
    (v) => {
      asset = v;
      show("charts");
    },
  ).ariaLabel = "Актив";
  select(
    tools,
    ["5m", "15m", "30m", "1h", "4h", "1d"].map((s) => [s, s]),
    frame,
    (v) => {
      frame = v;
      show("charts");
    },
  ).ariaLabel = "Таймфрейм";
  select(
    tools,
    ["OKX", "Binance"].map((s) => [s, s]),
    venue,
    (v) => {
      venue = v;
      show("charts");
    },
  ).ariaLabel = "Площадка";
  const q = await api(
    "candles?" + new URLSearchParams({ asset, frame, venue }),
  );
  if (generation !== epoch) return;
  const box = card(p, asset + "/USDT · " + venue + " · " + frame);
  add(
    box,
    "small",
    "Закрытые свечи · " +
      (q.stale ? "данные устарели" : "последнее закрытие ") +
      date(q.rows.at(-1)[0] + q.seconds * 1000),
  );
  const info = add(box, "p", null, "chartinfo"),
    source = add(box, "div", null, "plot tall");
  const chart = chartAt(source, 400),
    L = LightweightCharts;
  const price = chart.addSeries(L.CandlestickSeries, {
    upColor: "#3ab693",
    downColor: "#eb7979",
    borderVisible: false,
  });
  const series = q.rows.map(([ts, open, high, low, close]) => ({
    time: ts / 1000,
    open,
    high,
    low,
    close,
  }));
  price.setData(series);
  const derived = indicators(q.rows);
  for (const [key, color, pane] of [
    ["ema", "#edae56", 0],
    ["rsi", "#b493ef", 1],
    ["macd", "#81aded", 2],
  ])
    chart
      .addSeries(
        L.LineSeries,
        { color, lineWidth: 1, title: key.toUpperCase() },
        pane,
      )
      .setData(
        derived
          .filter((x) => x[key] != null)
          .map((x) => ({ time: x.time, value: x[key] })),
      );
  chart
    .addSeries(
      L.HistogramSeries,
      { color: "#6589b5", title: venue === "OKX" ? "V контр." : "V баз." },
      3,
    )
    .setData(derived.map((x) => ({ time: x.time, value: x.volume })));
  const markers = [];
  function mark(t, label) {
    const found = series.find((s) => s.time <= t && t < s.time + q.seconds);
    if (found)
      markers.push({
        time: found.time,
        position: "aboveBar",
        color: "#b493ef",
        shape: "circle",
        text: label,
      });
  }
  for (const { trade: t } of records)
    if (
      t.asset === asset &&
      t.currency === "USDT" &&
      t.contract === "linear" &&
      t.venue === venue
    ) {
      mark(Date.parse(t.entryAt) / 1000, "Вход");
      mark(Date.parse(t.exitAt) / 1000, "Выход");
    }
  const pos = panel.terminal?.position;
  if (pos?.symbol === asset && venue === "OKX") mark(pos.opened, "Paper");
  L.createSeriesMarkers(
    price,
    markers.sort((a, b) => a.time - b.time),
  );
  chart.timeScale().fitContent();
  const detail = (d) =>
    date(d.time * 1000) +
    " · O " +
    fmt(d.open) +
    "  H " +
    fmt(d.high) +
    "  L " +
    fmt(d.low) +
    "  C " +
    fmt(d.close);
  info.textContent = detail(series.at(-1));
  chart.subscribeCrosshairMove((e) => {
    const d = e.seriesData.get(price);
    if (d) info.textContent = detail(d);
  });
}
const labels = {
  asset: "Актив",
  market: "Рынок",
  venue: "Площадка",
  contract: "Контракт",
  side: "Направление",
  entryAt: "Время входа",
  exitAt: "Время выхода",
  entry: "Цена входа",
  exit: "Цена выхода",
  qty: "Количество (базовые единицы для линейной сделки)",
  currency: "Валюта цены и расчёта",
  notional: "Номинал в валюте расчёта",
  margin: "Маржа",
  leverage: "Историческое плечо",
  openFee: "Комиссия открытия",
  closeFee: "Комиссия закрытия",
  funding: "Funding (+ получено)",
  actual: "Фактический чистый результат",
  entryReason: "Причина входа",
  exitReason: "Причина выхода",
  strategy: "Стратегия",
  comment: "Комментарий",
};
function dialog(title) {
  modal.replaceChildren();
  add(modal, "h2", title);
  if (!$("#dialog").open) $("#dialog").showModal();
}
function edit(row) {
  dialog(row ? "Редактировать сделку" : "Добавить завершённую сделку");
  const form = add(modal, "form"),
    grid = add(form, "div", null, "fields"),
    more = add(form, "details");
  add(more, "summary", "Расширенные поля");
  const advanced = add(more, "div", null, "fields"),
    inputs = {};
  const lists = {
    market: ["Криптовалюта", "Золото"],
    side: ["LONG", "SHORT"],
    contract: ["linear", "spot", "inverse", "other"],
  };
  const names = {
    linear: "Линейный бессрочный",
    spot: "Спот",
    inverse: "Обратный",
    other: "Другой",
  };
  for (const [k, l] of Object.entries(labels)) {
    const advancedField =
      extras.includes(k) ||
      ["entryReason", "exitReason", "strategy", "comment"].includes(k);
    const label = add(advancedField ? advanced : grid, "label", l);
    let input;
    if (lists[k])
      input = select(
        label,
        lists[k].map((x) => [x, names[x] || x]),
        row?.trade[k] || lists[k][0],
        () => {},
      );
    else {
      input = add(label, "input");
      if (k.endsWith("At")) input.type = "datetime-local";
      else if ([...extras, "entry", "exit", "qty"].includes(k)) {
        input.type = "number";
        input.step = "any";
        input.placeholder = advancedField ? "Не указано" : "";
      } else input.maxLength = 1000;
      let v = row?.trade[k] ?? ({ currency: "USDT", venue: "OKX" }[k] || "");
      if (input.type === "datetime-local" && v) {
        const d = new Date(v);
        v = new Date(d - d.getTimezoneOffset() * 60000)
          .toISOString()
          .slice(0, 19);
        input.step = "1";
      }
      input.value = v;
    }
    inputs[k] = input;
  }
  const hint = add(
    form,
    "p",
    "Время вводится по часовому поясу устройства. Для обратного контракта укажите фактический результат.",
  );
  const preview = add(form, "p"),
    save = add(form, "button", "Сохранить", "primary");
  save.type = "submit";
  const id = row?.id || crypto.randomUUID();
  function read() {
    const t = {};
    for (const [k, i] of Object.entries(inputs))
      t[k] =
        k.endsWith("At") && i.value ? new Date(i.value).toISOString() : i.value;
    return normalize(t);
  }
  function update() {
    try {
      const r = result(read());
      preview.textContent =
        "Валовой результат " + fmt(r.gross) + " · чистый " + fmt(r.net);
    } catch {
      preview.textContent = "Введите обе цены, количество и даты для расчёта.";
    }
  }
  form.oninput = update;
  update();
  form.onsubmit = async (e) => {
    e.preventDefault();
    save.disabled = true;
    try {
      const response = await api("journal", {
        id,
        revision: row?.revision || 0,
        trade: read(),
      });
      $("#dialog").close();
      await load();
      if (response.delivered === false)
        status(
          "Запись сохранена. Уведомление в Telegram доставить не удалось.",
          true,
        );
    } catch (e) {
      hint.textContent = e.message;
    } finally {
      save.disabled = false;
    }
  };
}
function download(name, data, type) {
  const url = URL.createObjectURL(new Blob([data], { type })),
    a = node("a");
  a.href = url;
  a.download = name;
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}
function exportCSV() {
  const cols = [...Object.keys(labels), "net"];
  function safe(x) {
    let s = String(x ?? "");
    if (typeof x === "string" && /^[\s]*[=@+\-\t\r]/.test(s)) s = "'" + s;
    return '"' + s.replaceAll('"', '""') + '"';
  }
  download(
    "walt-journal.csv",
    "\ufeff" +
      [
        cols,
        ...records.map((r) =>
          cols.map((k) => (k === "net" ? r.result.net : r.trade[k])),
        ),
      ]
        .map((line) => line.map(safe).join(","))
        .join("\r\n"),
    "text/csv",
  );
}
function analysis(r) {
  dialog("Разбор · " + r.trade.asset);
  const a = r.analysis;
  for (const [k, t] of [
    ["before", "До входа"],
    ["after", "Ретроспектива на выходе"],
  ]) {
    const o = a[k];
    card(
      modal,
      t,
      o
        ? [
            o.venue +
              " · " +
              o.frame +
              " · начало закрытой свечи " +
              date(o.time * 1000),
            o.regime,
            ...[
              "rsi",
              "macd",
              "ema",
              "atr",
              "support",
              "resistance",
              "volume",
            ].map((k) => k.toUpperCase() + " " + fmt(o[k])),
          ].join("\n")
        : "Подходящих исторических данных нет",
    );
  }
  card(
    modal,
    "Записанные условия",
    [r.trade.strategy, r.trade.entryReason, r.trade.exitReason, r.trade.comment]
      .filter(Boolean)
      .join("\n") || "Не указаны",
  );
  for (const [k, l] of [
    ["before", "До входа"],
    ["after", "На выходе"],
  ]) {
    const o = a[k];
    card(
      modal,
      l + " · деривативы и новости",
      "Ставка funding: " +
        (o?.fundingRate ? fmt(o.fundingRate.rate * 100) + "%" : "нет данных") +
        " · OI: " +
        fmt(o?.openInterest?.quantity) +
        "\n" +
        ((a[k + "News"] || [])
          .map((n) => n.source + " · " + n.title)
          .join("\n") || "Подходящих архивных публикаций нет"),
    );
  }
  card(
    modal,
    "Заявленная стратегия",
    a.strategyCheck || "Условия не проверены",
  );
}
function journal() {
  const tools = add(content, "div", null, "toolbar");
  button(tools, "+ Добавить сделку", () => edit(), "primary");
  button(tools, "CSV", exportCSV);
  button(tools, "JSON", () =>
    download(
      "walt-journal.json",
      JSON.stringify(records, null, 2),
      "application/json",
    ),
  );
  const filter = add(content, "div", null, "toolbar"),
    search = add(filter, "input");
  search.placeholder = "Поиск по активу, стратегии, площадке";
  search.type = "search";
  let side = "",
    sort = "desc";
  select(
    filter,
    [
      ["", "Все направления"],
      ["LONG", "LONG"],
      ["SHORT", "SHORT"],
    ],
    side,
    (v) => {
      side = v;
      draw();
    },
  );
  select(
    filter,
    [
      ["desc", "Сначала новые"],
      ["asc", "Сначала старые"],
    ],
    sort,
    (v) => {
      sort = v;
      draw();
    },
  );
  const list = add(content, "div");
  function draw() {
    list.replaceChildren();
    const q = search.value.toLowerCase();
    const matches = records
      .filter(
        ({ trade: t }) =>
          (!side || t.side === side) &&
          [t.asset, t.venue, t.strategy].join(" ").toLowerCase().includes(q),
      )
      .sort(
        (a, b) =>
          a.trade.exitAt.localeCompare(b.trade.exitAt) *
          (sort === "asc" ? 1 : -1),
      );
    if (!matches.length)
      card(
        list,
        "Журнал сделок",
        journalError || "Подходящих записей пока нет",
      );
    for (const r of matches) {
      const t = r.trade,
        c = card(
          list,
          t.asset + " · " + t.side,
          fmt(r.result.net) +
            " " +
            t.currency +
            " · " +
            t.venue +
            " · " +
            date(t.exitAt),
        );
      const bar = add(c, "div", null, "toolbar");
      button(bar, "Разбор", () => analysis(r));
      button(bar, "Изменить", () => edit(r));
      button(bar, "Изменения", async () => {
        const revisions = await api("audit?id=" + r.id);
        dialog("Журнал изменений");
        for (const v of revisions)
          add(modal, "p", "Версия " + v.revision + " · " + date(v.updated));
      });
      button(bar, "Удалить", async () => {
        if (confirm("Удалить сделку и её зашифрованные версии?")) {
          await api("delete", { id: r.id, revision: r.revision });
          await load();
        }
      });
    }
  }
  search.oninput = draw;
  draw();
}
function bars(parent, title, pairs) {
  const b = card(parent, title),
    max = Math.max(1, ...pairs.map(([, v]) => Math.abs(v)));
  if (!pairs.length) add(b, "small", "Недостаточно наблюдений");
  for (const [k, v] of pairs) {
    const tr = add(b, "div", null, "row");
    add(tr, "span", k);
    const m = add(tr, "meter", null, "meter " + (v < 0 ? "loss" : ""));
    m.min = 0;
    m.max = max;
    m.value = Math.abs(v);
    m.setAttribute("aria-label", k);
    add(tr, "b", fmt(v), v >= 0 ? "positive" : "negative");
  }
}
function journalStats() {
  const groups = statistics(records.map((x) => x.trade));
  if (!records.length) {
    card(content, "Ручные записи", journalError || "Нет завершённых записей");
    return;
  }
  for (const [currency, s] of Object.entries(groups)) {
    const c = card(
      content,
      "Личный журнал · " + currency,
      "Известен чистый результат " +
        s.known +
        " из " +
        s.count +
        " записей. Выборка зависит от заполнения журнала.",
    );
    const g = add(c, "div", null, "grid");
    for (const [l, v] of [
      ["Сумма известных результатов", s.known ? s.net : null],
      ["Сумма положительных", s.gains],
      ["Сумма отрицательных", s.losses],
      ["Валовая прибыль до расходов", s.grossCount ? s.grossGains : null],
      ["Валовые убытки до расходов", s.grossCount ? s.grossLosses : null],
      [
        "Известные комиссии (" + s.feeCount + "/" + 2 * s.count + ")",
        s.feeCount ? s.fees : null,
      ],
      [
        "Известный funding (" + s.fundingCount + "/" + s.count + ")",
        s.fundingCount ? s.funding : null,
      ],
      ["Win Rate, %", s.known ? (100 * s.wins) / s.known : null],
      ["Profit Factor", s.losses ? s.gains / -s.losses : null],
      ["Средняя прибыль", s.wins ? s.gains / s.wins : null],
      ["Средний убыток", s.losers ? s.losses / s.losers : null],
      ["Просадка накопленного PnL", s.dd],
      ["Средняя длительность, ч", s.duration / s.count],
      ["Серия выигрышей", s.winStreak],
      ["Серия убытков", s.lossStreak],
    ])
      metric(g, l, fmt(v));
    bars(content, "Распределение сделок · " + currency, [
      ["Прибыль", s.wins],
      ["Убыток", s.losers],
      ["Ноль", s.known - s.wins - s.losers],
      ["Нет результата", s.count - s.known],
    ]);
    for (const side of ["LONG", "SHORT"]) {
      let net = 0;
      const day = new Map();
      for (const r of records
        .filter(
          (r) =>
            r.trade.currency === currency &&
            r.trade.side === side &&
            r.result.net != null,
        )
        .sort((a, b) => a.trade.exitAt.localeCompare(b.trade.exitAt))) {
        net += r.result.net;
        day.set(r.trade.exitAt.slice(0, 10), net);
      }
      if (day.size)
        plot(
          content,
          side + " · накопленный результат, " + currency,
          Array.from(day, ([time, value]) => ({ time, value })),
        );
    }
    const perDay = new Map();
    for (const [d, v] of s.curve) perDay.set(d.slice(0, 10), v);
    plot(
      content,
      "Накопленный результат журнала · " + currency,
      Array.from(perDay, ([time, value]) => ({ time, value })),
    );
    for (const [key, title] of [
      ["byAsset", "По активам"],
      ["bySide", "LONG и SHORT"],
      ["byStrategy", "По стратегиям"],
      ["byHour", "По часу входа UTC"],
    ]) {
      bars(content, title + " · " + currency, Object.entries(s[key]));
    }
  }
}
async function show(next) {
  const gen = ++epoch;
  page = next;
  for (const c of charts) c.remove();
  charts = [];
  content.replaceChildren();
  $("#title").textContent = sections[page];
  document
    .querySelectorAll("nav button")
    .forEach((b) => b.classList.toggle("active", b.dataset.key === page));
  const t = panel.terminal || {},
    views = panel.views || {};
  status(
    panel.updated
      ? "Снимок анализатора · " +
          date(panel.updated) +
          (Date.now() - Date.parse(panel.updated) > 1800000 ? " · устарел" : "")
      : "Ожидается первый снимок анализатора",
  );
  try {
    if (page === "home") dashboard(t);
    else if (page === "more") {
      const g = add(content, "div", null, "grid");
      for (const [k, l] of Object.entries(sections))
        if (k !== "more") button(g, l, () => show(k));
    } else if (page === "market") {
      const bar = add(content, "div", null, "toolbar");
      button(bar, "Золото · XAU/USD", () => show("gold"), "gold");
      view(content, "market");
      const box = card(
        content,
        "Ликвидные USDT-свопы OKX",
        "Рейтинг по оценке оборота за сутки · загрузка…",
      );
      const items = await api("assets");
      if (gen !== epoch) return;
      box.lastChild.remove();
      for (const r of items) {
        const row = add(box, "div", null, "row");
        button(row, r.asset, () => {
          asset = r.asset;
          venue = "OKX";
          return show("charts");
        });
        add(
          row,
          "span",
          fmt(r.price) +
            " USDT · " +
            fmt(r.change * 100) +
            "% · " +
            date(r.time),
        );
      }
    } else if (page === "charts") await candles(content, gen);
    else if (page === "journal") journal();
    else if (page === "stats") {
      journalStats();
      view(content, "stats", "Основной виртуальный портфель");
      paperCharts(content, t);
    } else if (page === "signals") {
      view(content, "signals");
      view(content, "active", "Активные окна");
    } else if (page === "strategies") {
      view(content, "best", "Champion");
      view(content, "strategies");
      view(content, "ranking", "Исторические результаты");
      view(content, "performance", "Новые виртуальные эксперименты");
      bars(
        content,
        "Сравнение учебных стратегий · PnL, USDT",
        t.strategies || [],
      );
    } else if (page === "errors") {
      view(content, "errors", "Автоматические эксперименты");
      const groups = manualCohorts(records);
      card(
        content,
        "Ручные наблюдения",
        "Группы по валюте, заявленной стратегии и режиму до входа. Выбор записей владельцем может смещать результат.",
      );
      if (!groups.length)
        card(
          content,
          "Личный журнал",
          "Нет записей с известным чистым результатом.",
        );
      for (const g of groups)
        card(
          content,
          g.key,
          g.count +
            " записей · " +
            (g.count < 10
              ? "Недостаточно наблюдений"
              : "убыточных " +
                g.losses +
                " · сумма " +
                fmt(g.net) +
                " · положительный валовой результат исчерпан издержками/расхождением с фактом в " +
                g.flipped +
                " случаях"),
        );
    } else if (page === "learning") {
      view(content, "learning");
      card(
        content,
        "Ручной набор",
        records.length + " записей · отдельная выборка.",
      );
      view(content, "backtest", "Независимая историческая проверка");
    } else if (page === "research") {
      view(content, "research");
      for (const a of t.reading || []) {
        const c = card(
          content,
          a.title,
          a.author +
            " · " +
            a.kind +
            " · проверено " +
            date(a.checked) +
            "\n" +
            a.excerpt +
            "\nГипотеза для проверки: " +
            a.hypothesis,
        );
        const l = add(c, "a", "Материал источника");
        l.href = a.url;
        l.target = "_blank";
        l.rel = "noopener noreferrer";
      }
      for (const a of t.papers || []) {
        const c = card(
          content,
          a.title,
          a.author + " · " + date(a.published) + "\n" + a.abstract,
          "agent",
        );
        const l = add(c, "a", "Аннотация arXiv");
        l.href = a.link;
        l.target = "_blank";
        l.rel = "noopener noreferrer";
      }
    } else if (page === "calendar") {
      card(content, "Календарь BLS", "Проверка " + date(t.calendar_checked));
      const future = (t.calendar || []).filter(
        ([d]) => Date.parse(d) > Date.now(),
      );
      for (const [d, title] of future) card(content, title, date(d));
      if (!future.length)
        card(content, "Предстоящие публикации", "Подтверждённых дат пока нет");
    } else if (page === "news") {
      const all = t.news || [],
        filter = add(content, "input");
      filter.type = "search";
      filter.placeholder = "Источник, актив, тема или дата ГГГГ-ММ-ДД";
      let importance = "",
        market = "";
      select(
        content,
        [
          ["", "Любая значимость"],
          ["повышенная", "Повышенная"],
          ["обычная", "Обычная"],
        ],
        importance,
        (v) => {
          importance = v;
          draw();
        },
      );
      select(
        content,
        [
          ["", "Все рынки"],
          ["gold", "Золото"],
          ["crypto", "Криптовалюты"],
          ["macro", "Макроэкономика"],
        ],
        market,
        (v) => {
          market = v;
          draw();
        },
      );
      const n = add(content, "div");
      function draw() {
        n.replaceChildren();
        newsCards(
          n,
          all
            .filter(
              (x) =>
                (!importance || importance === x.importance) &&
                (!market ||
                  (market === "gold"
                    ? x.assets?.includes("XAU")
                    : market === "macro"
                      ? x.source !== "CoinDesk"
                      : x.assets?.some((a) => a !== "XAU") ||
                        x.category === "Крипторынок")),
            )
            .filter((x) =>
              [
                x.source,
                x.title,
                x.category,
                x.tone,
                ...(x.assets || []),
                new Date(x.published * 1000).toISOString().slice(0, 10),
              ]
                .join(" ")
                .toLowerCase()
                .includes(filter.value.toLowerCase()),
            ),
        );
      }
      filter.oninput = draw;
      draw();
    } else if (page === "gold") {
      const q = t.gold;
      card(
        content,
        "XAU/USD · золото",
        q
          ? fmt(q.price) +
              " USD за тройскую унцию\n" +
              q.source +
              " · " +
              date(q.time)
          : "Котировка пока недоступна",
        "gold",
      );
      card(
        content,
        "Актуальность",
        "Последняя публикация источника. В выходные, праздники и между сессиями цена может сохраняться. Поток COMEX GC недоступен.",
      );
      const observations = t.gold_days || [];
      plot(
        content,
        "Последнее наблюдение по дням UTC · USD",
        observations.map(([time, value]) => ({ time, value })),
      );
      const prior = observations.filter(
        ([d]) => d < new Date().toISOString().slice(0, 10),
      );
      const returns = prior
        .slice(1)
        .map(([d, v], i) =>
          Date.parse(d) - Date.parse(prior[i][0]) === 86400000
            ? Math.log(v / prior[i][1])
            : null,
        )
        .filter(Number.isFinite)
        .slice(-20);
      if (returns.length >= 10) {
        const mean = returns.reduce((a, b) => a + b) / returns.length;
        card(
          content,
          "Наблюдаемая дневная волатильность",
          fmt(
            100 *
              Math.sqrt(
                returns.reduce((v, r) => v + (r - mean) ** 2, 0) /
                  (returns.length - 1),
              ),
          ) +
            "% · " +
            returns.length +
            " пар последовательных дат UTC",
        );
      }
      card(
        content,
        "Исследование золота",
        "Отдельная выборка XAU/USD · " +
          prior.length +
          " завершённых дат наблюдения · NO TRADE. Исторический допуск для золота отсутствует.",
      );
      const names = {
        DGS10: "Доходность US Treasury 10Y, %",
        DFF: "Ставка федеральных фондов, %",
        DTWEXBGS: "Индекс доллара",
        CPIAUCSL: "Индекс CPI США",
      };
      for (const [k, [d, v]] of Object.entries(t.macro || {}))
        card(content, names[k], fmt(v) + " · FRED · " + d);
    } else if (page === "notifications") {
      card(
        content,
        "События журнала",
        "Одно подтверждение сохранения записи и завершения разбора. Системные категории применяются при следующей синхронизации анализатора.",
      );
      const bar = add(content, "div", null, "toolbar");
      for (const [k, l] of [
        ["journal_alert", "Уведомления журнала"],
        ["silent", "Без звука"],
      ])
        button(bar, l + " · " + (prefs[k] ? "вкл" : "выкл"), async () => {
          await api("preferences", {
            alerts: prefs.alerts,
            silent: !!prefs.silent,
            journal_alert: !!prefs.journal_alert,
            [k]: !prefs[k],
          });
          prefs = await api("preferences");
          show(page);
        });
      const names = {
        signals: "Учебные сигналы",
        positions: "Позиции и выходы",
        strategy: "Смена стратегии",
        model: "Проверка моделей",
        news: "Важные новости",
        calendar: "Календарь",
        sources: "Сбои источников",
        reports: "Плановые отчёты",
      };
      for (const k of prefs.categories || [])
        button(
          bar,
          names[k] + " · " + (prefs.alerts[k] ? "вкл" : "выкл"),
          async () => {
            await api("preferences", {
              silent: !!prefs.silent,
              journal_alert: !!prefs.journal_alert,
              alerts: { ...prefs.alerts, [k]: !prefs.alerts[k] },
            });
            prefs = await api("preferences");
            show(page);
          },
        );
    } else if (page === "settings") {
      const b = card(content, "Оформление");
      select(
        b,
        [
          ["auto", "Как в Telegram"],
          ["light", "Светлая"],
          ["dark", "Тёмная"],
        ],
        localStorage.getItem("theme") || "auto",
        (v) => {
          localStorage.setItem("theme", v);
          theme(v);
        },
      );
      view(content, "settings");
      card(
        content,
        "Состояние сервисов",
        "Worker API · соединение установлено\nGitHub Actions · последний доступный снимок " +
          date(panel.updated) +
          "\nПериод проверки виртуальных позиций · 15 минут, возможны задержки",
      );
      const backup = card(
        content,
        "Резервная копия журнала",
        "Копия зашифрована ключом Worker. Восстановление добавляет отсутствующие записи. CSV и обычный JSON содержат открытый текст.",
      );
      button(backup, "Скачать зашифрованную копию", async () =>
        download(
          "walt-backup.json",
          JSON.stringify({
            format: "walt-journal-1",
            records: await pages("backup"),
          }),
          "application/json",
        ),
      );
      button(backup, "Удалить весь личный журнал", async () => {
        if (
          prompt(
            "Чтобы удалить ручные записи, версии, настройки и сессии, введите УДАЛИТЬ",
          ) !== "УДАЛИТЬ"
        )
          return;
        await api("erase", { confirm: "УДАЛИТЬ" });
        session = null;
        sessionStorage.removeItem("miniSession");
        records = [];
        panel = {};
        content.replaceChildren();
        status("Личные записи удалены. Закройте терминал.");
      });
      const label = add(backup, "label", "Восстановить из файла");
      const input = add(label, "input");
      input.type = "file";
      input.accept = ".json";
      input.onchange = async () => {
        try {
          const f = input.files[0];
          if (!f || f.size > 8e6) throw Error("Файл слишком велик");
          const b = JSON.parse(await f.text());
          if (b.format !== "walt-journal-1" || !Array.isArray(b.records))
            throw Error("Неверный формат");
          if (!confirm("Добавить отсутствующие записи из копии?")) return;
          let count = 0;
          for (const r of b.records) {
            if (records.some((x) => x.id === r.id)) continue;
            await api("restore", {
              id: r.id,
              revision: 0,
              sourceRevision: r.revision,
              sealed: r.sealed,
            });
            count++;
          }
          await load();
          status("Восстановлено записей: " + count);
        } catch (e) {
          status(e.message, true);
        }
      };
    } else view(content, page);
  } catch (e) {
    if (gen === epoch) status(e.message, true);
  }
}
for (const k of ["home", "market", "charts", "journal", "more"]) {
  const b = button($("nav"), k === "journal" ? "Сделки" : sections[k], () =>
    session ? show(k) : load(),
  );
  b.dataset.key = k;
}
$("#close").onclick = () => $("#dialog").close();
$("#refresh").onclick = load;
theme();
web?.onEvent("themeChanged", () => theme());
web?.ready();
web?.expand();
load();
