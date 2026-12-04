(() => {
  const svg = document.getElementById('plan');
  if (!svg) return;
  const box = svg.viewBox.baseVal;
  const x0 = box.x, y0 = box.y, width = box.width, height = box.height;
  let x = x0, y = y0, w = width, h = height;
  let focusedDetail = false;
  const bound = (value, lo, span) => Math.max(lo, Math.min(lo + span, value));
  function render() {
    x = bound(x, x0, width - w);
    y = bound(y, y0, height - h);
    svg.setAttribute('viewBox', [x, y, w, h].join(' '));
    svg.classList.toggle('is-zoomed', w < width);
    svg.classList.toggle('map-detail-zoom', focusedDetail || width / w >= Number(svg.dataset.detailZoom));
    const label = document.getElementById('zoom-level');
    if (label) label.textContent = `${Math.round(width / w * 100)}%`;
  }
  // Zoom cap: stop where one image pixel would cover more than data-max-zoom-px screen pixels (the image has no
  // larger source, so further zoom would only blur it).
  const minWidth = () => Math.min(width, Math.max(width * 0.05, svg.clientWidth / Number(svg.dataset.maxZoomPx || 2)));
  function zoom(factor, cx = x + w / 2, cy = y + h / 2) {
    if (factor > 1) focusedDetail = false;
    const next = Math.max(minWidth(), Math.min(width, w * factor));
    x = cx - (cx - x) * next / w;
    y = cy - (cy - y) * next / w;
    w = next;
    h = w * height / width;
    render();
  }
  function pan(direction) {
    const motion = {left: [-1, 0], right: [1, 0], up: [0, -1], down: [0, 1]}[direction];
    x += motion[0] * w / 5;
    y += motion[1] * h / 5;
    render();
  }
  function reset() { focusedDetail = false; w = width; h = height; x = x0; y = y0; render(); }
  svg.addEventListener('shms:reset-map', reset);
  svg.addEventListener('shms:map-base-changed', () => zoom(1));
  svg.addEventListener('shms:focus-area', event => {
    const target = event.detail;
    if (![target.x, target.y, target.width, target.height].every(Number.isFinite) || target.width <= 0 || target.height <= 0) return;
    focusedDetail = true;
    w = Math.min(width, Math.max(minWidth(), target.width + 80, (target.height + 80) * width / height));
    h = w * height / width;
    x = target.x + target.width / 2 - w / 2;
    y = target.y + target.height / 2 - h / 2;
    render();
  });
  svg.addEventListener('shms:focus-asset', event => {
    const target = event.detail;
    if (!Number.isFinite(target.x) || !Number.isFinite(target.y)) return;
    focusedDetail = true;
    w = Math.min(width, Math.max(minWidth(), 650));
    h = w * height / width;
    x = target.x - w / 2;
    y = target.y - h / 2;
    render();
  });
  function changeZoom(action) {
    if (action === 'reset') reset();
    else zoom(action === 'in' ? 0.7 : 1 / 0.7);
  }
  document.querySelectorAll('[data-zoom]').forEach(b => b.addEventListener('click', () => changeZoom(b.dataset.zoom)));
  document.querySelectorAll('[data-pan]').forEach(b => b.addEventListener('click', () => pan(b.dataset.pan)));
  svg.addEventListener('keydown', e => {
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    if (e.key.startsWith('Arrow')) pan(e.key.slice(5).toLowerCase());
    else if (['+', '='].includes(e.key)) zoom(0.7);
    else if (e.key === '-') zoom(1 / 0.7);
    else if (e.key === 'Home') reset();
    else return;
    e.preventDefault();
  });
  function point(e) {
    return new DOMPoint(e.clientX, e.clientY).matrixTransform(svg.getScreenCTM().inverse());
  }
  svg.addEventListener('wheel', e => {
    e.preventDefault();
    const p = point(e);
    zoom(e.deltaY < 0 ? 0.85 : 1 / 0.85, p.x, p.y);
  }, {passive: false});
  // Pinch to zoom on touch screens (two pointers); one finger pans once zoomed.
  const touches = new Map();
  let pinch = null;
  svg.addEventListener('pointerdown', e => { if (e.pointerType === 'touch') touches.set(e.pointerId, e); });
  svg.addEventListener('pointermove', e => {
    if (!touches.has(e.pointerId)) return;
    touches.set(e.pointerId, e);
    if (touches.size !== 2) return;
    const [a, b] = [...touches.values()];
    const dist = Math.hypot(a.clientX - b.clientX, a.clientY - b.clientY);
    const mid = point({clientX: (a.clientX + b.clientX) / 2, clientY: (a.clientY + b.clientY) / 2});
    if (pinch && dist > 0) zoom(pinch / dist, mid.x, mid.y);
    pinch = dist;
    drag = null;
    moved = true;
    e.preventDefault();
  });
  const lift = e => { touches.delete(e.pointerId); if (touches.size < 2) pinch = null; };
  svg.addEventListener('pointerup', lift);
  svg.addEventListener('pointercancel', lift);
  let drag = null, moved = false;
  svg.addEventListener('pointerdown', e => {
    moved = false;
    if (w < width && e.button === 0) drag = {id: e.pointerId, x: e.clientX, y: e.clientY, vx: x, vy: y};
  });
  svg.addEventListener('pointermove', e => {
    if (!drag || drag.id !== e.pointerId) return;
    const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
    if (!moved && Math.abs(dx) + Math.abs(dy) < 5) return;
    moved = true;
    svg.setPointerCapture(e.pointerId);
    const scale = svg.getScreenCTM().a;
    x = drag.vx - dx / scale;
    y = drag.vy - dy / scale;
    render();
  });
  window.addEventListener('pointerup', () => { drag = null; });
  svg.addEventListener('pointercancel', () => { drag = null; });
  svg.addEventListener('click', e => {
    if (moved) { e.preventDefault(); e.stopPropagation(); moved = false; }
  }, true);
})();
