// Enhance the existing report in place. Nothing entered here is put in browser storage.
(async () => {
  const byId = (id) => document.getElementById(id);
  const form = byId('confirm-form');
  const section = byId('observation-review');
  if (!form || !section) return;
  const endpoint = section.dataset.endpoint;
  const note = byId('assessment-note');
  const status = byId('suggest-status');
  const bands = JSON.parse(byId('confirm-bands').textContent);
  const token = form.elements.csrf_token.value;
  let setup;
  try {
    const response = await fetch(endpoint, { headers: { Accept: 'application/json' } });
    if (!response.ok) throw new Error();
    setup = await response.json();
    if (!Array.isArray(setup.catalog) || !setup.catalog.length) throw new Error();
  } catch {
    const warning = document.createElement('p');
    warning.className = 'small';
    warning.textContent =
      'The observation editor is unavailable. You can still report using the hazard type below.';
    section.after(warning);
    return;
  }

  const types = new Map(setup.catalog.map((item) => [item.id, item]));
  const groupName = { act: 'Unsafe Act', condition: 'Unsafe Condition' };
  const review = new ObservationReview();
  const panels = new Map();
  const views = new Map();
  const pristineRisk = byId('first-assessment').cloneNode(true);
  const pristineAction = byId('first-disposition').cloneNode(true);
  let request = null;
  let firstId = null;
  const photoFindings = new Map((setup.ppe_findings || []).map(item => [item.original_code, item]));
  const photoButtons = [...form.querySelectorAll('[data-confirm-photo]')];
  const optionalObservations = byId('optional-observations');
  let associatePhoto = null;

  const option = (name, value) => new Option(name, value);
  function titleOf(card) {
    const entry = types.get(card.category);
    const sub = entry?.subtypes.find((s) => s.id === card.subtype);
    if (sub && card.title === entry.name + ' · ' + sub.name) return sub.name;
    return card.title || entry?.name || 'New observation';
  }
  const active = (card) => !card.dismissed && !card.merged;

  function error(message, focus) {
    const box = byId('confirm-error');
    box.querySelector('span').textContent = message;
    box.querySelector('a').hidden = true;
    box.hidden = false;
    (focus || box).focus();
  }

  function copyPanel(template, suffix) {
    const panel = template.cloneNode(true);
    panel.id += suffix;
    for (const el of panel.querySelectorAll('[id], [name], [for], [aria-describedby]')) {
      if (el.id) {
        el.dataset.originalId = el.id;
        el.id += suffix;
      }
      if (el.name) {
        el.dataset.field = el.name;
        el.name += suffix;
        if (el.type === 'radio' || el.type === 'checkbox') el.checked = false;
        else if (el.type !== 'button') el.value = '';
      }
      if (el.htmlFor) el.htmlFor += suffix;
      if (el.hasAttribute('aria-describedby')) {
        el.setAttribute(
          'aria-describedby',
          el
            .getAttribute('aria-describedby')
            .split(/\s+/)
            .map((id) => id + suffix)
            .join(' '),
        );
      }
    }
    return panel;
  }

  function riskText(c, l) {
    const score = Number(c) * Number(l);
    const band = bands.find((b) => b.min <= score && score <= b.max);
    return band && c && l
      ? 'C' + c + ' × L' + l + ' = ' + score + ' · ' + band.level
      : 'Choose both levels to see the risk.';
  }

  function controls(panel, field) {
    return [...panel.querySelectorAll('[name]')].filter((el) => (el.dataset.field || el.name) === field);
  }

  function field(panel, name) {
    const list = controls(panel, name);
    return (list.find((el) => el.type !== 'radio' || el.checked) || {}).value || '';
  }

  function refreshExtra(pair) {
    const { action, risk } = pair;
    const part = (id) => action.querySelector('[data-original-id="' + id + '"]');
    const path = field(action, 'action_path');
    for (const group of action.querySelectorAll('[data-path]')) {
      group.hidden = group.disabled = group.dataset.path !== path;
      for (const input of group.querySelectorAll('[data-needed]')) input.required = !group.disabled;
    }
    const recurring =
      path === 'corrected' &&
      form.dataset.related === 'true' &&
      byId('context-equipment').value === form.dataset.equipmentId;
    part('fx-cause').required = part('fx-source-action').required = recurring;
    if (recurring) part('source-review').open = true;
    part('fx-evidence').required = path === 'corrected' && !part('cphoto').files.length;
    part('owner-routing').hidden = !path || path === 'corrected';
    risk.querySelector('[data-original-id="risk-preview"]').textContent = riskText(
      field(risk, 'consequence'),
      field(risk, 'likelihood'),
    );
    part('fx-res-out').textContent = riskText(
      field(action, 'residual_consequence'),
      field(action, 'residual_likelihood'),
    );
    part('temporary-risk-preview').textContent = riskText(
      field(action, 'temporary_consequence'),
      field(action, 'temporary_likelihood'),
    );
  }

  function allocate(card) {
    if (panels.has(card.id)) return;
    if (firstId === null) {
      firstId = card.id;
      panels.set(card.id, { risk: byId('first-assessment'), action: byId('first-disposition') });
      return;
    }
    const suffix = '-observation-' + card.id;
    const risk = copyPanel(pristineRisk, suffix);
    const action = copyPanel(pristineAction, suffix);
    byId('risk-assessments').append(risk);
    byId('case-dispositions').append(action);
    const pair = { risk, action };
    panels.set(card.id, pair);
    action.querySelector('[data-original-id="applied-now"]').addEventListener('click', () => {
      controls(action, 'implemented_by')[0].value = form.dataset.reporter;
      controls(action, 'implemented_at')[0].value = new Date(
        Date.now() + Number(form.dataset.siteOffset) * 3600000,
      )
        .toISOString()
        .slice(0, 16);
      controls(action, 'temporary_consequence')[0].focus();
    });
    for (const container of [risk, action]) container.addEventListener('change', () => refreshExtra(pair));
    refreshExtra(pair);
  }

  function touched(card) {
    const pair = panels.get(card.id);
    if (!pair) return false;
    return [pair.risk, pair.action].some((panel) =>
      [...panel.querySelectorAll('[name]')].some((el) =>
        el.type === 'radio' ? el.checked : Boolean(el.value),
      ),
    );
  }

  function updateSummary() {
    const live = review.active();
    byId('recap-hazard').textContent = live.map(titleOf).join(' · ');
    byId('recap-risk').textContent = live
      .map((card) => {
        const risk = panels.get(card.id).risk;
        return titleOf(card) + ' — ' + riskText(field(risk, 'consequence'), field(risk, 'likelihood'));
      })
      .join(' / ');
    byId('recap-action').textContent = live
      .map((card) => {
        const value = field(panels.get(card.id).action, 'action_path');
        const name =
          value === 'corrected'
            ? 'Awaiting independent verification'
            : value
              ? 'Route to ' + (byId('context-area').selectedOptions[0]?.dataset.owner || 'Area Owner')
              : 'Choose an action';
        return titleOf(card) + ' — ' + name;
      })
      .join(' / ');
  }

  function choices(view, card) {
    const entry = types.get(card.category);
    const term = view.search.value.toLowerCase().trim();
    view.category.replaceChildren(option('Choose category', ''));
    for (const type of types.values()) {
      if (
        type.group === card.group &&
        (type.id === card.category ||
          [type.name, ...type.subtypes.map((s) => s.name)].some((s) => s.toLowerCase().includes(term)))
      ) {
        view.category.add(option(type.name, type.id));
      }
    }
    view.category.value = card.category;
    view.subtype.replaceChildren(option('Choose subtype', ''));
    for (const sub of entry?.subtypes || []) view.subtype.add(option(sub.name, sub.id));
    view.subtypeLabel.hidden = !entry?.subtypes.length;
    view.subtype.value = card.subtype || '';
    view.definition.textContent = entry?.definition || '';
    view.category.disabled = view.search.disabled = !card.group;
    view.tags.replaceChildren();
    for (const type of types.values()) {
      if (type.id === card.category) continue;
      const label = document.createElement('label');
      const box = document.createElement('input');
      box.type = 'checkbox';
      box.checked = card.tags.includes(type.id);
      box.addEventListener('change', () => {
        review.change(card, {
          tags: box.checked ? [...card.tags, type.id] : card.tags.filter((v) => v !== type.id),
        });
        paintState(card);
      });
      label.append(box, document.createTextNode(type.name));
      view.tags.append(label);
    }
  }

  function paintState(card) {
    const v = views.get(card.id);
    const changed =
      card.sources.length &&
      (card.reviewedText !== null
        ? card.reviewedText !== note.value
        : card.sources.some((ref) => review.runs.get(ref.run_id).description !== note.value));
    const valid = review.isReviewed(card, note.value);
    v.heading.textContent = titleOf(card);
    v.state.textContent = card.dismissed
      ? 'Dismissed'
      : changed
        ? 'Review again'
        : valid
          ? 'Confirmed'
          : 'To review';
    v.stale.hidden = !changed;
    const quoteMissing = review.proposals(card).some((p) => !note.value.includes(p.quote));
    v.stale.textContent = quoteMissing
      ? 'An original quotation is absent from the current description. Check the revised wording before keeping this observation.'
      : 'Description changed. Review this observation again before submitting.';
    v.confirm.hidden = card.dismissed || (valid && !card.editing);
    v.edit.hidden = card.dismissed || card.editing;
    v.dismiss.hidden = card.dismissed && !changed;
    v.dismiss.textContent = card.dismissed ? 'Confirm dismissal' : 'Dismiss';
    v.restore.hidden = !card.dismissed;
    v.photo.hidden =
      !associatePhoto ||
      !active(card) ||
      associatePhoto?.category !== card.category ||
      associatePhoto?.subtype !== card.subtype ||
      byId('context-area').value !== form.dataset.areaId;
    v.organize.hidden = card.dismissed;
    v.editor.hidden = card.dismissed || !card.editing;
    const entry = types.get(card.category);
    const sub = entry?.subtypes.find((s) => s.id === card.subtype);
    v.classification.textContent = [
      groupName[card.group],
      entry?.name,
      sub?.name,
      ...card.tags.map((t) => types.get(t)?.name),
    ]
      .filter((item) => item && item !== titleOf(card))
      .join(' · ');
    v.classification.hidden = !v.classification.textContent || !v.editor.hidden;
    const pair = panels.get(card.id);
    for (const [panel, prefix] of [
      [pair.risk, 'Risk'],
      [pair.action, 'Action'],
    ]) {
      panel.hidden = panel.disabled = !active(card);
      const legend = panel.querySelector('.case-heading');
      legend.hidden = !active(card);
      if (panel === pair.risk) panel.querySelector('.case-risk-note').hidden = review.active().length < 2;
      legend.textContent = prefix + ' · ' + titleOf(card);
    }
  }

  function focusCard(card, field = 'heading') {
    const control = views.get(card.id)?.[field];
    control?.focus();
  }

  function attachPhoto(card, finding) {
    for (const other of review.cards) {
      if (other.photoCode === finding.original_code) {
        other.photoCode = null;
        other.fromPhoto = false;
      }
    }
    card.photoCode = finding.original_code;
    card.fromPhoto = true;
    associatePhoto = null;
    if (!card.title.trim() || card.tags.length > 8 || (card.sources.length && !review.isReviewed(card, note.value))) {
      optionalObservations.open = true;
      draw();
      focusCard(card, 'confirm');
      return;
    }
    review.confirm(card, note.value);
    card.editing = false;
    draw();
    if (optionalObservations && review.active().every(item => item.photoCode && !item.sources.length)) {
      optionalObservations.open = false;
      byId('observation-description').before(byId('risk-assessments'));
    }
    const riskPanel = panels.get(card.id).risk;
    (riskPanel.querySelector('input[type="radio"]:checked') || riskPanel.querySelector('input[type="radio"]')).focus();
  }

  function bindCard(card) {
    allocate(card);
    const el = byId('observation-card-template').content.firstElementChild.cloneNode(true);
    const v = Object.fromEntries(
      [...el.querySelectorAll('[data-el]')].map((item) => [item.dataset.el, item]),
    );
    v.el = el;
    views.set(card.id, v);
    byId('observation-cards').append(el);
    v.group.addEventListener('change', () => {
      card.photoCode = null;
      card.fromPhoto = false;
      review.change(card, { group: v.group.value, category: '', subtype: null });
      v.search.value = '';
      draw();
    });
    v.search.addEventListener('input', () => choices(v, card));
    v.category.addEventListener('change', () => {
      const autoTitle = !card.title || card.title === types.get(card.category)?.name;
      const category = v.category.value;
      card.photoCode = null;
      card.fromPhoto = false;
      review.change(card, {
        category,
        subtype: null,
        title: autoTitle ? types.get(category)?.name || '' : card.title,
        tags: card.tags.filter((t) => t !== category),
      });
      draw();
    });
    v.subtype.addEventListener('change', () => {
      card.photoCode = null;
      card.fromPhoto = false;
      review.change(card, { subtype: v.subtype.value || null });
      paintState(card);
    });
    v.title.addEventListener('input', () => {
      review.change(card, { title: v.title.value });
      paintState(card);
    });
    v.confirm.addEventListener('click', () => {
      try {
        if (types.get(card.category)?.subtypes.length && !card.subtype) {
          card.editing = true;
          draw();
          return error('Choose the subtype you observed.', v.subtype);
        }
        if (card.tags.length > 8)
          return error('Choose up to eight secondary categories for one observation.');
        review.confirm(card, note.value);
        card.editing = false;
        byId('confirm-error').hidden = true;
        draw();
        focusCard(card);
      } catch (failure) {
        card.editing = true;
        draw();
        error(failure.message, !card.group ? v.group : !card.category ? v.category : v.title);
      }
    });
    v.edit.addEventListener('click', () => {
      card.editing = true;
      card.checked = false;
      draw();
      focusCard(card, 'group');
    });
    v.photo.addEventListener('click', () => {
      if (associatePhoto) attachPhoto(card, associatePhoto);
    });
    v.dismiss.addEventListener('click', () => {
      review.dismiss(card, note.value);
      card.editing = false;
      draw();
      focusCard(card);
    });
    v.restore.addEventListener('click', () => {
      review.restore(card);
      draw();
      focusCard(card);
    });
    v.split.addEventListener('click', () => {
      if (review.active().length >= 12) return error('A submission holds up to 12 distinct hazards.');
      const extra = review.split(card);
      extra.editing = card.editing = true;
      draw();
      focusCard(extra, 'title');
    });
    v.combine.addEventListener('click', () => {
      const source = review.active().find((c) => c.id === Number(v.target.value));
      if (!source) return error('Choose a second observation to combine.', v.target);
      if (touched(source))
        return error(
          'The second observation already has an assessment or action. Keep it as a separate hazard or explicitly clear those entries before combining.',
          v.target,
        );
      review.combine(card, source);
      card.editing = true;
      draw();
      focusCard(card, 'title');
    });
  }

  function draw() {
    for (const card of review.cards) {
      if (!views.has(card.id)) bindCard(card);
      const v = views.get(card.id);
      v.el.hidden = Boolean(card.merged);
      v.group.value = card.group;
      v.title.value = card.title;
      choices(v, card);
      v.evidence.replaceChildren();
      const sources = review.proposals(card);
      const origin = document.createElement('p');
      origin.className = 'small muted';
      origin.textContent = sources.length
        ? 'Suggested from your description.'
        : card.fromPhoto
          ? 'Selected from the photo check.'
          : 'Entered manually.';
      v.evidence.append(origin);
      if (sources.length && card.photoCode) {
        const photo = document.createElement('p');
        photo.className = 'small';
        photo.textContent = 'You also confirmed the photo suggestion for this observation.';
        v.evidence.append(photo);
      }
      for (const proposal of sources) {
        const q = document.createElement('blockquote');
        q.textContent = proposal.quote;
        v.evidence.append(q);
      }
      const revised = sources.filter(
        (p) => p.category !== card.category || p.subtype !== card.subtype || p.group !== card.group,
      );
      if (revised.length) {
        const evidence = document.createElement('details');
        const heading = document.createElement('summary');
        heading.textContent = 'Original description suggestions';
        evidence.append(heading);
        for (const proposal of revised) {
          const original = document.createElement('p');
          original.textContent = groupName[proposal.group] + ' · ' + proposal.title;
          evidence.append(original);
        }
        v.evidence.append(evidence);
      }
      v.target.replaceChildren(option('Choose observation', ''));
      for (const other of review.active().filter((c) => c !== card))
        v.target.add(option(titleOf(other), other.id));
      v.combine.disabled = v.target.disabled = v.target.options.length <= 1;
      paintState(card);
    }
    for (const button of photoButtons) {
      const confirmed = review.active().some(card => card.photoCode === button.dataset.confirmPhoto && review.isReviewed(card, note.value));
      button.setAttribute('aria-pressed', String(confirmed));
      const label = button.textContent.split(' · ').at(-1);
      button.textContent = (confirmed ? 'Confirmed' : 'Confirm suggestion') + ' · ' + label;
    }
    updateSummary();
  }

  function addRun(run) {
    const blank = review
      .active()
      .find((card) => !card.group && !card.title && !card.sources.length && !touched(card));
    const cards = review.addRun(run);
    if (blank && cards.length) {
      // Preserve the original risk/action controls while replacing only an untouched placeholder.
      const [first] = cards;
      Object.assign(blank, {
        title: first.title,
        group: first.group,
        category: first.category,
        subtype: first.subtype,
        tags: first.tags,
        sources: first.sources,
        editing: false,
        checked: false,
      });
      review.cards.splice(review.cards.indexOf(first), 1);
    }
    draw();
  }

  byId('suggest-categories').addEventListener('click', async () => {
    const description = note.value;
    if (!description.trim() || description.length > 4000)
      return error('Enter a description of up to 4,000 characters.', note);
    if (request) {
      request.abort();
      return;
    }
    const previous = [...review.runs.values()].find((r) => r.description === description);
    if (previous) {
      status.textContent =
        previous.status === 'no_hazard'
          ? 'No current hazard was suggested for this wording. You may add an observation manually.'
          : previous.status === 'needs_clarification'
            ? 'Needs clarification. Describe what you observed or choose a category manually.'
            : 'The existing suggestions for this wording are shown below.';
      return;
    }
    request = new AbortController();
    const timeout = setTimeout(() => request?.abort(), 180000);
    byId('suggest-categories').textContent = 'Cancel suggestion request';
    status.textContent = 'Reading your description…';
    try {
      const response = await fetch(endpoint + '/suggest', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': token, Accept: 'application/json' },
        body: JSON.stringify({ description }),
        signal: request.signal,
      });
      const result = await response.json();
      if (!response.ok)
        throw new Error(
          typeof result.detail === 'string' ? result.detail : result.error || 'Suggestions unavailable.',
        );
      addRun({ ...result, description });
      const count = result.observations.length;
      status.textContent =
        result.status === 'needs_clarification'
          ? 'Needs clarification. Add what you observed or classify it manually.'
          : result.status === 'no_hazard'
            ? 'No current hazard was suggested from this wording. You can still report an observation.'
            : count + ' proposed observation' + (count === 1 ? '' : 's') + '. Review each before submitting.';
      if (description !== note.value) status.textContent += ' Your wording changed during analysis.';
    } catch (failure) {
      status.textContent =
        (failure.name === 'AbortError' ? 'Suggestion request cancelled or timed out.' : failure.message) +
        ' You can continue manually.';
    } finally {
      clearTimeout(timeout);
      request = null;
      byId('suggest-categories').textContent = 'Suggest hazard categories';
    }
  });

  byId('add-observation').addEventListener('click', () => {
    if (review.active().length >= 12) return error('A submission holds up to 12 distinct hazards.');
    const card = review.addManual();
    card.editing = true;
    draw();
    focusCard(card, 'group');
  });
  const emptyCard = () => review.active().find(card => !card.group && !card.title && !card.sources.length);
  function spareCard() {
    const blank = emptyCard();
    if (blank) return blank;
    if (review.active().length >= 12) {
      error('A submission holds up to 12 distinct hazards.');
      return null;
    }
    return review.addManual();
  }

  for (const button of photoButtons) {
    const finding = photoFindings.get(button.dataset.confirmPhoto);
    if (!finding) continue;
    const row = button.closest('[data-photo-code]');
    button.parentElement.hidden = false;
    button.addEventListener('click', () => {
      if (byId('context-area').value !== form.dataset.areaId) return;
      const matches = review.active().filter(card => card.category === finding.category && card.subtype === finding.subtype);
      const attached = matches.find(card => card.photoCode === finding.original_code);
      if (!attached && matches.length > 1) {
        associatePhoto = finding;
        optionalObservations.open = true;
        status.textContent = 'Choose which matching observation this photo finding refers to.';
        draw();
        return focusCard(matches[0], 'photo');
      }
      const card = attached || matches[0] || spareCard();
      if (!card) return;
      if (!card.category) review.change(card, {...finding, title: row.querySelector('strong').textContent});
      attachPhoto(card, finding);
    });
    row.querySelector('[data-correct-photo]').addEventListener('click', () => {
      const card = review.active().find(item => item.photoCode === finding.original_code) || spareCard();
      if (!card) return;
      associatePhoto = null;
      if (card.fromPhoto && !card.sources.length && card.title === row.querySelector('strong').textContent) {
        card.title = '';
      }
      card.photoCode = null;
      card.fromPhoto = false;
      card.checked = false;
      card.editing = true;
      optionalObservations.open = true;
      draw();
      focusCard(card, 'group');
    });
  }
  note.addEventListener('input', () => {
    for (const card of review.cards) paintState(card);
  });
  byId('context-equipment').addEventListener('change', () => {
    for (const [id, pair] of panels) if (id !== firstId) refreshExtra(pair);
  });
  byId('context-area').addEventListener('change', () => {
    associatePhoto = null;
    for (const card of review.cards) {
      if (card.photoCode && active(card)) {
        card.checked = false;
        optionalObservations.open = true;
      }
      card.photoCode = null;
      card.fromPhoto = false;
    }
    draw();
  });

  function readyForAction() {
    try {
      if (request)
        throw new Error('The description check is in progress. Wait for it or cancel the request.');
      review.decisions(note.value);
      const titles = review.active().map((card) => card.title.toLowerCase().trim().replace(/\s+/g, ' '));
      if (new Set(titles).size !== titles.length)
        throw new Error('Give distinct hazards different observation titles, or combine their cards.');
      byId('confirm-error').hidden = true;
      return true;
    } catch (failure) {
      error(failure.message);
      return false;
    }
  }

  function submission(nativeData) {
    const batch = new FormData();
    for (const key of [
      'csrf_token',
      'workflow_revision',
      'area_id',
      'equipment_id',
      'observed_at',
      'location_latitude',
      'location_longitude',
    ]) {
      if (nativeData.has(key)) batch.append(key, nativeData.get(key));
    }
    batch.append('description', note.value);
    batch.append('decisions', JSON.stringify(review.decisions(note.value)));
    const cases = review.active().map((card) => {
      const pair = panels.get(card.id);
      const fields = { assessment_note: note.value };
      let evidence;
      for (const panel of [pair.risk, pair.action]) {
        for (const el of panel.querySelectorAll('[name]')) {
          if (el.matches(':disabled') || (el.type === 'radio' && !el.checked)) continue;
          if (el.type === 'file') {
            if (el.files.length) {
              evidence = 'evidence_' + card.id;
              batch.append(evidence, el.files[0]);
            }
          } else if (el.value) {
            const name = el.dataset.field || el.name;
            fields[name === 'case_rationale' ? 'assessment_note' : name] = el.value;
          }
        }
      }
      return {
        title: card.title,
        group: card.group,
        category: card.category,
        subtype: card.subtype,
        tags: card.tags,
        sources: card.sources,
        fields,
        ...(evidence ? { evidence_field: evidence } : {}),
        ...(card.photoCode &&
        card.category === photoFindings.get(card.photoCode)?.category &&
        card.subtype === photoFindings.get(card.photoCode)?.subtype &&
        byId('context-area').value === form.dataset.areaId
          ? { photo_confirmation: card.photoCode }
          : {}),
      };
    });
    batch.append('observations', JSON.stringify(cases));
    return batch;
  }

  if (!note.value && setup.history?.length) note.value = setup.history.at(-1).description;
  const placeholder = review.addManual();
  placeholder.editing = true;
  draw();
  for (const run of setup.history || []) addRun(run);
  async function syncMissingRuns() {
    const response = await fetch(endpoint, { headers: { Accept: 'application/json' } });
    if (!response.ok) return false;
    const remote = await response.json();
    const missing = (remote.history || []).filter((run) => !review.runs.has(run.run_id));
    for (const run of missing) addRun(run);
    return missing.length > 0;
  }
  window.observationEditor = { endpoint, submission, readyForAction, updateSummary, syncMissingRuns };
  section.hidden = false;
  if (optionalObservations) optionalObservations.hidden = false;
  byId('manual-hazard').hidden = true;
  byId('cat').disabled = true;
})();
