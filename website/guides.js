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
