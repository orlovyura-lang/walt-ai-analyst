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
    const env={TELEGRAM_CHAT_ID:owner,WEBHOOK_SECRET:"test",DB:{prepare:()=>({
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
