/* Shared data rendered by the server; all period filters use one query contract. */
(function () {
  'use strict';
  const escape = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  function barMarkup(rows, key = 'n', action = '') {
    if (!rows.length) return '<p class="ops-empty">No matching records in this view.</p>';
    const max = Math.max(1, ...rows.map(r => Number(r[key]) || 0));
    return '<div class="ops-bars">' + rows.map(r => {
      const tag = action ? 'button' : r.id ? 'a' : 'div';
      const attributes = action ? ` type="button" data-filter-${action}="${escape(r.code)}"` : r.id ? ` href="/equipment/${encodeURIComponent(r.id)}"` : '';
      const color = /^#[a-f0-9]{6}$/i.test(r.color || '') ? r.color : '#427db6';
      return `<${tag} class="ops-bar-row"${attributes}><span>${escape(r.label || r.name)}</span><b>${escape(r[key])}</b><div class="ops-bar-track"><i class="ops-bar-fill" style="width:${100*(Number(r[key])||0)/max}%;background:${color}"></i></div>${r.cumulative !== undefined ? `<small>${escape(r.cumulative)}% cumulative share</small>` : ''}</${tag}>`;
    }).join('') + '</div>';
  }
  function trendMarkup(rows, width = 720) {
    if (!rows.length) return '<p class="ops-empty">No elapsed intervals in this period.</p>';
    const recorded = rows.filter(row => row.has_history !== false);
    if (!recorded.length) return '<p class="ops-empty">No recorded site history for these dates.</p>';

    const max = Math.max(1, ...recorded.flatMap(row => [row.reported, row.verified]));
    const magnitude = 10 ** Math.floor(Math.log10(Math.max(max / 4, 1)));
    const step = [1, 2, 5, 10].find(multiplier => multiplier * magnitude * 4 >= max) * magnitude;
    const ceiling = Math.ceil(max / step) * step;
    const left = String(ceiling).length * 8 + 12, right = width - 10, top = 12, baseline = 146;
    const x = index => rows.length === 1 ? (left + right) / 2 : left + index / (rows.length - 1) * (right - left);
    const y = count => baseline - count / ceiling * (baseline - top);
    let grid = '';
    for (let count = 0; count <= ceiling; count += step) {
      grid += `<line x1="${left}" x2="${right}" y1="${y(count)}" y2="${y(count)}" stroke="#d9e1e8"/>
        <text x="${left - 8}" y="${y(count) + 4}" text-anchor="end">${count}</text>`;
    }
    const labelCount = Math.max(2, Math.min(rows.length, Math.floor((right - left) / 105) + 1));
    const tickIndexes = new Set(Array.from({length: labelCount}, (_, i) => Math.round(i * (rows.length - 1) / (labelCount - 1))));
    const labels = [...tickIndexes].map(index => {
      const anchor = rows.length === 1 ? 'middle' : index === 0 ? 'start' : index === rows.length - 1 ? 'end' : 'middle';
      return `<text x="${x(index)}" y="${baseline + 24}" text-anchor="${anchor}">${escape(rows[index].label)}</text>`;
    }).join('');
    const series = [['reported', '#225e93', 'Reports received'], ['verified', '#207559', 'Closures verified']];
    const lines = series.map(([key, color, title]) => {
      const points = [], markers = [];
      rows.forEach((row, i) => {
        if (row.has_history === false) return;
        const cx = x(i), cy = y(row[key]);
        points.push(`${cx},${cy}`);
        if (rows.length < 42 || i === rows.length - 1) {
          const shape = key === 'verified'
            ? `<rect x="${cx - 2}" y="${cy - 2}" width="4" height="4"`
            : `<circle cx="${cx}" cy="${cy}" r="3.5"`;
          markers.push(`${shape} fill="${color}"><title>${escape(row.label)} · ${title}: ${row[key]}</title></${key === 'verified' ? 'rect' : 'circle'}>`);
        }
      });
      const stroke = key === 'verified' ? 'stroke-dasharray="6 4"' : '';
      return `<polyline points="${points.join(' ')}" fill="none" stroke="${color}" stroke-width="2.5" ${stroke}/>${markers.join('')}`;
    }).join('');
    let note = '';
    if (recorded.length < rows.length) note += 'Earlier intervals have no recorded site history. ';
    if (recorded.length === 1) note += 'One recorded interval is available. ';
    if (recorded.every(row => row.reported === 0 && row.verified === 0)) note += 'No reports or verifications recorded in these intervals.';
    return `<div class="ops-chart-key"><span><i></i>Reports received</span><span><i></i>Closures verified</span></div>
      <div class="trend-axis-title">Cases per interval</div>
      <svg class="ops-trend-svg" viewBox="0 0 ${width} 181" role="img" aria-label="Case counts by interval. Exact dates and counts are in View trend data.">${grid}${lines}${labels}</svg>
      ${note ? `<p class="trend-note">${note.trim()}</p>` : ''}`;
  }
  function clampView(base, next) {
    const w=Math.max(base.w/8,Math.min(base.w,next.w)),h=base.h*w/base.w;
    return {x:Math.max(base.x,Math.min(next.x,base.x+base.w-w)),y:Math.max(base.y,Math.min(next.y,base.y+base.h-h)),w,h};
  }
  function zoomView(base,view,factor,cx=view.x+view.w/2,cy=view.y+view.h/2) {
    const w=Math.max(base.w/8,Math.min(base.w,view.w*factor)),ratio=w/view.w;
    return clampView(base,{x:cx-(cx-view.x)*ratio,y:cy-(cy-view.y)*ratio,w});
  }
  // Export pure renderers for fast tests without a browser or a chart library.
  if (typeof module !== 'undefined' && module.exports) module.exports={escape,barMarkup,trendMarkup,clampView,zoomView};
  if (typeof document === 'undefined') return;
  const dataNode=document.getElementById('ops-data');
  if (!dataNode) return;
  const data=JSON.parse(dataNode.textContent), byId=new Map(data.map.assets.map(a=>[a.id,a]));
  const $=id=>document.getElementById(id), $$=s=>Array.from(document.querySelectorAll(s));
  const form=$('overview-filters'), plan=$('ops-plan'), detail=$('ops-asset-detail');
  const submit=()=>form.requestSubmit ? form.requestSubmit() : form.submit();
  $('ops-area')?.addEventListener('change', event => {
    form.elements.namedItem('map_scope').value = event.target.value ? '' : 'site';
  });
  $('ops-map-area')?.addEventListener('change', event => {
    const choice = event.target.value;
    form.elements.namedItem('area').value = ['assigned', 'site'].includes(choice) ? '' : choice;
    form.elements.namedItem('map_scope').value = choice === 'site' ? 'site' : '';
    form.action = event.target.form.action;
    submit();
  });
  function applyFilter(name,value) { const input=form.elements.namedItem(name); if(input){input.value=value;submit();} }
  const startDate = $('ops-start'), endDate = $('ops-end'), period = $('ops-period');
  function validateDates() {
    const reversed = period.value === 'custom' && startDate.value && endDate.value && startDate.value > endDate.value;
    endDate.setCustomValidity?.(reversed ? 'Choose a To date on or after the From date.' : '');
  }
  [startDate, endDate].forEach(field => field.addEventListener('change', () => {
    period.value = 'custom';
    validateDates();
  }));
  period.addEventListener('change', validateDates);
  $('ops-map-mode').addEventListener('change',event=>{$('ops-map-mode-value').value=event.target.value;submit();});
  ['zone','heat','known'].forEach(kind=>$( `ops-${kind}-toggle`).addEventListener('change',e=>{
    $(kind==='zone'?'ops-zones':`ops-${kind}`).toggleAttribute('hidden',!e.target.checked);
    if(kind==='known'&&!e.target.checked)$('ops-known-detail').hidden=true;
  }));
  $('ops-opacity').addEventListener('input',e=>$('ops-heat').setAttribute('opacity',Number(e.target.value)/100));
  let selectedId=null, focusedArea='';
  const explorer = $('home-explorer'), casePin = $('home-case-pin'), selectionNote = $('map-selection-note');
  function clearCase() {
    casePin?.setAttribute('hidden', '');
    if (selectionNote) selectionNote.textContent = '';
    $$('[data-home-case]').forEach(row => row.classList.remove('selected'));
  }
  function clearSelection(){clearCase();selectedId=null;detail.hidden=true;$$('.ops-asset,.ops-asset-row').forEach(el=>el.classList.remove('selected'));}
  function setAreaFocus(code) {
    focusedArea = code;
    for (const marker of $$('[data-map-asset]')) {
      marker.classList.toggle('outside-focused-area', Boolean(code) && marker.dataset.area !== code);
    }
    const label = $('ops-focus-label');
    if (label) label.textContent = code ? data.map.zones[code].name : 'Scroll to zoom · drag to pan';
    filterAssets();
  }
  function selectAsset(id, focus=false) {
    const a=byId.get(id);if(!a)return;
    if (focusedArea && a.area_code !== focusedArea) setAreaFocus('');
    clearCase();
    if (explorer) explorer.open = true;
    const equipmentToggle = $('ops-equipment-toggle');
    if (equipmentToggle && !equipmentToggle.checked) {
      equipmentToggle.checked = true;
      $('ops-assets').removeAttribute('hidden');
    }
    selectedId=id;detail.hidden=false;$('ops-known-detail').hidden=true;
    $$('[data-map-asset]').forEach(el=>el.classList.toggle('selected',el.dataset.mapAsset===id));
    $$('[data-list-asset]').forEach(el=>el.classList.toggle('selected',el.dataset.listAsset===id));
    detail.innerHTML=`<button type="button" class="ops-close-detail" aria-label="Close equipment details">×</button><h3>${escape(a.tag)} · ${escape(a.label)}</h3><div class="ops-detail-meta">${escape(a.id)} · ${escape(a.area_code)}</div><p><strong>${a.count}</strong> reports in this map view · <strong>${a.active}</strong> outstanding</p><p>Highest recorded risk: <strong>${escape(a.level || 'No matching reports')}</strong></p>${a.approximate?'<p class="ops-detail-meta">Approximate visual association; confirm the actual location before reporting.</p>':''}<a class="btn primary" href="/report?asset=${encodeURIComponent(a.id)}">Report at this equipment</a><a class="btn secondary" href="/equipment/${encodeURIComponent(a.id)}">Equipment history and controls</a>${a.cases.length?'<ul>'+a.cases.slice(0,8).map(c=>`<li><a href="/hazards/${c.id}">#${c.id}</a> · ${escape(c.level)} · ${escape(c.state.replaceAll('_',' '))}${c.overdue?' · overdue':''}</li>`).join('')+'</ul>':''}`;
    detail.querySelector('button').addEventListener('click',clearSelection);
    if(focus){view.w=Math.min(view.w,650);view.h=view.w*base.h/base.w;view.x=a.display_x-view.w/2;view.y=a.display_y-view.h/2;renderView();}
    detail.setAttribute('aria-live','polite');
  }
  function filterAssets(){const q=$('ops-search').value.trim().toLowerCase(),kind=$('ops-kind').value;let n=0;$$('[data-list-asset]').forEach(el=>{const a=byId.get(el.dataset.listAsset);const matches=el.dataset.search.includes(q)&&(!kind||el.dataset.kind===kind)&&(!focusedArea||q||a?.area_code===focusedArea);el.hidden=!matches;if(matches)n++;});$('ops-no-match').hidden=n>0;}
  function filterKinds() {
    const kind = $('ops-kind').value;
    filterAssets();
    $$('[data-map-asset]').forEach(el => {
      const outsideScope = data.map.scope && !data.map.scope.includes(el.dataset.area);
      el.toggleAttribute('hidden', Boolean(outsideScope || (kind && kind !== el.dataset.kind)));
    });
  }
  $('ops-search').addEventListener('input',filterAssets);
  $('ops-kind').addEventListener('change',filterKinds);
  const raw=plan.dataset.baseBox.split(' ').map(Number),base={x:raw[0],y:raw[1],w:raw[2],h:raw[3]};let view={...base},drag=null,suppressClick=false;
  const labels = plan.hasAttribute?.('data-scoped-map');
  function sizeAreaLabels() {
    if (!labels) return;
    const scale = plan.getScreenCTM()?.a;
    if (scale > 0) plan.style.setProperty('--area-label-scale', 1 / scale);
  }
  if (labels && typeof ResizeObserver !== 'undefined') new ResizeObserver(sizeAreaLabels).observe(plan);
  function renderView() {
    view = clampView(base, view);
    plan.setAttribute('viewBox', `${view.x} ${view.y} ${view.w} ${view.h}`);
    sizeAreaLabels();
    const detailZoom = base.w / view.w >= 1.35 || (Boolean(focusedArea) && view.w < base.w);
    plan.classList.toggle('map-detail-zoom', detailZoom);
  }
  const zoomStep = 0.7;
  function zoom(factor,cx,cy){view=zoomView(base,view,factor,cx,cy);renderView();}
  function scopeView() {
    const zones = (data.map.scope || []).map(code => data.map.zones[code]).filter(Boolean);
    if (!zones.length) return {...base};
    const x = Math.min(...zones.map(z => z.x)), y = Math.min(...zones.map(z => z.y));
    const w = Math.max(...zones.map(z => z.x + z.w)) - x;
    const h = Math.max(...zones.map(z => z.y + z.h)) - y;
    const width = Math.min(base.w, Math.max(w + 90, (h + 90) * base.w / base.h));
    return clampView(base, {x:x + (w - width)/2, y:y + (h - width * base.h/base.w)/2, w:width});
  }
  function wholeSite() {
    clearSelection();
    setAreaFocus('');
    view = scopeView();
    renderView();
  }
  function focusArea(code){const z=data.map.zones?.[code];if(!z)return;if(explorer)explorer.open=true;setAreaFocus(code);clearSelection();const w=Math.min(base.w,Math.max(z.w+90,(z.h+90)*base.w/base.h));view={x:z.x+z.w/2-w/2,y:z.y+z.h/2-(w*base.h/base.w)/2,w,h:w*base.h/base.w};renderView();$('ops-known-detail').hidden=false;$$('[data-area-guide]').forEach(el=>{el.hidden=el.dataset.areaGuide!==code;});}
  if (data.map.scope) {view=scopeView();renderView();}
  $('ops-whole-site')?.addEventListener('click',wholeSite);
  $$('[data-feature-toggle]').forEach(el=>el.addEventListener('change',()=>$(el.dataset.featureToggle)?.toggleAttribute('hidden',!el.checked)));
  $$('[data-ops-zoom]').forEach(b=>b.addEventListener('click',()=>{if(b.dataset.opsZoom==='reset')wholeSite();else zoom(b.dataset.opsZoom==='in'?zoomStep:1/zoomStep);}));
  function localPoint(x,y){return new DOMPoint(x,y).matrixTransform(plan.getScreenCTM().inverse());}
  plan.addEventListener('wheel',e=>{e.preventDefault();const point=localPoint(e.clientX,e.clientY);zoom(Math.exp(Math.max(-120,Math.min(120,e.deltaY))*.0025),point.x,point.y);},{passive:false});
  plan.addEventListener('dblclick',e=>{if(e.target.closest('[data-map-asset]'))return;e.preventDefault();const p=localPoint(e.clientX,e.clientY);zoom(.65,p.x,p.y);});
  plan.addEventListener('keydown',e=>{if(e.target!==plan)return;const step=view.w*.08;if(['+','=','-','ArrowLeft','ArrowRight','ArrowUp','ArrowDown','Home'].includes(e.key))e.preventDefault();if(e.key==='+'||e.key==='=')zoom(zoomStep);else if(e.key==='-')zoom(1/zoomStep);else if(e.key==='Home')wholeSite();else{if(e.key==='ArrowLeft')view.x-=step;if(e.key==='ArrowRight')view.x+=step;if(e.key==='ArrowUp')view.y-=step;if(e.key==='ArrowDown')view.y+=step;renderView();}});
  const pointers=new Map();let pinch=null;
  plan.addEventListener('pointerdown',e=>{if(e.button!==0)return;pointers.set(e.pointerId,{x:e.clientX,y:e.clientY});drag={x:e.clientX,y:e.clientY,view:{...view},moved:false};if(pointers.size===2){const [a,b]=[...pointers.values()];pinch={distance:Math.hypot(a.x-b.x,a.y-b.y),view:{...view},center:localPoint((a.x+b.x)/2,(a.y+b.y)/2)};}});
  plan.addEventListener('pointermove',e=>{
    if(!pointers.has(e.pointerId))return;pointers.set(e.pointerId,{x:e.clientX,y:e.clientY});
    if(pointers.size===2&&pinch){const [a,b]=[...pointers.values()],distance=Math.hypot(a.x-b.x,a.y-b.y);if(distance>0){view=zoomView(base,pinch.view,pinch.distance/distance,pinch.center.x,pinch.center.y);renderView();drag.moved=true;}return;}
    if(!drag)return;const dx=e.clientX-drag.x,dy=e.clientY-drag.y;if(Math.abs(dx)+Math.abs(dy)<6)return;drag.moved=true;plan.setPointerCapture?.(e.pointerId);const matrix=plan.getScreenCTM();view={...drag.view,x:drag.view.x-dx/matrix.a,y:drag.view.y-dy/matrix.d};renderView();
  });
  function endPointer(e){pointers.delete(e.pointerId);if(drag?.moved){suppressClick=true;setTimeout(()=>{suppressClick=false;},0);}drag=null;pinch=null;}
  window.addEventListener('pointerup',endPointer);window.addEventListener('pointercancel',endPointer);
  function locateCase(link) {
    const asset = byId.get(link.dataset.equipment);
    const hasPin = link.dataset.pinX !== undefined && link.dataset.pinY !== undefined;
    if (!asset && !hasPin) {
      if (!data.map.zones?.[link.dataset.area]) return false;
      focusArea(link.dataset.area);
      if (selectionNote) selectionNote.textContent = `Report #${link.dataset.locateCase} · Area only · ${link.dataset.area}`;
      plan.scrollIntoView({block:'nearest'});
      plan.focus({preventScroll:true});
      return true;
    }
    clearSelection();
    if (asset) {
      $('ops-kind').value = '';
      $('ops-search').value = '';
      setAreaFocus('');
      filterKinds();
      selectAsset(asset.id, true);
    }
    if (hasPin) {
      const x = Number(link.dataset.pinX), y = Number(link.dataset.pinY);
      casePin?.setAttribute('transform', `translate(${x} ${y})`);
      casePin?.removeAttribute('hidden');
      const width = asset ? Math.max(650, Math.abs(x - asset.display_x) * 1.3,
        Math.abs(y - asset.display_y) * base.w / base.h * 1.3) : 650;
      const cx = asset ? (x + asset.display_x) / 2 : x, cy = asset ? (y + asset.display_y) / 2 : y;
      view = clampView(base, {x:cx - width/2, y:cy - width*base.h/base.w/2, w:width});
      renderView();
    }
    link.closest('[data-home-case]')?.classList.add('selected');
    if (selectionNote) {
      const matched = data.map.cases.some(c => String(c.id) === link.dataset.locateCase);
      selectionNote.textContent = `Report #${link.dataset.locateCase} · ${asset ? asset.id : 'Recorded map pin'}` +
        (matched ? '' : ' · Location shown outside the selected map records');
    }
    plan.scrollIntoView({block:'nearest'});
    plan.focus({preventScroll:true});
    return true;
  }
  document.addEventListener('click',e=>{
    const locate = e.target.closest('[data-locate-case]');
    if (locate && !e.ctrlKey && !e.metaKey && !e.shiftKey && locateCase(locate)) {e.preventDefault();return;}
    const asset=e.target.closest('[data-map-asset],[data-list-asset],[data-tag-asset]');
    if(asset){e.preventDefault();if(!suppressClick)selectAsset(asset.dataset.mapAsset||asset.dataset.listAsset||asset.dataset.tagAsset,!!asset.dataset.listAsset);return;}
    const zone=e.target.closest('[data-zone-select]');if(zone){e.preventDefault();if(!suppressClick)focusArea(zone.dataset.zoneSelect);return;}
    const known=e.target.closest('[data-known-area]');if(known){e.preventDefault();if(explorer)explorer.open=true;clearSelection();$('ops-known-detail').hidden=false;$$('[data-area-guide]').forEach(el=>{el.hidden=el.dataset.areaGuide!==known.dataset.knownArea;});return;}
    const area=e.target.closest('[data-area-focus],[data-filter-area]');if(area){e.preventDefault();if(!suppressClick)applyFilter('area',area.dataset.areaFocus||area.dataset.filterArea);return;}
    const category=e.target.closest('[data-filter-category]');if(category)applyFilter('category',category.dataset.filterCategory);
  });
  const card=plan.closest('.ops-map-card');
  function expand(open){card.classList.toggle('is-expanded',open);document.body.classList.toggle('ops-map-open',open);$('ops-expand').setAttribute('aria-expanded',String(open));$('ops-expand').textContent=open?'Close expanded map':'Expand map';if(open)plan.focus();else $('ops-expand').focus();}
  $('ops-expand').addEventListener('click',()=>expand(!card.classList.contains('is-expanded')));
  document.addEventListener('keydown',e=>{if(e.key==='Escape'&&card.classList.contains('is-expanded'))expand(false);});
  $$('[data-chart]').forEach(el => {
    const kind = el.dataset.chart, rows = data.charts[kind] || [];
    if (kind === 'trend') {
      const draw = () => { el.innerHTML = trendMarkup(rows, el.clientWidth || 720); };
      draw();
      if (typeof ResizeObserver !== 'undefined') new ResizeObserver(draw).observe(el);
    } else {
      el.innerHTML = kind === 'areas'
        ? barMarkup(rows.filter(row => row.high > 0), 'high', 'area')
        : barMarkup(rows, 'n', kind === 'categories' ? 'category' : '');
    }
  });
})();
