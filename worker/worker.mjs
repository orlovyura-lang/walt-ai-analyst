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
const denied = () => new Response(null,{status:403});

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
  if (path!=="/telegram") {
    if (!env.WORKER_SYNC_SECRET || request.headers.get("Authorization")!=="Bearer "+env.WORKER_SYNC_SECRET) return denied();
    if (path==="/control" && request.method==="GET") {
      const row=await env.DB.prepare("SELECT seq AS revision,command FROM inbox WHERE command IN ('pause','resume') ORDER BY seq DESC LIMIT 1").first();
      return json(row ?? {revision:0});
    }
    if (path==="/snapshot" && request.method==="POST") {
      const body=await request.text();
      if (body.length>200000) return new Response(null,{status:413});
      const data=JSON.parse(body);
      if (!data.views?.market || !Number.isFinite(Date.parse(data.updated)) || !Array.isArray(data.symbols)) return new Response(null,{status:400});
      await env.DB.batch([
        env.DB.prepare("INSERT INTO panel VALUES(1,?) ON CONFLICT(id) DO UPDATE SET body=excluded.body").bind(body),
        env.DB.prepare("DELETE FROM inbox WHERE created < ? AND seq != COALESCE((SELECT MAX(seq) FROM inbox WHERE command IN ('pause','resume')),0)").bind(Date.now()-2*86400000)
      ]);
      return json({saved:true});
    }
    if (path==="/ready" && request.method==="POST") {
      const data=await request.json();
      const bot=await telegram(env,"getMe",{});
      const panel=await env.DB.prepare("SELECT json_extract(body,'$.updated') AS updated FROM panel WHERE id=1").first();
      return json({ready:!!env.WEBHOOK_SECRET && data.secret===env.WEBHOOK_SECRET && data.owner===env.TELEGRAM_CHAT_ID &&
        bot.id===data.bot && Date.now()-Date.parse(panel?.updated)<3600000});
    }
    return new Response(null,{status:404});
  }
  if (request.method!=="POST" || !env.WEBHOOK_SECRET || request.headers.get("X-Telegram-Bot-Api-Secret-Token")!==env.WEBHOOK_SECRET) return denied();
  const update=await request.json();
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
  catch {return new Response(null,{status:503});}
}};
