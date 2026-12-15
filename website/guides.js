'use strict';
const query = document.querySelector('#query');
if (query) {
  const guides = [...document.querySelectorAll('.manual section')];
  const links = [...document.querySelectorAll('.topics a')];
  function highlight() {
    const visible = guides.filter(section => !section.hidden);
    const active = visible.filter(section => section.getBoundingClientRect().top <= 95).pop() || visible[0];
    links.forEach(link => {
      if (active && link.hash === '#' + active.id) link.setAttribute('aria-current','location');
      else link.removeAttribute('aria-current');
    });
  }
  function filter() {
    const term = query.value.toLowerCase().trim();
    let count = 0;
    guides.forEach((section, index) => {
      const match = section.textContent.toLowerCase().includes(term);
      links[index].hidden = section.hidden = !match;
      if (match) count++;
    });
    document.querySelector('#matches').textContent = term ?
      (count ? count + (count === 1 ? ' guide' : ' guides') : 'No matches. Try “test” or “model”.') : '';
    highlight();
  }
  query.addEventListener('input', filter);
  query.addEventListener('keydown', event => {
    if (event.key === 'Enter') links.find(link => !link.hidden)?.click();
  });
  window.addEventListener('hashchange', () => {
    if (guides.some(section => section.hidden && '#' + section.id === location.hash)) {
      query.value = '';
      filter();
      document.getElementById(location.hash.slice(1)).scrollIntoView();
    }
  });
  window.addEventListener('scroll', highlight, {passive:true});
  filter();
}

const builder = document.querySelector('#plan');
if (builder) {
  const output = builder.querySelector('pre code');
  const plan = JSON.parse(output.textContent);
  function updatePlan() {
    const primary = builder.querySelector('#primary').value.trim();
    const alternate = builder.querySelector('#alternate').value.trim();
    const automatic = builder.querySelector('#route').checked;
    const problem = !primary ? 'Enter your primary model.' :
      automatic && (!alternate || alternate === primary) ? 'Select two different models or turn routing off.' : '';
    builder.querySelector('#hint').textContent = problem || (automatic ?
      'Kaos starts with your primary model until each has two qualifying trials.' :
      'Kaos starts with your primary model.');
    builder.querySelector('.copy').disabled = Boolean(problem);
    builder.querySelector('.command').hidden = Boolean(problem);
    if (problem) return;
    plan.assignments.forEach(worker => worker.model = primary);
    const first = plan.assignments[0];
    if (alternate) first.fallback = alternate;
    else delete first.fallback;
    first.auto_route = automatic;
    output.textContent = JSON.stringify(plan, null, 2);
  }
  builder.addEventListener('input',updatePlan);
  updatePlan();
}

const searchBar = document.querySelector('.article-search');
if (searchBar) {
  const field = searchBar.querySelector('input');
  const status = searchBar.querySelector('[role=status]');
  const subjects = [...document.querySelectorAll('.subjects details')];
  const previous = new Set();
  function findArticles() {
    const words = field.value.trim().toLowerCase().split(/\s+/).filter(Boolean);
    let total = 0;
    for (const group of subjects) {
      if (!status.textContent && words.length && group.open) previous.add(group);
      let matches = 0;
      for (const article of group.querySelectorAll('.story')) {
        const text = (article.textContent + ' ' + article.dataset.terms).toLowerCase();
        article.hidden = !words.every(word => text.includes(word));
        if (!article.hidden) matches++;
      }
      total += matches;
      group.hidden = !matches;
      group.open = words.length ? !!matches : previous.has(group);
    }
    if (!words.length) previous.clear();
    status.textContent = words.length ? (total ? total + (total === 1 ? ' article' : ' articles') : 'No matches') : '';
  }
  searchBar.hidden = false;
  field.addEventListener('input', findArticles);
  if (field.value) findArticles();
}
