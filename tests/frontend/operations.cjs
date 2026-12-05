// Pure chart renderers: exact counts, escaping, empty and single-interval cases.
const assert = require('node:assert/strict');
const {escape,barMarkup,trendMarkup} = require('../../shms/static/operations.js');
assert.equal(escape('<script>"&\''), '&lt;script&gt;&quot;&amp;&#39;');
assert.match(barMarkup([]), /No matching records/);
assert.match(barMarkup([{label:'A',n:5},{label:'B',n:10}]), /width:50%/);
assert.match(barMarkup([{label:'<script>',n:0,color:'red;evil()'}]), /&lt;script&gt;/);
assert(!barMarkup([{label:'X',n:1,color:'red;evil()'}]).includes('evil'));
assert.match(barMarkup([{name:'Digestion',code:'DIG',high:4}], 'high', 'area'), /data-filter-area="DIG"/);
assert.match(barMarkup([{label:'Pump 210',id:'HYD-PU210',n:2}]), /href="\/equipment\/HYD-PU210"/);
for(const rows of [[],[{label:'Dec 2026',reported:0,verified:0}],[{label:'Dec',reported:5,verified:2},{label:'Jan',reported:0,verified:3}]]) {
 const svg=trendMarkup(rows);assert(!/NaN|Infinity/.test(svg));
}
const intervals = Array.from({length: 30}, (_, i) => ({
  label: `Day ${i + 1}`, reported: i % 4, verified: i % 3, has_history: i > 2,
}));
const narrow = trendMarkup(intervals, 280);
assert.match(narrow, /viewBox="0 0 280 181"/);
assert.equal((narrow.match(/<polyline/g) || []).length, 2);
assert.equal((narrow.match(/<circle /g) || []).length, 27);
assert.match(narrow, /Earlier intervals have no recorded site history/);
assert(!/<text[^>]*>\d+\.\d+<\/text>/.test(narrow));
const tickCount = svg => (svg.match(/>Day \d+<\/text>/g) || []).length;
assert(tickCount(narrow) >= 2 && tickCount(narrow) < tickCount(trendMarkup(intervals, 780)));
assert.match(trendMarkup(intervals.slice(0, 3)), /No recorded site history/);
assert.match(trendMarkup([{label:'5 Dec',reported:0,verified:0}]), /No reports or verifications recorded/);
console.log('PASS: chart values/scales, empty and single-interval trends, filter links and HTML escaping.');

// Event harness for the map workspace. This is not browser/layout verification.
const fs=require('node:fs'),vm=require('node:vm');
class El {
 constructor(data={}){this.dataset=data;this.attrs={};this.handlers={};this.hidden=false;this.style={};this.value='';this.checked=true;this.innerHTML='';const classes=new Set();this.classList={add:c=>classes.add(c),remove:c=>classes.delete(c),contains:c=>classes.has(c),toggle:(c,on)=>{on??=!classes.has(c);on?classes.add(c):classes.delete(c);return on;}};}
 addEventListener(type,fn){(this.handlers[type]??=[]).push(fn);}
 fire(type,props={}){const e={target:this,button:0,preventDefault(){this.prevented=true;},...props};for(const fn of this.handlers[type]||[])fn(e);return e;}
 setAttribute(k,v){this.attrs[k]=String(v);}getAttribute(k){return this.attrs[k];}
 toggleAttribute(k,on){if(on)this.attrs[k]='';else delete this.attrs[k];}
 focus(){this.focused=true;}querySelector(){return close;}closest(){return null;}
}
const ids=['ops-data','overview-filters','ops-plan','ops-asset-detail','ops-start','ops-end','ops-period','ops-map-mode','ops-map-mode-value','ops-zone-toggle','ops-heat-toggle','ops-known-toggle','ops-zones','ops-heat','ops-known','ops-known-detail','ops-opacity','ops-search','ops-kind','ops-no-match','ops-expand'];
const elements=Object.fromEntries(ids.map(id=>[id,new El()]));
const asset={id:'HYD-PU210',tag:'P13',label:'Pump 210',area_code:'HYD',x:508,y:767,display_x:512,display_y:762,count:1,active:1,level:'Moderate',cases:[{id:101,level:'Moderate',state:'open',overdue:false}]};
elements['ops-data'].textContent=JSON.stringify({map:{assets:[asset]},charts:{trend:[{label:'Dec',reported:1,verified:0}],areas:[],categories:[]}});
const marker=new El({mapAsset:asset.id}),row=new El({listAsset:asset.id,search:'hyd-pu210 pump 210 p13',kind:'pump'}),guide=new El({areaGuide:'HYD'}),card=new El(),close=new El(),buttons=['in','out','reset'].map(opsZoom=>new El({opsZoom}));
const charts=['trend','areas','categories'].map(chart=>new El({chart}));
const fields={area:new El(),category:new El()};let submissions=0;
elements['overview-filters'].elements={namedItem:name=>fields[name]};elements['overview-filters'].requestSubmit=()=>submissions++;
elements['ops-plan'].dataset.baseBox='0 64 1672 847';elements['ops-plan'].closest=()=>card;
const document=new El();document.body=new El();document.getElementById=id=>elements[id];
document.querySelectorAll=selector=>({'[data-map-asset]':[marker],'[data-list-asset]':[row],'.ops-asset,.ops-asset-row':[marker,row],'[data-area-guide]':[guide],'[data-ops-zoom]':buttons,'[data-chart]':charts}[selector]||[]);
const window=new El();
vm.runInNewContext(fs.readFileSync(require.resolve('../../shms/static/operations.js'),'utf8'),{document,window,Map,Number,JSON,Array,Math,encodeURIComponent,setTimeout});
function click(el,selector){document.fire('click',{target:{closest:s=>s===selector?el:null}});}
click(row,'[data-map-asset],[data-list-asset],[data-tag-asset]');
assert(!elements['ops-asset-detail'].hidden);assert(marker.classList.contains('selected'));
assert.match(elements['ops-asset-detail'].innerHTML,/\/report\?asset=HYD-PU210/);
assert.match(elements['ops-asset-detail'].innerHTML,/\/equipment\/HYD-PU210/);
assert.equal(Number(elements['ops-plan'].attrs.viewBox.split(' ')[2]),650);
close.fire('click');assert(elements['ops-asset-detail'].hidden);
elements['ops-search'].value='missing';elements['ops-search'].fire('input');assert(row.hidden&&!elements['ops-no-match'].hidden);
elements['ops-search'].value='PUMP';elements['ops-search'].fire('input');assert(!row.hidden);
elements['ops-kind'].value='tank';elements['ops-kind'].fire('change');assert(row.hidden);
elements['ops-known-toggle'].checked=false;elements['ops-known-toggle'].fire('change');assert('hidden' in elements['ops-known'].attrs);
elements['ops-known-toggle'].checked=true;elements['ops-known-toggle'].fire('change');assert(!('hidden' in elements['ops-known'].attrs));
elements['ops-opacity'].value='35';elements['ops-opacity'].fire('input');assert.equal(elements['ops-heat'].attrs.opacity,'0.35');
elements['ops-start'].fire('change');assert.equal(elements['ops-period'].value,'custom');
elements['ops-map-mode'].value='reported';elements['ops-map-mode'].fire('change');assert.equal(elements['ops-map-mode-value'].value,'reported');assert.equal(submissions,1);
click(new El({filterArea:'DIG'}),'[data-area-focus],[data-filter-area]');assert.equal(fields.area.value,'DIG');assert.equal(submissions,2);
click(new El({filterCategory:'floor_liquid'}),'[data-filter-category]');assert.equal(fields.category.value,'floor_liquid');assert.equal(submissions,3);
elements['ops-expand'].fire('click');assert(card.classList.contains('is-expanded'));assert.equal(elements['ops-expand'].attrs['aria-expanded'],'true');
document.fire('keydown',{key:'Escape'});assert(!card.classList.contains('is-expanded'));assert(elements['ops-expand'].focused);
buttons[2].fire('click');assert.equal(elements['ops-plan'].attrs.viewBox,'0 64 1672 847');
// Overview signs return on Fit. A close zoom activates equipment detail on the same SVG.
assert(!elements['ops-plan'].classList.contains('map-detail-zoom'));
buttons[0].fire('click');
assert(elements['ops-plan'].classList.contains('map-detail-zoom'));
buttons[2].fire('click');
assert(!elements['ops-plan'].classList.contains('map-detail-zoom'));
assert.match(charts[0].innerHTML,/Reports received/);
console.log('PASS: equipment selection/prefill, search/type filtering, SVG layers, shared date/area/category submission, expansion and keyboard reset.');

// Zoom bounds and pointer-centred scaling are independent of viewport resolution.
const {clampView,zoomView}=require('../../shms/static/operations.js');
const base={x:0,y:45,w:1672,h:896};
const z=zoomView(base,base,.5,700,400);
assert.equal(z.w,836);assert.equal(z.x+(.5*(700-base.x)),700);
assert.equal(z.y+(.5*(400-base.y)),400);
const min=zoomView(base,z,.00001,700,400);assert.equal(min.w,209);
const fit=zoomView(base,min,100);assert.deepEqual(fit,base);
assert.deepEqual(clampView(base,{x:-999,y:9999,w:836}),{x:0,y:493,w:836,h:448});
console.log('PASS: zoom anchor, aspect ratio, minimum/maximum zoom and pan bounds.');

// The role queue drives the same SVG as the equipment explorer, including a distinct custom pin.
const roleElements = {
  'home-case-pin': new El(), 'home-explorer': new El(), 'map-selection-note': new El()
};
Object.assign(elements, roleElements);
const pin = roleElements['home-case-pin'];
pin.removeAttribute = name => delete pin.attrs[name];
elements['ops-plan'].scrollIntoView = () => {};
document.handlers.click = [];
const roleData = JSON.parse(elements['ops-data'].textContent);
roleData.map.cases = [{id:101}];
elements['ops-data'].textContent = JSON.stringify(roleData);
vm.runInNewContext(fs.readFileSync(require.resolve('../../shms/static/operations.js'),'utf8'),
  {document,window,Map,Number,JSON,Array,Math,encodeURIComponent,setTimeout});
const caseRow = new El();
function locate(dataset) {
  const link = new El(dataset);
  link.closest = selector => selector === '[data-home-case]' ? caseRow : null;
  click(link,'[data-locate-case]');
}
elements['ops-kind'].value='tank';
locate({locateCase:'101',equipment:asset.id,pinX:'525',pinY:'755'});
assert(marker.classList.contains('selected') && caseRow.classList.contains('selected'));
assert(!('hidden' in marker.attrs));
assert.equal(pin.attrs.transform, 'translate(525 755)');
assert.equal(roleElements['map-selection-note'].textContent, 'Report #101 · HYD-PU210');
locate({locateCase:'222',equipment:'',pinX:'610',pinY:'250'});
assert(!marker.classList.contains('selected'));
assert.equal(pin.attrs.transform, 'translate(610 250)');
assert.match(roleElements['map-selection-note'].textContent, /Location shown outside/);
console.log('PASS: role queue selects the matching equipment, custom and pin-only locations, and reports outside the current period.');
