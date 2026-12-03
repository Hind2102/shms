// Behavioural harness for the offline reviewer form; run: node tests/frontend/blind_review.cjs
const fs=require('node:fs');
const vm=require('node:vm');
const assert=require('node:assert/strict');
class El {
 constructor(tag='div',id=''){this.tagName=tag;this.id=id;this.children=[];this.listeners={};this.value='';this.checked=false;this.disabled=false;this.hidden=false;this.textContent='';this.name='';}
 addEventListener(event, fn){(this.listeners[event]??=[]).push(fn);}
 emit(event){for(const fn of this.listeners[event]??[])fn({target:this});}
 append(...xs){for(const x of xs){if(x.tagName==='#fragment')this.children.push(...x.children);else {this.children.push(x);x.parent=this;}}}
 replaceChildren(...xs){this.children=[];this.append(...xs);}
 all(){return this.children.flatMap(x=>[x,...x.all()]);}
 querySelector(s){let name=s.match(/name="(.*?)"/);return this.all().find(x=>x.tagName==='input'&&(!name||x.name===name[1]));}
 focus(){} scrollIntoView(){} showModal(){this.open=true;}close(){this.open=false;}
 remove(){if(this.parent)this.parent.children=this.parent.children.filter(x=>x!==this);}
 click(){if(this.tagName==='a')downloads.push(this.download);this.emit('click');}
}
const elements=new Map();
for(const id of ['rater','study-data','study-id','progress','message','welcome','review-content','independent','save-note','photo-progress','answer-progress','completion-help','incomplete','export-status','photo-title','photo','position','previous','next','questions','zoom-dialog','zoom','zoom-photo','zoom-title','close-zoom','backup','export'])elements.set(id,new El('div',id));
const study={study_id:'shms_test',questions:{no_hard_hat:'Helmet missing?',no_eye_protection:'Eyewear missing?',no_gloves:'Gloves missing?'},items:[{id:'photo_001',src:'data:image/jpeg;base64,'+'A'.repeat(80)},{id:'photo_002',src:'data:image/jpeg;base64,'+'A'.repeat(80)}]};
elements.get('study-data').textContent=JSON.stringify(study);
const storage=new Map(),downloads=[],blobs=[];
let confirm=true,brokenStorage=false;
const doc={getElementById:id=>elements.get(id),createElement:tag=>new El(tag),createDocumentFragment:()=>new El('#fragment'),body:new El('body'),addEventListener(){}};
const window={confirm:()=>confirm,matchMedia:()=>({matches:false}),setTimeout:fn=>fn(),addEventListener(){}};
const localStorage={getItem:k=>storage.get(k)||null,setItem(k,v){if(brokenStorage)throw Error('quota');storage.set(k,v);}};
const context=vm.createContext({document:doc,window,localStorage,Blob,URL:{createObjectURL:b=>{blobs.push(b);return 'blob:local';},revokeObjectURL(){}}});
const template=fs.readFileSync(require('node:path').join(__dirname,'../../evaluation/templates/blind_review.html'),'utf8');
const code=template.match(/<script>\s*([\s\S]*?)<\/script>/)[1];
vm.runInContext(code,context);
const el=id=>elements.get(id);
const chooseRater=id=>{el('rater').value=id;el('rater').emit('change');};
const choose=(hazard,value)=>{const input=el('questions').all().find(x=>x.tagName==='input'&&x.name===hazard&&x.value===value);assert(input);input.checked=true;input.emit('change');};
const fill=value=>Object.keys(study.questions).forEach(h=>choose(h,value));
(async()=>{
 chooseRater('R1');fill('yes');
 el('export').click();assert.equal(downloads.length,0);assert.match(el('message').textContent,/all three/);
 el('next').click();fill('no');
 el('export').click();assert.equal(downloads.length,0);assert.match(el('message').textContent,/declaration/);
 el('independent').checked=true;el('independent').emit('change');el('export').click();
 assert.deepEqual(downloads,['shms_test_R1_review.csv']);
 const csv=await blobs[0].text();assert.equal(csv.trim().split('\r\n').length,7);assert(csv.includes('"shms_test","R1","photo_001","no_hard_hat","yes","true"'));
 chooseRater('R2');assert.equal(el('independent').checked,false);assert.match(el('answer-progress').textContent,/^0 of 6/);
 choose('no_gloves','uncertain');confirm=false;chooseRater('R1');assert.equal(el('rater').value,'R2');
 confirm=true;chooseRater('R1');assert.match(el('answer-progress').textContent,/^6 of 6/);assert(el('independent').checked);
 chooseRater('R2');assert.match(el('answer-progress').textContent,/^1 of 6/);
 brokenStorage=true;choose('no_hard_hat','not_assessable');assert.match(el('save-note').textContent,/unavailable/);
 el('backup').click();assert.equal(downloads.at(-1),'shms_test_R2_draft.json');
 const draft=JSON.parse(await blobs.at(-1).text());assert.equal(draft.rater_id,'R2');assert.equal(draft.answers.photo_001.no_hard_hat,'not_assessable');assert.equal(draft.answers.photo_001.no_gloves,'uncertain');assert(!draft.answers.photo_002);
 console.log('PASS: CSV completeness/declaration gates, six labels, per-rater isolation and restore, cancelled switch, storage failure handling, separate partial JSON backup.');
})().catch(e=>{console.error(e);process.exitCode=1;});
