/* Progressive enhancement: equipment/area links remain usable without JavaScript. */
(() => {
  const $ = id => document.getElementById(id);
  const plan = $('plan');
  if (!plan) return;
  const workbench = $('map-workbench');
  const search = $('asset-search');
  const kind = $('asset-kind');
  const results = $('asset-results');
  const selection = $('asset-selection');
  const rows = [...document.querySelectorAll('[data-row]')];
  const cards = [...document.querySelectorAll('[data-detail]')];
  const markers = [...plan.querySelectorAll('[data-asset]')];
  const areas = [...document.querySelectorAll('[data-focus-area]')];
  const guidance = [...document.querySelectorAll('[data-guidance-card]')];
  const modes = [...document.querySelectorAll('[data-inspector-mode]')];
  const clear = $('clear-asset');
  const expand = $('expand-map');
  const baseSelector = $('map-base'); // Older embedded views may offer the original register drawing.
  let activeArea = '';
  let mode = 'equipment';

  const areaByCode = code => areas.find(area => area.dataset.focusArea === code);
  function setArea(code) {
    const area = areaByCode(code);
    activeArea = area ? code : '';
    $('unit').value = activeArea;
    $('area-focus-summary').hidden = !area;
    $('area-focus-name').textContent = area ? area.dataset.areaName : '';
    $('map-focus-title').textContent = area ? area.dataset.areaName : 'Detailed refinery map';
    $('map-focus-help').textContent = area ? 'Select equipment to report a new hazard or review its history.' : 'Select an area to enlarge its tanks and pumps.';
    clear.textContent = area ? 'Back to area equipment' : 'All equipment';
    areas.forEach(item => item.classList.toggle('selected', item === area));
    markers.forEach(item => item.classList.toggle('in-area', item.dataset.area === activeArea));
    const serverDetail = $('unit-detail');
    if (serverDetail) serverDetail.hidden = serverDetail.dataset.areaDetail !== activeArea;
    renderGuidance();
  }
  function renderGuidance() {
    $('guidance-area-list').hidden = Boolean(activeArea);
    guidance.forEach(card => { card.hidden = card.dataset.guidanceCard !== activeArea; });
  }
  function setMode(value) {
    mode = value;
    $('equipment-explorer').hidden = mode !== 'equipment';
    $('guidance-explorer').hidden = mode !== 'guidance';
    $('explorer-title').textContent = mode === 'equipment' ? 'Find equipment' : 'Area hazards and controls';
    modes.forEach(button => button.setAttribute('aria-pressed', String(button.dataset.inspectorMode === mode)));
    renderGuidance();
  }
  function filter() {
    const terms = search.value.toLowerCase().trim().split(/\s+/).filter(Boolean);
    let visible = 0;
    rows.forEach(row => {
      row.hidden = Boolean(activeArea && row.dataset.area !== activeArea) || Boolean(kind.value && row.dataset.kind !== kind.value) || !terms.every(term => row.dataset.search.includes(term));
      if (!row.hidden) visible++;
    });
    $('asset-result-count').textContent = activeArea ? `${visible} equipment items in this area` : `${visible} of ${rows.length} equipment records`;
    $('asset-empty').hidden = visible !== 0;
    markers.forEach(marker => { marker.style.display = kind.value && marker.dataset.kind !== kind.value ? 'none' : ''; });
  }
  function clearSelection() {
    selection.hidden = true;
    results.hidden = false;
    cards.forEach(card => { card.hidden = true; });
    markers.forEach(marker => marker.classList.remove('selected'));
    filter();
  }
  function focusArea(code, targetMode = mode) {
    const area = areaByCode(code);
    if (!area) return wholeSite();
    search.value = '';
    setArea(code);
    clearSelection();
    setMode(targetMode);
    plan.dispatchEvent(new CustomEvent('shms:focus-area', {detail: {x: Number(area.dataset.x), y: Number(area.dataset.y), width: Number(area.dataset.w), height: Number(area.dataset.h)}}));
  }
  function wholeSite() {
    search.value = '';
    kind.value = '';
    setArea('');
    clearSelection();
    plan.dispatchEvent(new CustomEvent('shms:reset-map'));
  }
  function selectAsset(id) {
    const marker = markers.find(item => item.dataset.asset === id);
    const card = cards.find(item => item.dataset.detail === id);
    if (!marker || !card) return;
    if (kind.value && kind.value !== marker.dataset.kind) kind.value = '';
    filter();
    setArea(marker.dataset.area);
    setMode('equipment');
    cards.forEach(item => { item.hidden = item !== card; });
    markers.forEach(item => item.classList.toggle('selected', item === marker));
    selection.hidden = false;
    results.hidden = true;
    $('asset-empty').hidden = true;
    $('asset-result-count').textContent = 'Selected equipment';
    $('toggle-equipment').checked = true;
    $('equipment-layer').style.display = '';
    const reference = baseSelector?.value === 'equipment';
    plan.dispatchEvent(new CustomEvent('shms:focus-asset', {detail: {
      x: Number(reference ? marker.dataset.storedX || marker.dataset.x : marker.dataset.x),
      y: Number(reference ? marker.dataset.storedY || marker.dataset.y : marker.dataset.y)
    }}));
    card.focus({preventScroll: true});
    // On narrow screens the inspector sits below the map.
    if (window.matchMedia('(max-width: 800px)').matches) card.scrollIntoView({block: 'nearest'});
  }
  function enhancedClick(event) {
    if (event.defaultPrevented || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || event.button > 0) return false;
    event.preventDefault();
    return true;
  }
  document.querySelectorAll('[data-asset]').forEach(link => link.addEventListener('click', event => {
    if (enhancedClick(event)) selectAsset(link.dataset.asset);
  }));
  areas.forEach(area => area.addEventListener('click', event => {
    if (enhancedClick(event)) focusArea(area.dataset.focusArea, 'equipment');
  }));
  $('unit').addEventListener('change', event => focusArea(event.target.value));
  $('whole-site').addEventListener('click', wholeSite);
  clear.addEventListener('click', () => { search.value = ''; clearSelection(); search.focus(); });
  search.addEventListener('input', () => { setArea(''); clearSelection(); });
  kind.addEventListener('change', clearSelection);
  search.addEventListener('keydown', event => {
    if (event.key === 'Enter') {
      const first = rows.find(row => !row.hidden);
      if (first) { event.preventDefault(); selectAsset(first.dataset.row); }
    }
  });
  modes.forEach(button => button.addEventListener('click', () => setMode(button.dataset.inspectorMode)));
  $('show-area-controls').addEventListener('click', () => setMode('guidance'));
  document.querySelectorAll('[data-guidance-area]').forEach(link => link.addEventListener('click', event => {
    if (!enhancedClick(event)) return;
    focusArea(link.dataset.guidanceArea, 'guidance');
    const card = guidance.find(item => item.dataset.guidanceCard === activeArea);
    if (card) {
      card.focus({preventScroll: true});
      if (window.matchMedia('(max-width: 800px)').matches) card.scrollIntoView({block: 'nearest'});
    }
  }));
  document.querySelectorAll('[data-return-equipment]').forEach(button => button.addEventListener('click', () => focusArea(button.dataset.returnEquipment, 'equipment')));
  [['toggle-heat', '#heat-layer'], ['toggle-equipment', '#equipment-layer'], ['toggle-pins', '.case-pins'], ['toggle-known', '#known-area-layer']].forEach(([id, selector]) => {
    $(id).addEventListener('change', event => {
      document.querySelectorAll(selector).forEach(layer => { layer.style.display = event.target.checked ? '' : 'none'; });
      if (id === 'toggle-heat') $('heat-opacity').disabled = !event.target.checked;
    });
  });
  $('heat-opacity').addEventListener('input', event => {
    $('heat-layer').setAttribute('opacity', Number(event.target.value) / 100);
  });
  $('toggle-labels').addEventListener('change', event => workbench.classList.toggle('show-equipment-labels', event.target.checked));
  baseSelector?.addEventListener('change', event => {
    const equipment = event.target.value === 'equipment';
    $('equipment-base').style.display = equipment ? '' : 'none';
    $('illustration-base').style.display = equipment ? 'none' : '';
    workbench.classList.toggle('equipment-plan-mode', equipment);
    const heatUrl = new URL($('heat-layer').getAttribute('href'), window.location.href);
    heatUrl.searchParams.set('layout', equipment ? 'reference' : 'approved');
    $('heat-layer').setAttribute('href', heatUrl.pathname + heatUrl.search);
    const corrected = $('approved-labels');
    if (corrected) corrected.style.display = equipment ? 'none' : '';
    markers.forEach(marker => {
      const dx = Number(marker.dataset.storedX || marker.dataset.x) - Number(marker.dataset.x);
      const dy = Number(marker.dataset.storedY || marker.dataset.y) - Number(marker.dataset.y);
      marker.setAttribute('transform', equipment ? `translate(${dx} ${dy})` : 'translate(0 0)');
    });
    plan.querySelectorAll('.case-pin[data-projected-x]').forEach(pin => {
      const d = pin.dataset;
      pin.setAttribute('transform', `translate(${equipment ? d.originalX : d.projectedX} ${equipment ? d.originalY : d.projectedY})`);
    });
    plan.dataset.maxZoomPx = equipment ? '4' : '2';
    plan.dispatchEvent(new CustomEvent('shms:map-base-changed'));
  });
  function setExpanded(value) {
    workbench.classList.toggle('is-expanded', value);
    document.body.classList.toggle('map-expanded', value);
    expand.setAttribute('aria-expanded', String(value));
    expand.textContent = value ? 'Exit expanded view' : 'Expand map';
  }
  expand.addEventListener('click', () => setExpanded(!workbench.classList.contains('is-expanded')));
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape' && workbench.classList.contains('is-expanded')) { setExpanded(false); expand.focus(); }
  });
  // Server-rendered deep links retain filters and no-JavaScript fallback pages.
  const params = new URLSearchParams(window.location.search);
  const initialArea = params.get('unit') || $('unit').value;
  if (initialArea) focusArea(initialArea);
  if (params.get('asset')) selectAsset(params.get('asset'));
})();
