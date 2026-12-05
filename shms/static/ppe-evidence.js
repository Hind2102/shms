(() => {
  const link = document.querySelector('[data-enlarge-ppe]');
  const viewer = document.querySelector('.ppe-viewer');
  if (!link || typeof viewer?.showModal !== 'function') return;

  const target = viewer.querySelector('[data-full-photo]');
  const zoom = viewer.querySelector('[data-zoom-photo]');
  function setZoom(enabled) {
    viewer.toggleAttribute('data-zoomed', enabled);
    zoom.setAttribute('aria-pressed', String(enabled));
    zoom.textContent = enabled ? 'Fit photo' : 'Zoom in';
  }
  link.addEventListener('click', event => {
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    target.replaceChildren(
      link.querySelector('.ppe-picture').cloneNode(true),
      link.closest('figure').querySelector('figcaption ol').cloneNode(true)
    );
    setZoom(false);
    viewer.showModal();
  });
  zoom.addEventListener('click', () => setZoom(!viewer.hasAttribute('data-zoomed')));
  viewer.querySelector('[data-close-photo]').addEventListener('click', () => viewer.close());
  viewer.addEventListener('close', () => link.focus());
})();
