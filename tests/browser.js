(async () => {
  const el = id => document.getElementById(id);
  const passed = [];
  function check(value, message) {
    if (!value) throw Error(message);
    passed.push(message);
  }
  const select = (id, v) => {
    el(id).value = v;
    el(id).dispatchEvent(new Event("change", {bubbles:true}));
  };
  const fits = () => document.documentElement.scrollWidth <= innerWidth;
  check(fits(), 'fits initial viewport');
  if (el('rwaChart')) {
    el('rwaChart').scrollIntoView({behavior:"instant"});
    await new Promise(r=>setTimeout(r,300));
    for (const key of ['forecast', 'today', 'byscope', 'forecast']) {
      document.querySelector('[data-ds="'+key+'"]').click();
      const rows = [...document.querySelectorAll('#chartRows .name a')].map(el=>el.hash).sort();
      const table = [...document.querySelectorAll('#forecast .tablewrap:not([hidden]) .fig a')].map(el=>el.hash).sort();
      check(rows.length && rows.join()===table.join(),'chart matches table '+key);
      check(!rows.includes('#claim-sc-2028'),'no off-horizon point');
      check(fits(), 'report fits '+key);
    }
  } else {
    const data=JSON.parse(el('reader-data').textContent);
    const dates=Object.keys(data.history.distributed).sort();
    document.querySelector('[data-key=represented]').click();
    check(el('series-name').textContent==='Ledger records only','definition control');
    check(el('meaning').innerText.includes('unconfirmed'), 'ledger change is explained');
    select('trend','represented');
    check(!el('period').innerText.includes('21 Dec 2026') || el('period').innerText.includes('withheld'), 'series break');
    select('fund-filter','AAA');
    check(document.querySelectorAll('.fund:not([hidden])').length===3, 'three AAA assessments');
    el('fund-expand').click();
    check(document.querySelectorAll('.fund[open]:not([hidden])').length===3 && fits(), 'fund terms fit');
    select('fund-filter','all');
    check(document.querySelectorAll('.fund:not([hidden])').length===11 && fits(), 'all published ratings');
    check(el('volume').innerText.includes('$131M') && el('volume').innerText.includes('Net issuance'), 'volume methodology');
    check(el('treasury-shift').innerText.includes('$1.12B') && el('market-gap').innerText.includes('42%'), 'December analysis');
    select('question','size_today');
    select('basis','multisource');
    check(el('results').innerText.includes('$50.4B') && !el('results').innerText.includes('$89.8B'), 'stock and flow separated');
    select('basis','any');
    el('calculator').open=true;
    const shared = dates.filter(d => data.history.represented[d]).at(-1);
    select('date',shared);
    el('ledger').click();
    const sum=(data.history.distributed[shared]+data.history.represented[shared])/1e9;
    check(el('total').innerText.includes('$'+(+sum.toFixed(2))+'B'),'compatible sum');
    select('network','private');
    check(el('total').textContent.includes('Unavailable'),'unsupported network withheld');
    select('trend','stocks');
    check(el('period').textContent.includes('readings'),'time series');
    select('target','sc-2028');
    check(el('progress').textContent.includes('No matching'),'no proxy for broad projection');
    select('target','binance-2030-base');
    check(el('progress').textContent.includes('-58.69%'),'forecast revision');
    select('question','forecasts');
    select('basis','narrow');
    check(el('results').innerText.includes('2035') && !el('results').innerText.includes('DeFi only') && location.search.includes('basis=narrow'),'horizon and definition filter');
    select('basis','any');
    select('question','revised');
    check(el('results').innerText.includes('Previously'),'revisions filter');
    select('question','rails');
    check(el('results').innerText.includes('Related report') && location.search.includes('rails'),'stance and URL');
    select('desk','citi');
    check(el('results').children.length===1,'institution filter');
    el('library').open=true;
    check([...document.querySelectorAll('.claim')].length===Object.keys(data.figures).length,'evidence coverage');
    document.querySelectorAll('details').forEach(d=>d.open=true);
    check(fits(),'expanded content fits');
  }
  return passed;
})()
