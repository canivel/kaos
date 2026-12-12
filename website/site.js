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

const versions = document.querySelector('.shipping .versions');
if (versions) {
  const buttons = versions.querySelectorAll('button');
  const rows = document.querySelectorAll('.shipping tbody tr');
  function checkShipping(selected) {
    const fixed = selected.dataset.rule === 'after';
    for (const button of buttons) button.setAttribute('aria-pressed', String(button === selected));
    for (const row of rows) {
      const total = Number(row.dataset.order);
      const free = fixed ? total >= 50 : total > 50;
      const passed = free === (row.dataset.free === 'true');
      row.cells[2].textContent = free ? 'Free' : 'Paid';
      row.cells[3].textContent = passed ? 'Pass' : 'Fail';
      row.classList.toggle('failed', !passed);
    }
    document.querySelector('.shipping [role="status"]').textContent = fixed
      ? 'The fix includes orders of exactly $50. All three tests pass, and the results for $49 and $51 stay the same.'
      : 'The original rule gives free shipping only on orders above $50. An order of exactly $50 fails the test.';
  }
  for (const button of buttons) button.addEventListener('click', () => checkShipping(button));
  versions.hidden = false;
}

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
