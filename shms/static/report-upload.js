// Report form: photo check before upload, "Analysing…" state, and the optional device location.
(() => {
  const form = document.querySelector('#hazard-report');
  if (!form) return;
  const photo = form.querySelector('#photo');
  const photoStatus = document.querySelector('#photo-status');
  const maxMb = Number(photo.dataset.maxMb || 30);
  const help = photoStatus.textContent;

  photo.addEventListener('change', () => {
    const file = photo.files[0];
    photo.setCustomValidity('');
    if (!file) { photoStatus.textContent = help; return; }
    const mb = file.size / (1024 * 1024);
    if (mb > maxMb) {
      const msg = `This photo is ${mb.toFixed(1)} MB; the limit is ${maxMb} MB. Choose a smaller copy or take a screenshot of it.`;
      photo.setCustomValidity(msg);
      photoStatus.textContent = msg;
      photoStatus.classList.add('err');
      return;
    }
    photoStatus.classList.remove('err');
    photoStatus.textContent = `Selected: ${file.name} (${mb.toFixed(1)} MB).`;
  });

  form.addEventListener('submit', () => {
    if (!form.checkValidity()) return;
    const box = document.querySelector('#analysing');
    document.getElementById('upload-progress').textContent = photo.files.length ? 'Analysing your photo…' : 'Preparing your report…';
    box.hidden = false;
    box.scrollIntoView({ block: 'center' });  // centre: on phones the bottom action bar covers the lower edge
  });

  // Browser location: only after the reporter taps the button; needs https or localhost (a secure context).
  const button = document.querySelector('#use-location');
  const status = document.querySelector('#location-status');
  const lat = document.querySelector('#device-lat');
  const lon = document.querySelector('#device-lon');
  const acc = document.querySelector('#device-accuracy');
  if (!('geolocation' in navigator)) {
    status.textContent = 'This browser cannot share a location. You can still report by area and map pin.';
    return;
  }
  if (!window.isSecureContext) {
    status.textContent = 'Location sharing needs a secure (https) connection. You can still report by area and map pin.';
    return;
  }
  button.hidden = false;
  button.addEventListener('click', () => {
    button.disabled = true;
    status.textContent = 'Asking your device for its location…';
    navigator.geolocation.getCurrentPosition(pos => {
      lat.value = pos.coords.latitude.toFixed(6);
      lon.value = pos.coords.longitude.toFixed(6);
      acc.value = Math.round(pos.coords.accuracy);
      status.textContent = `Location added (accurate to about ${Math.round(pos.coords.accuracy)} m). It is used only if the photo has no GPS.`;
      form.dispatchEvent(new CustomEvent('device-location',{detail:{latitude:lat.value,longitude:lon.value,accuracy:acc.value}}));
      button.textContent = 'Update my location';
      button.disabled = false;
    }, err => {
      const reasons = {
        1: 'Location permission was refused. You can allow it in the browser settings, or report by area and map pin.',
        2: 'Your device could not find its location. Try again outdoors, or report by area and map pin.',
        3: 'Finding your location took too long. Try again, or report by area and map pin.',
      };
      status.textContent = reasons[err.code] || 'Location is not available. Report by area and map pin.';
      button.disabled = false;
    }, { enableHighAccuracy: true, timeout: 15000, maximumAge: 60000 });
  });
})();

// Preview and metadata assistance. Late responses never overwrite a user's selection.
(() => {
  const form=document.getElementById('hazard-report');if(!form)return;
  const photo=form.elements.photo,area=form.elements.area_id,equipment=form.elements.equipment_id;
  const preview=document.getElementById('photo-preview'),context=document.getElementById('photo-context');
  let objectUrl,controller,sequence=0,areaEdited=false,timeEdited=false,photoHasGps=false;
  const when=document.getElementById('report-observed-at'),nearby=document.getElementById('nearby-equipment'),search=document.getElementById('equipment-search');
  form.elements.time_unknown.addEventListener('change',()=>{timeEdited=true;});
  when?.addEventListener('input',()=>{timeEdited=true;});
  document.getElementById('report-now')?.addEventListener('click',()=>{when.value=new Date().toISOString();timeEdited=true;});
  function chooseCandidate(candidate){const option=[...area.options].find(o=>o.dataset.code===candidate.area_code);if(!option)return;areaEdited=true;search.value='';area.value=option.value;area.dispatchEvent(new Event('change'));equipment.value=candidate.id;equipment.dispatchEvent(new Event('change'));nearby.querySelectorAll('button').forEach(b=>b.classList.toggle('primary',b.dataset.asset===candidate.id));}
  function showCandidates(data){if(!nearby)return;nearby.replaceChildren();nearby.hidden=!(data.candidates?.length);if(nearby.hidden)return;const title=document.createElement('strong');title.textContent=data.simulated?'Nearby equipment · simulated GPS test':'Nearby registered equipment · confirm your choice';nearby.append(title);for(const c of data.candidates){const b=document.createElement('button');b.type='button';b.className='btn secondary';b.dataset.asset=c.id;b.textContent=`${c.id} · ${c.name} · ${c.distance_m} m${data.simulated?' (simulated)':''}`;b.addEventListener('click',()=>chooseCandidate(c));nearby.append(b);}}
  form.addEventListener('device-location',async e=>{if(photoHasGps)return;const body=new FormData();body.append('csrf_token',form.elements.csrf_token.value);for(const [k,v] of Object.entries(e.detail))body.append(k,v);try{const response=await fetch('/report/device-context',{method:'POST',body});if(!response.ok)throw new Error();const data=await response.json();if(photoHasGps)return;showCandidates(data);document.getElementById('location-status').textContent=data.message;}catch{document.getElementById('location-status').textContent='Device location retained. Nearby matching is unavailable; choose equipment manually.';}});

  function filterEquipment(){const code=area.selectedOptions[0]?.dataset.code;for(const option of equipment.options){option.hidden=Boolean(option.value&&(option.dataset.area!==code||(search?.value&&!option.textContent.toLowerCase().includes(search.value.toLowerCase()))));option.disabled=option.hidden;}if(equipment.selectedOptions[0]?.disabled)equipment.value='';}
  area.addEventListener('change',e=>{if(e.isTrusted)areaEdited=true;filterEquipment();});
  equipment.addEventListener('change',e=>{if(e.isTrusted)areaEdited=true;const selected=equipment.selectedOptions[0];if(selected?.value){form.elements.x.value=selected.dataset.x;form.elements.y.value=selected.dataset.y;form.elements.x.dispatchEvent(new Event('input'));form.elements.y.dispatchEvent(new Event('input'));}});
  search?.addEventListener('input',filterEquipment);
  filterEquipment();
  photo.addEventListener('change',async()=>{
    const file=photo.files[0],current=++sequence;controller?.abort();if(objectUrl)URL.revokeObjectURL(objectUrl);preview.hidden=true;context.hidden=true;photoHasGps=false;if(nearby)nearby.hidden=true;if(when&&!timeEdited)when.value='';
    if(!file||!photo.validity.valid)return;
    objectUrl=URL.createObjectURL(file);preview.src=objectUrl;preview.hidden=false;preview.onerror=()=>{preview.hidden=true;};
    context.hidden=false;context.textContent='Reading the photo’s capture time and GPS…';
    const body=new FormData();body.append('photo',file);body.append('csrf_token',form.elements.csrf_token.value);controller=new AbortController();
    try{
      const response=await fetch('/report/photo-context',{method:'POST',body,signal:controller.signal});if(!response.ok)throw new Error('Metadata unavailable');
      const data=await response.json();if(current!==sequence)return;photoHasGps=data.latitude!==null;showCandidates(data);if(when&&!timeEdited)when.value=data.captured_at||'';context.replaceChildren();
      const title=document.createElement('strong');title.textContent='Photo details';context.append(title);
      const time=document.createElement('p');time.textContent=data.captured_at?`Captured: ${data.captured_at}`:'Capture time not recorded in this photo.';context.append(time);
      const location=document.createElement('p');location.textContent=data.message;context.append(location);
      if(data.latitude!==null){const gps=document.createElement('p');gps.className='small';gps.textContent=`Photo GPS: ${data.latitude}, ${data.longitude}`;context.append(gps);}
      if(data.equipment_id&&!areaEdited){const candidate=data.candidates[0],option=[...area.options].find(o=>o.dataset.code===candidate.area_code);if(option){area.value=option.value;area.dispatchEvent(new Event('change'));equipment.value=data.equipment_id;equipment.dispatchEvent(new Event('change'));}}
    }catch(error){if(error.name==='AbortError'||current!==sequence)return;context.textContent='Photo details could not be read yet. You can still upload and confirm them manually.';}
  });
  const drop=document.querySelector('.photo-drop');for(const event of ['dragenter','dragover'])drop.addEventListener(event,e=>{e.preventDefault();drop.classList.add('dragover');});for(const event of ['dragleave','drop'])drop.addEventListener(event,e=>{e.preventDefault();drop.classList.remove('dragover');});drop.addEventListener('drop',e=>{if(e.dataTransfer.files.length===1){photo.files=e.dataTransfer.files;photo.dispatchEvent(new Event('change'));}});
})();

(() => {
  const form = document.getElementById('hazard-report');
  if (!form) return;
  const {photo, photo_exception_reason: reason, photo_follow_up: followUp, observed_at: time, time_unknown: unknown} = form.elements;
  function review() {
    const exception = Boolean(reason.value.trim() || followUp.value.trim());
    photo.required = !exception;
    reason.required = followUp.required = exception;
    unknown.setCustomValidity(unknown.checked && time.value.trim() ? 'Choose a time or mark it unknown.' : '');
    time.required = !unknown.checked;
  }
  [photo, reason, followUp, time, unknown].forEach(field => field.addEventListener('input', review));
  unknown.addEventListener('change', () => {
    if (unknown.checked) time.value = '';
    review();
  });
  document.getElementById('report-now').addEventListener('click', () => {
    unknown.checked = false;
    review();
  });
  form.addEventListener('submit', review);
  review();
})();
