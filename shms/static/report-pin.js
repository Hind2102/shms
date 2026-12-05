(() => {
  const form = document.querySelector('#hazard-report');
  if (!form) return;
  const area = form.elements.area_id;
  area.required = true;
  const x = form.elements.x;
  const y = form.elements.y;
  const map = document.querySelector('#report-map');
  const bounds = document.querySelector('#pin-bounds');
  const marker = document.querySelector('#picked-point');
  const status = document.querySelector('#pin-status');
  const clear = document.querySelector('#clear-pin');
  const picker = document.querySelector('#pin-picker');
  const source = document.getElementById('pin-source');
  source.name = 'pin_source';
  const summary = document.getElementById('pin-summary');

  const visuals = new Map(JSON.parse(document.getElementById('report-map-assets')?.textContent || '[]').map(a => [a.id, a]));
  let polygon = [];
  function inside(px, py) {  // point in polygon, outline counts as inside (same rule as the server)
    let hit = false;
    for (let i = 0, j = polygon.length - 1; i < polygon.length; j = i++) {
      const [x1, y1] = polygon[i], [x2, y2] = polygon[j];
      const onEdge = (px - x1) * (y2 - y1) === (py - y1) * (x2 - x1) &&
        Math.min(x1, x2) <= px && px <= Math.max(x1, x2) && Math.min(y1, y2) <= py && py <= Math.max(y1, y2);
      if (onEdge) return true;
      if ((y1 > py) !== (y2 > py) && px < x1 + (py - y1) * (x2 - x1) / (y2 - y1)) hit = !hit;
    }
    return hit;
  }
  function updatePoint() {
    x.required = y.value !== '';
    y.required = x.value !== '';
    const valid = x.value !== '' && y.value !== '' && x.validity.valid && y.validity.valid && inside(x.valueAsNumber, y.valueAsNumber);
    marker.style.display = valid ? '' : 'none';
    if (valid) {
      const a = visuals.get(form.elements.equipment_id?.value);
      const projected = source.value === 'equipment' && a && a.x === x.valueAsNumber && a.y === y.valueAsNumber;
      marker.setAttribute('transform', `translate(${projected ? a.display_x : x.valueAsNumber} ${projected ? a.display_y : y.valueAsNumber})`);
    }
    clear.disabled = x.value === '' && y.value === '';
    const label = source.value === 'equipment' ? 'Registered equipment point' : 'Manually placed';
    summary.textContent = valid ? ` · ${label}` : ' · No pin';
    status.textContent = valid ? `Pin at X ${x.value}, Y ${y.value}. ${label} on the illustrative map.` :
      `Choose a point inside the outlined zone (X ${x.min}–${x.max}, Y ${y.min}–${y.max}), or leave the pin blank.`;
  }
  function updateArea() {
    const unit = area.selectedOptions[0]?.dataset;
    picker.hidden = !unit?.w;
    if (picker.hidden) return;
    const left = Number(unit.x), top = Number(unit.y), w = Number(unit.w), h = Number(unit.h);
    x.min = left;
    x.max = left + w;
    y.min = top;
    y.max = top + h;
    const pad = Math.max(20, Math.round(Math.max(w, h) * 0.06));
    map.setAttribute('viewBox', `${left - pad} ${top - pad} ${w + 2 * pad} ${h + 2 * pad}`);
    polygon = unit.points.split(' ').map(p => p.split(',').map(Number));
    bounds.setAttribute('points', unit.points);
    updatePoint();
  }
  function clearPoint() {
    source.value = 'none';
    x.value = '';
    y.value = '';
    updatePoint();
  }
  area.addEventListener('change', () => { clearPoint(); updateArea(); });
  clear.addEventListener('click', clearPoint);
  for (const input of [x, y]) {
    input.addEventListener('input', () => {
      source.value = x.value || y.value ? 'manual' : 'none';
      updatePoint();
    });
    input.addEventListener('invalid', () => {
      picker.open = true;
      input.closest('details').open = true;
    });
  }
  map.addEventListener('click', event => {
    event.preventDefault();
    const p = new DOMPoint(event.clientX, event.clientY).matrixTransform(map.getScreenCTM().inverse());
    const px = Math.round(p.x), py = Math.round(p.y);
    if (!inside(px, py)) {
      status.textContent = 'Choose a point inside the outlined zone.';
      return;
    }
    x.value = px;
    y.value = py;
    source.value = 'manual';
    updatePoint();
  });
  map.removeAttribute('hidden');
  clear.hidden = false;
  updateArea();

  const equipment = form.elements.equipment_id;
  const search = document.getElementById('equipment-search');
  const results = document.getElementById('equipment-results');
  const matches = document.getElementById('equipment-status');
  const manual = document.getElementById('manual-area');
  const areaHint = document.getElementById('area-hint');
  const areaOnly = document.getElementById('choose-area-only');
  const options = Array.from(equipment.options).filter(option => option.value);
  let derivedArea = false;

  function showSelection() {
    const asset = equipment.selectedOptions[0];
    if (asset?.value) {
      const target = Array.from(area.options).find(option => option.dataset.code === asset.dataset.area);
      if (!target) return;
      if (area.value !== target.value) {
        derivedArea = true;
        area.value = target.value;
        area.dispatchEvent(new Event('change'));
        derivedArea = false;
      }
      if (visuals.get(asset.value)?.pin_available) {
        x.value = asset.dataset.x;
        y.value = asset.dataset.y;
        source.value = 'equipment';
      } else {
        clearPoint();
      }
      areaHint.textContent = `Area from equipment · ${target.textContent.trim()}` +
        (source.value === 'none' ? '. Equipment point is approximate or unavailable. Place a pin if you know the spot.' : '');
      search.value = asset.textContent.trim();
      manual.open = false;
    } else {
      clearPoint();
      search.value = '';
    }
    updatePoint();
    results.hidden = true;
    matches.textContent = '';
    search.setCustomValidity('');
  }

  function selectEquipment(id) {
    equipment.value = id;
    equipment.dispatchEvent(new Event('change'));
  }
  equipment.addEventListener('change', showSelection);
  function useAreaOnly() {
    if (!area.value) { area.reportValidity(); return; }
    selectEquipment('');
    areaHint.textContent = `Area only · ${area.selectedOptions[0].textContent.trim()}`;
    manual.open = false;
    manual.querySelector('summary').focus();
  }
  area.addEventListener('change', () => { if (!derivedArea) useAreaOnly(); });
  area.addEventListener('invalid', () => { manual.open = true; });
  areaOnly.addEventListener('click', useAreaOnly);

  function searchEquipment() {
    const terms = search.value.toLowerCase().trim().split(/\s+/).filter(Boolean);
    const hits = options.filter(option => {
      const description = (option.textContent + ' ' + option.dataset.aliases).toLowerCase();
      return terms.every(term => description.includes(term));
    });
    results.replaceChildren();
    results.hidden = !terms.length;
    matches.textContent = '';
    if (!terms.length) { search.setCustomValidity(''); return; }
    search.setCustomValidity('Choose a matching equipment record or use Area only.');
    if (!hits.length) {
      matches.textContent = 'No equipment matches. Try another name or ID, or choose Area only.';
      return;
    }
    for (const option of hits.slice(0, 6)) {
      const button = document.createElement('button');
      button.type = 'button';
      button.dataset.equipment = option.value;
      button.textContent = option.textContent.trim();
      button.addEventListener('click', () => { selectEquipment(option.value); search.focus(); });
      results.append(button);
    }
    matches.textContent = hits.length > 6 ? `Showing 6 of ${hits.length}. Type more to narrow the list.` :
      `${hits.length} matching equipment ${hits.length === 1 ? 'record' : 'records'}.`;
  }
  search.addEventListener('input', () => {
    // A new search must never silently submit a previously selected piece of equipment.
    if (equipment.value) {
      equipment.value = '';
      clearPoint();
      areaHint.textContent = area.value ? `Area · ${area.selectedOptions[0].textContent.trim()}` : '';
    }
    searchEquipment();
  });
  search.addEventListener('focus', () => { if (equipment.value) search.select(); });
  search.addEventListener('keydown', event => {
    if (event.key === 'Enter' && !results.hidden) {
      event.preventDefault();
      if (results.children.length === 1) results.firstElementChild.click();
      else results.firstElementChild?.focus();
    }
  });
  document.getElementById('registered-select').hidden = true;
  document.getElementById('equipment-finder').hidden = false;
  areaOnly.hidden = false;
  manual.open = false;
  if (equipment.value) {
    // An HTML validation response can already contain a more precise pin.
    const previousX = x.value, previousY = y.value, previousSource = source.value;
    showSelection();
    if (previousSource !== 'auto' || previousX !== '' || previousY !== '') {
      x.value = previousX;
      y.value = previousY;
      source.value = previousSource;
      updatePoint();
    }
  } else if (area.value) {
    areaHint.textContent = `${area.selectedOptions[0].textContent.trim()} · ${areaHint.textContent.trim()}`;
  }
})();
