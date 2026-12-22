"use strict";
(() => {
  const byId = id => document.getElementById(id);
  const data = JSON.parse(byId('reader-data').textContent);
  const {history: series, figures, names, sources, desks, urls} = data;
  const money = n => n < 1e9 ? '$' + +(n / 1e6).toFixed(2) + 'M' : n >= 1e12 ? '$' + +(n / 1e12).toFixed(2) + 'T' : '$' + +(n / 1e9).toFixed(2) + 'B';
  const percent = n => (n > 0 ? '+' : '') + n.toFixed(2) + '%';
  const day = 86400000;
  const latest = key => Object.keys(series[key]).sort().at(-1);
  const amount = key => series[key][latest(key)];
  const when = d => new Date(d).toLocaleDateString('en-GB', {day:'numeric',month:'short',year:'numeric',timeZone:'UTC'});
  const node = (tag, text, url) => {
    const element = document.createElement(tag);
    element.textContent = text;
    if (url) element.href = url;
    return element;
  };
  const option = (id, key, label) => byId(id).add(new Option(label, key));
  const params = new URLSearchParams(location.search);
  const restore = id => {
    const el = byId(id);
    if ([...el.options].some(o => o.value === params.get(id))) el.value = params.get(id);
  };
  const views = {
    distributed:'Eligible investors can hold and transfer these tokens on a blockchain. This measure excludes stablecoins and record-only assets.',
    represented:'A blockchain records ownership, but the asset changes hands elsewhere. This is a separate category from transferable assets.',
    stablecoins:'Tokens designed to track a reference value, often the dollar. Their reserves can overlap with the assets they finance.',
    treasuries:'A subset of transferable assets. These products include funds holding U.S. government debt.',
    commodities:'A subset of transferable assets linked to physical goods such as gold, or to securities and funds that track them.',
    stocks:'A subset of transferable assets. A token can track an equity or ETF without giving its holder shareholder rights.',
    llama:'Circulating stablecoin value in dollars across tracked pegs. Coverage differs from RWA.xyz. Never add the two stablecoin estimates.'
  };
  const breaksFor = key => Object.entries(data.breaks?.[key] || {});
  function renderReading(key) {
    const date = latest(key);
    const days = Math.floor(Date.now()/day) - Date.parse(date)/day;
    byId('series-name').textContent = names[key];
    byId('value').textContent = money(amount(key));
    byId('asof').textContent = when(date);
    byId('age').textContent = (key === 'llama' ? 'Provider date' : 'Dashboard read') + ' · ' + when(date)
      + (days > 2 ? ' · Stale (' + days + ' days old)' : '');
    byId('provider').href = urls[key];
    byId('provider').textContent = (key === 'llama' ? 'DefiLlama' : 'RWA.xyz') + ' ↗';
    byId('meaning').textContent = views[key];
    for (const [start, reason] of breaksFor(key)) {
      if (date >= start) byId('meaning').append(node('small',reason));
    }
    if (key === 'distributed' && series.treasuries[date]) {
      byId('meaning').textContent += ' About $' + Math.round(100 * series.treasuries[date] / amount(key))
        + ' in every $100 is tied to U.S. Treasury funds.';
    }
    for (const btn of byId('series').children) btn.setAttribute('aria-pressed', btn.dataset.key === key);
  }
  for (const key of ['distributed','represented','stablecoins']) {
    const btn = node('button', '');
    btn.className = 'metric';
    btn.dataset.key = key;
    btn.append(node('span', names[key].split(' · ')[0]), node('b',money(amount(key))));
    if (latest(key) !== latest('distributed')) btn.firstChild.append(node('small',when(latest(key))));
    btn.onclick = () => renderReading(key);
    byId('series').append(btn);
  }
  renderReading('distributed');

  const dates = new Set(Object.keys(series).filter(k => ['distributed','represented','stablecoins'].includes(k)).flatMap(k => Object.keys(series[k])));
  for (const date of [...dates].sort().reverse()) option('date',date,when(date));
  function calculate() {
    const end = byId('date').value;
    const asset = byId('asset').value;
    const out = byId('total');
    if (byId('network').value !== 'all') {
      out.textContent = 'Unavailable for this date. Network access and transferability describe different things.';
      const pub=figures['21shares-today-public'], combined=figures['21shares-today-permissioned'];
      const example=node('small','Separate example from the June 2026 21Shares report · ');
      example.append(node('a',range(pub)+' public',claim(pub)),' or ',node('a',range(combined)+' including permissioned networks',claim(combined)),'. No private-only total was published.');
      out.append(example);
      return;
    }
    const keys = asset === 'none' ? [] : [asset];
    if (byId('ledger').checked) keys.push('represented');
    if (byId('cash').checked) keys.push('stablecoins');
    const missing = keys.filter(k => !series[k]?.[end]);
    if (!keys.length || missing.length) {
      out.textContent = !keys.length ? 'Choose at least one category.' : 'No total. Missing ' + missing.map(k=>names[k]).join(', ') + ' for this date.';
      return;
    }
    const sum = keys.reduce((v,k)=>v+series[k][end],0);
    out.replaceChildren(node('div', money(sum) + ' · ' + when(end)));
    for(const k of keys) {
      const row = node('small','');
      row.append(node('a', names[k]+' · '+money(series[k][end])+' ↗',urls[k]));
      out.append(row);
    }
  }
  byId('calculator').onchange = calculate;
  calculate();

  function trend() {
    const key = byId('trend').value, rows = series[key], end = latest(key);
    const dates = Object.keys(rows).sort();
    const format=key==='usdc-holders'? n=>n.toLocaleString('en-US') : money;
    const vs = dates.map(d=>rows[d]);
    const lo = Math.min(...vs), hi = Math.max(...vs);
    const chart = byId('chart');
    const title = node('div',format(rows[end]));
    title.className = 'large';
    chart.replaceChildren(title);
    const ns = 'http://www.w3.org/2000/svg';
    const svg = document.createElementNS(ns,'svg');
    svg.setAttribute('viewBox','0 0 420 120');
    svg.setAttribute('preserveAspectRatio','none');
    svg.setAttribute('role','img');
    svg.setAttribute('aria-label',names[key] + ', ' + dates.length + ' readings from ' + when(dates[0]) + ' to ' + when(end) + ', minimum ' + format(lo) + ', maximum ' + format(hi));
    const line = document.createElementNS(ns,'path');
    let path = '';
    dates.forEach((d,i)=>{
      const x = 5 + 410*(Date.parse(d)-Date.parse(dates[0]))/(Date.parse(end)-Date.parse(dates[0])||1);
      const y = hi === lo ? 60 : 110 - (rows[d]-lo)/(hi-lo)*100;
      const gap = !i || data.breaks?.[key]?.[d] || Date.parse(d) - Date.parse(dates[i-1]) !== day;
      path += (gap?'M':'L') + x + ' ' + y;
      if(gap || i===dates.length-1){
        const dot = document.createElementNS(ns,'circle');
        for (const [name,v] of Object.entries({cx:x,cy:y,r:4,fill:'var(--red)'})) dot.setAttribute(name,v);
        svg.append(dot);
      }
    });
    line.setAttribute('d',path);
    line.setAttribute('stroke','var(--teal)');
    line.setAttribute('stroke-width',2.5);
    line.setAttribute('fill','none');
    svg.prepend(line);
    chart.append(svg);
    const label=dates.length===1 ? when(end) : when(dates[0])+' – '+when(end);
    byId('period').replaceChildren(node('a',label+' ↗', urls[key]),
      dates.length===1 ? ' · 1 reading' : ' · '+dates.length+' readings · '+ format(lo)+' to '+format(hi));
    for (const [start, reason] of breaksFor(key)) {
      if (dates[0] < start && start <= end) byId('period').append(node('small',reason));
    }
    byId('returns').replaceChildren();
    for (const n of [7,30,90]) {
      const from = new Date(Date.parse(end)-day*n).toISOString().slice(0,10);
      const interrupted = breaksFor(key).some(([start])=>from < start && start <= end);
      const cell = node('div', interrupted ? 'Series break' : rows[from] ? percent((rows[end]/rows[from]-1)*100) : 'No data');
      cell.append(node('small',n+' days'));
      byId('returns').append(cell);
    }
  }
  for (const key of ['llama', ...Object.keys(series).filter(k=>k!=='llama')]) option('trend',key,names[key]);
  byId('trend').onchange=trend;
  trend();
  const older = [...document.querySelectorAll('.weeks details')].slice(1);
  const more=byId('more');
  more.hidden=!older.length;
  function weeks(show) {
    older.forEach(el=>el.hidden=!show);
    more.setAttribute('aria-expanded',show);
    more.textContent=show?'Hide earlier weeks':'Earlier weeks';
  }
  weeks(false);
  more.onclick=()=>weeks(more.getAttribute('aria-expanded')!=='true');

  const funds = [...document.querySelectorAll('.fund')];
  byId('fund-filter').onchange = () => {
    const rating = byId('fund-filter').value;
    for (const row of funds) row.hidden = rating !== 'all' && row.dataset.rating !== rating;
    byId('fund-count').textContent = funds.filter(row=>!row.hidden).length + ' of ' + funds.length + ' funds';
  };
  byId('fund-expand').onclick = () => {
    const button = byId('fund-expand');
    const show = button.getAttribute('aria-pressed') !== 'true';
    funds.forEach(row=>row.open=show);
    button.setAttribute('aria-pressed', String(show));
    button.textContent = show ? 'Collapse terms' : 'Expand all terms';
  };
  byId('fund-filter').onchange();

  const all = Object.values(figures);
  const current = all.filter(f=>f.status==='current');
  const previous = f => all.filter(old=>old.superseded_by===f.id);
  const label = f => f.label || desks[f.desk];
  const claim = f => '#claim-'+f.id;
  const range = f => f.low_usd === f.value_usd && f.high_usd ? money(f.low_usd)+'–'+money(f.high_usd) : (f.approx?'~':'')+money(f.value_usd);
  const active = figures['defillama-active-nov'], onchain = figures['defillama-onchain-nov'];
  const fraction = Math.round(100 * active.value_usd / onchain.value_usd);
  byId('active-example').append('On '+when(active.as_of)+', DefiLlama counted ',
    node('a', money(active.value_usd)+' as active', claim(active)), ' out of ',
    node('a', money(onchain.value_usd)+' on public blockchains', claim(onchain)),
    '. That means investors or financial applications bore market risk on about $'+fraction+' of every $100 tracked.');
  const targets = current.filter(f=>f.kind==='forecast' && f.horizon && ['market_size','stablecoin_supply'].includes(f.metric));
  targets.sort((a,b)=>previous(b).length-previous(a).length);
  for (const f of targets) option('target',f.id,label(f)+' · '+f.horizon+' · '+range(f));
  function tracker() {
    const f = figures[byId('target').value], detail = byId('target-detail'), progress=byId('progress');
    const value = node('div','');
    value.className='large';
    value.append(node('a',range(f),claim(f)));
    detail.replaceChildren(value,node('p',f.definition),node('small','Published '+f.published+' · Target '+f.horizon));
    const revisions = [];
    let cursor=f;
    while (previous(cursor).length && !revisions.includes(cursor)) {
      revisions.push(cursor);
      cursor=previous(cursor)[0];
    }
    const old=previous(f)[0];
    if(old) {
      progress.replaceChildren(node('b',percent(100*(f.value_usd/old.value_usd-1))+' since the prior estimate'));
      for (const item of [cursor,...revisions.reverse()]) {
        const row=node('p','');
        row.append(node('a',item.published+' · '+money(item.value_usd),claim(item)));
        progress.append(row);
      }
    } else progress.replaceChildren(node('p','No earlier value for this projection is recorded.'));
    if (Number.isFinite(data.scores[f.id])) {
      progress.append(node('p', 'Signed forecast error '+percent(data.scores[f.id])),
        node('a','Matched year-end observation ↗',claim(figures[f.outcome])));
      return;
    }
    const key = f.metric==='stablecoin_supply' ? 'llama' :
      (f.scope==='narrow' && f.includes_stablecoins===false && !f.asset_class ? 'distributed' : null);
    if (!key) {
      progress.append(node('small','No matching reference series. Growth and progress are withheld because the scope differs or is unclear.'));
      return;
    }
    const start=amount(key), years=(Date.UTC(f.horizon,11,31)-Date.parse(latest(key)))/day/365.2425;
    const note=node('small','Illustrative benchmark · ');
    note.append(node('a',names[key]+' at '+money(start)+' on '+when(latest(key)),urls[key]), '. Definitions may differ. No accuracy score without a matched year-end observation.');
    if (years>0) {
      const goals=f.low_usd===f.value_usd ? [f.value_usd,f.high_usd] : [f.value_usd];
      const rate=goals.map(n=>percent(100*((n/start)**(1/years)-1))).join(' to ');
      progress.append(node('p',rate+' annual growth required through December '+f.horizon+'.'),
        node('p','Current benchmark as a share of target: '+goals.slice().reverse().map(n=>(100*start/n).toFixed(2)+'%').join(' to ')));
    }
    progress.append(note);
  }
  restore('target');
  byId('target').onchange=tracker;
  tracker();

  option('desk','all','All institutions');
  for (const k of [...new Set(data.positions.map(p=>p.desk))].sort((a,b)=>desks[a].localeCompare(desks[b]))) option('desk',k,desks[k]);
  for (const [key,name] of Object.entries(data.scopes)) option('basis',key,key==='public'?'Public networks':name);
  option('basis','null','Unclassified');
  const controls=['question','desk','basis','scope'];
  function compare() {
    const q=byId('question').value, desk=byId('desk').value, scope=byId('scope').value;
    const basis=byId('basis').value;
    const numeric=['size_2030','size_today','forecasts','revised'].includes(q);
    byId('basis-label').hidden=!numeric;
    byId('include').hidden=!numeric;
    const results=byId('results');
    results.replaceChildren();
    function result(name,note,description,value,url) {
      const row=node('div',''), publisher=node('div',''), link=node('a',value,url);
      row.className='result';
      publisher.append(node('b',name),node('small',note));
      if (numeric) link.replaceChildren(node('strong',value));
      row.append(publisher,node('p',description),link);
      results.append(row);
    }
    if (numeric) {
      const matches=current.filter(f=>(desk==='all'||f.desk===desk) && (scope==='all'||String(f.includes_stablecoins)===scope))
        .filter(f=>basis==='any'||String(f.scope)===basis)
        .filter(f=>q==='revised' ? f.kind==='forecast' && previous(f).length :
          f.metric==='market_size' && (q==='size_today' ? f.kind==='today' : f.kind==='forecast' && (q==='forecasts'||f.horizon===2030)))
        .sort((a,b)=>b.value_usd-a.value_usd);
      for(const f of matches) {
        const status=f.includes_stablecoins===null?'unknown':f.includes_stablecoins?'included':'excluded';
        const period=f.horizon ? f.horizon+' · '+(f.low_usd===f.value_usd?'range':f.scenario||'estimate') : f.as_of||'Date unknown';
        const change=q==='revised'?'Previously '+money(previous(f)[0].value_usd)+'. ':'';
        result(label(f),period+' · Stablecoins '+status,change+f.definition,range(f),claim(f));
      }
    } else {
      for (const p of data.positions.filter(p=>p.question===q && (desk==='all'||desk===p.desk))) {
        const value=data.questions[q].values.find(x=>x.id===p.value);
        result(desks[p.desk],value.label+(p.qualifier?' · '+p.qualifier:''),value.description,(sources[p.source][2]||'Related report')+' ↗',sources[p.source][1]);
      }
    }
    byId('count').textContent=results.childElementCount+' results';
    if (!results.childElementCount) results.append(node('p','No matching published position. Try a different institution or definition.'));
    byId('share').textContent='Copy comparison link';
  }
  for(const id of controls) {
    restore(id);
    byId(id).onchange=()=>{
      const url=new URL(location.href);
      for(const k of controls) url.searchParams.set(k,byId(k).value);
      url.hash='explore';
      history.replaceState(null,'',url);
      compare();
    };
  }
  compare();
  byId('share').onclick=async()=>{
    const url=new URL(location.href);
    for(const k of controls) url.searchParams.set(k,byId(k).value);
    url.hash='explore';
    try {await navigator.clipboard.writeText(url.href);byId('share').textContent='Link copied';}
    catch {window.prompt('Copy this comparison link',url.href);}
  };
  function follow() {
    const id=location.hash.slice(1);
    if(['consensus','map','forecast','denominator','stablecoins','lead-asset','rails','constraint','takeaway','sources','revisions','top'].includes(id)){
      location.replace('research.html#'+id);
      return;
    }
    const el=byId(id);
    if (!el) return;
    if(id.startsWith('week-')) weeks(true);
    if(id.startsWith('claim-')) byId('library').open=true;
    if(el.tagName==='DETAILS') el.open=true;
    el.scrollIntoView();
  }
  window.addEventListener('hashchange',follow);
  follow();
})();
