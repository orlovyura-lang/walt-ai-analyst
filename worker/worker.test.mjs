import {test} from "node:test";
import assert from "node:assert/strict";
import worker,{parseOwner,keyboard} from "./worker.mjs";
const owner="111";
const cb={update_id:9,callback_query:{id:"a",from:{id:111},data:"r:market",message:{message_id:4,chat:{id:111,type:"private"}}}};
test("checks callback sender and private destination",()=>{
  assert.equal(parseOwner(cb,owner).cmd,"market");
  assert.equal(parseOwner(cb,"88"),null);
  const spoof=structuredClone(cb);spoof.callback_query.from.id=42;
  assert.equal(parseOwner(spoof,owner),null);
});
test("market navigation refreshes current card",()=>{
  const keys=keyboard("TON",["BTC","ETH","SOL","TON"]).inline_keyboard.flat();
  assert.ok(keys.some(k=>k.callback_data==="r:TON"));
  assert.ok(keys.some(k=>k.callback_data==="detail"));
});
test("no secrets or auth headers never expose data",async()=>{
  for (const path of ["/telegram","/control","/snapshot","/ready","/"]) {
    assert.equal((await worker.fetch(new Request("https://example.test"+path,{method:"POST"}),{})).status,403);
  }
});
test("repeated callback edits a single message",async()=>{
  let claimed=false;
  const methods=[];
  const old=globalThis.fetch;
  globalThis.fetch=async url=>{methods.push(url.split("/").pop());return Response.json({ok:true,result:{}});};
  try {
    const env={TELEGRAM_BOT_TOKEN:"1:test",TELEGRAM_CHAT_ID:owner,WEBHOOK_SECRET:"test",DB:{prepare:()=>({
      first:async()=>({body:JSON.stringify({views:{market:"пример"},symbols:["BTC"],updated:new Date().toISOString()})}),
      bind:()=>({run:async()=>{const changes=claimed?0:1;claimed=true;return {meta:{changes}};}})
    })}};
    for(let i=0;i<2;i++){
      const req=new Request("https://example.test/telegram",{method:"POST",headers:{"X-Telegram-Bot-Api-Secret-Token":"test"},body:JSON.stringify(cb)});
      assert.equal((await worker.fetch(req,env)).status,200);
    }
    assert.deepEqual(methods,["answerCallbackQuery","editMessageText"]);
  } finally {globalThis.fetch=old;}
});
test("health is public; DB checks require the sync credential",async()=>{
  const send=(path,env,headers={})=>worker.fetch(new Request("https://example.test"+path,{headers}),env);
  assert.deepEqual(await (await send("/health",{})).json(),{service:"walt-panel-v2"});
  const env={WORKER_SYNC_SECRET:"test"};
  assert.equal((await send("/checks",env)).status,403);
  const headers={Authorization:"Bearer test"};
  assert.equal((await (await send("/checks",env,headers)).json()).reason,"db_binding");
  env.DB={prepare:s=>s,batch:async()=>{throw new Error("D1: no such table private-payload")}};
  assert.deepEqual(await (await send("/checks",env,headers)).json(),{reason:"db_schema"});
});
test("ready reports empty panel, and webhook probe checks its own header",async()=>{
  const env={WORKER_SYNC_SECRET:"sync",WEBHOOK_SECRET:"hook",TELEGRAM_CHAT_ID:"owner",
    DB:{prepare:()=>({first:async()=>null})}};
  const post=(path,payload,headers)=>worker.fetch(new Request("https://example.test"+path,{
    method:"POST",headers,body:JSON.stringify(payload)}),env);
  const ready=await post("/ready",{owner:"owner",secret:"hook"},{Authorization:"Bearer sync"});
  assert.deepEqual(await ready.json(),{reason:"snapshot_missing"});
  assert.equal((await post("/telegram",{diagnostic:"webhook_auth"},{})).status,403);
  assert.deepEqual(await (await post("/telegram",{diagnostic:"webhook_auth"},{"X-Telegram-Bot-Api-Secret-Token":"hook"})).json(),{authorized:true});
});
test("snapshot requires readback from D1",async()=>{
  const data={views:{market:"private"},updated:new Date().toISOString(),symbols:[]};
  const env={WORKER_SYNC_SECRET:"sync",DB:{prepare:()=>({bind:()=>({})}),batch:async()=>[{}, {}, {results:[]}]}};
  const send=()=>worker.fetch(new Request("https://example.test/snapshot",{method:"POST",
    headers:{Authorization:"Bearer sync"},body:JSON.stringify(data)}),env);
  assert.deepEqual(await (await send()).json(),{reason:"snapshot_verify"});
  env.DB.batch=async()=>[{}, {}, {results:[{updated:data.updated}]}];
  assert.deepEqual(await (await send()).json(),{saved:true});
});

async function readyWith(respond,token="1:mock"){
  const old=globalThis.fetch;
  const calls=[];
  globalThis.fetch=async (_url,init)=>{
    calls.push(init.method);
    assert.equal(init.redirect,"manual");
    if (init.method==="GET") assert.equal(init.body,undefined);
    return respond(init,calls.length);
  };
  const env={TELEGRAM_BOT_TOKEN:token,WORKER_SYNC_SECRET:"sync",WEBHOOK_SECRET:"hook",TELEGRAM_CHAT_ID:"owner",
    DB:{prepare:()=>({first:async()=>({updated:new Date().toISOString()})})}};
  try {
    const reply=await worker.fetch(new Request("https://example.test/ready",{method:"POST",
      headers:{Authorization:"Bearer sync"},body:JSON.stringify({secret:"hook",owner:"owner",bot:12})}),env);
    return {body:await reply.json(),status:reply.status,calls};
  } finally {globalThis.fetch=old;}
}
const botResponse=()=>Response.json({ok:true,result:{is_bot:true,id:12}});
test("both getMe methods verify the expected bot after whitespace normalization",async()=>{
  const {body,calls}=await readyWith(botResponse," 1:mock\n");
  assert.deepEqual(calls,["GET","POST"]);
  assert.equal(body.ready,true);
  assert.deepEqual(body.probes.map(p=>p.reason),["verified","verified"]);
});
test("missing and malformed credentials stop before fetch",async()=>{
  for (const [token,reason] of [["","token_missing"],["bot1:mock","token_format"],["1:mock/unsafe","token_format"]]) {
    const r=await readyWith(botResponse,token);
    assert.equal(r.calls.length,0);
    assert.equal(r.body.reason,reason);
  }
});
test("getMe classifies permanent failures and redacts external detail",async()=>{
  const cases=[
    [()=>Response.json({ok:false,error_code:401,description:"sensitive"},{status:401}),"tg_credentials",401],
    [()=>Response.json({ok:false,error_code:403},{status:403}),"tg_api",403],
    [()=>Response.json({ok:false,error_code:429},{status:429}),"tg_rate_limit",429],
    [()=>new Response("Cloudflare access denied sensitive",{status:403}),"tg_cf_block",403],
    [()=>new Response("sensitive",{status:403}),"tg_non_json",403],
    [()=>Response.redirect("https://example.test/sensitive"),"tg_redirect",302],
    [()=>Response.json({ok:true,result:{id:12}}),"tg_protocol",200],
    [()=>Response.json({ok:true,result:{is_bot:true,id:99}}),"bot_mismatch",200]
  ];
  for (const [respond,reason,status] of cases){
    const r=await readyWith(respond);
    assert.equal(r.body.reason,reason);
    assert.equal(r.body.probes[0].status,status);
    assert.equal(r.calls.length,1);
    assert.equal(JSON.stringify(r.body).includes("sensitive"),false);
  }
});
test("transient getMe retries are bounded and a POST failure blocks registration",async()=>{
  const recovered=await readyWith((_init,n)=>n===1?Promise.reject(new Error("sensitive")):botResponse());
  assert.deepEqual(recovered.calls,["GET","GET","POST"]);
  assert.equal(recovered.body.ready,true);
  const failed=await readyWith(init=>init.method==="POST"?new Response("",{status:503}):botResponse());
  assert.deepEqual(failed.calls,["GET","POST","POST"]);
  assert.equal(failed.body.reason,"tg_unavailable");
  assert.equal(failed.body.ready,undefined);
});
test("aborts stalled response and retries only the read-only probe",async()=>{
  const result=await readyWith((init,n)=>n===1?new Promise((_,reject)=>{
    init.signal.addEventListener("abort",()=>reject(new Error("sensitive")));
  }):botResponse());
  assert.equal(result.body.probes[0].reason,"tg_timeout");
  assert.equal(result.body.ready,true);
});
test("research pages are reachable and preserve existing actions",()=>{
  const keys=keyboard("learning",["BTC"]).inline_keyboard.flat().map(b=>b.callback_data);
  for(const name of ["strategies","best","ranking","regime","backtest","performance","errors","research","active","balance","daily","news"])
    assert.ok(keys.includes(name));
});
