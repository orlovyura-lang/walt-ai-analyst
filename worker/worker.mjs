const mainMenu = [
  [["📊 Рынок","market"],["📈 Сигналы","signals"]],
  [["💰 Баланс","balance"],["💵 Профит","daily"]],
  [["📰 Новости","news"],["🌐 Настроение","sentiment"]],
  [["📂 Сделки","history"],["📉 Графики","charts"]],
  [["⚙️ Настройки","settings"],["🔄 Обновить","refresh"]]
];
const aliases = {start:"home",help:"home",scan:"market",profit:"daily",status:"settings"};
const ok = () => new Response("OK", {headers:{"Cache-Control":"no-store"}});
const json = value => Response.json(value,{headers:{"Cache-Control":"no-store"}});
const failure = (status,reason) => Response.json({reason},{status,headers:{"Cache-Control":"no-store"}});
const denied = () => failure(403,"sync_denied");

async function telegram(env, method, data) {
  const form = data instanceof FormData;
  const r = await fetch("https://api.telegram.org/bot"+env.TELEGRAM_BOT_TOKEN+"/"+method,{
    method:"POST",redirect:"error",headers:form?{}:{"Content-Type":"application/json"},
    body:form?data:JSON.stringify(data)
  });
  const result = await r.json();
  if (method==="editMessageText" && result.description?.startsWith("Bad Request: message is not modified")) return;
  if (!r.ok || !result.ok) throw new Error("Telegram");
  return result.result;
}

export function keyboard(view,symbols) {
  let extra=[];
  if (["market","detail",...symbols].includes(view)) {
    extra=[[["Кратко","market"],["Подробно","detail"]]];
    for (let i=0;i<symbols.length;i+=4) extra.push(symbols.slice(i,i+4).map(s=>[s,s]));
  }
  if (["balance","daily","weekly","monthly","stats"].includes(view))
    extra=[[["День","daily"],["Неделя","weekly"],["Месяц","monthly"],["Всё время","stats"]]];
  if (["positions","history"].includes(view)) extra=[[["Открытые","positions"],["Закрытые","history"]]];
  if (view==="settings") extra=[[["Пауза","pause"],["Возобновить","resume"]]];
  return {inline_keyboard:[...extra,...mainMenu].map(row=>row.map(([text,key])=>({
    text, callback_data:key==="refresh"?"r:"+view:key
  })))};
}

export function parseOwner(update, owner) {
  const callback=update.callback_query;
  const msg=callback?.message ?? update.message;
  const from=callback?.from ?? msg?.from;
  if (!Number.isSafeInteger(update.update_id) || msg?.chat?.type!=="private" ||
      String(from?.id)!==owner || String(msg.chat.id)!==owner) return null;
  let cmd=callback?.data ?? msg.text?.split(/\s/)[0]?.replace(/^\//,"");
  if (typeof cmd!=="string") return null;
  if (cmd.startsWith("r:")) cmd=cmd.slice(2);
  return {callback,msg,cmd:Object.hasOwn(aliases,cmd)?aliases[cmd]:cmd};
}

async function handler(request,env) {
  const path=new URL(request.url).pathname;
  if (path==="/health" && request.method==="GET") return json({service:"walt-panel-v2"});
  if (path!=="/telegram") {
    if (!env.WORKER_SYNC_SECRET || request.headers.get("Authorization")!=="Bearer "+env.WORKER_SYNC_SECRET) return denied();
    if (!env.DB?.prepare) return failure(503,"db_binding");
    if (path==="/checks" && request.method==="GET") {
      await env.DB.batch([
        env.DB.prepare("SELECT id,body FROM panel LIMIT 0"),
        env.DB.prepare("SELECT seq,update_id,created,command FROM inbox LIMIT 0")
      ]);
      return json({db:true});
    }
    if (path==="/control" && request.method==="GET") {
      const row=await env.DB.prepare("SELECT seq AS revision,command FROM inbox WHERE command IN ('pause','resume') ORDER BY seq DESC LIMIT 1").first();
      return json(row ?? {revision:0});
    }
    if (path==="/snapshot" && request.method==="POST") {
      const body=await request.text();
      if (body.length>200000) return failure(413,"snapshot_large");
      let data;
      try {data=JSON.parse(body);} catch {return failure(400,"snapshot_invalid");}
      if (!data?.views?.market || !Number.isFinite(Date.parse(data.updated)) || !Array.isArray(data.symbols)) return failure(400,"snapshot_invalid");
      const results=await env.DB.batch([
        env.DB.prepare("INSERT INTO panel VALUES(1,?) ON CONFLICT(id) DO UPDATE SET body=excluded.body").bind(body),
        env.DB.prepare("DELETE FROM inbox WHERE created < ? AND seq != COALESCE((SELECT MAX(seq) FROM inbox WHERE command IN ('pause','resume')),0)").bind(Date.now()-2*86400000),
        env.DB.prepare("SELECT json_extract(body,'$.updated') AS updated FROM panel WHERE id=1")
      ]);
      if (results[2]?.results?.[0]?.updated!==data.updated) return failure(503,"snapshot_verify");
      return json({saved:true});
    }
    if (path==="/ready" && request.method==="POST") {
      const data=await request.json();
      if (!env.WEBHOOK_SECRET || data.secret!==env.WEBHOOK_SECRET) return failure(403,"webhook_denied");
      if (!env.TELEGRAM_CHAT_ID || data.owner!==env.TELEGRAM_CHAT_ID) return failure(409,"owner_mismatch");
      const panel=await env.DB.prepare("SELECT json_extract(body,'$.updated') AS updated FROM panel WHERE id=1").first();
      if (!panel) return failure(409,"snapshot_missing");
      const age=Date.now()-Date.parse(panel.updated);
      if (!Number.isFinite(age) || age < -60000 || age>=3600000) return failure(409,"snapshot_stale");
      let bot;
      try {bot=await telegram(env,"getMe",{});} catch {return failure(502,"bot_auth");}
      if (bot.id!==data.bot) return failure(409,"bot_mismatch");
      return json({ready:true});
    }
    return new Response(null,{status:404});
  }
  if (request.method!=="POST" || !env.WEBHOOK_SECRET || request.headers.get("X-Telegram-Bot-Api-Secret-Token")!==env.WEBHOOK_SECRET) return failure(403,"webhook_denied");
  const update=await request.json();
  if (update?.diagnostic==="webhook_auth") return json({authorized:true});
  const owner=parseOwner(update,env.TELEGRAM_CHAT_ID);
  if (!owner) return ok();
  let {cmd,callback,msg}=owner;
  const row=await env.DB.prepare("SELECT body FROM panel WHERE id=1").first();
  if (!row) return new Response(null,{status:503});
  const data=JSON.parse(row.body);
  if (!Object.hasOwn(data.views,cmd) && !["charts","pause","resume","home"].includes(cmd)) cmd="home";
  const claimed=await env.DB.prepare("INSERT OR IGNORE INTO inbox(update_id,created,command) VALUES(?,?,?)").bind(update.update_id,Date.now(),cmd).run();
  if (!claimed.meta.changes) return ok();
  try {
    if (callback) await telegram(env,"answerCallbackQuery",{callback_query_id:callback.id}).catch(()=>{});
    if (cmd==="charts") {
      const form=new FormData();
      form.set("chat_id",env.TELEGRAM_CHAT_ID);
      form.set("photo",new Blob([Uint8Array.from(atob(data.png),c=>c.charCodeAt(0))],{type:"image/png"}),"paper.png");
      form.set("caption","PAPER TRADING · баланс и результат закрытий, USDT\nСнимок "+data.updated);
      await telegram(env,"sendPhoto",form);
      return ok();
    }
    let text=data.views[cmd] ?? "Выберите раздел";
    if (cmd==="pause" || cmd==="resume") {
      text="Команда сохранена. Анализатор применит её при ближайшем запуске.";
      cmd="settings";
    }
    const stale=Date.now()-Date.parse(data.updated)>30*60000?" · данные устарели":"";
    const payload={chat_id:env.TELEGRAM_CHAT_ID,text:("PAPER TRADING · обновлено "+data.updated+stale+"\n"+text).slice(0,4000),
      link_preview_options:{is_disabled:true},reply_markup:keyboard(cmd,data.symbols)};
    if (callback?.message) await telegram(env,"editMessageText",{...payload,message_id:msg.message_id});
    else await telegram(env,"sendMessage",payload);
    return ok();
  } catch (error) {
    // Control is recorded exactly once even if its acknowledgement fails.
    if (!["pause","resume"].includes(owner.cmd))
      await env.DB.prepare("DELETE FROM inbox WHERE update_id=?").bind(update.update_id).run();
    throw error;
  }
}

export default {async fetch(request,env) {
  try {return await handler(request,env);}
  catch (error) {
    // Match D1 errors locally. Never include SQL, bindings, requests or exception text in responses.
    const msg=String(error?.message ?? "");
    if (/no such (table|column)|has no column/i.test(msg)) return failure(503,"db_schema");
    if (/D1/i.test(msg)) return failure(503,"db_operation");
    return new Response(null,{status:503});
  }
}};
