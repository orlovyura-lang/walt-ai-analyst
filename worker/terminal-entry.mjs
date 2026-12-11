import bot, { telegram } from "./worker.mjs";
import { miniApi, reportSettings } from "./mini.mjs";
import assets from "terminal-assets";

export default {
  async fetch(req, env) {
    const { pathname, origin } = new URL(req.url);
    if (pathname === "/terminal-report") {
      if (
        req.method !== "POST" ||
        !env.WORKER_SYNC_SECRET ||
        req.headers.get("Authorization") !== "Bearer " + env.WORKER_SYNC_SECRET
      )
        return new Response(null, { status: 403 });
      try {
        const { day, zone } = await req.json();
        return Response.json(await reportSettings(env, day, zone), {
          headers: { "Cache-Control": "no-store" },
        });
      } catch {
        return new Response(null, { status: 503 });
      }
    }
    if (pathname.startsWith("/api/"))
      return miniApi(req, env, (silent) =>
        telegram(env, "sendMessage", {
          chat_id: env.TELEGRAM_CHAT_ID,
          text: "Личный журнал · запись сохранена, отчёт о покрытии данных готов.",
          disable_notification: silent,
        }),
      );
    if (pathname === "/app") return Response.redirect(origin + "/app/", 302);
    if (Object.hasOwn(assets, pathname)) {
      if (req.method !== "GET") return new Response(null, { status: 405 });
      const [type, data] = assets[pathname];
      return new Response(data, {
        headers: {
          "Content-Type": type + "; charset=utf-8",
          "Cache-Control": "no-cache",
          "Referrer-Policy": "no-referrer",
          "X-Content-Type-Options": "nosniff",
          "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
          "Content-Security-Policy":
            "default-src 'none'; script-src 'self' https://telegram.org; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors https://web.telegram.org https://*.telegram.org https://*.t.me",
        },
      });
    }
    return bot.fetch(req, { ...env, MINI_APP_ORIGIN: origin });
  },
};
