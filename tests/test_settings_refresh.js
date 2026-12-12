const assert = require("node:assert/strict");
const fs = require("node:fs");
const {JSDOM} = require("jsdom");
(async () => {
  const dom = new JSDOM('<button id="settings-refresh-data-btn">Refresh schema &amp; prices</button><div id="settings-refresh-data-status"></div>',
    {runScripts:"outside-only", url:"http://localhost:5000"});
  const w = dom.window;
  let calls = 0;
  let finish;
  w.fetch = (path, options) => {
    calls++;
    assert.equal(path, "/api/cache/refresh");
    assert.equal(options.headers["X-TF2-Refresh"], "1");
    assert.deepEqual(JSON.parse(options.body), {refresh:true});
    return new Promise(resolve => {finish=resolve;});
  };
  w.eval(fs.readFileSync("static/ui.js","utf8"));
  w.setupDataRefresh();
  const button = w.document.getElementById("settings-refresh-data-btn");
  button.click();
  assert.equal(button.disabled,true);
  button.click();
  assert.equal(calls,1);
  finish({ok:true,json:async()=>({schema_files:13,price_entries:3000})});
  await new Promise(resolve=>setTimeout(resolve,10));
  assert.equal(button.disabled,false);
  assert.match(w.document.getElementById("settings-refresh-data-status").textContent,/Updated 13 schema files/);
  dom.window.close();
})().catch(error=>{console.error(error);process.exitCode=1;});
