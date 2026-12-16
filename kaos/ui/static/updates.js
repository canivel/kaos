'use strict';
const updates = (() => {
  const dialog = $('update-dialog');
  const status = $('update-status');
  const toggle = $('update-auto');
  const check = $('update-check');
  const install = $('update-install');
  const link = $('update-link');
  const badges = [...document.querySelectorAll('.update-badge')];
  let timer, current, restarting=false;
  const buttons=()=>[...document.querySelectorAll('.restart-update')];
  const ready=()=>current?.phase==='ready' && current.native;

  function render(data) {
    current = data;
    const {phase, latest, size, automatic, packaged} = data;
    const busy = ['checking','downloading'].includes(phase);
    const label = latest ? 'Kaos ' + latest : 'Kaos';
    const amount = size ? (size / 1048576).toFixed(1) + ' MB' : '';
    const messages = {
      idle: packaged ? 'Kaos checks GitHub for stable releases every six hours.' : 'This copy is managed outside the desktop installer.',
      checking: 'Checking GitHub for a stable release…',
      current: 'You’re up to date.',
      available: label + ' is available. The signed update is ' + amount + '.',
      downloading: 'Downloading and verifying ' + label + ' · ' + amount,
      ready: label + ' is ready. Quit and reopen Kaos to use it. Your current sessions can finish first.',
      reverted: label + ' didn’t finish starting. Kaos kept your previous version.',
      installer: label + (packaged ? ' needs a new installer.' : ' is available. Use your package manager or download the desktop app.'),
      error: 'Kaos couldn’t check or verify the update. Try again or open GitHub Releases.'
    };
    status.textContent = ready() ? label+' is ready. Kaos will reopen this workspace and keep your text draft.' : messages[phase];
    for(const button of buttons()){
      button.hidden=!ready() || (button.id==='restart-factory' && !updates.factoryView?.().id);
      button.title='Restart and open '+label;
    }
    toggle.checked = automatic;
    $('update-preference').hidden = !packaged;
    $('update-version').textContent = 'Installed · Kaos ' + data.current;
    $('update-time').textContent = data.checked ? 'Last checked ' + new Date(data.checked * 1000).toLocaleString() : '';
    install.hidden = !['available','reverted'].includes(phase);
    check.disabled = busy;
    link.href = 'https://github.com/canivel/kaos/releases/' + (latest ? 'tag/desktop-v' + latest : 'latest');
    link.textContent = phase === 'installer' ? 'Get the installer ↗' : 'Release notes ↗';
    for (const badge of badges) {
      badge.hidden = !latest || ready();
      badge.textContent = phase === 'ready' ? 'Update ready' : 'Update available';
      badge.title = label;
    }
    clearTimeout(timer);
    if (packaged || busy) timer = setTimeout(() => refresh(), busy ? 800 : 30000);
  }
  async function refresh(action) {
    clearTimeout(timer);
    try {
      const data=await api('updates', action ? {action} : undefined);
      if(!restarting)render(data);
      return data.resume;
    }
    catch (e) { status.textContent = e.message; check.disabled = false; }
  }
  function open() {
    $('update-report').replaceChildren(reportBug());
    if (!dialog.open) dialog.showModal();
    refresh();
  }
  async function restart(){
    if(restarting || !ready())return;
    const warn=text=>{ if(dialog.open) status.textContent=text; else chat.toast(text); };
    if(voice.busy())return warn('Finish dictating before restarting.');
    if(routes.selected())return warn('Send or clear your model selection before restarting.');
    for(const id of ['input','first']){
      const d=chat.draft($(id));
      if(d.reading||d.sending||d.files.length||d.fork)
        return warn('Finish your fork or send or remove attachments before restarting.');
    }
    const fx=updates.factoryView?.();
    if(fx?.planning || fx?.draft)return warn('Finish or discard the Factory draft before restarting.');
    const log=$('log');
    const view={conversation:cur?.id || '',build:fx?.open ? fx.id : '', cwd:$('cwd').value,
      first:$('first').value,input:cur ? $('input').value : '',tab,
      panel:!$('app').classList.contains('nopanel'),scroll:Math.round(Math.max(0,log.scrollHeight-log.clientHeight-log.scrollTop))};
    restarting=true;
    clearTimeout(timer);
    const locked=[$('app'),...document.querySelectorAll('dialog[open]')].filter(n=>!n.inert);
    locked.forEach(n=>n.inert=true);
    buttons().forEach(b=>{b.disabled=true;b.textContent='Restarting…';});

    try {
      const data=await api('updates',{action:'restart',version:current.latest,view});
      if(!data.restarting)throw Error('Check the update and try again.');
      setTimeout(async ()=>{
        try {
          await api('updates');
          locked.forEach(n=>n.inert=false);restarting=false;
          buttons().forEach(b=>{b.disabled=false;b.textContent='Restart to update';});
          warn('The window could not close. Quit and reopen Kaos to finish updating.');
        } catch { /* The server has already stopped. */ }
      },15000);
    } catch(e){

      locked.forEach(n=>n.inert=false);
      restarting=false;
      buttons().forEach(b=>{b.disabled=false;b.textContent='Restart to update';});
      warn(e.message);
      timer=setTimeout(()=>refresh(),30000);
    }
  }
  async function restore(s){
    $('cwd').value=s.cwd;
    $('first').value=s.first; grow($('first'));
    if(s.conversation){
      try {
        if(s.tab && (!S.prefs.simple||s.tab==='agents')) {
          tab=s.tab;
          for(const el of document.querySelectorAll('.tabs button[data-tab]'))el.classList.toggle('on',el.dataset.tab===tab);
        }
        await openConv(s.conversation,s.panel);
        $('app').classList.toggle('nopanel',!s.panel);
        $('input').value=s.input; grow($('input'));
        const log=$('log'); log.scrollTop=log.scrollHeight-log.clientHeight-s.scroll;
      } catch {
        $('first').value=[s.first,s.input].filter(Boolean).join('\n');grow($('first'));
        chat.toast('This conversation could not reopen. Your draft is on the home screen.');
        return;
      }
    } else $('first').focus();
    if(s.build)window.dispatchEvent(new CustomEvent('kaos-open-build',{detail:s.build}));
    chat.toast('Kaos '+current.current+' · Workspace restored');
  }
  function init() {
    for(const button of buttons())button.onclick=restart;
    for (const badge of badges) badge.onclick = open;
    $('update-close').onclick = () => dialog.close();
    $('update-simple').onclick = open;
    check.onclick = () => refresh('check');
    install.onclick = () => refresh('install');
    toggle.onchange = async () => {
      toggle.disabled = true;
      try {
        S.prefs = await api('prefs', {auto_update:toggle.checked});
        await refresh();
      } catch (e) {
        toggle.checked = current.automatic;
        status.textContent = e.message;
      } finally { toggle.disabled = false; }
    };
    setTimeout(() => refresh(), 11000);
    return refresh('confirm');
  }
  return {init,open,ready,restore};
})();
