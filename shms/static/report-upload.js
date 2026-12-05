// Read capture metadata before submission. The photo and unfinished fields stay in the open form.
(() => {
  const form = document.getElementById('hazard-report');
  if (!form) return;
  const byId = id => document.getElementById(id);
  const {photo, observed_at: time, time_unknown: unknown, equipment_id: equipment} = form.elements;
  const reason = form.elements.photo_exception_reason;
  const followUp = form.elements.photo_follow_up;
  const exception = byId('photo-exception');
  const status = byId('photo-status');
  const preview = byId('photo-preview');
  const context = byId('photo-context');
  const nearby = byId('nearby-equipment');
  const deviceStatus = byId('location-status');
  const timeSource = byId('time-source');
  const errorBox = byId('intake-error');
  const help = status.textContent;
  const maxMb = Number(photo.dataset.maxMb);
  const now = byId('report-now');
  let objectUrl, photoRequest, deviceResult, photoResult;
  let waitingForDevice = false;
  let submitting = false;
  let manualTime = Boolean(time.value || unknown.checked);
  let exactTime = time.value;

  function updateTime(value, caption) {
    // datetime-local displays the wall time. Retain any original offset and seconds for the POST.
    exactTime = value || '';
    time.value = exactTime.slice(0, 19);
    timeSource.textContent = caption;
    time.disabled = unknown.checked;
    time.required = !unknown.checked;
  }
  time.type = 'datetime-local';
  time.step = '1';
  updateTime(exactTime, '');
  time.addEventListener('input', () => {
    manualTime = true;
    exactTime = time.value;
    timeSource.textContent = 'Entered by you.';
  });
  unknown.addEventListener('change', () => {
    manualTime = true;
    const captured = exception.open ? '' : photoResult?.captured_at;
    updateTime(unknown.checked ? '' : captured, unknown.checked ? 'Marked unknown by you.' :
      (captured ? 'From photo capture time.' : ''));
    if (!unknown.checked && !time.value) time.focus();
  });
  now.hidden = false;
  now.addEventListener('click', () => {
    manualTime = true;
    unknown.checked = false;
    const stamp = new Date();
    const offset = stamp.getTimezoneOffset();
    const local = new Date(stamp.getTime() - offset * 60000).toISOString().slice(0, 19);
    const minutes = Math.abs(offset);
    const tz = (offset > 0 ? '-' : '+') + String(Math.floor(minutes / 60)).padStart(2, '0') + ':' +
      String(minutes % 60).padStart(2, '0');
    updateTime(local + tz, 'From your device clock, selected by you.');
  });

  function validateException() {
    const active = exception.open;
    reason.setCustomValidity(active && !reason.value.trim() ? 'Explain why photography is unsafe or prohibited.' : '');
    followUp.setCustomValidity(active && !followUp.value.trim() ? 'Describe the safe follow-up.' : '');
  }
  function evidenceMode() {
    const useException = exception.open;
    photo.disabled = useException;
    photo.required = !useException;
    reason.disabled = followUp.disabled = !useException;
    reason.required = followUp.required = useException;
    validateException();
    byId('take-photo').disabled = useException;
    if (!manualTime) updateTime(useException ? '' : photoResult?.captured_at,
      !useException && photoResult?.captured_at ? 'From photo capture time.' : '');
    preview.hidden = useException || !objectUrl || !preview.naturalWidth;
    context.hidden = useException || !photo.files.length;
    updateLocation();
  }
  exception.addEventListener('toggle', evidenceMode);
  reason.addEventListener('input', validateException);
  followUp.addEventListener('input', validateException);

  function updateLocation() {
    const capture = exception.open ? null : photoResult;
    const data = capture?.source === 'photo' ? capture : deviceResult;
    nearby.replaceChildren();
    nearby.hidden = !data?.candidates?.length;
    if (!nearby.hidden) {
      const title = document.createElement('strong');
      title.textContent = data.simulated ? 'Nearby equipment · simulated photo GPS' :
        (data === deviceResult ? 'Nearby equipment · device GPS' : 'Nearby equipment · photo GPS');
      nearby.append(title);
      for (const candidate of data.candidates) {
        const button = document.createElement('button');
        button.type = 'button';
        button.className = 'btn secondary';
        button.dataset.asset = candidate.id;
        button.textContent = `${candidate.name} · ${candidate.id} · ${candidate.distance_m} m`;
        button.addEventListener('click', () => {
          equipment.value = candidate.id;
          equipment.dispatchEvent(new Event('change'));
          byId('equipment-search').focus();
        });
        nearby.append(button);
      }
    }
    if (deviceResult) {
      const accuracy = byId('device-accuracy').value;
      deviceStatus.textContent = capture?.source === 'photo' ? 'Photo GPS takes priority over the shared device location.' :
        `Device GPS shared (± ${accuracy} m). ${deviceResult.message}`;
    }
  }
  const deviceButton = byId('use-location');
  const clearDevice = byId('clear-device');
  let deviceRequest = 0;
  clearDevice.addEventListener('click', () => {
    deviceRequest++;
    waitingForDevice = false;
    deviceResult = null;
    for (const id of ['device-lat', 'device-lon', 'device-accuracy']) byId(id).value = '';
    clearDevice.hidden = true;
    deviceButton.disabled = false;
    deviceButton.textContent = 'Share device location';
    deviceStatus.textContent = 'Device location removed.';
    updateLocation();
  });
  if (navigator.geolocation && window.isSecureContext) {
    deviceButton.hidden = false;
    deviceButton.addEventListener('click', () => {
      deviceButton.disabled = true;
      clearDevice.hidden = false;
      clearDevice.textContent = 'Cancel location sharing';
      const request = ++deviceRequest;
      deviceStatus.textContent = 'Requesting location from your device…';
      waitingForDevice = true;
      navigator.geolocation.getCurrentPosition(async position => {
        if (request !== deviceRequest) return;
        const body = new FormData();
        body.set('csrf_token', form.elements.csrf_token.value);
        for (const [key, id, value] of [
          ['latitude', 'device-lat', position.coords.latitude.toFixed(6)],
          ['longitude', 'device-lon', position.coords.longitude.toFixed(6)],
          ['accuracy', 'device-accuracy', String(Math.round(position.coords.accuracy))]
        ]) {
          byId(id).value = value;
          body.set(key, value);
        }
        waitingForDevice = false;
        clearDevice.textContent = 'Remove device location';
        deviceResult = {message: 'Looking for registered equipment nearby.', candidates: []};
        updateLocation();
        try {
          const response = await fetch('/report/device-context', {method: 'POST', body});
          if (!response.ok) throw new Error();
          const data = await response.json();
          if (request !== deviceRequest) return;
          deviceResult = data;
        } catch {
          if (request !== deviceRequest) return;
          deviceResult = {message: 'Nearby matching is unavailable. Choose equipment or an area manually.'};
        }
        updateLocation();
        deviceButton.textContent = 'Update device location';
        deviceButton.disabled = false;
      }, error => {
        if (request !== deviceRequest) return;
        clearDevice.hidden = !deviceResult;
        clearDevice.textContent = 'Remove device location';
        deviceButton.disabled = false;
        waitingForDevice = false;
        const message = {1: 'Location permission denied.', 2: 'Device location unavailable.', 3: 'The location request timed out.'};
        const fallback = deviceResult ? ' Your previous shared location is still selected.' : ' Choose equipment or an area manually.';
        deviceStatus.textContent = (message[error.code] || 'Device location unavailable.') + fallback;
      }, {enableHighAccuracy: true, timeout: 15000, maximumAge: 60000});
    });
  } else {
    deviceStatus.textContent = 'Device location needs a supported browser and secure connection. Choose equipment or an area manually.';
  }

  function contextText(message) {
    context.hidden = exception.open || !message;
    context.textContent = message;
  }
  const camera = byId('take-photo');
  let fromCamera = false;
  camera.hidden = false;
  camera.addEventListener('click', () => {
    fromCamera = true;
    try { photo.click(); } finally { fromCamera = false; }
  });
  photo.addEventListener('click', () => {
    if (fromCamera) photo.setAttribute('capture', 'environment');
    else photo.removeAttribute('capture');
  });

  photo.addEventListener('change', async () => {
    photoRequest?.abort();
    if (objectUrl) URL.revokeObjectURL(objectUrl);
    objectUrl = null;
    photoResult = null;
    preview.hidden = true;
    preview.removeAttribute('src');
    photo.removeAttribute('capture');
    photo.setCustomValidity('');
    status.classList.remove('err');
    contextText('');
    if (!manualTime) updateTime('', '');
    updateLocation();
    const file = photo.files[0];
    if (!file) { status.textContent = help; return; }
    if (!file.size || file.size > maxMb * 1024 * 1024) {
      const message = file.size ? `This photo exceeds ${maxMb} MB. Choose a smaller copy.` : 'This file is empty. Choose another photo.';
      photo.setCustomValidity(message);
      status.textContent = message;
      status.classList.add('err');
      return;
    }
    status.textContent = file.name;
    objectUrl = URL.createObjectURL(file);
    preview.onload = () => { preview.hidden = exception.open; };
    preview.onerror = () => { preview.hidden = true; };
    preview.src = objectUrl;
    const request = new AbortController();
    photoRequest = request;
    const body = new FormData();
    body.set('photo', file);
    body.set('csrf_token', form.elements.csrf_token.value);
    contextText('Reading photo capture time and GPS…');
    try {
      const response = await fetch('/report/photo-context', {method: 'POST', body, signal: request.signal});
      if (request.signal.aborted) return;
      if (response.status === 413 || response.status === 422) {
        const message = 'This photo could not be read. Choose a supported JPEG, HEIC, PNG or WebP photo within the size limit.';
        photo.setCustomValidity(message);
        status.textContent = message;
        status.classList.add('err');
        contextText('');
        return;
      }
      if (!response.ok) throw new Error();
      const data = await response.json();
      if (request.signal.aborted) return;
      photoResult = data;
      if (!manualTime && !exception.open) updateTime(data.captured_at, data.captured_at ?
        'From photo capture time.' : 'No capture time in this photo.');
      const gps = data.source === 'photo' ? `Photo GPS · ${data.latitude}, ${data.longitude}. ` : '';
      const captureTime = data.captured_at ? `Captured ${data.captured_at.replace('T', ' ')}. ` : '';
      const location = data.source === 'photo' ? data.message : 'No GPS in this photo.';
      contextText(`Photo details · ${captureTime}${gps}${location}`);
      updateLocation();
    } catch {
      if (request.signal.aborted) return;
      contextText('Photo details are unavailable. Choose the observation time and location manually.');
    }
  });
  const drop = form.querySelector('.photo-drop');
  for (const eventName of ['dragenter', 'dragover', 'dragleave', 'drop']) {
    drop.addEventListener(eventName, event => {
      event.preventDefault();
      drop.classList.toggle('dragover', !exception.open && ['dragenter', 'dragover'].includes(eventName));
      if (eventName === 'drop' && !exception.open && event.dataTransfer.files.length === 1) {
        photo.files = event.dataTransfer.files;
        photo.dispatchEvent(new Event('change'));
      }
    });
  }

  const buttons = Array.from(form.elements).filter(field => field.type === 'submit');
  const progress = byId('analysing');
  function busy(active) {
    submitting = active;
    byId('intake-fields').disabled = active;
    buttons.forEach(button => { button.disabled = active; });
    progress.hidden = !active;
    form.setAttribute('aria-busy', String(active));
  }
  form.addEventListener('formdata', event => {
    event.formData.set('observed_at', unknown.checked ? '' : exactTime);
  });
  form.addEventListener('submit', async event => {
    event.preventDefault();
    if (submitting || !form.reportValidity()) return;
    if (waitingForDevice) {
      byId('device-picker').open = true;
      deviceStatus.textContent = 'Waiting for the requested device location. Respond to your browser’s permission prompt.';
      deviceStatus.scrollIntoView({block: 'center'});
      return;
    }
    const body = new FormData(form);
    busy(true);
    errorBox.hidden = true;
    byId('upload-progress').textContent = exception.open ? 'Preparing your report…' : 'Analysing your photo…';
    try {
      const response = await fetch(form.action, {method: 'POST', headers: {Accept: 'application/json'}, body});
      if (response.redirected || response.status === 401 || response.status === 403) {
        throw new Error('Your session needs attention. Open SHMS in another tab to sign in, then retry here.');
      }
      const result = response.headers.get('content-type')?.includes('application/json') ? await response.json() : {};
      if (!response.ok) {
        if (response.status === 409 && result.idem_key) form.elements.idem_key.value = result.idem_key;
        throw new Error(result.error || (typeof result.detail === 'string' ? result.detail : 'Check the report fields and retry.'));
      }
      if (!/^\/hazards\/\d+\/confirm$/.test(result.case_url)) throw new Error('The server response could not be confirmed. Retry this step.');
      window.location.assign(result.case_url);
    } catch (error) {
      busy(false);
      errorBox.textContent = error instanceof TypeError ?
        'Connection interrupted. Your photo and entries are still here. Reconnect and retry.' : error.message;
      errorBox.hidden = false;
      errorBox.focus();
    }
  });
  window.addEventListener('pageshow', event => { if (event.persisted) busy(false); });
  evidenceMode();
})();
