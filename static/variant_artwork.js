// Optional, post-scan artwork pass. No provider calls in the inventory stream.
(function () {
  const mode = window.variantImageMode;
  if (!["cache", "live"].includes(mode)) return;
  const goodUrl = /^https:\/\/(?:(?:community\.cloudflare\.steamstatic\.com|community\.steamstatic\.com|steamcommunity-a\.akamaihd\.net|cdn\.cloudflare\.steamstatic\.com|media\.steampowered\.com|steamcdn-a\.akamaihd\.net)\/economy\/image\/[A-Za-z0-9_-]{10,2048}|(?:www\.)?scrap\.tf\/img\/items\/warpaint\/[^?#]+\.png)$/;
  const attempted = new WeakSet();
  let paused = false, running = false, dirty = false, generation = 0, controller;
  let timer;
  function identity(item) {
    const id = Number(item.defindex), kit = item.paintkit_id, wear = item.wear_id;
    const aussie = item.is_australium === true;
    const decorated = Number.isInteger(kit) && kit >= 0 && kit < 1000000 &&
      Number.isInteger(wear) && wear >= 1 && wear <= 5;
    if (!Number.isInteger(id) || id <= 0 || id >= 1000000 || !(aussie || decorated)) return null;
    if ((item.is_war_paint_tool || kit != null || item.is_skin) && !decorated) return null;
    const fields = [id, decorated ? 15 : 11];
    if (aussie) fields.push("australium");
    if (item.is_festivized === true) fields.push("festive");
    if (decorated) fields.push("pk" + kit, "w" + wear);
    return fields.join(";");
  }
  function show(node, url) {
    if (!node.isConnected || typeof url !== "string" || !goodUrl.test(url)) return;
    let item;
    try { item = JSON.parse(node.dataset.item); } catch { return; }
    let img = node.querySelector(".item-img, .kit-bg");
    if (!img) {
      const missing = node.querySelector(".missing-icon");
      if (!missing) return;
      img = document.createElement("img");
      img.className = "item-img";
      missing.replaceWith(img);
    }
    if (item.image_url === url) return;
    const fallback = img.getAttribute("data-src") || img.getAttribute("src") || item.image_url;
    img.loading = "lazy";
    img.decoding = "async";
    img.onerror = () => {
      img.onerror = null;
      item.image_url = fallback;
      node.dataset.item = JSON.stringify(item);
      if (fallback) img.src = fallback;
      else img.style.display = "none";
    };
    item.image_url = url;
    node.dataset.item = JSON.stringify(item);
    img.removeAttribute("data-src");
    img.src = url;
  }
  function status(message, tastyrock = false) {
    const el = document.getElementById("variant-artwork-status");
    if (el) el.textContent = message || "Artwork: waiting for inventories";
    // Keep provider attribution visible wherever its artwork is shown,
    // but do not put the progress counter in the scanner header.
    const attribution = document.getElementById("artwork-attribution");
    if (tastyrock && attribution) attribution.hidden = false;
  }
  function sleep(ms) { return new Promise(resolve => setTimeout(resolve, ms)); }
  async function run() {
    if (paused || running) return;
    running = true;
    dirty = false;
    const ticket = generation;
    const active = () => !paused && ticket === generation;
    controller = new AbortController();
    const signal = controller.signal;
    const nodes = new Map(), items = new Map(), found = new Set(), sources = new Set();
    try {
      for (const node of document.querySelectorAll(".user-card.parsed [data-variant-artwork]")) {
        if (attempted.has(node)) continue;
        let item;
        try { item = JSON.parse(node.dataset.item); } catch { continue; }
        const sku = identity(item);
        if (!sku) continue;
        if (!nodes.has(sku)) nodes.set(sku, []);
        nodes.get(sku).push(node);
        items.set(sku, Object.fromEntries(["defindex","is_australium","is_festivized","is_war_paint_tool","is_skin","paintkit_id","wear_id","paintkit_name","base_name","composite_name","resolved_name","image_url"].map(k=>[k,item[k]])));
      }
      if (!items.size) return;
      const total = items.size, pending = new Set();
      async function round(keys, resolve) {
        const response = await fetch("/api/appearance-artwork", {method:"POST",headers:{"Content-Type":"application/json"},
          body:JSON.stringify({items:keys.map(k=>items.get(k)),resolve}), signal});
        if (!response.ok) throw Error("HTTP " + response.status);
        const data = await response.json();
        if (!active()) return data;
        for (const [sku, image] of Object.entries(data.images || {})) {
          if (!nodes.has(sku) || !goodUrl.test(image.url)) continue;
          found.add(sku);
          sources.add(image.source);
          for (const node of nodes.get(sku)) show(node, image.url);
        }
        if (Array.isArray(data.pending)) {
          for (const key of keys) pending.delete(key);
          for (const key of data.pending) if (items.has(key) && !found.has(key)) pending.add(key);
        } else if (data.status === "complete") {
          for (const key of keys) pending.delete(key);
        }
        status("Artwork: " + found.size + "/" + total + " · " + data.status, sources.has("tastyrock"));
        return data;
      }
      const keys = [...items.keys()];
      // Read the entire cache before any upstream calls, across all players.
      for (let start=0; active() && start<keys.length; start+=500) {
        await round(keys.slice(start,start+500), false);
      }
      let rounds = 0;
      while (active() && mode === "live" && pending.size && rounds++ < total * 3 + 3) {
        const result = await round([...pending].slice(0,500), true);
        if (!active() || !["more","paced","complete"].includes(result.status)) break;
        if (!pending.size) break;
        await sleep(result.status === "paced" ? Math.max(1000, (result.retry_after || 1)*1000) : 1000);
      }
      if (active()) {
        for (const list of nodes.values()) for (const node of list) attempted.add(node);
        status("Artwork: " + found.size + "/" + total + (found.size === total ? " · complete" : " · partial (schema fallback)"), sources.has("tastyrock"));
      }
    } catch (e) {
      if (active() && e.name !== "AbortError") status("Variant images unavailable; using schema images");
    } finally {
      running = false;
      controller = null;
      if (dirty && !paused) schedule();
    }
  }
  function schedule() {
    dirty = true;
    if (paused || running) return;
    clearTimeout(timer);
    timer = setTimeout(run, 100);
  }
  window.variantArtwork = {
    pause() {
      paused = true; generation++; clearTimeout(timer); controller?.abort();
      status("");
    },
    resume() { paused = false; schedule(); },
    schedule
  };
  document.addEventListener("DOMContentLoaded", schedule);
})();
