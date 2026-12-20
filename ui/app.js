'use strict';
const $ = s => document.querySelector(s);
const esc = x => String(x ?? '').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const svg = id => '<svg aria-hidden="true"><use href="#'+id+'"/></svg>';
const fmt = n => Number(n).toLocaleString('en-US',{maximumSignificantDigits:4});
const pct = p => p>0 && p<.000001 ? (p*100).toExponential(2)+'%' : fmt(p*100)+'%';
const labels = ['Current item','Target item'];
const ids = ['#current','#targetItem'];
const priorities = {chance:'Best odds',cost:'Lowest cost',safe:'Lowest risk'};
const data={items:[],pools:[],sample:[true,true],bases:{},market:{prices:{}},settings:{enhanced:true,advanced:true,fracture:'',lowAbyss:false},priority:'chance',result:null};
let revision=0, serial=0, priceSerial=0;
async function post(path,body={}) {
  const r=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
  const v=await r.json();
  if(!r.ok) throw Error(v.error || 'Local request failed');
  return v;
}
function message(text='',selector='#message') {
  const el=$(selector); el.textContent=text; el.hidden=!text;
}
function guard(fn) {return async e=>{try{await fn(e)}catch(err){message(err.message,$('#dialog').open?'#dialogError':'#message')}}}
function modal(title,body,submit) {
  $('#dialogTitle').textContent=title;
  $('#dialogBody').innerHTML=body;
  message('','#dialogError');
  $('#dialogForm').onsubmit=guard(async e=>{e.preventDefault();if(submit)await submit()});
  if(!$('#dialog').open) $('#dialog').showModal();
  $('#dialogBody').scrollTop=0;
}
function closeDialog(){$('#dialog').close()}
$('#dialogClose').onclick=closeDialog;
$('#dialog').addEventListener('keydown',e=>{
  // A focused search field would otherwise consume the first Escape.
  if(e.key==='Escape'){
    e.preventDefault();
    e.stopPropagation();
    closeDialog();
  }
});
$('#dialog').addEventListener('click',e=>{
  if(e.target!==$('#dialog'))return;
  const r=e.target.getBoundingClientRect();
  if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)closeDialog();
});
const option=(v,name,current)=>'<option value="'+esc(v)+'"'+(current===v?' selected':'')+'>'+esc(name)+'</option>';
const check=(id,label,state)=>'<label><input type="checkbox" id="'+id+'" '+(state?'checked':'')+'>'+esc(label)+'</label>';
function tierText(m) {return m?.source==='abyss'?'Abyss':m?.source==='essence'?'Ess.':m?.tier?'T'+m.tier:'?'}
function stat(m,values=[]) {
  if(!m)return '';
  let j=0;
  return esc(m.text || m.name).replace(/#/g,()=>{
    const n=values[j],r=m.ranges?.[j++];
    const a = n!=null?n:r?r[0]===r[1]?r[0]:'('+r[0]+'–'+r[1]+')':'#';
    return '<b>'+esc(a)+'</b>';
  }).replace(/\n/g,' · ');
}
const basic=(base,level=75,rarity='normal')=>({base,level,rarity,mods:[],warnings:[],name:data.bases[base]?.name || ''});
function blankResult(){
  revision++; data.result=null; message();
  $('#result').innerHTML='<div class="empty">Choose your affixes, then select <strong>Find craft</strong> to compare routes.</div>';
}
// A craft has one equipment identity. Both panels always share its modifier pool.
async function commitPair(items,samples,active,resetBase=false){
  const base=items[0].base;
  if(!data.bases[base] || items[1].base!==base)throw Error('Select a shared base first.');
  const pool=await post('mods',{base,keys:items.flatMap(item=>item.mods.map(m=>m.key).filter(Boolean))});
  data.items=items;data.sample=samples;data.pools=[pool,pool];
  if(resetBase || !active)data.settings.fracture='';
  if(resetBase || active)$('#needed').value='0';
  if(resetBase)resetBrowser(active);
  else clearSelection(active);
  blankResult();renderItems();
}
async function changeBase(key){
  if(key===data.items[0].base)return;
  const level=Math.max(data.bases[key].level,data.items[0].level);
  await commitPair([basic(key,level),basic(key,level,'rare')],[false,false],0,true);
}
function renderEquipment(){
  const current=data.items[0],base=data.bases[current.base],el=$('#equipment');
  el.innerHTML='<span class="label">Item base</span><button class="base" title="Change the shared equipment base">'+
    svg('chest')+'<span>'+esc(base.category)+'</span><span class="separator">›</span><strong>'+esc(base.name)+'</strong><span class="arrow">▾</span></button>'+
    '<label>Item level <input class="level" aria-label="Item level" type="number" min="1" max="100" value="'+current.level+'"></label>'+
    '<label>Current rarity <select class="rarity '+esc(current.rarity)+'" aria-label="Current item rarity">'+
    ['normal','magic','rare'].map(r=>option(r,r[0].toUpperCase()+r.slice(1),current.rarity)).join('')+'</select></label>';
  el.querySelector('.base').onclick=guard(openBasePicker);
  el.onchange=e=>{
    const node=e.target;
    if(node.matches('.level'))current.level=Math.min(100,Math.max(1,Math.round(Number(node.value))));
    if(node.matches('.rarity'))current.rarity=node.value;
    changed(0);
  };
}
function renderItems(){
  renderEquipment();
  data.items.forEach((item,i)=>{
    const root=$(ids[i]),pool=data.pools[i].mods;
    const known=m=>pool[m.key]?.side||m.side;
    const slot=(m,idx)=>{
      const meta=pool[m.key];
      const notes=[];
      if(meta && !meta.eligible)notes.push('Wrong base');
      if(!meta)notes.push('Resolve');
      if(m.fractured)notes.push('Fractured');
      if(m.crafted)notes.push('Crafted');
      if(!i && m.protect)notes.push('Protected');
      if(m.desecrated && meta?.source!=='abyss')notes.push('Desecrated');
      if(i && m.exact)notes.push('Exact tier');
      if(meta?.source==='conquerors')notes.push('Special');
      if(i && meta?.level>data.items[0].level)notes.push('Listed ilvl '+meta.level);
      const desc=meta?stat(meta,m.values):esc(m.raw||m.name||m.key);
      return '<div class="row '+(m.enabled===false?'off':'')+'" data-slot="'+idx+'">'+(i?'<input aria-label="Include '+esc(meta?.name||m.key)+'" type="checkbox" data-include="'+idx+'" '+(m.enabled===false?'':'checked')+'>':'')+
        '<button class="row-main" data-edit="'+idx+'" title="'+esc((meta?.name||m.key)+' · Click to change tier. Right-click for options.')+'"><span class="chip">'+tierText(meta)+'</span><span>'+desc+(notes.length?'<small>'+notes.join(' · ')+'</small>':'')+'</span></button>'+
        '<button class="square more" title="Affix options" aria-label="Affix options" data-flags="'+idx+'">⋮</button><button class="square" title="Remove affix" aria-label="Remove affix" data-remove="'+idx+'">'+svg('close')+'</button></div>';
    };
    const column=s=>{
      const mods=item.mods.map((m,j)=>[m,j]).filter(([m])=>known(m)===s);
      return '<div class="column '+s+'"><div class="section-label">'+(s==='prefix'?'Prefixes':'Suffixes')+' <span>'+mods.length+' / 3</span></div>'+
        mods.map(([m,j])=>slot(m,j)).join('')+
        Array.from({length:Math.max(0,3-mods.length)},()=>'<button class="row add" data-add="'+s+'">'+svg('plus')+' Add '+s+'</button>').join('')+'</div>';
    };
    root.innerHTML='<div class="title">'+svg(i?'target':'shield')+'<h2>'+labels[i]+'</h2>'+(data.sample[i]?'<span class="tag">Example</span>':'')+
      '<button class="outlined browse">Modifiers</button><button class="outlined paste">'+svg('clip')+'Paste '+(i?'target':'item')+'</button><button class="square clear" title="Clear affixes" aria-label="Clear '+labels[i]+'">'+svg('reset')+'</button></div>'+
      '<div class="columns">'+column('prefix')+column('suffix')+'</div>'+
      item.mods.map((m,j)=>!['prefix','suffix'].includes(known(m))?slot(m,j):'').join('')+
      (item.corrupted||item.mirrored?'<div class="warning">Mirrored or corrupted item</div>':'')+
      (item.warnings||[]).filter(w=>!w.startsWith('Unrecognized')&&!w.startsWith('Multiple possible')).map(w=>'<div class="warning">'+esc(w)+'</div>').join('');
    root.onclick=guard(async e=>{
      const b=e.target.closest('button');if(!b)return;
      if(b.matches('.paste'))paste(i);
      if(b.matches('.clear')){
        data.items[i]=basic(item.base,data.items[0].level,i?'rare':'normal');
        clearSelection(i);changed(i);
      }
      if(b.matches('.browse'))openBrowser(i);
      if(b.dataset.add)openBrowser(i,b.dataset.add);
      if(b.dataset.edit!=null)openBrowser(i,known(item.mods[b.dataset.edit]),Number(b.dataset.edit));
      if(b.dataset.flags!=null)showAffixMenu(i,Number(b.dataset.flags),b);
      if(b.dataset.remove!=null)removeMod(i,Number(b.dataset.remove));
    });
    root.oncontextmenu=e=>{
      const row=e.target.closest('[data-slot]');if(!row)return;
      e.preventDefault();showAffixMenu(i,Number(row.dataset.slot),row.querySelector('.more'));
    };
    root.onchange=e=>{
      const idx=e.target.dataset.include;
      if(idx!=null){item.mods[idx].enabled=e.target.checked;changed(i)}
    };
  });
  const n=data.items[1].mods.filter(m=>m.enabled!==false).length;
  const was=$('#needed').value;
  $('#needed').innerHTML=option('0',n===1?'1 affix':'All '+n+' affixes','0')+Array.from({length:Math.max(n-1,0)},(_,j)=>option(String(j+1),'Any '+(j+1)+' of '+n,was)).join('');
  if(Number(was)<n)$('#needed').value=was;
  $('#dataset').textContent='RePoE '+data.pools[0].version+'  ·  '+Object.keys(data.bases).length.toLocaleString()+' bases  ·  Prices by poe.ninja';
  renderBrowser();
}
function changed(i) {
  data.sample[i]=false;
  if(!i && !data.items[0].mods.some(m=>m.key===data.settings.fracture))data.settings.fracture='';
  blankResult();renderItems();
}
async function importText(i,text){
  const item=await post('parse',{text});
  const pair=data.items.slice(),examples=data.sample.slice();
  const selected=pair[0].base;
  if(!data.bases[item.base])throw Error('The copied base could not be identified. Choose the base above and enter its modifiers manually.');
  const differs=item.base!==selected;
  // The first paste can replace the initial example. A target can never
  // change the base of a real item. Allow compatible same-class templates.
  if(differs && examples.every(Boolean)){
    pair[1-i]=basic(item.base,item.level,i?'normal':'rare');
    examples[1-i]=false;
  }else if(differs){
    const prior=data.bases[selected],incoming=data.bases[item.base];
    if(i && prior.category!==incoming.category)
      throw Error('This target is for '+incoming.category+'. Choose a target for '+prior.name+' ('+prior.category+'). Your items are unchanged.');
    if(!i && (examples[1] || !pair[1].mods.length)){
      pair[1]=basic(item.base,item.level,'rare');examples[1]=false;
    }else{
      const goal=i?item:structuredClone(pair[1]),base=i?selected:item.base;
      const options=await post('mods',{base,keys:goal.mods.map(m=>m.key)});
      if(prior.category!==incoming.category || goal.mods.some(m=>!options.mods[m.key]?.eligible))
        throw Error('The target has incompatible affixes for '+data.bases[base].name+'. Clear the target or use a matching item. Your selections are unchanged.');
      goal.base=base;goal.name=data.bases[base].name;
      goal.warnings=['Kept compatible target affixes on '+goal.name+'.'];
      pair[1]=goal;
    }
  }
  if(!i && !data.sample[0] && !differs)
    for(const m of item.mods)m.protect=!!pair[0].mods.find(x=>x.key===m.key && x.protect);
  pair[i]=item;examples[i]=false;
  await commitPair(pair,examples,i,selected!==pair[0].base);
  closeDialog();
  if(!i && item.mods.every(m=>m.key) && data.items[1].mods.length)await calculate(false);
}
function paste(i) {
  modal('Import '+labels[i].toLowerCase(),'<p>Paste <strong>English PoE2 item text</strong> (Ctrl + Alt + C in game), <strong>Craft of Exile item JSON</strong>, or a share link with item details.'+
    (i?' Only the target affixes will be used on your selected base.':' The starting item sets the level for the craft.')+
    '</p><textarea id="input" autocomplete="off" spellcheck="false" placeholder="Paste here with Ctrl + V" aria-label="Item input"></textarea><p class="subtle">Item text stays on this computer. Only market prices use the network.</p><div class="actions"><button type="button" class="outlined" id="read">Read clipboard</button><button class="cta">Import '+(i?'target':'item')+'</button></div>',
    ()=>importText(i,$('#input').value));
  $('#input').focus();
  $('#read').onclick=guard(async()=>{try{$('#input').value=await navigator.clipboard.readText();$('#input').focus()}catch{throw Error('Clipboard access unavailable. Press Ctrl + V in the box.')}});
}
function options(){
  const opt=data.settings;
  const fracturable=data.items[0].mods.filter(m=>m.key && !m.desecrated && data.pools[0].mods[m.key]?.source!=='abyss');
  modal('Crafting options',check('advanced','Use Essences, Omens, Whittling and Desecration',opt.advanced)+
    check('enhanced','Consider Greater and Perfect orbs',opt.enhanced)+
    check('alchemy','Consider Alchemy for four or more wanted affixes',opt.alchemy!==false)+
    check('lowAbyss','Allow over-level exclusive mods with Preserved bones',opt.lowAbyss)+
    '<p class="subtle">Low-level exceptions have been reported. This is experimental and could raise the equip requirement.</p>'+
    '<h3>Replacement cost</h3><label>Exalted Orbs to replace the starting item after a miss <input type="number" id="replacement" min="0" max="1000000000" step="any" value="'+(opt.replacement||0)+'" required></label>'+
    '<p class="subtle">Set this to zero to compare currency spend alone. This price applies to each failed attempt and can change the lowest-cost route.</p>'+
    '<h3>Optional Fracturing Orb</h3><p>Choose a current affix to try to lock before the craft. A miss permanently fractures another modifier and ends this attempt.</p>'+
    '<select id="fracture" aria-label="Fracture target"><option value="">Skip fracturing</option>'+fracturable.map(m=>option(m.key,data.pools[0].mods[m.key]?.text||m.key,opt.fracture)).join('')+'</select>'+
    '<p class="subtle">To protect an affix without spending a Fracturing Orb, right-click it under Current item and select Protect.</p>'+
    '<div class="actions"><button class="cta">Apply settings</button></div>',()=>{
       data.settings={advanced:$('#advanced').checked,enhanced:$('#enhanced').checked,alchemy:$('#alchemy').checked,lowAbyss:$('#lowAbyss').checked,fracture:$('#fracture').value,replacement:Number($('#replacement').value)};
       closeDialog();blankResult();
    });
}
function how(){
  modal('How it works','<h3>Build a pair</h3><ol><li>In PoE2, hover the item and use Ctrl + Alt + C. Click Paste item and press Ctrl + V. Confirm any unresolved stats. Use English tooltips.</li><li>On <a href="https://beta.craftofexile.com/?game=poe2" target="_blank" rel="noreferrer">Craft of Exile</a>, make the target and copy its item JSON or share URL. Import it under Paste target.</li><li>Select the base once for the entire craft. Click a modifier family to see its tiers. Click a tier to add it, another to replace it, or the selected tier to remove it. Single-tier modifiers toggle directly. Right-click an affix or use ⋮ to change flags. T1 is best here. Target rolls are examples. A selected tier or better counts unless you choose exact tier. Uncheck optional mods or choose a required count. This item export does not describe the calculator’s separate probability rules.</li><li>Find craft compares methods. Follow one step, then paste the updated current item to recalculate. Never continue blindly after a miss.</li></ol>'+
    '<h3>What the numbers mean</h3><p>One attempt starts with this item. Each action must gain a selected tier or clear a blocker. Any other outcome ends the modeled attempt. The search compares successful branches and can change the next action after different rolls. The displayed path follows the most likely successful branch.</p>'+
    '<p>The per-success cost includes average currency spend across repeated attempts and any replacement cost you set in Options. The first item is already owned. Missing quotes stay unknown. Risk means losing an already-matched affix. Protect excludes actions that could remove a selected affix. A wrong fracture is separate.</p>'+
    '<p>Monte Carlo trials sample the same branching model. Zero wins in a finite run can occur for a possible craft. This is a bounded search, not a guarantee of the cheapest strategy. The target covers explicit affixes only. Implicits, quality, runes, exact numeric rolls, trades and recovery loops are outside the model.</p>'+
    '<h3>Sources and limits</h3><p>Equipment data from <a href="https://repoe-fork.github.io/poe2/" target="_blank" rel="noreferrer">RePoE</a>. Rules informed by <a href="https://poe2db.tw/us/Crafting" target="_blank" rel="noreferrer">PoE2DB</a>. Exchange quotes by <a href="https://poe.ninja/poe2" target="_blank" rel="noreferrer">poe.ninja</a>, cached for at least five minutes. Refresh to check for changes.</p>'+
    '<p>Weights are estimates. Krakenbul 0.4 via <a href="https://github.com/solven-eu/craft_simulator" target="_blank" rel="noreferrer">craft_simulator</a> © 2026 Benoit Chatain, adapted to current tags under <a href="https://creativecommons.org/licenses/by-nc-sa/4.0/" target="_blank" rel="noreferrer">CC BY-NC-SA 4.0</a>. Unknown weights default to 1,000. Game data © Grinding Gear Games.</p>');
}
function money(x){
  if(x==null)return 'Unpriced';
  const rate=data.market.prices['Divine Orb'];
  if(rate && x>=rate*2)return fmt(x/rate)+' div';
  return fmt(x)+' ex';
}
function choiceText(branch,fracture=false){
  const name=(key,from)=> {
    const mod=data.pools[from].mods[key]||data.pools[1-from].mods[key];
    if(!mod)return esc(key);
    const exact=data.items[1].mods.find(m=>m.key===key)?.exact;
    return '<b>'+stat(mod)+'</b> <span class="subtle">'+tierText(mod)+(!from||exact||mod.tier===1?'':' or better')+'</span>';
  };
  if(fracture)return 'Lock '+name(branch.add,0);
  if(Array.isArray(branch.add))return 'Roll all four · '+branch.add.map(k=>name(k,1)).join(' · ');
  return (branch.remove?'Remove '+name(branch.remove,0)+(branch.add?' and gain ':''):'Gain ')+(branch.add?name(branch.add,1):'');
}
function stepHTML(s,j){
  const [orb,...omens]=s.currency,fracture=orb==='Fracturing Orb';
  const bone=/^Preserved /.test(orb);
  const prep=omens.filter(o=>o!=='Omen of Abyssal Echoes');
  const first=s.choices[0];
  let detail=prep.length?'Activate '+prep.map(esc).join(' and ')+', then use '+esc(orb)+'. ':'';
  if(orb==='Orb of Alchemy')detail='Replaces existing magic modifiers with four random affixes. ';
  if(bone)detail+='Reveal at the Well of Souls. '+(omens.includes('Omen of Abyssal Echoes')?'Activate Omen of Abyssal Echoes before revealing and reroll once if needed. ':'');
  return '<div class="step"><div class="num">'+(j+1)+'</div><div class="step-info"><h3>'+esc(orb)+'</h3>'+
    (detail?'<div class="subtle">'+detail+'</div>':'')+'<div>'+choiceText(first,fracture)+'</div>'+
    (s.risk>0?'<div class="danger">'+pct(s.risk)+' chance of removing a matched affix.</div>':'')+
    (fracture?'<div class="danger">'+pct(1-s.progress)+' chance to lock a different affix permanently.</div>':'')+
    (s.choices.length>1?'<details><summary>'+s.choices.length+' possible progress outcomes · '+pct(first.prob)+' for the one shown</summary><ul>'+s.choices.map(c=>'<li>'+choiceText(c)+' · '+pct(c.prob)+'</li>').join('')+'</ul>Re-paste the item for the path after a different outcome.</details>':'')+
    '</div><div class="odds">'+pct(s.progress)+'<span>progress</span></div><div class="cost" title="'+esc(s.currency.map(c=>c+' · '+money(data.market.prices[c])).join('\n'))+'">'+money(s.price)+'</div></div>';
}
function renderPlan(){
  const out=$('#result'),res=data.result;if(!res)return;
  const warnings=res.warnings.map(w=>'<li>'+esc(w)+'</li>').join('');
  const heading='<div class="heading">'+svg('hammer')+'<h2>Crafting route</h2><span class="tag">'+esc(priorities[data.priority])+'</span><small class="right">'+res.hits.length+' matched · '+fmt(res.states)+' states explored</small></div>';
  if(!res.routes.length){
    out.innerHTML=heading+(res.complete?'<p class="success">The starting item already meets the selected affix requirements.</p>':'<p class="warning">'+esc(res.reason)+'</p>')+'<ul class="subtle">'+warnings+'</ul>';return;
  }
  const plan=res.routes.find(r=>r.priority===data.priority)||res.routes[0];
  const metric=(label,value,hint,cls='')=>'<div class="metric"><div class="label">'+label+'</div><strong class="'+cls+'">'+value+'</strong><small>'+hint+'</small></div>';
  const rate=plan.chance;
  const notes=(plan.unknown.length?'<p class="warning">No quotes for '+plan.unknown.map(esc).join(', ')+'. Cost is unavailable for this route.</p>':'')+
    (data.priority==='safe' && plan.risk>0?'<p class="warning">All explored routes risk a matched affix. Right-click an affix and select Protect to prevent removal.</p>':'');
  const summary=metric('Success chance',pct(rate),'About 1 in '+fmt(1/rate)+' attempts','success')+
    metric('Per attempt',money(plan.attempt),'Expected currency')+
    metric('Per success',money(plan.expected),plan.replacement?fmt(plan.replacement)+' ex per replacement':'Excludes replacement bases')+
    metric('Affix loss risk',pct(plan.risk),'Matched affixes only',plan.risk>0?'danger':'success')+
    metric('Simulated wins',plan.wins.toLocaleString()+' / '+plan.trials.toLocaleString(),pct(plan.wins/plan.trials)+' in this run');
  const explanation='<details><summary>Calculation notes &amp; limitations</summary><ul>'+warnings+'<li>The search stops an attempt on a miss. Adjust replacement cost in Options. Rare outcomes may yield zero simulated wins.</li><li>Best odds and lowest risk can coincide. Lowest cost favors fully quoted actions and ranks the explored routes by cost per success. Changing the priority uses this same calculation.</li></ul></details>';
  out.innerHTML=heading+'<div class="summary">'+summary+'</div>'+notes+
    '<p class="note">Estimated odds from community weights. The steps show one successful path. <strong>Paste the item again after each roll</strong> to update the next step.</p>'+
    '<div style="margin-bottom:13px">'+explanation+'</div>'+plan.steps.map(stepHTML).join('');
}
async function calculate(scroll=true){
  const id=++serial,rev=revision;
  const payload={current:data.items[0],target:data.items[1],prices:data.market.prices,settings:{...data.settings,needed:Number($('#needed').value),trials:Number($('#trials').value.replace(/,/g,''))}};
  message();$('#solve').disabled=true;$('#solve').textContent='Solving…';
  try{
    const result=await post('solve',payload);
    if(rev!==revision||id!==serial)return;
    data.result=result;renderPlan();
    if(scroll)$('#result').scrollIntoView({behavior:'smooth',block:'start'});
  }catch(e){
    if(rev===revision&&id===serial){data.result=null;$('#result').innerHTML='<p class="warning">'+esc(e.message)+'</p>';message(e.message)}
  }finally{
    if(id===serial){$('#solve').disabled=false;$('#solve').innerHTML=svg('hammer')+'Find craft'}
  }
}
async function prices(league=''){
  const id=++priceSerial;
  $('#refresh').disabled=true;$('.dot').classList.remove('live');$('#marketText').textContent='Checking market…';
  data.market={prices:{}};const recalc=!!data.result;
  if(recalc)blankResult();
  try{
    const m=await post('prices',{league});
    if(id!==priceSerial)return;
    data.market=m;
    if(m.leagues.length)$('#league').innerHTML=m.leagues.map(l=>option(l,l,m.league)).join('');
    const count=Object.keys(m.prices).length;
    $('#marketText').textContent=count?(m.error?'Partial prices':'Live prices')+' · '+new Date(m.asof).toLocaleTimeString([],{hour:'2-digit',minute:'2-digit'}):'Prices offline';
    $('#marketText').title=(m.error||count+' quotes from poe.ninja')+' · '+(m.source||'');
    $('.dot').classList.toggle('live',!!count&&!m.error);
  }catch(e){$('#marketText').textContent='Prices offline';$('#marketText').title=e.message}
  finally{if(id===priceSerial){$('#refresh').disabled=false;if((recalc||data.result||$('#solve').disabled)&&data.items[1]?.mods.length)await calculate(false)}}
}
async function loadExample(){
  data.settings={advanced:true,enhanced:true,alchemy:true,fracture:'',replacement:0,lowAbyss:false};
  $('#trials').value='10,000';
  $('[data-priority="chance"]').click();
  await commitPair([basic(data.example.base,75),structuredClone(data.example)],[true,true],0,true);
  await calculate(false);
}
$('#example').onclick=guard(loadExample);
$('#settingsOpen').onclick=guard(options);
$('#helpOpen').onclick=how;
$('#solve').onclick=guard(()=>calculate());
$('#needed').onchange=$('#trials').onchange=blankResult;
$('#priority').onclick=e=>{
  const value=e.target.dataset.priority;if(!value)return;
  data.priority=value;
  document.querySelectorAll('[data-priority]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.priority===value)));
  renderPlan();
};
$('#refresh').onclick=guard(()=>prices($('#league').value));
$('#league').onchange=guard(()=>prices($('#league').value));
document.addEventListener('paste',guard(async e=>{
  if($('#dialog').open || e.target.matches('input,select,textarea'))return;
  const text=e.clipboardData.getData('text/plain').trim();
  if(!text)return;
  e.preventDefault();
  const panel=e.target.closest('.item')||document.querySelector('.item:hover');
  const i=panel?Number(panel.id==='targetItem'):e.target.closest('#modBrowser')?browserState.i:Number(/^(?:\{|https?:)/.test(text));
  await importText(i,text);
}));
setInterval(()=>post('ping').catch(()=>message('Local session ended. Reopen Exile Forge to reconnect.')),18000);
guard(async()=>{
  const init=await post('init');Object.assign(data,init);
  prices();await loadExample();
})();
