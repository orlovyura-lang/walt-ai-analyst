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
