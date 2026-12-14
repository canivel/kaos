'use strict';

const finder = document.querySelector('.finder');
if (finder) {
  const input = finder.querySelector('input');
  const topic = finder.querySelector('select');
  const status = finder.querySelector('[role=status]');
  const groups = [...document.querySelectorAll('.academy section')];
  const cards = [...document.querySelectorAll('.lesson-card')];
  function filterLessons() {
    const words = input.value.trim().toLowerCase().split(/\s+/);
    let count = 0;
    for (const card of cards) {
      const section = card.closest('section').querySelector('h2').textContent;
      const text = [section, card.textContent, card.dataset.search].join(' ').toLowerCase();
      card.hidden = (topic.value && section !== topic.value) || !words.every(word => text.includes(word));
      if (!card.hidden) count++;
    }
    for (const group of groups) group.hidden = !group.querySelector('.lesson-card:not([hidden])');
    status.textContent = count ? count + (count === 1 ? ' tutorial' : ' tutorials') : 'No matches. Try another topic or search term.';
  }
  finder.hidden = false;
  input.addEventListener('input', filterLessons);
  topic.addEventListener('change', filterLessons);
  window.addEventListener('pageshow', filterLessons);
  filterLessons();
}

const player = document.querySelector('.viewer .screen');
if (player) {
  const jumps = [...document.querySelectorAll('.jump')];
  const cover = player.querySelector('.video-cover');
  cover.hidden = false;
  function start(step) {
    const time = step ? step.dataset.time : player.dataset.start;
    const frame = playChapter(player, time);
    for (const jump of jumps) jump.setAttribute('aria-current', String(jump === step));
    const bounds = frame.getBoundingClientRect();
    if (bounds.top < 0 || bounds.bottom > window.innerHeight) frame.scrollIntoView({block:'center'});
  }
  cover.addEventListener('click', () => start());
  for (const jump of jumps) {
    jump.hidden = false;
    jump.addEventListener('click', () => start(jump));
  }
}
