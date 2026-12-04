// Rolling-period Home only. Once someone interacts, leave their workspace in place.
(() => {
  const controls = document.getElementById('live-controls');
  const status = document.getElementById('live-status');
  const toggle = document.getElementById('live-toggle');
  const refresh = document.getElementById('live-refresh');
  const preference = 'shms-home-refresh-paused';
  let paused = false;
  let timer;
  try { paused = sessionStorage.getItem(preference) === 'true'; } catch { /* Storage is optional. */ }

  function refreshWhenQuiet() {
    if (paused || document.hidden) return;
    const focused = document.activeElement;
    if ((focused && focused !== document.body && focused !== document.documentElement)
        || window.scrollY || window.scrollX || location.hash
        || window.getSelection()?.isCollapsed === false
        || document.querySelector('details[open], #risk-map:hover')) {
      setPaused(true);
      return;
    }
    location.reload();
  }

  function schedule() {
    clearTimeout(timer);
    if (!paused && !document.hidden) timer = setTimeout(refreshWhenQuiet, 60_000);
  }

  function setPaused(value) {
    paused = value;
    status.textContent = paused ? 'Auto-refresh paused' : 'Refreshes every minute';
    toggle.textContent = paused ? 'Resume auto-refresh' : 'Pause auto-refresh';
    schedule();
  }

  function protectActivity(event) {
    if (!paused && !controls.contains(event.target)) setPaused(true);
  }

  for (const type of ['pointerdown', 'wheel', 'scroll', 'keydown', 'focusin', 'input', 'change', 'toggle', 'click']) {
    document.addEventListener(type, protectActivity, {capture: true, passive: true});
  }
  document.addEventListener('visibilitychange', schedule);
  toggle.addEventListener('click', event => {
    setPaused(!paused);
    // A pointer click can leave the button focused indefinitely. Retain keyboard focus.
    if (!paused && event.detail > 0) toggle.blur();
    try { sessionStorage.setItem(preference, String(paused)); } catch { /* Keep the in-page choice. */ }
  });
  refresh.addEventListener('click', () => location.reload());
  setPaused(paused);
  controls.hidden = false;
})();
