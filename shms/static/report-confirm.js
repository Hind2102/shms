// The two review steps share one form so changing a decision keeps notes and selected files.
(() => {
  const form = document.getElementById('confirm-form');
  if (!form) return;
  const byId = id => document.getElementById(id);
  const fields = form.elements;
  const riskStep = byId('risk-step');
  const actionStep = byId('action-step');
  const offer = byId('suggestion-controls');
  const category = byId('cat');
  const area = byId('context-area');
  const asset = byId('context-equipment');
  const error = byId('confirm-error');
  const submitButtons = document.querySelectorAll('[data-submit]');
  const bands = JSON.parse(byId('confirm-bands').textContent);
  let sending = false;

  function riskText(c, l) {
    if (!c || !l) return '';
    const score = Number(c) * Number(l);
    const band = bands.find(item => item.min <= score && score <= item.max);
    return band ? `C${c} × L${l} = ${score} · ${band.level}` : '';
  }

  function updatePreview(id, c, l) {
    const text = riskText(fields[c].value, fields[l].value);
    byId(id).textContent = text || 'Choose both levels to see the risk.';
  }

  function updateSummary() {
    const location = [area.selectedOptions[0]?.text, asset.value && asset.selectedOptions[0]?.text].filter(Boolean).join(' · ');
    const time = fields.observed_at.value || 'Observation time unknown';
    byId('context-summary').textContent = byId('recap-location').textContent = location;
    byId('time-summary').textContent = byId('recap-time').textContent = time;
    byId('recap-hazard').textContent = category.value ? category.selectedOptions[0].text : 'Choose a hazard';
    byId('recap-risk').textContent = riskText(fields.consequence.value, fields.likelihood.value) || 'Choose both levels';
    const choice = form.querySelector('[name="action_path"]:checked');
    const owner = area.selectedOptions[0]?.dataset.owner || 'Area Owner';
    if (choice?.value === 'corrected') {
      byId('recap-action').textContent = 'Corrected · awaiting independent verification';
    } else {
      byId('recap-action').textContent = choice ? `${choice.labels[0].textContent.trim()} · routes to ${owner}` : 'Choose an action';
    }
    window.observationEditor?.updateSummary();
  }

  function updateRisks() {
    updatePreview('risk-preview', 'consequence', 'likelihood');
    updatePreview('temporary-risk-preview', 'temporary_consequence', 'temporary_likelihood');
    updatePreview('fx-res-out', 'residual_consequence', 'residual_likelihood');
    updateSummary();
  }

  function showChoices() {
    const originalArea = area.value === form.dataset.areaId;
    const changedArea = byId('changed-area-review');
    if (changedArea) {
      changedArea.hidden = originalArea;
      byId('photo-finding').hidden = !originalArea;
    }
    if (!offer) return;
    const eligible = originalArea && [...category.options].some(option => option.value === offer.dataset.code && !option.disabled);
    offer.hidden = !eligible;
    byId('category-label').textContent = eligible ? 'Change hazard' : 'Hazard type';
    const confirmed = eligible && category.value === offer.dataset.code;
    byId('confirm-suggestion').textContent = confirmed ? 'Suggestion confirmed' : 'Confirm suggestion';
    byId('confirm-suggestion').setAttribute('aria-pressed', String(confirmed));
  }

  byId('confirm-suggestion')?.addEventListener('click', () => {
    category.value = offer.dataset.code;
    showChoices();
    updateSummary();
  });
  category.addEventListener('change', showChoices);
  area.addEventListener('change', () => {
    category.value = '';
    showChoices();
    updateSummary();
  });

  function updateBranch() {
    const path = fields.action_path.value;
    for (const group of byId('first-disposition').querySelectorAll('[data-path]')) {
      group.hidden = group.disabled = group.dataset.path !== path;
      for (const field of group.querySelectorAll('[data-needed]')) field.required = !group.disabled;
    }
    byId('owner-routing').hidden = !path || path === 'corrected';
    const recurring = path === 'corrected' && asset.value === form.dataset.equipmentId && form.dataset.related === 'true';
    byId('fx-cause').required = byId('fx-source-action').required = recurring;
    if (recurring) byId('source-review').open = true;
    byId('fx-evidence').required = path === 'corrected' && !byId('cphoto').files.length;
    updateSummary();
  }

  function showStep(action, focusHeading) {
    riskStep.hidden = action;
    actionStep.hidden = actionStep.disabled = !action;
    document.body.dataset.stage = action ? '3' : '2';
    byId(action ? 'action-marker' : 'risk-marker').setAttribute('aria-current', 'step');
    byId(action ? 'risk-marker' : 'action-marker').removeAttribute('aria-current');
    window.observationEditor?.updateSummary();
    if (focusHeading) byId(action ? 'action-heading' : 'risk-heading').focus();
  }

  function showError(message, caseUrl) {
    error.querySelector('span').textContent = message;
    const link = error.querySelector('a');
    link.hidden = !caseUrl;
    if (caseUrl) link.href = caseUrl;
    error.hidden = false;
    error.focus();
  }

  function continueToAction() {
    if (window.observationEditor && !window.observationEditor.readyForAction()) return;
    if (!form.reportValidity()) return;
    error.hidden = true;
    updateBranch();
    showStep(true, true);
  }

  form.addEventListener('invalid', event => {
    // Opening all containing disclosures lets native validation focus the exact field.
    for (let details = event.target.closest('details'); details; details = details.parentElement.closest('details')) {
      details.open = true;
    }
  }, true);
  byId('continue-action').addEventListener('click', continueToAction);
  byId('back-risk').addEventListener('click', () => showStep(false, true));
  for (const radio of fields.action_path) radio.addEventListener('change', updateBranch);
  byId('cphoto').addEventListener('change', updateBranch);
  asset.addEventListener('change', updateBranch);
  form.addEventListener('change', updateRisks);

  byId('applied-now').addEventListener('click', () => {
    const siteTime = new Date(Date.now() + Number(form.dataset.siteOffset) * 3600000);
    fields.implemented_by.value = form.dataset.reporter;
    fields.implemented_at.value = siteTime.toISOString().slice(0, 16);
    fields.temporary_consequence.focus();
  });

  function reportUrl(value) {
    if (typeof value !== 'string') return null;
    const target = new URL(value, window.location.href);
    const casePath = new URL(form.action).pathname.replace(/\/confirm$/, '');
    return target.origin === window.location.origin && target.pathname === casePath ? target.href : null;
  }

  function failureMessage(response, result) {
    if (typeof result.error === 'string') return result.error;
    if (typeof result.detail === 'string') return result.detail;
    if (Array.isArray(result.detail)) {
      const messages = result.detail.filter(item => item && typeof item.msg === 'string').map(item => {
        const name = item.loc?.at(-1);
        return name ? String(name).replaceAll('_', ' ') + ': ' + item.msg : item.msg;
      });
      if (messages.length) return messages.join(' ');
    }
    if (response.status === 413) return 'The after-photo is too large. Choose a smaller copy and submit again.';
    if (response.status === 401 || response.status === 403 || response.redirected) {
      return 'Your session or permission could not be verified. Your entries are here. Check your sign-in in another tab.';
    }
    return 'Submission could not be confirmed. Your entries are here. Check the case or try again.';
  }

  form.addEventListener('submit', async event => {
    event.preventDefault();
    if (sending) return;
    if (actionStep.hidden) {
      continueToAction();
      return;
    }
    if (!form.reportValidity()) return;
    let data = new FormData(form);
    let endpoint = form.action;
    try {
      if (window.observationEditor) {
        data = window.observationEditor.submission(data);
        endpoint = window.observationEditor.endpoint + '/confirm';
      }
    } catch (failure) {
      showError(failure.message);
      showStep(false, true);
      return;
    }
    sending = true;
    form.inert = true;
    for (const button of submitButtons) button.disabled = true;
    error.hidden = true;
    const status = byId('submit-status');
    status.hidden = false;
    status.textContent = 'Submitting your report…';
    try {
      const response = await fetch(endpoint, { method: 'POST', body: data, headers: { Accept: 'application/json' } });
      const json = response.headers.get('content-type')?.includes('application/json') ? await response.json() : {};
      const caseUrl = reportUrl(json.url || json.case_url);
      if (response.ok && !json.error && caseUrl) {
        window.location.assign(caseUrl);
        return;
      }
      const message = failureMessage(response, json);
      if (window.observationEditor && /review or dismiss every original/i.test(message)) {
        if (await window.observationEditor.syncMissingRuns()) showStep(false, true);
      }
      if (/earlier reports/i.test(message)) byId('source-review').open = true;
      showError(message, caseUrl);
    } catch {
      showError('Connection interrupted. Your entries and selected file are here. Check your connection and try submitting again.');
    } finally {
      sending = false;
      form.inert = false;
      for (const button of submitButtons) button.disabled = false;
      status.hidden = true;
    }
  });

  for (const id of ['continue-action', 'back-risk', 'applied-now', 'submit-recap']) byId(id).hidden = false;
  showChoices();
  updateRisks();
  updateBranch();
  showStep(!error.hidden && Boolean(fields.action_path.value && category.value && fields.consequence.value && fields.likelihood.value && fields.assessment_note.value.trim()), false);
})();
