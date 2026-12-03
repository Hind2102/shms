/* Progressive enhancement: equipment links still open history without JavaScript. */
(() => {
  const plan = document.getElementById('plan');
  if (!plan) return;
  const workbench = document.getElementById('map-workbench');
  const search = document.getElementById('asset-search');
  const results = document.getElementById('asset-results');
  const selection = document.getElementById('asset-selection');
  const rows = [...document.querySelectorAll('[data-row]')];
  const cards = [...document.querySelectorAll('[data-detail]')];
  const markers = [...plan.querySelectorAll('[data-asset]')];
  const clear = document.getElementById('clear-asset');
  const expand = document.getElementById('expand-map');

  function filter() {
    const terms = search.value.toLowerCase().trim().split(/\s+/).filter(Boolean);
    let visible = 0;
    rows.forEach(row => {
      row.hidden = !terms.every(term => row.dataset.search.includes(term));
      if (!row.hidden) visible++;
    });
    document.getElementById('asset-result-count').textContent = `${visible} of ${rows.length} equipment records`;
    document.getElementById('asset-empty').hidden = visible !== 0;
  }
  function clearSelection() {
    selection.hidden = true;
    results.hidden = false;
    cards.forEach(card => { card.hidden = true; });
    markers.forEach(marker => marker.classList.remove('selected'));
    filter();
  }
  function selectAsset(id) {
    const marker = markers.find(item => item.dataset.asset === id);
    const card = cards.find(item => item.dataset.detail === id);
    if (!marker || !card) return;
    cards.forEach(item => { item.hidden = item !== card; });
    markers.forEach(item => item.classList.toggle('selected', item === marker));
    selection.hidden = false;
    results.hidden = true;
    document.getElementById('asset-empty').hidden = true;
    document.getElementById('toggle-equipment').checked = true;
    document.getElementById('equipment-layer').style.display = '';
    plan.dispatchEvent(new CustomEvent('shms:focus-asset', {detail: {x: Number(marker.dataset.x), y: Number(marker.dataset.y)}}));
    card.focus({preventScroll: true});
    // On narrow screens the inspector is below the map. Make the selected details visible.
    if (window.matchMedia('(max-width: 800px)').matches) card.scrollIntoView({block: 'nearest'});
  }
  document.querySelectorAll('[data-asset]').forEach(link => link.addEventListener('click', event => {
    if (event.defaultPrevented || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || event.button > 0) return;
    event.preventDefault();
    selectAsset(link.dataset.asset);
  }));
  clear.addEventListener('click', () => { clearSelection(); search.focus(); });
  search.addEventListener('input', () => { clearSelection(); });
  search.addEventListener('keydown', event => {
    if (event.key === 'Enter') {
      const first = rows.find(row => !row.hidden);
      if (first) { event.preventDefault(); selectAsset(first.dataset.row); }
    }
  });
  [['toggle-heat', '#heat-layer'], ['toggle-equipment', '#equipment-layer'], ['toggle-pins', '.case-pins']].forEach(([id, selector]) => {
    document.getElementById(id).addEventListener('change', event => {
      document.querySelectorAll(selector).forEach(layer => { layer.style.display = event.target.checked ? '' : 'none'; });
      if (id === 'toggle-heat') document.getElementById('heat-opacity').disabled = !event.target.checked;
    });
  });
  document.getElementById('heat-opacity').addEventListener('input', event => {
    document.getElementById('heat-layer').setAttribute('opacity', Number(event.target.value) / 100);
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
  // Deep links from an equipment history page retain the map interaction.
  const requested = new URLSearchParams(window.location.search).get('asset');
  if (requested) selectAsset(requested);
})();
