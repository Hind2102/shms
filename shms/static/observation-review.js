// In-memory review state. Original proposals and their text snapshots remain separate from edits.
(() => {
  const choice = (item) => ({
    title: item.title || '',
    group: item.group || '',
    category: item.category || '',
    subtype: item.subtype || null,
    tags: [...new Set(item.tags || [])],
  });

  class ObservationReview {
    constructor() {
      this.cards = [];
      this.runs = new Map();
      this.next = 1;
    }

    active() {
      return this.cards.filter((card) => !card.dismissed && !card.merged);
    }

    addManual(values = {}) {
      const card = { ...choice(values), id: this.next++, sources: [], checked: false, reviewedText: null };
      this.cards.push(card);
      return card;
    }

    addRun(run) {
      if (this.runs.has(run.run_id)) return [];
      this.runs.set(run.run_id, run);
      return run.observations.map((item, index) => {
        const card = this.addManual(item);
        card.sources = [{ run_id: run.run_id, index }];
        return card;
      });
    }

    change(card, values) {
      Object.assign(card, choice({ ...card, ...values }), { checked: false });
    }

    confirm(card, description) {
      if (!card.category || !card.group || !card.title.trim())
        throw new Error('Choose a category and an observation title.');
      card.checked = true;
      card.reviewedText = description;
    }

    isReviewed(card, description) {
      return card.checked && (!card.sources.length || card.reviewedText === description);
    }

    dismiss(card, description) {
      card.dismissed = true;
      card.reviewedText = description;
    }

    restore(card) {
      card.dismissed = false;
      card.checked = false;
    }

    split(card) {
      const extra = this.addManual(card);
      extra.sources = card.sources.slice();
      card.checked = false;
      extra.title = '';
      return extra;
    }

    combine(target, other) {
      if (target === other || target.dismissed || other.dismissed || target.merged || other.merged) {
        throw new Error('Choose two active observations.');
      }
      const refs = [...target.sources, ...other.sources];
      target.sources = refs.filter(
        (ref, i) => refs.findIndex((r) => r.run_id === ref.run_id && r.index === ref.index) === i,
      );
      target.tags = [...new Set([...target.tags, other.category, ...other.tags])].filter(
        (tag) => tag && tag !== target.category,
      );
      target.checked = false;
      other.merged = true;
    }

    proposals(card) {
      return card.sources.map((ref) => this.runs.get(ref.run_id).observations[ref.index]);
    }

    decisions(description) {
      const live = this.active();
      if (!live.length) throw new Error('Add and confirm at least one observation.');
      if (live.length > 12)
        throw new Error(
          'A submission holds up to 12 distinct hazards. Review the list and submit any additional hazards separately.',
        );
      if (live.some((card) => !this.isReviewed(card, description)))
        throw new Error('Review and confirm each observation against the current description.');
      const decisions = [];
      for (const run of this.runs.values()) {
        run.observations.forEach((proposal, index) => {
          const linked = this.cards.filter(
            (c) => !c.merged && c.sources.some((ref) => ref.run_id === run.run_id && ref.index === index),
          );
          const kept = linked.filter((c) => !c.dismissed);
          if (linked.some((c) => c.dismissed && c.reviewedText !== description)) {
            throw new Error('Review the dismissed suggestion against the changed description.');
          }
          const card = kept[0];
          let decision;
          if (!card) decision = 'dismissed';
          else if (kept.length > 1) decision = 'split';
          else if (card.sources.length > 1) decision = 'combined';
          else if (
            !description.includes(proposal.quote) ||
            JSON.stringify(choice(card)) !== JSON.stringify(choice(proposal))
          )
            decision = 'edited';
          else decision = 'confirmed';
          decisions.push({ run_id: run.run_id, index, decision, reviewed_current_text: true });
        });
      }
      return decisions;
    }
  }
  if (typeof module !== 'undefined' && module.exports) module.exports = { ObservationReview };
  else globalThis.ObservationReview = ObservationReview;
})();
