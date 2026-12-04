// Deterministic browser events and timer checks for the live Home.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync(require.resolve('../../shms/static/workspace-live.js'), 'utf8');

function browser() {
  const events = new Map();
  const on = (name, fn) => events.set(name, fn);
  const emit = (name, target = {}) => events.get(name)?.({target});
  const toggle = {blur: () => { document.activeElement = document.body; }}, refresh = {};
  for (const el of [toggle, refresh]) {
    el.addEventListener = (name, fn) => { assert.equal(name, 'click'); el.click = (event = {detail:0}) => fn(event); };
  }
  const status = {};
  const controls = {contains: target => target === toggle || target === refresh, hidden: true};
  const elements = {'live-controls':controls, 'live-toggle':toggle, 'live-refresh':refresh, 'live-status':status};
  const document = {
    body: {}, documentElement: {}, hidden: false, addEventListener: on,
    getElementById: id => elements[id], querySelector: () => null
  };
  document.activeElement = document.body;
  const window = {scrollY: 0, scrollX: 0, getSelection: () => ({isCollapsed:true})};
  const sessionStorage = new Map();
  let timer, reloads = 0;
  const location = {hash: '', search:'?area=DIG&period=week', reload: () => ++reloads};
  vm.runInNewContext(source, {
    document, window, location,
    sessionStorage: {getItem:k => sessionStorage.get(k), setItem:(k,v) => sessionStorage.set(k,v)},
    setTimeout(fn, ms) { assert.equal(ms, 60000); timer = fn; return 1; },
    clearTimeout() { timer = null; }
  });
  return {document, window, location, controls, status, toggle, refresh, emit,
    tick: () => { const fn = timer; timer = null; fn?.(); }, reloads: () => reloads};
}

const idle = browser();
assert.equal(idle.controls.hidden, false);
idle.tick();
assert.equal(idle.reloads(), 1);
assert.equal(idle.location.search, '?area=DIG&period=week');

for (const event of ['pointerdown','keydown','focusin','input','change','scroll','wheel','toggle']) {
  const busy = browser();
  busy.emit(event);
  busy.tick();
  assert.equal(busy.reloads(), 0, event);
  assert.match(busy.status.textContent, /paused/i, event);
  busy.refresh.click();
  assert.equal(busy.reloads(), 1, event);
}
for (const guard of [
  b => { b.document.activeElement = b.toggle; },
  b => { b.window.scrollY = 60; },
  b => { b.location.hash = '#risk-map'; },
  b => { b.document.querySelector = () => ({}); },
  b => { b.window.getSelection = () => ({isCollapsed:false}); }
]) {
  const busy = browser();
  guard(busy); busy.tick();
  assert.equal(busy.reloads(), 0);
}
const paused = browser();
paused.toggle.click(); paused.tick();
assert.equal(paused.reloads(), 0);
assert.match(paused.toggle.textContent, /resume/i);
paused.toggle.click(); paused.tick();
assert.equal(paused.reloads(), 1);
const resumedByPointer = browser();
resumedByPointer.toggle.click({detail:1});
resumedByPointer.document.activeElement = resumedByPointer.toggle;
resumedByPointer.toggle.click({detail:1});
resumedByPointer.tick();
assert.equal(resumedByPointer.reloads(), 1);
const hidden = browser();
hidden.document.hidden = true; hidden.emit('visibilitychange'); hidden.tick();
assert.equal(hidden.reloads(), 0);
hidden.document.hidden = false; hidden.emit('visibilitychange'); hidden.tick();
assert.equal(hidden.reloads(), 1);
console.log('PASS: quiet Home refresh, preserved query, protected interactions, pause, resume and visibility.');
