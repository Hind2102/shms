(() => {
  const viewer = document.querySelector('.ppe-viewer');
  if (typeof viewer?.showModal !== 'function') return;

  const target = viewer.querySelector('[data-full-photo]');
  const zoom = viewer.querySelector('[data-zoom-photo]');
  let opener;
  function setZoom(enabled) {
    if (enabled) {
      const image = target.querySelector('img');
      const width = Math.max(image.naturalWidth, image.getBoundingClientRect().width * 2);
      viewer.style.setProperty('--photo-zoom-width', width + 'px');
    }
    viewer.toggleAttribute('data-zoomed', enabled);
    zoom.setAttribute('aria-pressed', String(enabled));
    zoom.textContent = enabled ? 'Fit photo' : 'Zoom in';
    if (!enabled) target.scrollTo(0, 0);
  }
  for (const link of document.querySelectorAll('[data-enlarge-ppe]')) {
    link.addEventListener('click', event => {
      if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      opener = link;
      const figure = document.createElement('figure');
      figure.append(link.querySelector('.ppe-picture').cloneNode(true));
      const legend = link.closest('figure').querySelector('figcaption');
      if (legend) figure.append(legend.cloneNode(true));
      target.replaceChildren(figure);
      setZoom(false);
      viewer.showModal();
    });
  }
  zoom.addEventListener('click', () => setZoom(!viewer.hasAttribute('data-zoomed')));
  viewer.querySelector('[data-close-photo]').addEventListener('click', () => viewer.close());
  viewer.addEventListener('close', () => opener?.focus());
})();
