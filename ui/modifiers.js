'use strict';

// One modifier family per row. Conflict groups can include several distinct families.
const browserState={i:0,editing:null,side:'prefix',query:'',source:'all',tag:'All',expanded:new Set(),collapsed:new Set()};
const sources={normal:'Regular',essence:'Essence',abyss:'Desecrated',conquerors:'Special'};
const familyId=m=>JSON.stringify([m.side,m.source,m.family]);
const tagSets=[
  ['Life',/life/],['Mana',/mana/],['Spirit',/spirit/],['Defences',/defences|armour|evasion|energy shield|block|stun threshold/],
  ['Attributes',/attribute|strength|dexterity|intelligence/],['Resistances',/resistance/],
  ['Damage',/damage/],['Attack',/attack/],['Caster',/caster|spell/],['Speed',/speed/],
  ['Critical',/critical/],['Ailments',/ailment|poison|ignite|bleed|freeze|shock/],['Skills',/gem|skill|aura|minion/],
  ['Flasks',/flask|charm/]
];
function resetBrowser(i=0){
  Object.assign(browserState,{i,editing:null,side:'prefix',query:'',source:'all',tag:'All'});
  browserState.expanded.clear();browserState.collapsed.clear();
  $('#modBrowser').hidden=false;
}
function clearSelection(i){
  if(browserState.i===i)browserState.editing=null;
}
function closeBrowser(){
  $('#modBrowser').hidden=true;
  browserState.editing=null;
  markEditing();
}
function markEditing(){
  for(const [i,id] of ids.entries()){
    const active=!$('#modBrowser').hidden&&browserState.i===i;
    $(id+' .browse').setAttribute('aria-pressed',String(active));
    $(id).querySelectorAll('[data-slot]').forEach(row=>row.classList.toggle('editing',active&&data.items[i].mods[row.dataset.slot]===browserState.editing));
  }
}
function openBrowser(i,side='prefix',index=-1){
  const item=data.items[i],m=item.mods[index],db=data.pools[i].mods;
  resetBrowser(i);
  browserState.side=side||'prefix';
  browserState.editing=m||null;
  if(m&&db[m.key])browserState.expanded.add(familyId(db[m.key]));
  renderBrowser();
  const root=$('#modBrowser'),visible=root.querySelector('.'+browserState.side+' .families');
  const selected=visible?.querySelector('[data-tier][aria-pressed=true].editing')||visible?.querySelector('.editing');
  if(selected)visible.scrollTop=Math.max(0,selected.offsetTop-visible.clientHeight/2);
  const bounds=root.getBoundingClientRect();
  if(bounds.bottom>innerHeight || bounds.top<0)root.scrollIntoView({block:'nearest'});
  if(bounds.height>innerHeight)root.scrollIntoView({block:'start'});
}
function removeMod(i,index){
  const old=data.items[i].mods.splice(index,1)[0];
  if(old===browserState.editing)browserState.editing=null;
  changed(i);
}
function showAffixMenu(i,index,anchor){
  const m=data.items[i].mods[index],meta=data.pools[i].mods[m.key],menu=$('#affixMenu');
  if(menu.matches(':popover-open'))menu.hidePopover();
  menu.innerHTML='<div class="menu-name">'+(meta?stat(meta,m.values):esc(m.raw||m.name))+'</div>'+
    (i?check('exact','Require exact tier',m.exact):check('protect','Protect from removal',m.protect)+
      check('fractured','Fractured',m.fractured)+check('crafted','Crafted',m.crafted||meta?.source==='essence')+
      check('desecrated','Desecrated',m.desecrated||meta?.source==='abyss'))+
    '<button data-command="tier">Change modifier or tier</button><button class="danger" data-command="remove">Remove affix</button>';
  if(!i && meta?.source==='essence')$('#crafted').disabled=true;
  if(!i && meta?.source==='abyss')$('#desecrated').disabled=true;
  menu.onchange=e=>{
    const flag=e.target.id;
    if(!['exact','protect','fractured','crafted','desecrated'].includes(flag))return;
    m[flag]=e.target.checked;
    if(flag==='fractured'&&m.fractured)data.settings.fracture='';
    changed(i);
  };
  menu.onclick=e=>{
    const action=e.target.closest('button')?.dataset.command;
    if(!action)return;
    menu.hidePopover();
    if(action==='remove')removeMod(i,index);else openBrowser(i,meta?.side||m.side,index);
  };
  const r=anchor.getBoundingClientRect();
  menu.showPopover();
  menu.style.left=Math.max(7,Math.min(innerWidth-menu.offsetWidth-8,r.right-menu.offsetWidth))+'px';
  menu.style.top=Math.max(7,Math.min(innerHeight-menu.offsetHeight-8,r.bottom+4))+'px';
}
function groupMods(i){
  const map=new Map(), {mods}=data.pools[i],item=data.items[i];
  const candidates=new Set(browserState.editing?.candidates||[]);
  for(const [key,m] of Object.entries(mods)){
    if(!m.eligible || (m.source==='conquerors'&&i&&!item.mods.some(x=>x.key===key)))continue;
    const id=familyId(m);
    if(!map.has(id)){
      const subject=(m.text+' '+m.tags.join(' ')).toLowerCase();
      const tags=tagSets.filter(([,pattern])=>pattern.test(subject)).map(([tag])=>tag);
      const label=m.text.replace(/\n/g,' · ');
      map.set(id,{id,label,side:m.side,source:m.source,tags:tags.length?tags:['Other'],entries:[],candidate:false});
    }
    const g=map.get(id);
    g.entries.push({key,m,search:[m.name,m.text,key,...m.tags,...(m.essences||[]),'t'+m.tier].join(' ').toLowerCase()});
    if(candidates.has(key))g.candidate=true;
  }
  const groups=[...map.values()];
  for(const g of groups)g.entries.sort((a,b)=>a.m.tier-b.m.tier||b.m.level-a.m.level);
  groups.sort((a,b)=>Number(b.candidate)-Number(a.candidate)||a.label.localeCompare(b.label));
  return groups;
}
function renderBrowser(){
  markEditing();
  const root=$('#modBrowser'),state=browserState;
  if(root.hidden)return;
  const original=root.querySelector('#modSearch');
  const typing=original && document.activeElement===original,caret=original?.selectionStart;
  const scroll=Array.from(root.querySelectorAll('.families'),v=>v.scrollTop);
  const {i,source,tag,query,editing}=state,db=data.pools[i].mods,mods=data.items[i].mods;
  const groups=groupMods(i);
  const enabledTags=new Set(groups.flatMap(g=>g.tags));
  if(!enabledTags.has(state.tag))state.tag='All';
  const sourcesHere=Object.keys(sources).filter(s=>groups.some(g=>g.source===s));
  if(!sourcesHere.includes(state.source))state.source='all';
  const terms=query.trim().toLowerCase().split(/\s+/);
  const filtered=groups.filter(g=>(state.source==='all'||source===g.source)&&(state.tag==='All'||g.tags.includes(tag))
      && g.entries.some(entry=>terms.every(t=>entry.search.includes(t))));
  const toggle=(key,val,label,active)=>'<button data-'+key+'="'+esc(val)+'" aria-pressed="'+(val===active)+'">'+esc(label)+'</button>';
  const currentLevel=data.items[0].level;
  const modRow=g=>{
    const {id,entries,source}=g;
    const chosen=entries.find(entry=>mods.some(m=>entry.key===m.key));
    const open=state.expanded.has(id),single=entries.length===1;
    const entry=entries[0],meta=entry.m;
    const focus=editing&&entries.some(x=>x.key===editing.key);
    const label=single?stat(meta):esc(g.label);
    const count=chosen?tierText(chosen.m):single?'1 tier':entries.length+' tiers';
    const attrs=single?'data-tier="'+esc(entry.key)+'" aria-pressed="'+!!chosen+'"':'data-family="'+esc(id)+'" aria-expanded="'+open+'"';
    const hint=single?(chosen?'Click to remove':'Click to apply'):'Expand tiers';
    const button='<button class="family-line'+(chosen?' chosen':'')+(focus?' editing':'')+'" '+attrs+' title="'+esc(hint+' · '+(meta.name||entry.key))+'">'+
        '<span class="chev">'+(single?(chosen?'✓':'+'):open?'▾':'▸')+'</span><span>'+label+
        (g.candidate?' <em>Possible match</em>':'')+'</span><span class="family-count">'+count+'</span></button>';
    if(single||!open)return button;
    const rows=entries.map(({key,m})=>{
      const active=chosen?.key===key;
      const gated=m.level>currentLevel && source==='normal';
      const tooltip=[m.name,...(m.essences||[]),gated?'Above current item level':'',active?'Click to remove':'Click to apply'].filter(Boolean).join(' · ');
      return '<button class="tier-line'+(gated?' gated':'')+(editing?.key===key?' editing':'')+'" data-tier="'+esc(key)+'" aria-pressed="'+active+'" title="'+esc(tooltip)+'">'+
        '<span>'+(active?'✓ ':'')+'T'+m.tier+'</span><span>'+stat(m)+'</span><span>'+m.level+'</span><span>'+fmt(m.weight)+'</span></button>';
    }).join('');
    return button+'<div class="tier-table"><div class="tier-line tier-head"><span>Tier</span><span>Roll range</span><span>ilvl</span><span title="Estimated spawn weight">Wt.</span></div>'+rows+'</div>';
  };
  const column=side=>{
    const rows=filtered.filter(g=>g.side===side);
    const used=mods.filter(m=>(db[m.key]?.side||m.side)===side).length;
    const sets=sourcesHere.map(source=>{
      const part=rows.filter(g=>g.source===source);if(!part.length)return '';
      const id=side+source,open=query.trim()||!state.collapsed.has(id);
      return '<button class="source-line" data-collapse="'+id+'" aria-expanded="'+!!open+'"><span>'+sources[source]+'</span><span>'+part.length+'</span><span>'+(open?'−':'+')+'</span></button>'+
        (open?part.map(modRow).join(''):'');
    }).join('');
    return '<section class="mod-column '+side+'" data-side="'+side+'"><div class="section-label">'+(side==='prefix'?'Prefixes':'Suffixes')+' <span>'+used+' / 3</span></div>'+
      '<div class="families">'+(sets||'<div class="no-matches">No matching '+(side==='prefix'?'prefixes':'suffixes')+'</div>')+'</div></section>';
  };
  const mode=editing?'<span class="replace-text">Replacing <strong>'+(db[editing.key]?stat(db[editing.key],editing.values):esc(editing.raw||editing.key))+'</strong></span><button id="stopEditing">Cancel replacement</button>':
    '<span>Expand a group and click a tier to apply. Click it again to remove.</span>';
  root.innerHTML='<div class="mod-header"><h2>Modifiers</h2><div class="segments">'+labels.map((l,j)=>toggle('edititem',j,l,i)).join('')+'</div>'+
    '<input type="search" id="modSearch" aria-label="Search modifiers" placeholder="Search stats, tags or names…" value="'+esc(query)+'" autocomplete="off">'+
    '<button class="square" id="hideMods" title="Close modifiers" aria-label="Close modifiers">'+svg('close')+'</button></div>'+
    '<div class="mod-tags"><div class="filters">'+toggle('source','all','All sources',state.source)+sourcesHere.map(s=>toggle('source',s,sources[s],state.source)).join('')+'</div>'+
    '<div class="filters tags">'+['All',...tagSets.map(x=>x[0]),'Other'].filter(t=>t==='All'||enabledTags.has(t)).map(t=>toggle('tag',t,t==='All'?'All tags':t,state.tag)).join('')+'</div></div>'+
    '<div id="modNotice" role="status">'+mode+'</div>'+
    '<div class="narrow-switch">'+toggle('side','prefix','Prefixes',state.side)+toggle('side','suffix','Suffixes',state.side)+'</div>'+
    '<div class="mod-columns" data-show="'+esc(state.side)+'">'+column('prefix')+column('suffix')+'</div>';
  root.querySelectorAll('.families').forEach((el,j)=>el.scrollTop=scroll[j]||0);
  if(typing){$('#modSearch').focus({preventScroll:true});$('#modSearch').setSelectionRange(caret,caret)}
  $('#modSearch').oninput=e=>{state.query=e.target.value;refilter()};
  root.onclick=guard(e=>{
    const b=e.target.closest('button');if(!b)return;
    const d=b.dataset;
    if(b.id==='hideMods')return closeBrowser();
    if(b.id==='stopEditing'){state.editing=null;renderBrowser();return}
    if(d.edititem!=null){state.i=Number(d.edititem);state.editing=null;refilter();return}
    if(d.source){state.source=d.source;refilter();return}
    if(d.tag){state.tag=d.tag;refilter();return}
    if(d.side){state.side=d.side;renderBrowser();return}
    if(d.tier){applyTier(d.tier);return}
    if(d.family||d.collapse){
      const key=d.family||d.collapse,list=d.family?state.expanded:state.collapsed;
      if(list.has(key))list.delete(key);else list.add(key);
      if(d.collapse)state.query='';
      renderBrowser();
      const next=root.querySelector(d.family?'[data-family="'+CSS.escape(key)+'"]':'[data-collapse="'+key+'"]');
      if(next){
        next.focus({preventScroll:true});
        const area=next.closest('.families');
        if(d.family && list.has(key) && next.offsetTop-area.scrollTop>area.clientHeight-175)
          area.scrollTop=next.offsetTop;
      }
    }
  });
  root.oncontextmenu=e=>{
    const el=e.target.closest('[data-tier], [data-family]');if(!el)return;
    const pos=mods.findIndex(m=>el.dataset.tier?el.dataset.tier===m.key:db[m.key]&&familyId(db[m.key])===el.dataset.family);
    if(pos<0)return;
    e.preventDefault();showAffixMenu(i,pos,el);
  };
}
function refilter(){
  renderBrowser();
  $('#modBrowser').querySelectorAll('.families').forEach(el=>el.scrollTop=0);
}
function applyTier(key){
  const state=browserState,{i,editing}=state,item=data.items[i],db=data.pools[i].mods,meta=db[key];
  const same=item.mods.findIndex(m=>m.key===key);
  if(same>=0){removeMod(i,same);return}
  let index=item.mods.findIndex(m=>db[m.key] && familyId(db[m.key])===familyId(meta));
  if(index<0 && editing)index=item.mods.indexOf(editing);
  const other=item.mods.filter((_,j)=>j!==index);
  function warn(text){
    $('#modNotice').innerHTML='<strong class="warning">'+esc(text)+'</strong>'+(editing?'<button id="stopEditing">Cancel replacement</button>':'');
  }
  if(other.filter(m=>(db[m.key]?.side||m.side)===meta.side).length>=3)
    return warn('All three '+meta.side+' slots are full. Click an existing affix to replace it.');
  const conflict=other.find(m=>db[m.key]?.groups.some(g=>meta.groups.includes(g)));
  if(conflict)return warn('Conflicts with '+db[conflict.key].text.replace(/\n/g,' · ')+'. Click that affix to replace it.');
  const old=item.mods[index];
  const sameFamily=old && db[old.key] && familyId(db[old.key])===familyId(meta);
  const keep=sameFamily||old&&!db[old.key]?old:{};
  const next={key,side:meta.side,values:[],enabled:true,exact:!!keep.exact,protect:!!keep.protect,fractured:!!keep.fractured,
    desecrated:meta.source==='abyss'||!!keep.desecrated,crafted:meta.source==='essence'||!!keep.crafted};
  if(index<0)item.mods.push(next);else item.mods[index]=next;
  if(item.rarity==='normal'||other.some(m=>db[m.key]?.side===meta.side))item.rarity='rare';
  state.editing=null;
  changed(i);
  const notice=$('#modNotice');
  notice.innerHTML='<span class="applied">✓ '+labels[i]+' · '+stat(meta)+' · '+tierText(meta)+'</span><button id="editApplied">Affix options</button>';
  $('#editApplied').onclick=e=>showAffixMenu(i,item.mods.indexOf(next),e.currentTarget);
}
document.addEventListener('keydown',e=>{
  if(e.key==='Escape'&&!$('#dialog').open&&!$('#affixMenu').matches(':popover-open')&&!$('#modBrowser').hidden){
    if(e.target.id==='modSearch'&&e.target.value)return;
    closeBrowser();
  }
});
