const menu = document.querySelector('.menu');
const header = document.querySelector('header');

function setMenu(open) {
  menu.setAttribute('aria-expanded', String(open));
  header.classList.toggle('open', open);
}
menu.addEventListener('click', e => {
  const open = !header.classList.contains('open');
  setMenu(open);
  if (open && e.detail === 0) header.querySelector('nav a').focus();
});
header.addEventListener('focusout', e => {
  if (!header.contains(e.relatedTarget)) setMenu(false);
});
document.addEventListener('click', e => {
  if (!menu.contains(e.target)) setMenu(false);
});
document.addEventListener('keydown', e => {
  if (e.key === 'Escape' && header.classList.contains('open')) {
    setMenu(false);
    menu.focus();
  }
});

const motion = matchMedia('(prefers-reduced-motion: reduce)');
if (!motion.matches && 'IntersectionObserver' in window) {
  const observer = new IntersectionObserver(entries => {
    for (const { target, isIntersecting } of entries) {
      if (isIntersecting) {
        target.classList.remove('waiting');
        observer.unobserve(target);
      }
    }
  });
  document.querySelectorAll('.reveal').forEach(section => {
    section.classList.add('waiting');
    observer.observe(section);
  });
}

function selectOne(selector, onSelect) {
  const buttons = document.querySelectorAll(selector);
  buttons.forEach((button, index) => button.addEventListener('click', () => {
    buttons.forEach(item => item.setAttribute('aria-pressed', String(item === button)));
    onSelect(index);
  }));
}

const video = document.querySelector('.recording video');
if (video) {
  const chapters = [...document.querySelectorAll('.chapters button')];
  function watch(time) {
    video.currentTime = time;
    video.play().catch(() => { /* Native controls remain available. */ });
  }
  chapters.forEach(button => button.addEventListener('click', () => watch(+button.dataset.time)));
  document.querySelectorAll('[data-watch]').forEach(link => link.addEventListener('click', e => {
    if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    e.preventDefault();
    video.scrollIntoView({ block: 'center' });
    video.focus({ preventScroll: true });
    watch(0);
  }));
  video.addEventListener('timeupdate', () => {
    const active = chapters.filter(b => +b.dataset.time <= video.currentTime).pop();
    for (const b of chapters) b.setAttribute('aria-pressed', String(b === active));
  });
}

// Default profile, 21 valid pairs, harnesses-2026-12-11.results.json.
const metrics = [
  ['Tokens per solved task', 79613, 326453, '79,613', '326,453'],
  ['List cost per solved task', 0.42, 0.31, '$0.42', '$0.31'],
  ['Trials passed', 19, 17, '19 of 21', '17 of 21'],
  ['Median trial time', 102, 51, '102 s', '51 s'],
];
selectOne('.metrics button', index => {
  const [title, a, b, first, second] = metrics[index];
  document.querySelector('.plot h3').textContent = title;
  const max = index === 2 ? 21 : Math.max(a, b);
  document.querySelectorAll('.plot i').forEach((bar, i) => {
    bar.style.width = 100 * (i ? b : a) / max + '%';
    bar.parentNode.previousElementSibling.querySelector('b').textContent = i ? second : first;
  });
});

document.querySelectorAll('.copy').forEach(button => {
  let timeout;
  button.addEventListener('click', async () => {
    const code = button.closest('.command').querySelector('code');
    try {
      await navigator.clipboard.writeText(code.textContent);
      button.textContent = 'Copied';
    } catch {
      const range = document.createRange();
      range.selectNodeContents(code);
      const selection = window.getSelection();
      selection.removeAllRanges();
      selection.addRange(range);
      button.textContent = 'Selected';
    }
    clearTimeout(timeout);
    timeout = setTimeout(() => { button.textContent = 'Copy'; }, 2000);
  });
});
