/**
 * Number of unseen results waiting below the viewport.
 * @type {number}
 */
let pendingResults = 0;

/** Button used to jump to newly appended cards. */
const jumpBtn = document.getElementById("jump-btn");

/**
 * Update visibility and text of the jump button.
 * @returns {void}
 */
function updateJumpButton() {
  if (!jumpBtn) return;
  if (pendingResults > 0) {
    jumpBtn.textContent = `New results — Jump ↓ (${pendingResults})`;
    jumpBtn.classList.remove("hidden");
  } else {
    jumpBtn.classList.add("hidden");
  }
}

jumpBtn?.addEventListener("click", () => {
  window.scrollTo({ top: document.body.scrollHeight, behavior: "smooth" });
  pendingResults = 0;
  updateJumpButton();
});

window.addEventListener("scroll", () => {
  if (window.innerHeight + window.scrollY >= document.body.offsetHeight - 5) {
    pendingResults = 0;
    updateJumpButton();
  }
});

/**
 * Append a user card to the specified bucket.
 * Keeps public cards before private ones in the Completed bucket and
 * auto-scrolls if the bucket bottom is visible; otherwise tracks unseen cards.
 *
 * @param {HTMLElement} card - Rendered user card element.
 * @param {string} containerId - ID of the bucket container.
 * @returns {void} No return value.
 * @example
 * addCardToBucket(cardEl, "completed-container");
 */
function addCardToBucket(card, containerId, {preview = false, replacing = false} = {}) {
  const container = document.getElementById(containerId);
  if (!container || !card) return;
  const atBottom =
    container.getBoundingClientRect().bottom <= window.innerHeight + 5;

  // For Completed bucket, keep public first and private last
  if (containerId === "completed-container") {
    const isPrivate = card.classList.contains("private");
    if (isPrivate) {
      // Private cards always go to the very end
      container.appendChild(card);
    } else {
      // Insert before the first private card, if any; otherwise append
      const firstPrivate = container.querySelector(".user-card.private");
      if (firstPrivate) {
        container.insertBefore(card, firstPrivate);
      } else {
        container.appendChild(card);
      }
    }
  } else {
    container.appendChild(card);
  }

  if (window.attachHandlers) {
    window.attachHandlers();
  }
  if (window.refreshLazyLoad) {
    window.refreshLazyLoad(card);
  }
  if (!preview) window.variantArtwork?.schedule();
  if (replacing || preview) return;
  if (atBottom) {
    card.scrollIntoView({ behavior: "smooth", block: "end" });
  } else {
    pendingResults += 1;
    updateJumpButton();
  }
}

// Expose for reuse in other modules
window.addCardToBucket = addCardToBucket;

/**
 * Fetch a batch of user cards and append each result to its bucket.
 *
 * @param {string[]} ids - Steam identifiers.
 * @returns {Promise<void>} Resolves when the batch is processed.
 */
async function fetchUserCards(ids, onCard = () => {}) {
  const resp = await fetch("/api/users/stream", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ ids, progressive: true }),
  });
  if (!resp.ok) throw new Error("Scan request failed");
  if (!resp.body?.getReader) throw new Error("Streaming is unavailable");
  const reader = resp.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let done = false;
  // Yield a browser frame between cards/chunks even if the network coalesces
  // several NDJSON events into a single read. Timeout also works in hidden tabs.
  const paint = () => new Promise(resolve => {
    let done = false;
    const finish = () => { if (!done) { done = true; clearTimeout(timer); resolve(); } };
    const timer = setTimeout(finish, 50);
    if (window.requestAnimationFrame) requestAnimationFrame(() => requestAnimationFrame(finish));
    else setTimeout(finish, 0);
  });
  async function handleLine(line) {
    if (!line.trim()) return;
    const event = JSON.parse(line);
    if (event.type === "error") throw new Error(event.message);
    if (event.type === "done") done = true;
    if (event.type === "items") {
      const card = document.getElementById("user-" + event.steamid);
      const inventory = card?.querySelector(".inventory-container");
      if (!inventory) return;
      inventory.insertAdjacentHTML("beforeend", event.html);
      const progress = card.querySelector(".inventory-progress");
      if (progress) progress.textContent = "Processing " + event.processed + "/" + event.total;
      const input = card.querySelector(".user-search");
      if (input?.value) input.dispatchEvent(new Event("input"));
      window.refreshLazyLoad?.(card);
      await paint();
      return;
    }
    if (event.type !== "card" && event.type !== "preview") return;
    const wrapper = document.createElement("div");
    wrapper.innerHTML = event.html;
    const card = wrapper.firstElementChild;
    if (!card) return;
    const previous = document.getElementById(card.id);
    const search = previous?.querySelector(".user-search")?.value || "";
    const scroll = previous?.querySelector(".inventory-container")?.scrollLeft || 0;
    const containerId = card.classList.contains("failed")
      ? "failed-container"
      : "completed-container";
    if (previous && previous.parentElement?.id === containerId) {
      previous.replaceWith(card);
      window.attachHandlers?.();
      window.refreshLazyLoad?.(card);
    } else {
      previous?.remove();
      addCardToBucket(card, containerId, {preview: event.type === "preview", replacing: !!previous});
    }
    const input = card.querySelector(".user-search");
    if (input && search) { input.value = search; input.dispatchEvent(new Event("input")); }
    const inventory = card.querySelector(".inventory-container");
    if (inventory) inventory.scrollLeft = scroll;
    if (event.type === "card") onCard(event);
    await paint();
  }
  try {
    while (true) {
      const chunk = await reader.read();
      if (chunk.done) break;
      buffer += decoder.decode(chunk.value, { stream: true });
      let newline;
      while ((newline = buffer.indexOf("\n")) !== -1) {
        const line = buffer.slice(0, newline);
        buffer = buffer.slice(newline + 1);
        await handleLine(line);
      }
    }
    buffer += decoder.decode();
    if (buffer.trim()) await handleLine(buffer);
    if (!done) throw new Error("Scan ended before completion");
  } finally {
    await reader.cancel().catch(() => {});
    reader.releaseLock();
  }
}

/**
 * Extract valid Steam IDs from raw text input.
 *
 * @param {string} text - Raw user-provided input.
 * @returns {string[]} Array of unique Steam IDs.
 */
function extractSteamIds(text) {
  const tokens = text.trim().split(/[\s,]+/);
  const steam2 = /^STEAM_0:[01]:\d+$/;
  const steam3 = /^\[U:1:\d+\]$/;
  const steam64 = /^\d{17}$/;
  const ids = [];
  const seen = new Set();
  for (const token of tokens) {
    if (!token) continue;
    if (steam2.test(token) || steam3.test(token) || steam64.test(token)) {
      if (!seen.has(token)) {
        seen.add(token);
        ids.push(token);
      }
    }
  }
  const profileUrls = /(?:https?:\/\/)?(?:www\.)?steamcommunity\.com\/profiles\/(\d{17})(?!\d)/gi;
  for (const match of text.matchAll(profileUrls)) {
    if (!seen.has(match[1])) { seen.add(match[1]); ids.push(match[1]); }
  }
  const vanityUrls = /(?:https?:\/\/)?(?:www\.)?steamcommunity\.com\/id\/([A-Za-z0-9_-]{2,32})\/?/gi;
  for (const match of text.matchAll(vanityUrls)) {
    if (!seen.has(match[1])) {
      seen.add(match[1]);
      ids.push(match[1]);
    }
  }
  return ids;
}

/**
 * Handle submission of the scan form.
 * Clears existing results, shows the progress toast, and
 * concurrently fetches each requested inventory.
 *
 * @param {SubmitEvent} e - Form submission event.
 * @returns {Promise<void>} Resolves when all scans complete.
 * @example
 * form.addEventListener("submit", handleSubmit);
 */
async function handleSubmit(e) {
  e.preventDefault();
  const completed = document.getElementById("completed-container");
  const failed = document.getElementById("failed-container");
  const text = document.getElementById("steamids").value || "";
  const ids = extractSteamIds(text);
  const total = ids.length;
  if (total === 0) {
    const error = document.getElementById("scan-error");
    if (error) { error.textContent = "Enter a Steam ID or Steam Community profile link."; error.hidden = false; }
    return;
  }
  if (completed) completed.innerHTML = "";
  if (failed) failed.innerHTML = "";
  window.variantArtwork?.pause();

  if (window.updateScanToast) {
    window.updateScanToast(0, total);
  }

  const results = document.getElementById("results");
  if (results) {
    results.classList.add("show");
  }

  let current = 0;
  const batchSize = 100;
  const submit = e.currentTarget?.querySelector('[type="submit"]');
  if (submit) submit.disabled = true;
  const error = document.getElementById("scan-error");
  if (error) error.hidden = true;
  try {
    for (let start = 0; start < total; start += batchSize) {
      const batch = ids.slice(start, start + batchSize);
      await fetchUserCards(batch, () => {
        current += 1;
        if (window.updateScanToast) window.updateScanToast(current, total);
      });
      current = start + batch.length;
      if (window.updateScanToast) window.updateScanToast(current, total);
    }
  } catch (err) {
    console.error("Scan interrupted", err);
    if (error) {
      error.textContent = "Scan interrupted. Completed results have been kept; submit again to retry.";
      error.hidden = false;
    }
  } finally {
    if (submit) submit.disabled = false;
    if (window.hideScanToast) window.hideScanToast();
    window.variantArtwork?.resume();
  }
}

document.addEventListener("DOMContentLoaded", () => {
  const form = document.querySelector("form.input-form");
  if (form) {
    form.addEventListener("submit", handleSubmit);
  }
});
