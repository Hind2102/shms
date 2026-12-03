// Unit-level DOM/event harness (not a browser or a visual-layout test).
// Run: node tests/frontend/map_workspace.cjs
const fs = require('node:fs'), vm = require('node:vm'), assert = require('node:assert/strict');
const path = require('node:path');
class Element {
  constructor(dataset = {}) {
    this.dataset = dataset; this.handlers = {}; this.style = {}; this.attrs = {};
    this.hidden = false; this.value = ''; this.checked = true; this.disabled = false;
    const classes = new Set();
    this.classList = {add: x => classes.add(x), remove: x => classes.delete(x), contains: x => classes.has(x), toggle(x, flag) { const next = flag ?? !classes.has(x); if (next) classes.add(x); else classes.delete(x); return next; }};
  }
  addEventListener(name, fn) { (this.handlers[name] ??= []).push(fn); }
  dispatchEvent(e) { e.target ??= this; e.preventDefault ??= () => { e.defaultPrevented = true; }; e.stopPropagation ??= () => {}; for (const fn of this.handlers[e.type] ?? []) fn(e); return !e.defaultPrevented; }
  fire(type, data = {}) { const e = {type, ...data}; this.dispatchEvent(e); return e; }
  setAttribute(key, value) { this.attrs[key] = String(value); }
  focus() { this.focused = true; }
  scrollIntoView() { this.scrolled = true; }
}
const ids = ['plan','map-workbench','asset-search','asset-results','asset-selection','clear-asset','expand-map','asset-result-count','asset-empty','toggle-equipment','equipment-layer','toggle-heat','toggle-pins','heat-opacity','heat-layer','zoom-level'];
const elements = Object.fromEntries(ids.map(id => [id, new Element()]));
const assets = [{id:'HYD-PU210',x:508,y:767,search:'hyd-pu210 pump 210 hydrate filtration demo-p13'}, {id:'DIG-TK110',x:268,y:425,search:'dig-tk110 digestion vessel 110 demo-t01'}];
const markers = assets.map(a => new Element({asset:a.id,x:String(a.x),y:String(a.y)}));
const links = assets.map(a => new Element({asset:a.id}));
const rows = assets.map(a => new Element({row:a.id,search:a.search}));
const cards = assets.map(a => new Element({detail:a.id}));
const pins = new Element();
const zoomButtons = ['in','out','reset'].map(zoom => new Element({zoom}));
const plan = elements.plan;
plan.viewBox = {baseVal:{x:0,y:64,width:1672,height:877}}; plan.clientWidth = 850;
plan.dataset.maxZoomPx = '2';
plan.querySelectorAll = () => markers;
const document = new Element(); document.body = new Element();
document.getElementById = id => elements[id];
document.querySelectorAll = selector => ({'[data-row]':rows,'[data-detail]':cards,'[data-asset]':[...markers,...links],'[data-zoom]':zoomButtons,'[data-pan]':[],'.case-pins':[pins],'#heat-layer':[elements['heat-layer']],'#equipment-layer':[elements['equipment-layer']]}[selector] ?? []);
const window = new Element(); window.location = {search:'?asset=HYD-PU210'}; window.matchMedia = () => ({matches:false});
const context = vm.createContext({document,window,URLSearchParams,CustomEvent:class {constructor(type,options){this.type=type;this.detail=options.detail;}}});
for (const file of ['site-plan.js','map-workspace.js']) vm.runInContext(fs.readFileSync(path.join(__dirname,'../../shms/static',file),'utf8'),context);
assert.equal(cards[0].hidden,false); assert.equal(cards[1].hidden,true); assert.equal(elements['asset-results'].hidden,true);
let view = plan.attrs.viewBox.split(' ').map(Number); assert.equal(view[2],650); assert(view[1]+view[3] <= 941);
elements['clear-asset'].fire('click'); assert.equal(elements['asset-results'].hidden,false); assert.equal(elements['asset-selection'].hidden,true);
elements['asset-search'].value='  DEMO-P13  '; elements['asset-search'].fire('input'); assert(!rows[0].hidden && rows[1].hidden);
elements['asset-search'].fire('keydown',{key:'Enter'}); assert(!cards[0].hidden && cards[0].focused);
elements['asset-search'].value='digestion 110'; elements['asset-search'].fire('input'); assert(rows[0].hidden && !rows[1].hidden);
elements['asset-search'].value='nonexistent'; elements['asset-search'].fire('input'); assert(!elements['asset-empty'].hidden); assert.equal(elements['asset-result-count'].textContent,'0 of 2 equipment records');
assert(!links[1].fire('click',{ctrlKey:true}).defaultPrevented); assert(elements['asset-selection'].hidden);
assert(!links[1].fire('click',{defaultPrevented:true}).prevented); assert(elements['asset-selection'].hidden);
links[1].fire('click'); assert(!cards[1].hidden); assert(markers[1].classList.contains('selected'));
elements['toggle-heat'].checked=false; elements['toggle-heat'].fire('change'); assert.equal(elements['heat-layer'].style.display,'none'); assert(elements['heat-opacity'].disabled);
elements['toggle-heat'].checked=true; elements['toggle-heat'].fire('change'); assert.equal(elements['heat-layer'].style.display,'');
elements['heat-opacity'].value='35'; elements['heat-opacity'].fire('input'); assert.equal(elements['heat-layer'].attrs.opacity,'0.35');
elements['toggle-pins'].checked=false; elements['toggle-pins'].fire('change'); assert.equal(pins.style.display,'none');
elements['toggle-equipment'].checked=false; elements['toggle-equipment'].fire('change'); links[0].fire('click'); assert.equal(elements['equipment-layer'].style.display,''); assert(elements['toggle-equipment'].checked);
zoomButtons[2].fire('click'); assert.equal(plan.attrs.viewBox,'0 64 1672 877'); assert.equal(elements['zoom-level'].textContent,'100%');
zoomButtons[0].fire('click'); assert(Number(plan.attrs.viewBox.split(' ')[2]) < 1672);
plan.fire('keydown',{key:'Home'}); assert.equal(plan.attrs.viewBox,'0 64 1672 877');
elements['expand-map'].fire('click'); assert(elements['map-workbench'].classList.contains('is-expanded')); assert.equal(elements['expand-map'].attrs['aria-expanded'],'true');
document.fire('keydown',{key:'Escape'}); assert(!elements['map-workbench'].classList.contains('is-expanded')); assert(!document.body.classList.contains('map-expanded')); assert(elements['expand-map'].focused);
console.log('PASS: deep link, bounded locate/zoom/reset, search by alias and multiple terms, keyboard selection, empty results, modified/prevented clicks, layer toggles, opacity, expanded-view escape.');
