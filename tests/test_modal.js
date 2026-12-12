const { JSDOM } = require('jsdom');
const fs = require('fs');

const modalCode = fs.readFileSync('static/modal.js', 'utf8');

const dom = new JSDOM('<!DOCTYPE html><dialog id="item-modal"><div id="modal-badges"></div><div class="modal-body"></div></dialog>', { runScripts: 'dangerously' });

const { window } = dom;
window.badgeIconRegistry = JSON.parse(fs.readFileSync('static/badge_icons.json', 'utf8'));
window.document.body.appendChild(window.document.getElementById('item-modal'));
const script = window.document.createElement('script');
script.textContent = modalCode;
window.document.body.appendChild(script);

const modal = window.modal;
modal.initModal();
modal.populateModal('<p>Hello</p>');
modal.openModal();
if (!window.document.getElementById('item-modal').classList.contains('open')) {
  throw new Error('Modal should have open class');
}
if (window.document.querySelector('.modal-body').innerHTML.trim() !== '<p>Hello</p>') {
  throw new Error('Modal body not updated');
}
modal.closeModal();
if (window.document.getElementById('item-modal').classList.contains('open')) {
  throw new Error('Modal should be closed');
}
modal.populateModal('<p>Hello</p>');
modal.openModal();
if (!window.document.getElementById('item-modal').classList.contains('open')) {
  throw new Error('Modal should reopen with open class');
}
if (window.document.querySelector('.modal-body').innerHTML.trim() !== '<p>Hello</p>') {
  throw new Error('Modal body not restored after reopen');
}
modal.closeModal();
modal.showItemModal('<p>Hello again</p>');
if (!window.document.getElementById('item-modal').classList.contains('open')) {
  throw new Error('showItemModal should open the modal');
}
if (!window.document.querySelector('.modal-body').innerHTML.includes('Hello again')) {
  throw new Error('showItemModal should populate modal HTML');
}
modal.renderBadges([{ icon: '🌈', title: 'Weapon color spell' }]);
if (!window.document.querySelector('#modal-badges').textContent.includes('🌈')) {
  throw new Error('Badge not rendered');
}
const html1 = modal.generateModalHTML({ spells: ['A Spell', 'B Spell'] });
if (!html1.includes('<li>A Spell</li>') || !html1.includes('<li>B Spell</li>')) {
  throw new Error('String spells not rendered');
}
const html2 = modal.generateModalHTML({
  spells: [
    { name: 'Ghosts', count: 2 },
    { name: 'Fire', count: 1 },
  ],
});
if (!html2.includes('<li>Ghosts (2)</li>')) {
  throw new Error('Spell count not shown');
}
if (!html2.includes('<li>Fire</li>')) {
  throw new Error('Spell object not rendered');
}
const htmlWearGrade = modal.generateModalHTML({
  grade_name: 'Elite Grade',
  wear_name: 'Factory New',
  wear_float: 0.042,
});
if (!htmlWearGrade.includes('Elite Grade')) {
  throw new Error('Grade badge not rendered');
}
if (!htmlWearGrade.includes('Wear:</span> <span>Factory New')) {
  throw new Error('Wear line not rendered');
}
if (!htmlWearGrade.includes('Wear Float:</span> <span>0.0420')) {
  throw new Error('Wear float line not rendered');
}
const htmlHistory = modal.generateModalHTML({ id: 123 });
if (!htmlHistory.includes('https://next.backpack.tf/item/123')) {
  throw new Error('History link missing');
}
const thTs = 1600000000;
const htmlHold = modal.generateModalHTML({ id: 123, trade_hold_expires: thTs });
const expectedDate = new Date(thTs * 1000).toLocaleString();
if (!htmlHold.includes('Tradable after:')) {
  throw new Error('Trade hold text missing');
}
if (!htmlHold.includes(expectedDate)) {
  throw new Error('Trade hold date missing');
}
const htmlStacked = modal.generateModalHTML({ id: 123, quantity: 2 });
if (htmlStacked.includes('backpack.tf')) {
  throw new Error('History link should not show for stacked items');
}
const htmlHidden = modal.generateModalHTML({ id: 123, _hidden: true });
if (htmlHidden.includes('backpack.tf')) {
  throw new Error('History link should not show for hidden items');
}
const inspect = modal.generateModalHTML({ id: '9007199254740993', display_name: 'Rocket Launcher', image_url: '/item.png' }, '76561197960287930');
if (!inspect.includes('/inventory/#440_2_9007199254740993') || !inspect.includes('width="64" height="64"')) {
  throw new Error('Compact actions, exact asset ID or artwork missing');
}
if (inspect.includes('data-copy-name') || inspect.includes('Copy name')) throw new Error('Copy name action must be absent');
const stacked = modal.generateModalHTML({ id: '123', quantity: 2 }, '76561197960287930');
if (!stacked.includes('/inventory/#440') || stacked.includes('#440_2_')) throw new Error('Stack must open inventory, not an arbitrary asset');
const invalid = modal.generateModalHTML({ id: '123' }, 'invalid');
if (invalid.includes('steamcommunity.com')) throw new Error('Invalid owner must not generate a link');
const fixture = window.document.createElement('div');
fixture.innerHTML = modal.generateModalHTML({
  base_name: 'Rocket Launcher', quality: 'Strange', item_type_name: 'Rocket Launcher',
  level: 10, origin: 'Timed Drop', craftable: true, is_australium: true, killstreak_tier: 3,
});
const more = fixture.querySelector('details.modal-more');
if (!more || more.open || !more.textContent.includes('Level: 10') || !more.textContent.includes('Type: Rocket Launcher')) throw new Error('Type and Level should be collapsed');
const stats = new URL(fixture.querySelector('.modal-pricing').href);
const actionFixture = window.document.createElement('div');
actionFixture.innerHTML = modal.generateModalHTML({ id: '123', base_name: 'Rocket Launcher', quality: 'Strange' }, '76561197960287930');
for (const [selector, icon, label] of [['.history-link', 'fa-clock-rotate-left', 'History'], ['.modal-inspect', 'fa-arrow-up-right-from-square', 'Inspect in inventory'], ['.modal-pricing', 'fa-chart-line', 'View pricing']]) {
  const action = actionFixture.querySelector(selector);
  if (!action || !action.querySelector('i.' + icon + '[aria-hidden="true"]') || action.textContent.trim() !== label) throw new Error('Missing action icon or accessible label: ' + selector);
}
if (stats.origin !== 'https://next.backpack.tf' || stats.pathname !== '/stats' ||
    stats.searchParams.get('item') !== 'Rocket Launcher' || stats.searchParams.get('quality') !== 'Strange' ||
    stats.searchParams.get('australium') !== 'true' || stats.searchParams.get('killstreakTier') !== '3') {
  throw new Error('Australium pricing URL incorrect');
}
fixture.innerHTML = modal.generateModalHTML({ base_name: 'Taunt: The Meet the Medic', quality: 'Unusual', unusual_effect_id: 3205, craftable: false });
const unusual = new URL(fixture.querySelector('.modal-pricing').href);
if (unusual.searchParams.get('priceindex') !== '3205' || unusual.searchParams.get('craftable') !== 'false' || unusual.searchParams.get('item') !== 'Taunt: The Meet the Medic') throw new Error('Unusual pricing link incorrect');
fixture.innerHTML = modal.generateModalHTML({ base_name: 'Skull Cracked War Paint', is_war_paint_tool: true, quality: 'Unusual', paintkit_name: 'Skull Cracked', wear_name: 'Field-Tested', unusual_effect_id: 703 });
const paint = new URL(fixture.querySelector('.modal-pricing').href);
if (paint.searchParams.get('item') !== 'War Paint' || paint.searchParams.get('texture') !== 'Skull Cracked' || paint.searchParams.get('wearTier') !== 'Field-Tested' || paint.searchParams.get('priceindex') !== '703') throw new Error('War Paint pricing link incorrect');
fixture.innerHTML = modal.generateModalHTML({ base_name: 'Sax Waxed Rocket Launcher', quality: 'Strange', paintkit_name: 'Sax Waxed', wear_name: 'Field-Tested', quantity: 2 });
const skin = new URL(fixture.querySelector('.modal-pricing').href);
if (skin.searchParams.get('item') !== 'Rocket Launcher' || skin.searchParams.get('texture') !== 'Sax Waxed' || fixture.querySelector('.history-link')) throw new Error('Stacked decorated pricing link incorrect');
if (modal.generateModalHTML({ base_name: 'Unknown Weapon', quality: 'Unique' }).includes('modal-pricing')) throw new Error('Unknown item must not have pricing link');
modal.closeModal();
modal.showItemModal('<p>Race</p>');
setTimeout(() => {
  if (!window.document.getElementById('item-modal').classList.contains('open')) {
    throw new Error('Modal should stay open after quick reopen');
  }
  if (!window.document.querySelector('.modal-body').innerHTML.includes('Race')) {
    throw new Error('Modal body lost content after quick reopen');
  }
  console.log('Modal tests passed');
}, 250);


const partsFixture = window.document.createElement('div');
partsFixture.innerHTML = modal.generateModalHTML({
  strange_part_details: [
    {name:'Headshot Kills',count:0},
    {name:'Dominations',count:12345},
    {name:'<img src=x onerror=alert(1)>',count:null}
  ],
  strange_builtin_counters: [{name:'Kills',count:21}]
});
const partSection = partsFixture.querySelector('#modal-strange-parts');
if (!partSection || !partSection.textContent.includes('Headshot Kills: 0') ||
    !partSection.textContent.includes('12,345') || !partSection.textContent.includes('—') ||
    partSection.querySelector('img')) throw new Error('Strange Part rendering, counts or escaping incorrect');
if (!partsFixture.querySelector('details.modal-more').textContent.includes('Kills: 21')) throw new Error('Intrinsic counter should be secondary');
if (modal.generateModalHTML({strange_part_details:[]}).includes('id="modal-strange-parts"')) throw new Error('Empty Strange Parts section');

if (!partSection.querySelector('h4 .fa-wrench')) throw new Error('Strange Parts heading must use wrench');
modal.renderBadges([{type:'strange_parts', icon:'🔧', title:'Strange Parts: Headshot Kills'}]);
if (!window.document.querySelector('#modal-badges .strange-parts-badge .fa-wrench')) throw new Error('Strange Parts badge must use wrench');

modal.renderBadges([{type:'statclock', icon:'X', title:'StatTrak'}]);
if (window.document.querySelector('#modal-badges').textContent.includes('X')) throw new Error('Obsolete StatTrak badge must not render');


const craftHeading = window.document.createElement('h3');
craftHeading.id = 'modal-title';
window.document.body.appendChild(craftHeading);
for (const [craft, expected] of [[null, ''], [0, ''], [5, ' #5'], [999, ' #999'], [1000, ''], [1001, '']]) {
  modal.updateHeader({modal_name:'Strange Stylish DeGroot',craft_number:craft});
  if (craftHeading.textContent !== 'Strange Stylish DeGroot' + expected) throw new Error('Craft suffix threshold incorrect');
}
modal.updateHeader({modal_name:'Strange Stylish DeGroot #5',craft_number:5});
if (craftHeading.textContent !== 'Strange Stylish DeGroot #5') throw new Error('Duplicated craft suffix');
if (modal.generateModalHTML({craft_number:5}).includes('Craft number:')) throw new Error('Low craft number duplicated in details');
if (!modal.generateModalHTML({craft_number:1000}).includes('#1000')) throw new Error('Large craft number missing in details');

for (const item of [{item_class:'supply_crate'}, {base_name:'War Paint Case'}, {item_type_name:'Cosmetic Case'}]) {
  if (modal.generateModalHTML({...item,grade_name:'Elite Grade'}).includes('grade-badge')) throw new Error('Container grade should be hidden');
}
for (const item of [{item_class:'tf_wearable'}, {finish_type:'war_paint'}, {finish_type:'decorated_weapon'}, {finish_type:'legacy_skin'}]) {
  if (!modal.generateModalHTML({...item,grade_name:'Elite Grade'}).includes('grade-badge')) throw new Error('Valid item grade missing');
}

modal.renderBadges([{type:'spell',icon:'✨',title:'Headless Horseshoes'},{type:'spell',icon:'🎃',title:'Pumpkin Bombs'},{type:'unusual',icon:'★',title:'Unusual'}]);
if (!window.document.querySelector('#modal-badges .fa-shoe-prints') || !window.document.querySelector('#modal-badges img[src="/static/images/icons/pumpkin.svg"]') || window.document.querySelector('#modal-badges .fa-star')) throw new Error('Semantic badge registry or unusual suppression incorrect');


// Actual card markup must be the source of truth for the modal header.
const iconCard = window.document.createElement('div');
iconCard.innerHTML = '<div class="item-badges"><span class="paint-dot" style="background-color:#b00" title="Paint: Team Spirit"></span><img class="australium-icon" src="/static/images/logos/australium.png"><span class="badge festive"><img class="festive-icon" src="/static/images/logos/festive.png"></span><span class="badge low-craft-badge">#</span><span class="badge" data-icon="›››"><span class="chevron-icon" style="color:#ff0">›››</span></span><span class="badge strange-parts-badge" data-badge-type="strange_parts"><i class="fa-solid fa-wrench"></i></span><span class="badge semantic-badge" data-badge-type="spell"><i class="fa-solid fa-shoe-prints"></i></span><img class="badge-icon" src="/paint.png"><span data-icon="★"><i class="fa-star"></i></span><span data-icon="🎨">🎨</span></div><img class="statclock-badge" src="/clock.png">';
modal.renderBadges([], iconCard);
const badgeRow = window.document.querySelector('#modal-badges');
for (const selector of ['.paint-dot','.australium-icon','.festive-icon','.low-craft-badge','.chevron-icon','.fa-wrench','.fa-shoe-prints','.badge-icon','.statclock-badge']) {
  if (!badgeRow.querySelector(selector)) throw new Error('Missing synchronized badge: '+selector);
}
if (badgeRow.querySelector('.fa-star,[data-icon="🎨"]')) throw new Error('Redundant quality/paint icon rendered');
if (badgeRow.querySelector('.paint-dot').style.backgroundColor !== iconCard.querySelector('.paint-dot').style.backgroundColor) throw new Error('Paint color differs from card');
if (iconCard.querySelectorAll('.item-badges > *').length !== 10) throw new Error('Original card badges were moved');
const emptyCard = window.document.createElement('div');
emptyCard.innerHTML = '<div class="item-badges"></div>';
modal.renderBadges([], emptyCard);
if (!badgeRow.hidden || badgeRow.children.length) throw new Error('Empty modal badge row should be hidden');
