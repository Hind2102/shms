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
  let objectUrl,controller,sequence=0,areaEdited=false;
  function filterEquipment(){const code=area.selectedOptions[0]?.dataset.code;for(const option of equipment.options){option.hidden=Boolean(option.value&&option.dataset.area!==code);option.disabled=option.hidden;}if(equipment.selectedOptions[0]?.disabled)equipment.value='';}
  area.addEventListener('change',e=>{if(e.isTrusted)areaEdited=true;filterEquipment();});
  equipment.addEventListener('change',e=>{if(e.isTrusted)areaEdited=true;const selected=equipment.selectedOptions[0];if(selected?.value){form.elements.x.value=selected.dataset.x;form.elements.y.value=selected.dataset.y;form.elements.x.dispatchEvent(new Event('input'));form.elements.y.dispatchEvent(new Event('input'));}});
  filterEquipment();
  photo.addEventListener('change',async()=>{
    const file=photo.files[0],current=++sequence;controller?.abort();if(objectUrl)URL.revokeObjectURL(objectUrl);preview.hidden=true;context.hidden=true;
    if(!file||!photo.validity.valid)return;
    objectUrl=URL.createObjectURL(file);preview.src=objectUrl;preview.hidden=false;preview.onerror=()=>{preview.hidden=true;};
    context.hidden=false;context.textContent='Reading the photo’s capture time and GPS…';
    const body=new FormData();body.append('photo',file);body.append('csrf_token',form.elements.csrf_token.value);controller=new AbortController();
    try{
      const response=await fetch('/report/photo-context',{method:'POST',body,signal:controller.signal});if(!response.ok)throw new Error('Metadata unavailable');
      const data=await response.json();if(current!==sequence)return;context.replaceChildren();
      const title=document.createElement('strong');title.textContent='Photo details';context.append(title);
      const time=document.createElement('p');time.textContent=data.captured_at?`Captured: ${data.captured_at}`:'Capture time not recorded in this photo.';context.append(time);
      const location=document.createElement('p');location.textContent=data.message;context.append(location);
      if(data.latitude!==null){const gps=document.createElement('p');gps.className='small';gps.textContent=`Photo GPS: ${data.latitude}, ${data.longitude}`;context.append(gps);}
      if(data.equipment_id&&!areaEdited){const candidate=data.candidates[0],option=[...area.options].find(o=>o.dataset.code===candidate.area_code);if(option){area.value=option.value;area.dispatchEvent(new Event('change'));equipment.value=data.equipment_id;equipment.dispatchEvent(new Event('change'));}}
    }catch(error){if(error.name==='AbortError'||current!==sequence)return;context.textContent='Photo details could not be read yet. You can still upload and confirm them manually.';}
  });
  const drop=document.querySelector('.photo-drop');for(const event of ['dragenter','dragover'])drop.addEventListener(event,e=>{e.preventDefault();drop.classList.add('dragover');});for(const event of ['dragleave','drop'])drop.addEventListener(event,e=>{e.preventDefault();drop.classList.remove('dragover');});drop.addEventListener('drop',e=>{if(e.dataTransfer.files.length===1){photo.files=e.dataTransfer.files;photo.dispatchEvent(new Event('change'));}});
})();
