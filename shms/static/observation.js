(() => {
  const area = document.getElementById('context-area');
  const equipment = document.getElementById('context-equipment');
  const category = document.getElementById('cat');
  if (!area || !equipment) return;
  function filter() {
    const code = area.selectedOptions[0]?.dataset.code;
    for (const option of equipment.options) {
      option.hidden = Boolean(option.value && option.dataset.area !== code);
      option.disabled = option.hidden;
    }
    if (equipment.selectedOptions[0]?.disabled) equipment.value = '';
    const allowed = new Set((area.selectedOptions[0]?.dataset.categories || '').split(','));
    if (category) {
      for (const option of category.options) {
        option.hidden = Boolean(option.value && !allowed.has(option.value));
        option.disabled = !option.value || option.hidden;
      }
      if (category.value && !allowed.has(category.value)) category.value = '';
    }
  }
  area.addEventListener('change', filter);
  filter();
})();
