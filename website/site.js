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

// Keep the website free of video requests until a visitor selects playback.
let stopRecording;
function playChapter(screen, seconds) {
  if (stopRecording) stopRecording();
  const cover = screen.querySelector('.video-cover');
  const frame = document.createElement('iframe');
  frame.title = cover.getAttribute('aria-label');
  frame.allow = 'autoplay; encrypted-media; picture-in-picture; fullscreen';
  frame.allowFullscreen = true;
  const url = new URL('https://www.youtube-nocookie.com/embed/' + screen.dataset.youtube);
  url.searchParams.set('start', Math.floor(seconds));
  if (screen.dataset.end) url.searchParams.set('end', screen.dataset.end);
  url.searchParams.set('autoplay', '1');
  url.searchParams.set('rel', '0');
  frame.src = url;
  cover.hidden = true;
  screen.appendChild(frame);
  stopRecording = () => {
    frame.remove();
    cover.hidden = false;
  };
  frame.focus({preventScroll:true});
  return frame;
}

// Keep the four chaptered walkthroughs linkable even without JavaScript.
const demos = document.querySelector('.showcase');
function selectDemo(hash) {
  const links = demos.querySelectorAll('.demo-links a');
  if (![...links].some(link => link.hash === hash)) return;
  for (const link of links) {
    const panel = document.getElementById(link.hash.slice(1));
    const active = link.hash === hash;
    if (!active && panel.querySelector('iframe')) {
      stopRecording();
      panel.querySelectorAll('.chapters button').forEach((item, i) =>
        item.setAttribute('aria-pressed', String(i === 0)));
      panel.querySelector('.youtube-link').search = '';
    }
    panel.hidden = !active;
    if (active) link.setAttribute('aria-current', 'true');
    else link.removeAttribute('aria-current');
  }
}
if (demos) {
  selectDemo('#factory');
  selectDemo(location.hash);
  window.addEventListener('hashchange', () => selectDemo(location.hash || '#factory'));
  for (const link of document.querySelectorAll('a[href^="#"],a[href^="./#"]')) {
    link.addEventListener('click', event => {
      if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      selectDemo(link.hash);
    });
  }
}

for (const figure of document.querySelectorAll('.recording')) {
  const section = figure.closest('section');
  const screen = figure.querySelector('.screen');
  const cover = screen.querySelector('.video-cover');
  const link = figure.querySelector('.youtube-link');
  screen.dataset.youtube = new URL(link.href).pathname.slice(1);
  const chapters = [...section.querySelectorAll('.chapters button')];
  function watch(button) {
    const time = Math.floor(button.dataset.time);
    for (const chapter of chapters) chapter.setAttribute('aria-pressed', String(button === chapter));
    link.search = '?t=' + time;
    playChapter(screen, time).scrollIntoView({block:'center'});
  }
  cover.hidden = false;
  cover.addEventListener('click', () => watch(chapters[0]));
  chapters.forEach(button => button.addEventListener('click', () => watch(button)));
  for (const link of document.querySelectorAll('[data-watch]')) {
    if (link.hash !== '#' + section.id) continue;
    link.addEventListener('click', e => {
      if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
      e.preventDefault();
      watch(chapters[0]);
    });
  }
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
