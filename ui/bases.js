'use strict';

function openBasePicker() {
  const current = data.items[0]?.base;
  const groups = ['Armour', 'One-handed', 'Two-handed', 'Off-hand', 'Jewellery'];
  const defences = {
    str_armour: ['STR', 'Armour'], dex_armour: ['DEX', 'Evasion'], int_armour: ['INT', 'Energy Shield'],
    str_dex_armour: ['STR / DEX', 'Armour and Evasion'], str_int_armour: ['STR / INT', 'Armour and Energy Shield'],
    dex_int_armour: ['DEX / INT', 'Evasion and Energy Shield'],
    str_dex_int_armour: ['STR / DEX / INT', 'Armour, Evasion and Energy Shield']
  };
  function groupFor(key, category) {
    if (/Shields$|^(Bucklers|Targes|Foci|Quivers)$/.test(category)) return 'Off-hand';
    if (key.includes('/OneHandWeapons/')) return 'One-handed';
    if (key.includes('/TwoHandWeapons/')) return 'Two-handed';
    if (key.includes('/Armours/')) return 'Armour';
    return 'Jewellery';
  }
  const normalize = text => text.toLowerCase().replace(/['’]/g, '').replace(/[_/-]/g, ' ');
  const counts = new Map();
  const bases = Object.entries(data.bases).map(([key, base]) => {
    const {name, category, level, tags} = base;
    const group = groupFor(key, category);
    const defence = defences[tags.find(t => defences[t])];
    const school = tags.find(t => t.endsWith('_implicit_skill'))?.split('_')[0];
    const subtype = defence?.[0] || (school ? school[0].toUpperCase()+school.slice(1) : 'Other');
    const variant = key.split('/').pop();
    const text = normalize([name, category, group, subtype, defence?.[1], variant].join(' '));
    counts.set(name, (counts.get(name) || 0)+1);
    return {key, name, category, group, subtype, hint:defence?.[1], variant, text, level};
  }).sort((a,b) => a.name.localeCompare(b.name) || a.level-b.level || a.key.localeCompare(b.key));
  const original = bases.find(b => b.key===current);
  let pending = original;
  let group = original?.group || 'Armour', category = original?.category || '', subtype = '';
  let busy = false;
  modal('Equipment base', `
    <div class="basePicker">
      <input id="baseSearch" type="search" placeholder="Search all bases by name, class or defence…" aria-label="Search all bases" autocomplete="off">
      <div class="bpFilters"></div>
      <div class="bpHeading"><span class="label">Base type</span><span class="bpCount" role="status"></span><span>Level</span></div>
      <div class="bpResults" role="group" aria-label="Base types"></div>
      <div class="bpFooter">
        <div class="bpSelection" aria-live="polite"></div>
        <button type="button" id="cancelBase" class="outlined">Cancel</button>
        <button type="button" id="useBase" class="cta" disabled>Use base</button>
      </div>
    </div>`);
  const root = $('.basePicker'), search = $('#baseSearch'), apply = $('#useBase');
  const filters = root.querySelector('.bpFilters'), results = root.querySelector('.bpResults');
  const unique = values => [...new Set(values)];
  function filterRow(title, attr, values, active, hints={}) {
    const buttons = ['', ...values].map(v =>
      `<button type="button" data-${attr}="${esc(v)}" aria-pressed="${v===active}" title="${esc(hints[v]||v||'All')}">${esc(v || 'All')}</button>`
    ).join('');
    return `<div class="bpFilter" role="group" aria-label="${title}"><span class="label">${title}</span><div>${buttons}</div></div>`;
  }
  function renderSelection() {
    apply.disabled = !pending || pending.key===current || busy;
    const detail = pending && counts.get(pending.name)>1 ? ' · '+pending.variant : '';
    const name = pending ? esc(pending.name+detail) : 'Choose a base';
    root.querySelector('.bpSelection').innerHTML = `<strong>${name}</strong><small>Changing the base clears both items’ affixes.</small>`;
  }
  function render() {
    let visible = group ? bases.filter(b=>b.group===group) : bases;
    let html = filterRow('Group','group',groups,group);
    if (group) html += filterRow('Class','category',unique(visible.map(b=>b.category)).sort(),category);
    if (category) visible = visible.filter(b=>b.category===category);
    const types = unique(visible.map(b=>b.subtype));
    if (category && types.length>1) {
      const order = Object.values(defences).map(d=>d[0]);
      const rank = t => t==='Other'?99:order.indexOf(t);
      types.sort((a,b)=>rank(a)-rank(b)||a.localeCompare(b));
      html += filterRow(visible.some(b=>b.hint)?'Defence':'Skill','subtype',types,subtype,
        Object.fromEntries(visible.map(b=>[b.subtype,b.hint])));
    }
    filters.innerHTML = html;
    const words = normalize(search.value).trim().split(/\s+/);
    visible = visible.filter(b=>(!subtype||b.subtype===subtype) && words.every(w=>b.text.includes(w)));
    if (!visible.some(b=>b===pending)) pending = null;
    root.querySelector('.bpCount').textContent = visible.length.toLocaleString()+' results';
    results.innerHTML = visible.map(b => {
      const meta = [b.category, b.subtype==='Other'?'':b.subtype, counts.get(b.name)>1?b.variant:''].filter(Boolean).join(' · ');
      return `<button type="button" data-key="${esc(b.key)}" aria-pressed="${pending===b}" title="${esc(b.key)}">
        <span>${esc(b.name)}${b.key===current?'<em>Current</em>':''}</span>
        <small>${esc(meta)}</small><span>${b.level}</span>
      </button>`;
    }).join('') || '<p>No matches. Try another name or choose All.</p>';
    results.scrollTop = 0;
    const selected = results.querySelector('[aria-pressed="true"]');
    if (selected) results.scrollTop = selected.offsetTop - (results.clientHeight-selected.offsetHeight)/2;
    renderSelection();
  }
  search.oninput = () => {
    // A typed base name should find an item outside the previously selected class.
    group = category = subtype = '';
    pending = null;
    render();
  };
  filters.onclick = e => {
    const button = e.target.closest('button');
    if (!button || busy) return;
    const {group:g, category:c, subtype:s} = button.dataset;
    if (g!==undefined) {group=g; category=''; subtype=''}
    if (c!==undefined) {category=c; subtype=''}
    if (s!==undefined) subtype=s;
    render();
    filters.querySelector('[data-'+Object.keys(button.dataset)[0]+'][aria-pressed="true"]')?.focus({preventScroll:true});
  };
  results.onclick = e => {
    const button = e.target.closest('button[data-key]');
    if (!button || busy) return;
    results.querySelector('[aria-pressed="true"]')?.setAttribute('aria-pressed','false');
    button.setAttribute('aria-pressed','true');
    pending = bases.find(b=>b.key===button.dataset.key);
    renderSelection();
  };
  $('#cancelBase').onclick = () => closeDialog();
  apply.onclick = guard(async () => {
    if (busy || !pending || pending.key===current) return;
    busy = true;
    apply.disabled = true;
    try {
      await changeBase(pending.key);
      if (root.isConnected) closeDialog();
    } finally {
      busy = false;
      renderSelection();
    }
  });
  render();
  search.focus({preventScroll:true});
}
