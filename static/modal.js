(function (global) {
  let initialized = false;
  let closeTimer = null;

  function getModal() {
    return document.getElementById('item-modal');
  }

  function getBody() {
    const modal = getModal();
    return modal ? modal.querySelector('.modal-body') : null;
  }

  function openModal() {
    const modal = getModal();
    if (!modal) return;
    if (closeTimer) {
      clearTimeout(closeTimer);
      closeTimer = null;
    }
    if (typeof modal.showModal === 'function') {
      modal.showModal();
    } else {
      modal.style.display = 'block';
    }
    modal.classList.add('open');
  }

  function populateModal(html) {
    const body = getBody();
    if (body) body.innerHTML = html;
  }

  function closeModal() {
    const modal = getModal();
    if (!modal) return;
    modal.classList.remove('open');
    closeTimer = setTimeout(() => {
      if (typeof modal.close === 'function') {
        modal.close();
      } else {
        modal.style.display = 'none';
      }
      const body = getBody();
      if (body) body.innerHTML = '';
      closeTimer = null;
    }, 200);
  }

  function updateModal(html) {
    populateModal(html);
  }

  function escapeHtml(str) {
    return String(str || '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  /**
   * Return the CSS class suffix for a grade label.
   *
   * @param {string|null|undefined} gradeName - Grade label from enriched item data.
   * @returns {string} Safe CSS suffix, or an empty string when grade is missing.
   */
  function gradeClassSuffix(gradeName) {
    if (!gradeName) return '';
    return String(gradeName).toLowerCase().replace(/\s+/g, '-');
  }

  function numericId(value) {
    if (typeof value === 'number' && !Number.isSafeInteger(value)) return '';
    const id = String(value ?? '');
    return /^[1-9]\d*$/.test(id) ? id : '';
  }

  // Stats pages identify an item variant, rather than an individual asset.
  function pricingUrl(data) {
    const quality = typeof data.quality === 'string' ? data.quality.trim() : '';
    let item = data.is_war_paint_tool ? 'War Paint' : (data.base_weapon || data.base_name || '');
    if (typeof item !== 'string' || !quality || /^(unknown(?: weapon)?|normal)$/i.test(quality)) return '';
    item = item.trim();
    if (!item || /^unknown(?: weapon)?$/i.test(item)) return '';
    const texture = data.paintkit_name || data.skin_name || data.warpaint_name;
    if (!data.is_war_paint_tool && typeof texture === 'string' &&
        item.toLowerCase().startsWith(texture.toLowerCase() + ' ')) {
      item = item.slice(texture.length + 1);
    }
    if (data.is_australium) item = item.replace(/^Australium /i, '');
    if (!item) return '';
    const params = new URLSearchParams({ item, quality });
    if (typeof data.craftable === 'boolean') params.set('craftable', String(data.craftable));
    if (data._hidden) params.set('tradable', 'false');
    if (data.is_australium) params.set('australium', 'true');
    const tier = Number(data.killstreak_tier);
    if ([1, 2, 3].includes(tier)) params.set('killstreakTier', String(tier));
    if (data.is_festivized) params.set('festivized', 'true');
    if (typeof texture === 'string' && texture.trim()) params.set('texture', texture.trim());
    if (data.wear_name) params.set('wearTier', data.wear_name);
    const effect = numericId(data.unusual_effect_id || (data.unusual_effect && data.unusual_effect.id));
    const target = numericId(data.target_weapon_defindex);
    if (effect) params.set('priceindex', effect);
    else if (data.killstreak_tool_type && target && [1, 2, 3].includes(tier)) {
      params.set('priceindex', tier + '-' + target);
    }
    return 'https://next.backpack.tf/stats?' + params.toString();
  }

  function generateModalHTML(data, ownerId) {
    if (!data) return '';
    const esc = escapeHtml;
    const attrs = [];
    const secondary = [];
    const row = (label, value) => '<div class="modal-attribute"><span class="modal-label">' + esc(label) + ':</span> <span>' + value + '</span></div>';

    const tierMap = { 1: 'Killstreak', 2: 'Specialized', 3: 'Professional' };
    const tierName = data.killstreak_tier ? tierMap[data.killstreak_tier] || data.killstreak_tier : null;
    const hasKsInfo = tierName || data.sheen || data.killstreak_effect;
    if (hasKsInfo) {
      let info = '<div class="killstreak-info">';
      if (tierName) {
        info += '<span class="killstreak-tier">' + esc(tierName) + '</span>';
      }
      if (data.sheen) {
        info += '<span class="sheen">';
        const bgStyle = data.sheen_gradient_css || `background-color:${esc(data.sheen_color || '#ccc')}`;
        info += `<span class="sheen-dot" style="${bgStyle}"></span>` + esc(data.sheen) + '</span>';
      }
      if (data.killstreak_effect) {
        info += '<span class="killstreaker">| ' + esc(data.killstreak_effect) + '</span>';
      }
      info += '</div>';
      attrs.push(info);
    }

    if (data.unusual_effect) {
      const name = typeof data.unusual_effect === 'object'
        ? data.unusual_effect.name
        : data.unusual_effect;
      if (name) {
        attrs.push(row('Unusual Effect', esc(name)));
      }
    }

    ;[
      [
        'Craftable',
        typeof data.craftable === 'boolean'
          ? data.craftable
            ? 'Craftable'
            : 'Uncraftable'
          : null,
      ],
    ].forEach(([label, value]) => {
      if (!value) return;
      attrs.push(row(label, esc(value)));
    });

    if (data.item_type_name) secondary.push(row('Type', esc(data.item_type_name)));
    if (data.level !== undefined && data.level !== null && data.level !== '') secondary.push(row('Level', esc(String(data.level))));
    if (data.origin) secondary.push(row('Origin', esc(data.origin)));
    if (data.paint_name) {
      let html = '<div>';
      if (data.paint_hex) {
        html += '<span class="paint-dot" style="background:' + esc(data.paint_hex) + '"></span>';
      }
      html += 'Paint: ' + esc(data.paint_name) + '</div>';
      attrs.push(html);
    }

    if (data.wear_name) attrs.push(row('Wear', esc(data.wear_name)));
    if (data.wear_float !== undefined && data.wear_float !== null) {
      if (Number.isFinite(Number(data.wear_float))) secondary.push(row('Wear Float', esc(Number(data.wear_float).toFixed(4))));
    }

    if (data.paintkit_name) {
      const label = data.finish_type === 'legacy_skin' ? 'Skin' :
        data.finish_type === 'war_paint' ? 'War Paint' :
        data.finish_type === 'decorated_weapon' ? 'War Paint / Skin' : 'Paintkit';
      attrs.push(row(label, esc(data.paintkit_name)));
    }
    const itemClass = String(data.item_class || '').toLowerCase();
    const itemType = String(data.item_type_name || '').toLowerCase();
    const baseName = String(data.base_name || data.display_name || '').toLowerCase();
    const container = ['supply_crate','crate','case','container','tool_crate'].includes(itemClass) ||
      /\b(?:case|crate)\b/.test(itemType) || ['#tf_tool_crate','#tf_supply_crate'].includes(itemType) ||
      / (?:case|crate)(?:$| #)/.test(baseName);
    if (data.grade_name && !container) {
      const cls = gradeClassSuffix(data.grade_name);
      attrs.push(
        '<div>Grade: <span class="meta-badge grade-badge grade-' + esc(cls) + '">' + esc(data.grade_name) + '</span></div>',
      );
    }

    if (data.crate_series || data.crate_series_name) secondary.push(row('Crate series', esc(data.crate_series_name || '#' + data.crate_series)));
    if (Number.isSafeInteger(Number(data.craft_number)) && Number(data.craft_number) >= 1000) secondary.push(row('Craft number', esc('#' + data.craft_number)));
    if (data.target_weapon_name) attrs.push(row('Target item', esc(data.target_weapon_name)));
    if (Array.isArray(data.used_by_classes) && data.used_by_classes.length) secondary.push(row('Classes', esc(data.used_by_classes.join(', '))));
    if (data.slot_type) secondary.push(row('Slot', esc(data.slot_type)));
    if (data.sku) secondary.push(row('SKU', esc(data.sku)));
    if (Array.isArray(data.fabricator_requirements) && data.fabricator_requirements.length) {
      secondary.push('<div><strong>Parts required</strong><ul>' +
        data.fabricator_requirements.map(p => '<li>' + esc(p.part) + ' × ' + esc(p.qty) + '</li>').join('') + '</ul></div>');
    }

    if (data.custom_description) attrs.push(row('Custom description', esc(data.custom_description)));
    if (data.is_festivized || (Array.isArray(data.attributes) && data.attributes.some(a => Number(a?.defindex) === 2053))) attrs.push('<div data-row="festivized" class="modal-attribute">Festivized</div>');
    if (data.price_string || data.formatted_price) attrs.push(row('Price', esc(data.price_string || data.formatted_price)));


    const parts = Array.isArray(data.strange_part_details) ? data.strange_part_details : [];
    const counters = Array.isArray(data.strange_builtin_counters) ? data.strange_builtin_counters : [];
    const counterValue = value => Number.isSafeInteger(value) && value >= 0
      ? esc(value.toLocaleString('en-US')) : '—';
    for (const counter of counters) {
      if (counter && counter.name) secondary.push(row(counter.name, counterValue(counter.count)));
    }
    if (parts.some(part => part && part.name)) {
      attrs.push('<section class="modal-strange-parts" id="modal-strange-parts"><h4><i class="fa-solid fa-wrench" aria-hidden="true"></i> Strange Parts</h4>' +
        parts.filter(part => part && part.name).map(part => row(part.name, counterValue(part.count))).join('') + '</section>');
    }

    let spells = '';
    if (Array.isArray(data.spells) && data.spells.length) {
      spells += '<h4 id="modal-spells">Spells</h4><ul>';
      data.spells.forEach(sp => {
        let name = '';
        let count = null;
        if (typeof sp === 'string') {
          name = sp;
        } else if (sp && typeof sp === 'object') {
          name = sp.name || '';
          count = sp.count;
        } else {
          name = String(sp || '');
        }
        let line = esc(name);
        if (count && count > 1) {
          line += ' (' + esc(count) + ')';
        }
        spells += '<li>' + line + '</li>';
      });
      spells += '</ul>';
    }

    const itemId = numericId(data.id);
    const owner = numericId(ownerId);
    const single = !data.quantity || Number(data.quantity) <= 1;
    const actions = [];
    if (itemId && single && !data._hidden) {
      actions.push('<a class="modal-action history-link" target="_blank" rel="noopener noreferrer" href="https://next.backpack.tf/item/' + itemId + '"><i class="fa-solid fa-clock-rotate-left" aria-hidden="true"></i><span>History</span></a>');
    }
    if (data.trade_hold_expires) {
      attrs.push(row('Tradable after', esc(new Date(data.trade_hold_expires * 1000).toLocaleString())));
    }
    if (owner && /^\d{17}$/.test(owner)) {
      const fragment = itemId && single && !data._hidden ? '440_2_' + itemId : '440';
      const label = fragment === '440' ? 'Open inventory' : 'Inspect in inventory';
      actions.push('<a class="modal-action modal-inspect" target="_blank" rel="noopener noreferrer" href="https://steamcommunity.com/profiles/' + owner + '/inventory/#' + fragment + '"><i class="fa-solid fa-arrow-up-right-from-square" aria-hidden="true"></i><span>' + label + '</span></a>');
    }

    const statsUrl = pricingUrl(data);
    if (statsUrl) actions.push('<a class="modal-action modal-pricing" target="_blank" rel="noopener noreferrer" href="' + esc(statsUrl) + '"><i class="fa-solid fa-chart-line" aria-hidden="true"></i><span>View pricing</span></a>');

    const details = attrs.join('') + spells;
    const more = secondary.length ? '<details class="modal-more"><summary>More item information</summary>' + secondary.join('') + '</details>' : '';
    const imgTag = data.image_url ? '<img class="modal-item-image" src="' + esc(data.image_url) + '" width="64" height="64" alt="">' : '';
    const effect = numericId(data.unusual_effect_id);
    const particle = effect ? '<img class="modal-item-particle" src="/static/images/effects/' + effect + '.png" width="64" height="64" alt="" aria-hidden="true">' : '';
    return '<div class="modal-item-layout">' + (imgTag || particle ? '<div class="modal-artwork">' + particle + imgTag + '</div>' : '') + '<div id="modal-details" class="modal-details">' + details + more + '</div></div>' +
      (actions.length ? '<div class="modal-actions">' + actions.join('') + '</div>' : '');
  }

  function updateHeader(data) {
    const title = document.getElementById('modal-title');
    const custom = document.getElementById('modal-custom-name');
    const effectBox = document.getElementById('modal-effect');

    if (title) {
      let text = '';
      if (data.killstreak_name) {
        if (["Specialized", "Professional"].includes(data.killstreak_name)) {
          text += data.killstreak_name + ' Killstreak ';
        } else {
          text += data.killstreak_name + ' ';
        }
      }
      text += data.display_name || data.composite_name || data.name || '';
      let heading = data.modal_name || text.trim();
      const craft = Number(data.craft_number);
      if (Number.isSafeInteger(craft) && craft > 0 && craft < 1000 && !heading.endsWith(' #' + craft)) {
        heading += ' #' + craft;
      }
      title.textContent = heading;
      title.style.color = /^#[0-9a-f]{6}$/i.test(data.quality_color || '') ? data.quality_color : '';
    }

    if (custom) custom.textContent = data.custom_name || '';
    let effectText = '';
    if (data.unusual_effect) {
      effectText = typeof data.unusual_effect === 'object'
        ? data.unusual_effect.name || ''
        : data.unusual_effect;
    }
    if (effectBox) effectBox.textContent = effectText;
  }

  function renderBadges(badges, card) {
    const box = document.getElementById('modal-badges');
    if (!box) return;
    box.replaceChildren();
    const bindDetail = (node, type) => {
      if (type !== 'strange_parts' && type !== 'spell') return;
      node.classList.add('modal-detail-badge');
      node.addEventListener('click', () => {
        const sec = document.getElementById(type === 'strange_parts' ? 'modal-strange-parts' : 'modal-spells');
        if (sec && typeof sec.scrollIntoView === 'function') sec.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
      });
    };
    // Reuse the actual server-rendered card badges rather than rebuilding
    // a second icon set from the underlying item metadata.
    const source = card?.querySelector('.item-badges');
    if (source) {
      const tracking = Array.from(card.children).find(node => node.classList.contains('statclock-badge'));
      if (tracking) box.appendChild(tracking.cloneNode(true));
      for (const node of source.children) {
        if (['unusual','paint'].includes(node.dataset.badgeType) || ['★','🎨'].includes(node.dataset.icon) || node.querySelector('.fa-star')) continue;
        const badge = node.cloneNode(true);
        bindDetail(badge, badge.dataset.badgeType);
        box.appendChild(badge);
      }
      box.hidden = !box.children.length;
      return;
    }
    (badges || []).forEach(b => {
      if (!b || !b.icon || ['statclock','unusual','paint'].includes(b.type) || ['★','🎨'].includes(b.icon)) return;
      const span = document.createElement('span');
      span.className = 'badge';
      span.dataset.icon = b.icon;
      if (b.type === 'strange_parts') {
        span.classList.add('strange-parts-badge');
        span.style.color = '#CF6A32';
        span.setAttribute('aria-label', b.title || 'Strange Parts');
        const icon = document.createElement('i');
        icon.className = 'fa-solid fa-wrench';
        icon.setAttribute('aria-hidden', 'true');
        span.appendChild(icon);
      } else {
        const registry = global.badgeIconRegistry || {};
        const style = (registry.spells || {})[b.title] || (registry.icons || {})[b.icon];
        if (style && (style.fa || style.image)) {
          span.classList.add('semantic-badge');
          span.style.color = style.color;
          span.setAttribute('aria-label', b.title || '');
          const icon = document.createElement(style.fa ? 'i' : 'img');
          if (style.fa) icon.className = 'fa-solid fa-' + style.fa;
          else { icon.className = 'semantic-badge-image'; icon.src = style.image; icon.alt = ''; }
          icon.setAttribute('aria-hidden', 'true');
          span.appendChild(icon);
        } else {
          span.textContent = b.icon;
          if (b.color) span.style.color = b.color;
        }
      }
      span.title = b.title || '';
      bindDetail(span, b.type);
      box.appendChild(span);
    });
    box.hidden = !box.children.length;
  }

  function setParticleBackground(effectId) {
    const box = document.getElementById('modal-effect-bg');
    if (!box) return;
    if (effectId) {
      const url = '/static/images/effects/' + effectId + '.png';
      box.innerHTML = '<img src="' + url + '" alt="">';
    } else {
      box.innerHTML = '';
    }
  }

  function showItemModal(html) {
    if (!html) {
      console.warn('Empty modal HTML!');
      return;
    }
    populateModal(html);
    openModal();
  }

  function initModal() {
    if (initialized) return;
    const modal = getModal();
    if (!modal) return;
    modal.addEventListener('click', e => {
      if (e.target === modal || e.target.closest('[data-modal-close]')) {
        closeModal();
        return;
      }
    });
    document.addEventListener('keydown', e => {
      if (e.key === 'Escape') closeModal();
    });
    initialized = true;
  }

  global.modal = {
    initModal,
    openModal,
    closeModal,
    populateModal,
    renderBadges,
    showItemModal,
    generateModalHTML,
    updateHeader,
    setParticleBackground,
  };
})(window);
