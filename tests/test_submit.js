const assert = require("node:assert/strict");
const { JSDOM } = require("jsdom");
const fs = require("node:fs");

(async () => {
  const dom = new JSDOM(
    '<div id="completed-container"></div><div id="failed-container"></div>',
    { runScripts: "outside-only" },
  );
  const { window } = dom;
  window.TextDecoder = TextDecoder;
  window.HTMLElement.prototype.scrollIntoView = () => {};
  window.eval(fs.readFileSync("static/submit.js", "utf8"));
  const ids = window.extractSteamIds("STEAM_0:1:4 https://steamcommunity.com/id/gaben/");
  assert.equal(JSON.stringify(ids), JSON.stringify(["STEAM_0:1:4", "gaben"]));
  let controller;
  const requests = [];
  const encoder = new TextEncoder();
  const stream = new ReadableStream({start(c) { controller = c; }});
  window.fetch = async (url, options) => {
    assert.equal(url, "/api/users/stream");
    requests.push(JSON.parse(options.body));
    return { ok: true, body: stream };
  };
  const progress = [];
  let firstCard;
  const first = new Promise(resolve => { firstCard = resolve; });
  const scan = window.fetchUserCards(["1", "2"], event => {
    progress.push(event.steamid);
    if (progress.length === 1) firstCard();
  });
  const line = (event) => JSON.stringify(event) + "\n";
  const data = encoder.encode(line({type:"card", steamid:"2", html:'<div id="user-2" class="user-card parsed">Café</div>'}));
  const split = data.indexOf(195) + 1;
  controller.enqueue(data.slice(0, split));
  controller.enqueue(data.slice(split));
  await first;
  assert.equal(window.document.querySelector("#completed-container #user-2").textContent, "Café");
  assert.equal(window.document.getElementById("user-1"), null);
  controller.enqueue(encoder.encode(line({type:"card", steamid:"1", html:'<div id="user-1" class="user-card failed"></div>'}) + line({type:"done"})));
  controller.close();
  await scan;
  assert.equal(JSON.stringify(requests), JSON.stringify([{ ids: ["1", "2"], progressive: true }]));
  assert.deepEqual(progress, ["2", "1"]);
  assert.ok(window.document.querySelector("#failed-container #user-1"));
  dom.window.close();
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});


(async () => {
  const dom = new JSDOM('<div id="completed-container"></div><div id="failed-container"></div>', {runScripts:"outside-only"});
  const w = dom.window;
  w.TextDecoder = TextDecoder;
  w.HTMLElement.prototype.scrollIntoView = () => {};
  let controller;
  const stream = new ReadableStream({start(c){controller=c;}});
  w.fetch = async () => ({ok:true,body:stream});
  w.eval(fs.readFileSync("static/submit.js","utf8"));
  const scan = w.fetchUserCards(["1","2"]);
  const send = event => controller.enqueue(new TextEncoder().encode(JSON.stringify(event)+"\n"));
  const until = async predicate => {
    for(let i=0;i<100;i++){if(predicate())return;await new Promise(r=>setTimeout(r,5));}
    throw Error("Timed out waiting for progressive DOM");
  };
  send({type:"preview",steamid:"1",html:'<div id="user-1" class="user-card processing"><span class="inventory-progress"></span><div class="inventory-container"></div></div>'});
  send({type:"items",steamid:"1",html:'<div class="item-wrapper">First item</div>',processed:48,total:100});
  await until(()=>w.document.querySelector("#user-1 .item-wrapper"));
  assert.equal(w.document.querySelector("#user-1 .item-wrapper").textContent,"First item");
  send({type:"card",steamid:"2",html:'<div id="user-2" class="user-card parsed">Fast player</div>'});
  await until(()=>w.document.getElementById("user-2"));
  assert.ok(w.document.querySelector("#user-1.processing"));
  send({type:"card",steamid:"1",html:'<div id="user-1" class="user-card parsed">Final sorted player</div>'});
  send({type:"done"});
  controller.close();
  await scan;
  assert.equal(w.document.querySelectorAll("#user-1").length,1);
  assert.equal(w.document.getElementById("user-1").textContent,"Final sorted player");
  dom.window.close();
})().catch(e=>{console.error(e);process.exitCode=1;});

// Profile URLs and comma-separated Steam IDs should be accepted without a vanity lookup.
{
  const dom = new JSDOM('', {runScripts:"outside-only"});
  dom.window.eval(fs.readFileSync("static/submit.js","utf8"));
  assert.deepEqual(Array.from(dom.window.extractSteamIds("https://steamcommunity.com/profiles/76561197960265728/ , STEAM_0:1:4")), ["STEAM_0:1:4","76561197960265728"]);
  dom.window.close();
}
