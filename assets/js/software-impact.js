(() => {
  'use strict';
  const labels = {
    stars: 'GitHub stars', forks: 'GitHub forks', pypi_downloads: 'PyPI downloads · trailing 30 days',
    downloads: 'Bioconda downloads · cumulative', zenodo_views: 'Software archive · unique views',
    zenodo_downloads: 'Software archive · unique downloads', benchmark_views: 'Benchmark archive · unique views',
    benchmark_downloads: 'Benchmark archive · unique downloads', citations: 'Journal article citations · Crossref',
    external_issues: 'External issues', external_prs: 'External pull requests',
    external_contributors: 'External contributors', verified_studies: 'Verified external studies'
  };
  const get = id => document.getElementById(id);
  const format = new Intl.NumberFormat('en-NZ');
  const elem = (tag, text, parent, className) => {
    const el = document.createElement(tag); if (text !== null) el.textContent = text;
    if (className) el.className = className; if (parent) parent.append(el); return el;
  };
  const link = (parent, text, url) => {
    // Sources originate from the controlled collector. Refuse non-web schemes.
    try { const safe = new URL(url, document.baseURI); if (!['https:', 'http:'].includes(safe.protocol)) return;
      elem('a', text, parent).href = safe.href; } catch (_) { /* invalid URL */ }
  };
  const load = async name => {
    const r = await fetch(`/data/impact/${name}.json`, {cache:'no-cache'});
    if (!r.ok) throw new Error(`${name}: HTTP ${r.status}`); return r.json();
  };
  const date = s => s ? s.slice(0, 10) : '—';
  const valueText = v => Number.isInteger(v) && v >= 0 ? format.format(v) : '—';
  function cards(projects, data) {
    Object.entries(projects).forEach(([id, p]) => {
      const card = elem('article', null, get('impact-projects'), 'impact-project');
      elem('h2', p.name, card);
      const links = elem('p', null, card);
      link(links,'GitHub',`https://github.com/${p.repository}`); links.append(' · ');
      link(links,'Issues',`https://github.com/${p.repository}/issues`); links.append(' · ');
      link(links,'Pull requests',`https://github.com/${p.repository}/pulls`);
      if (p.publication_doi) { links.append(' · '); link(links,'Journal article',`https://doi.org/${p.publication_doi}`); }
      const grid = elem('div', null, card, 'impact-metrics');
      Object.entries(labels).forEach(([key,label]) => {
        if (key.startsWith('benchmark_') && !p.zenodo_benchmark_record) return;
        const m = data[id]?.metrics?.[key];
        const cell = elem('div', null, grid, 'impact-metric');
        elem('span', label, cell); elem('strong', valueText(m?.value), cell);
        if (m?.as_of) {
          const age = (Date.now() - Date.parse(m.as_of)) / 86400000;
          const threshold = key.startsWith('external_') ? 10 : key === 'verified_studies' ? 100 : 40;
          elem('small', `${date(m.as_of)} UTC${m.status === 'stale' || age > threshold ? ' · older observation' : ''}`, cell);
          if (m.status === 'stale') elem('small', `Latest attempt ${date(m.attempted_at)} unavailable`, cell);
        } else {
          const msg = key === 'verified_studies' ? 'Not yet reviewed' : key === 'citations' && !p.publication_doi ? 'No journal DOI configured' : m?.status === 'unavailable' ? `Unavailable · ${date(m.attempted_at)}` : 'Not yet collected';
          elem('small', msg, cell);
        }
        if (m?.source) link(cell, m.provider || 'Source', m.source);
      });
    });
  }
  function svgChart(rows, label) {
    const root = get('impact-chart'); root.replaceChildren();
    const valid = rows.filter(r => r.status === 'ok' && Number.isInteger(r.value));
    if (!valid.length) { elem('p','No successful observations for the selected period.',root); return; }
    const ns = 'http://www.w3.org/2000/svg';
    const add = (tag, attrs, parent, text) => { const node = document.createElementNS(ns,tag); Object.entries(attrs).forEach(([k,v])=>node.setAttribute(k,v)); if(text !== undefined) node.textContent=text; parent.append(node); return node; };
    const svg = add('svg',{viewBox:'0 0 760 280',role:'img','aria-label':`${label}; ${valid.length} successful observations. Full values in table below.`},root);
    const times = rows.map(r=>Date.parse(r.observed_at)); const first = Math.min(...times), last = Math.max(...times);
    const max = Math.max(1,...valid.map(r=>r.value)); const step = Math.max(1,Math.ceil(max/4)); const top=step*4;
    const x = t=>70+(last===first ? 330 : (t-first)/(last-first)*660); const y=v=>230-v/top*205;
    for(let i=0;i<=4;i++){const n=i*step; add('line',{x1:70,x2:730,y1:y(n),y2:y(n),stroke:'#d4dfdf'},svg);add('text',{x:60,y:y(n)+4,'text-anchor':'end'},svg,format.format(n));}
    // Plot only measured points, never interpolate between observations or over failed requests.
    valid.forEach(r=>{const c=add('circle',{cx:x(Date.parse(r.observed_at)),cy:y(r.value),r:5,fill:'#18746b',stroke:'#fff','stroke-width':1},svg); add('title',{},c,`${r.observed_at}: ${format.format(r.value)}`);});
    add('text',{x:70,y:260},svg,date(new Date(first).toISOString())); if(last!==first)add('text',{x:730,y:260,'text-anchor':'end'},svg,date(new Date(last).toISOString()));
  }
  function history(rows, projects) {
    const select=get('impact-metric'); Object.entries(labels).forEach(([key,label])=>{elem('option',label,select).value=key;}); select.value='pypi_downloads';
    const render=()=>{
      const project=get('impact-project').value, metric=select.value, from=get('impact-from').value, to=get('impact-to').value;
      const filtered=rows.filter(r=>r.project===project && r.metric===metric && (!from || date(r.observed_at)>=from) && (!to || date(r.observed_at)<=to)).sort((a,b)=>a.observed_at.localeCompare(b.observed_at));
      const good=filtered.filter(r=>r.status==='ok'); const summary=get('impact-summary');
      summary.textContent=`${projects[project].name} · ${labels[metric]} · ${good.length} successful observations`;
      if(good.length){const first=good[0], last=good[good.length-1]; summary.textContent+=` · First: ${valueText(first.value)} (${date(first.observed_at)}) · Last: ${valueText(last.value)} (${date(last.observed_at)})`; if(good.length>1 && metric!=='pypi_downloads') summary.textContent+=` · Observed net change: ${format.format(last.value-first.value)}`;}
      svgChart(filtered, labels[metric]); const body=get('impact-history');body.replaceChildren();
      [...filtered].reverse().forEach(r=>{const tr=elem('tr',null,body);elem('td',r.observed_at.replace('T',' ').slice(0,19),tr);elem('td',valueText(r.value),tr);elem('td',r.status.replaceAll('_',' '),tr);const td=elem('td',null,tr);if(r.source)link(td,r.provider,r.source);else td.textContent=r.provider;});
    };
    ['impact-project','impact-metric','impact-from','impact-to'].forEach(id=>get(id).addEventListener('change',render));
    get('impact-export').addEventListener('click',()=>{
      const from=get('impact-from').value, to=get('impact-to').value;
      const output=[['project','metric','window','provider','first_observed_utc','first_value','last_observed_utc','last_value','observed_net_change','successful_observations']];
      Object.keys(projects).forEach(project=>Object.keys(labels).forEach(metric=>{
        const good=rows.filter(r=>r.project===project && r.metric===metric && r.status==='ok' && (!from || date(r.observed_at)>=from) && (!to || date(r.observed_at)<=to)).sort((a,b)=>a.observed_at.localeCompare(b.observed_at));
        if(!good.length)return;
        const a=good[0],b=good[good.length-1];
        output.push([project,metric,b.window,b.provider,a.observed_at,a.value,b.observed_at,b.value,good.length>1 && metric!=='pypi_downloads'?b.value-a.value:'',good.length]);
      }));
      const csv=output.map(row=>row.map(v=>'"'+String(v).replaceAll('"','""')+'"').join(',')).join('\r\n')+'\r\n';
      const url=URL.createObjectURL(new Blob([csv],{type:'text/csv;charset=utf-8'}));
      const a=document.createElement('a');a.href=url;a.download=`software-impact-${from||'start'}-to-${to||'latest'}.csv`;document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);
    });
    render();
  }
  function studies(projects, review){Object.entries(projects).forEach(([key,p])=>{const box=elem('div',null,get('impact-studies'),'impact-project');elem('h3',p.name,box);const r=review[key];elem('p',r.reviewed_on?`Last reviewed ${r.reviewed_on} · ${r.studies.length} verified articles`:'Review not yet recorded; absence of entries does not establish zero use.',box);if(r.studies.length){const ul=elem('ul',null,box);r.studies.forEach(s=>{const li=elem('li',null,ul);link(li,s.title,'https://doi.org/'+s.doi);elem('p',s.evidence,li);});}});}
  (async()=>{try{const projects=await load('projects'); const ids=Object.keys(projects);const [rows,review,...results]=await Promise.all([load('history'),load('verified-studies'),...ids.map(load)]);cards(projects,Object.fromEntries(ids.map((id,i)=>[id,results[i]])));history(rows,projects);studies(projects,review);get('impact-status').textContent='Recorded data loaded. All dates are UTC.';}catch(e){get('impact-status').textContent='Impact data could not be loaded. The historical CSV remains available above.';console.error(e);}})();
})();
