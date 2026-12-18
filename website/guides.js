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
    const target = document.getElementById(location.hash.slice(1));
    if (target?.closest('.manual section[hidden]')) {
      query.value = '';
      filter();
      target.scrollIntoView();
    }
  });
  window.addEventListener('scroll', highlight, {passive:true});
  filter();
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
