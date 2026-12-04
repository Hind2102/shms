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
  getAttribute(key) { return this.attrs[key]; }
  focus() { this.focused = true; }
  scrollIntoView() { this.scrolled = true; }
}
const ids = ['plan','map-workbench','asset-search','asset-results','asset-selection','clear-asset','expand-map','asset-result-count','asset-empty','toggle-equipment','equipment-layer','toggle-heat','toggle-pins','heat-opacity','heat-layer','zoom-level','unit','whole-site','map-base','equipment-base','illustration-base','map-focus-title','map-focus-help','area-focus-summary','area-focus-name','equipment-explorer','guidance-explorer','explorer-title','guidance-area-list','show-area-controls','toggle-known','known-area-layer','asset-kind','toggle-labels'];
const elements = Object.fromEntries(ids.map(id => [id, new Element()]));
const assets = [{id:'HYD-PU210',area:'HYD',kind:'pump',x:508,y:767,search:'hyd-pu210 pump 210 hydrate filtration demo-p13'}, {id:'DIG-TK110',area:'DIG',kind:'tank',x:268,y:425,search:'dig-tk110 digestion vessel 110 demo-t01'}];
const markers = assets.map(a => new Element({asset:a.id,area:a.area,kind:a.kind,x:String(a.x),y:String(a.y)}));
const links = assets.map(a => new Element({asset:a.id}));
const rows = assets.map(a => new Element({row:a.id,area:a.area,kind:a.kind,search:a.search}));
const cards = assets.map(a => new Element({detail:a.id}));
const pins = new Element();
const areas = [new Element({focusArea:'HYD',areaName:'Hydrate filtration',x:'434',y:'710',w:'500',h:'85'}),new Element({focusArea:'DIG',areaName:'Digestion',x:'92',y:'300',w:'315',h:'487'})];
const guidance = ['HYD','DIG'].map(guidanceCard => new Element({guidanceCard}));
const guides = ['HYD','DIG'].map(guidanceArea => new Element({guidanceArea}));
const returns = ['HYD','DIG'].map(returnEquipment => new Element({returnEquipment}));
const modes = ['equipment','guidance'].map(inspectorMode => new Element({inspectorMode}));
const zoomButtons = ['in','out','reset'].map(zoom => new Element({zoom}));
const plan = elements.plan;
plan.viewBox = {baseVal:{x:0,y:64,width:1672,height:877}}; plan.clientWidth = 850;
plan.dataset.maxZoomPx = '2';
plan.querySelectorAll = selector => selector === '[data-asset]' ? markers : [];
elements['heat-layer'].setAttribute('href', '/site/heat.png?status=active');
const document = new Element(); document.body = new Element();
document.getElementById = id => elements[id];
document.querySelectorAll = selector => ({'[data-focus-area]':areas,'[data-guidance-card]':guidance,'[data-inspector-mode]':modes,'[data-guidance-area]':guides,'[data-return-equipment]':returns,'#known-area-layer':[elements['known-area-layer']],'[data-row]':rows,'[data-detail]':cards,'[data-asset]':[...markers,...links],'[data-zoom]':zoomButtons,'[data-pan]':[],'.case-pins':[pins],'#heat-layer':[elements['heat-layer']],'#equipment-layer':[elements['equipment-layer']]}[selector] ?? []);
const window = new Element(); window.location = {search:'?asset=HYD-PU210',href:'https://shms.test/site?asset=HYD-PU210'}; window.matchMedia = () => ({matches:false});
const context = vm.createContext({document,window,URL,URLSearchParams,CustomEvent:class {constructor(type,options){this.type=type;this.detail=options?.detail;}}});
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

// Expanding an area narrows equipment choices without changing report/heat layers.
elements['whole-site'].fire('click'); assert.equal(plan.attrs.viewBox,'0 64 1672 877');
assert(rows.every(row=>!row.hidden)); assert(elements['area-focus-summary'].hidden);
const heatBefore = {...elements['heat-layer'].attrs};
areas[0].fire('click'); assert.equal(elements.unit.value,'HYD');
assert(!rows[0].hidden && rows[1].hidden); assert(!elements['area-focus-summary'].hidden);
view = plan.attrs.viewBox.split(' ').map(Number);
assert(view[2] < 1672 && view[2] >= 580); assert(view[0] <= 434 && view[0]+view[2] >= 934);
assert.equal(elements['map-focus-title'].textContent,'Hydrate filtration');
elements['show-area-controls'].fire('click'); assert(elements['equipment-explorer'].hidden);
assert(!elements['guidance-explorer'].hidden && !guidance[0].hidden && guidance[1].hidden);
assert.equal(modes[1].attrs['aria-pressed'],'true');
assert.deepEqual(elements['heat-layer'].attrs,heatBefore);
elements['toggle-known'].checked=true; elements['toggle-known'].fire('change'); assert.equal(elements['known-area-layer'].style.display,'');
elements['whole-site'].fire('click'); assert(!elements['guidance-area-list'].hidden && guidance.every(card=>card.hidden));
guides[1].fire('click'); assert(!guidance[1].hidden && guidance[1].focused); assert.equal(elements.unit.value,'DIG');
returns[1].fire('click'); assert(!elements['equipment-explorer'].hidden && elements['guidance-explorer'].hidden);
assert(rows[0].hidden && !rows[1].hidden);
elements.unit.value='HYD'; elements.unit.fire('change'); assert(!rows[0].hidden && rows[1].hidden);
// Search is deliberately site-wide, even after expanding a different area.
elements['asset-search'].value='digestion'; elements['asset-search'].fire('input');
assert.equal(elements.unit.value,''); assert(rows[0].hidden && !rows[1].hidden);
elements['asset-search'].fire('keydown',{key:'Enter'}); assert(!cards[1].hidden);
// Tank/pump selection filters don't touch the report/heat layers.
elements['whole-site'].fire('click');
elements['asset-kind'].value='tank'; elements['asset-kind'].fire('change');
assert(rows[0].hidden && !rows[1].hidden); assert.equal(markers[0].style.display,'none');
elements['asset-search'].value='digestion'; elements['asset-search'].fire('input');
assert(rows[0].hidden && !rows[1].hidden);
links[0].fire('click'); assert.equal(elements['asset-kind'].value,''); assert(!cards[0].hidden);
assert(markers[0].classList.contains('in-area') && !markers[1].classList.contains('in-area'));
elements['toggle-labels'].checked=false; elements['toggle-labels'].fire('change');
assert(!elements['map-workbench'].classList.contains('show-equipment-labels'));
elements['toggle-labels'].checked=true; elements['toggle-labels'].fire('change');
assert(elements['map-workbench'].classList.contains('show-equipment-labels'));
// Detailed illustration is the default; the optional vector has a different zoom cap.
assert.equal(plan.dataset.maxZoomPx,'2');
elements['map-base'].value='equipment'; elements['map-base'].fire('change');
for(let i=0;i<20;i++) zoomButtons[0].fire('click');
assert.equal(Number(plan.attrs.viewBox.split(' ')[2]),850/4);
elements['map-base'].value='illustration'; elements['map-base'].fire('change');
assert.equal(elements['equipment-base'].style.display,'none'); assert.equal(elements['illustration-base'].style.display,'');
assert.equal(Number(plan.attrs.viewBox.split(' ')[2]),850/2);
elements['map-base'].value='equipment'; elements['map-base'].fire('change');
assert.equal(elements['equipment-base'].style.display,''); assert(elements['map-workbench'].classList.contains('equipment-plan-mode'));
console.log('PASS: equipment selection/search, area zoom and list filtering, independent guidance, source switching and zoom caps, report layer controls, keyboard and expanded-view controls.');

// The interactive labels step aside on zoom or area focus and reappear after Fit.
plan.dataset.detailZoom='1.35';
elements['whole-site'].fire('click');
assert(!plan.classList.contains('map-detail-zoom'));
zoomButtons[0].fire('click');
assert(plan.classList.contains('map-detail-zoom'));
zoomButtons[2].fire('click');
assert(!plan.classList.contains('map-detail-zoom'));
areas[0].fire('click');
assert(plan.classList.contains('map-detail-zoom'));
elements['whole-site'].fire('click');
assert(!plan.classList.contains('map-detail-zoom'));
console.log('PASS: area labels respond to zoom, area focus and Fit.');
