// Browser-only search/filtering. Keep local per-player search independent.
(function () {
  function setup() {
    const panel = document.getElementById("inventory-filters");
    const results = document.getElementById("results");
    const input = document.getElementById("global-item-search");
    if (!panel || !results || !input) return;
    const selected = new Set();
    const cache = new WeakMap();
    let frame = 0;
    const buttons = [...panel.querySelectorAll("[data-filter]")];
    const count = document.getElementById("filter-count");
    const sortButtons = [...panel.querySelectorAll("[data-player-sort]")];
    const order = new Map();
    let sequence = 0, sortKey = "", descending = true;
    const numeric = value => value !== null && value !== undefined && value !== "" && Number.isFinite(Number(value)) && Number(value) >= 0 ? Number(value) : null;
    const format = value => value.toLocaleString("en-US", {maximumFractionDigits:2});
    function setSummary(card, summary, total, counts, priced, refined) {
      if (!summary) return;
      summary.hidden = card.classList.contains("failed") || card.classList.contains("private") || !total;
      if (summary.hidden) return;
      const rate = numeric(card.dataset.keyRef || results.dataset.keyRef);
      const value = priced ? (rate > 0 ? format(Math.floor(refined / rate)) + (Math.floor(refined / rate) === 1 ? " key" : " keys") : format(refined) + " ref") : "—";
      const label = summary.querySelector('[data-summary="value"]');
      if (label) {
        label.textContent = value;
        label.title = priced + " of " + total + " inventory items have cached suggested prices; excludes unknown prices and collector premiums.";
      }
      for (const [key, amount] of Object.entries({items:total,...counts})) {
        const el = summary.querySelector('[data-summary="' + key + '"]');
        if (el) el.textContent = format(amount);
        if (el && key !== "items") el.parentElement.hidden = !amount;
      }
      const special = summary.querySelector(".summary-special");
      if (special) special.hidden = !Object.values({spells:counts.spells,craft:counts.craft}).some(Boolean);
    }
    function sortPlayers(metrics) {
      const bucket = document.getElementById("completed-container");
      if (!bucket) return;
      const current = [...bucket.children].filter(el => el.matches(".user-card"));
      for (const card of current) {
        const id = card.dataset.steamid || card.id || card;
        if (!order.has(id)) order.set(id, sequence++);
      }
      const rank = card => card.classList.contains("private") ? 2 : card.classList.contains("processing") ? 1 : 0;
      const sorted = [...current].sort((a,b) => {
        const r = rank(a) - rank(b);
        if (r) return r;
        const original = order.get(a.dataset.steamid || a.id || a) - order.get(b.dataset.steamid || b.id || b);
        if (!sortKey) return original;
        const x = metrics.get(a)?.[sortKey] ?? null;
        const y = metrics.get(b)?.[sortKey] ?? null;
        if (x === null || y === null) return x === y ? original : x === null ? 1 : -1;
        return (descending ? y-x : x-y) || original;
      });
      if (current.some((card,i)=>card!==sorted[i])) {
        // Only move out-of-order nodes, preserving scroll and event handlers.
        for (let i=0;i<sorted.length;i++) {
          const currentAt = bucket.children[i];
          if (currentAt !== sorted[i]) bucket.insertBefore(sorted[i], currentAt || null);
        }
      }
    }
    function metadata(wrapper) {
      if (cache.has(wrapper)) return cache.get(wrapper);
      const card = wrapper.querySelector(".item-card");
      let item = {};
      try { item = JSON.parse(card?.dataset.item || "{}"); } catch {}
      const tags = new Set();
      if (item.is_unusual || item.quality === "Unusual" || item.unusual_effect_id) tags.add("unusual");
      if (item.is_strange || item.quality === "Strange" || item.has_strange_tracking) tags.add("strange");
      if (item.is_australium) tags.add("australium");
      if (Array.isArray(item.spells) && item.spells.length) tags.add("spells");
      if (Array.isArray(item.strange_parts) && item.strange_parts.length) tags.add("parts");
      if (item.is_war_paint_tool || ["war_paint", "decorated_weapon"].includes(item.finish_type)) tags.add("warpaint");
      if (item.finish_type === "legacy_skin") tags.add("decorated");
      if (Number(item.killstreak_tier) > 0) tags.add("killstreak");
      if (Number(item.craft_number) > 0) tags.add("craft");
      const text = [wrapper.dataset.name, card?.title, item.display_name, item.base_name, item.quality,
        item.unusual_effect_name, item.paintkit_name, item.wear_name, item.grade_name,
        item.paint_name, item.sheen_name, item.killstreak_effect, item.custom_name,
        item.target_weapon_name, item.sku, item.craft_number,
        ...(Array.isArray(item.spells) ? item.spells.map(s => typeof s === "string" ? s : s?.name) : []),
        ...(Array.isArray(item.strange_parts) ? item.strange_parts : [])
      ].filter(v => v != null).join(" ").toLowerCase();
      const quantity = Number(item.quantity);
      if (Number(item.craft_number) > 0 && Number(item.craft_number) < 1000) tags.add("lowcraft");
      const value = {tags, text, price: numeric(item.price?.value_raw), quantity: Number.isSafeInteger(quantity) && quantity > 0 ? quantity : 1};
      cache.set(wrapper, value);
      return value;
    }
    function apply() {
      frame = 0;
      const terms = input.value.trim().toLowerCase().split(/\s+/).filter(Boolean);
      let total = 0, matching = 0;
      const cards = results.querySelectorAll(".user-card");
      const metrics = new Map();
      if (!cards.length) order.clear();
      for (const card of cards) {
        let ownTotal = 0, ownMatching = 0, priced = 0, refined = 0;
        const counts = {unusual:0, spells:0, craft:0};
        for (const wrapper of card.querySelectorAll(".item-wrapper")) {
          const m = metadata(wrapper);
          // Selected categories are OR; text is AND across search terms.
          const visible = (!selected.size || [...selected].some(tag => m.tags.has(tag))) &&
            terms.every(term => m.text.includes(term));
          wrapper.classList.toggle("global-filter-hidden", !visible);
          ownTotal += m.quantity;
          if (m.price !== null) { priced += m.quantity; refined += m.price * m.quantity; }
          for (const tag of ["unusual","spells"]) if (m.tags.has(tag)) counts[tag] += m.quantity;
          if (m.tags.has("lowcraft")) counts.craft += m.quantity;
          if (visible && wrapper.style.display !== "none") ownMatching += m.quantity;
        }
        total += ownTotal;
        matching += ownMatching;
        metrics.set(card, {hours:numeric(card.dataset.playtime),value:priced ? refined : null});
        setSummary(card, card.querySelector(".player-summary"), ownTotal, counts, priced, refined);
        const label = card.querySelector(".inventory-match-count");
        if (label) label.textContent = ownTotal ? (ownMatching === ownTotal ? ownTotal + " items" : ownMatching + "/" + ownTotal + " items") : "";
      }
      sortPlayers(metrics);
      for (const button of sortButtons) {
        const active = button.dataset.playerSort === sortKey;
        button.setAttribute("aria-pressed", String(active));
        button.title = active ? (descending ? "Highest first; click for lowest first" : "Lowest first; click to reset") : "Sort highest first";
        const icon = button.querySelector(".sort-direction");
        if (icon) { icon.classList.toggle("fa-arrow-up", active && !descending); icon.classList.toggle("fa-arrow-down", !active || descending); }
      }
      panel.hidden = !cards.length;
      if (count) count.textContent = matching.toLocaleString() + " of " + total.toLocaleString() + " items";
      for (const button of buttons) button.setAttribute("aria-pressed", String(button.dataset.filter === "all" ? !selected.size : selected.has(button.dataset.filter)));
    }
    function schedule() {
      if (!frame) frame = requestAnimationFrame(apply);
    }
    panel.addEventListener("click", event => {
      const sort = event.target.closest("[data-player-sort]");
      if (sort) {
        const key = sort.dataset.playerSort;
        if (key !== sortKey) { sortKey = key; descending = true; }
        else if (descending) descending = false;
        else { sortKey = ""; descending = true; }
        schedule();
        return;
      }
      const button = event.target.closest("[data-filter]");
      if (!button) return;
      const key = button.dataset.filter;
      if (key === "all") selected.clear();
      else if (selected.has(key)) selected.delete(key);
      else selected.add(key);
      schedule();
    });
    input.addEventListener("input", schedule);
    input.addEventListener("search", schedule);
    results.addEventListener("input", schedule);
    results.addEventListener("search", schedule);
    new MutationObserver(records => {
      if (records.some(record => [...record.addedNodes, ...record.removedNodes].some(n =>
        n.nodeType === 1 && (n.matches(".user-card,.item-wrapper") || n.querySelector(".user-card,.item-wrapper"))))) schedule();
    }).observe(results, {childList:true, subtree:true});
    apply();
  }
  document.addEventListener("DOMContentLoaded", setup);
})();
