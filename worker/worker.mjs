const mainMenu = [
  [["📊 Рынок","market"],["📈 Сигналы","signals"]],
  [["💰 Баланс","balance"],["💵 Профит","daily"]],
  [["📰 Новости","news"],["🌐 Настроение","sentiment"]],
  [["📂 Сделки","history"],["📉 Графики","charts"]],
  [["⚙️ Настройки","settings"],["🔄 Обновить","refresh"]],
  [["Исследование","learning"],["Активные сигналы","active"]]
];
const aliases = {start:"home",help:"home",scan:"market",profit:"daily",status:"settings"};
const ok = () => new Response("OK", {headers:{"Cache-Control":"no-store"}});
const json = value => Response.json(value,{headers:{"Cache-Control":"no-store"}});
const failure = (status,reason) => Response.json({reason},{status,headers:{"Cache-Control":"no-store"}});
const denied = () => failure(403,"sync_denied");

class TelegramError extends Error {
  constructor(reason, status=null, code=null) {
    super(reason);
    this.reason=reason;
    this.status=status;
    this.code=Number.isInteger(code) && code>=100 && code<=599 ? code : null;
  }
}

function botToken(env) {
  const raw=env.TELEGRAM_BOT_TOKEN;
  if (typeof raw!=="string" || !raw.trim()) throw new TelegramError("token_missing");
  // A pasted trailing newline is common. Validate before constructing the URL.
  const token=raw.trim();
  if (!/^[1-9][0-9]*:[A-Za-z0-9_-]+$/.test(token)) throw new TelegramError("token_format");
  return token;
}

export async function telegram(env, method, data, verb="POST") {
  const token=botToken(env);
  const controller=new AbortController();
  const timer=setTimeout(()=>controller.abort(),method==="getMe"?4000:10000);
  let status=null;
  try {
    const headers={"Accept":"application/json","User-Agent":"WaltAIAnalyst/1.0"};
    const init={method:verb,redirect:"manual",headers,signal:controller.signal};
    if (verb==="POST") {
      if (data instanceof FormData) init.body=data;
      else {
        headers["Content-Type"]="application/json";
        init.body=JSON.stringify(data);
      }
    }
    const response=await fetch("https://api.telegram.org/bot"+token+"/"+method,init);
    status=response.status;
    if (status>=300 && status<400) throw new TelegramError("tg_redirect",status);
    const raw=await response.text();
    let result;
    try {result=JSON.parse(raw);} catch {
      const cfBlock=response.headers.get("cf-mitigated")==="challenge" ||
        (status===403 && /cloudflare/i.test(raw) && /access denied|error (?:1010|1020)|you have been blocked/i.test(raw));
      throw new TelegramError(cfBlock?"tg_cf_block":status>=500?"tg_unavailable":"tg_non_json",status);
    }
    if (!result || typeof result.ok!=="boolean") throw new TelegramError("tg_protocol",status);
    if (!response.ok || !result.ok) {
      if (method==="editMessageText" && status===400 && result.description?.startsWith("Bad Request: message is not modified")) return;
      const code=result.error_code;
      const reason=code===401 || (method==="getMe" && code===404) ? "tg_credentials" :
        code===429 || status===429 ? "tg_rate_limit" : status>=500 ? "tg_unavailable" : "tg_api";
      throw new TelegramError(reason,status,code);
    }
    if (method==="getMe" && (result.result?.is_bot!==true || !Number.isSafeInteger(result.result.id) || result.result.id<=0))
      throw new TelegramError("tg_protocol",status);
    return method==="getMe" ? {bot:result.result,status} : result.result;
  } catch (error) {
    if (error instanceof TelegramError) throw error;
    throw new TelegramError(controller.signal.aborted?"tg_timeout":"tg_network",status);
  } finally {clearTimeout(timer);}
}

async function verifyBot(env, expected) {
  // Both probes are read-only. Never replay a sendMessage or a sendPhoto.
  const probes=[];
  for (const verb of ["GET","POST"]) {
    for (let attempt=1;attempt<=2;attempt++) {
      try {
        const {bot,status}=await telegram(env,"getMe",{},verb);
        if (bot.id!==expected) throw new TelegramError("bot_mismatch",status);
        probes.push({verb,attempt,reason:"verified",status});
        break;
      } catch (error) {
        if (!(error instanceof TelegramError)) throw error;
        probes.push({verb,attempt,reason:error.reason,status:error.status,code:error.code});
        if (attempt===1 && ["tg_timeout","tg_network","tg_unavailable"].includes(error.reason)) {
          await new Promise(resolve=>setTimeout(resolve,200));
          continue;
        }
        // Diagnostic data is only returned after authorization on /ready.
        return Response.json({reason:error.reason,probes},{status:error.reason==="bot_mismatch"?409:502,
          headers:{"Cache-Control":"no-store"}});
      }
    }
  }
  return json({ready:true,probes});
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
  if (["learning","strategies","research","errors","ranking","backtest","performance","regime","best","active"].includes(view))
    extra=[[["Стратегии","strategies"],["Champion","best"],["Рейтинг","ranking"]],
           [["Режим","regime"],["Тесты","backtest"],["Результаты","performance"]],
           [["Ошибки","errors"],["Материалы","research"]]];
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
      return verifyBot(env,data.bot);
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
    if (["signals","active"].includes(cmd) && (stale || Date.now() >= (Math.floor(Date.parse(data.updated)/3600000)+1)*3600000))
      text="NO SIGNAL · срок актуальности сигналов этого снимка истёк.";
    const payload={chat_id:env.TELEGRAM_CHAT_ID,text:("PAPER TRADING · обновлено "+data.updated+stale+"\n"+text).slice(0,4000),
      link_preview_options:{is_disabled:true},reply_markup:keyboard(cmd,data.symbols)};
    if(env.MINI_APP_ORIGIN)payload.reply_markup.inline_keyboard.unshift([{text:"Открыть аналитический терминал",web_app:{url:env.MINI_APP_ORIGIN+"/app/"}}]);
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
