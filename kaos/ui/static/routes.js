'use strict';
// Models are chosen for one message. A slot, rather than a model name,
// identifies each live worker so repeated models have separate histories.
const routes = (() => {
  let selection = [];
  const models = () => (S.agents.find(a => a.name === 'native')?.models || [])
    .filter(m => !/[,\s]/.test(m.name));
  const modelName = id => {
    const key = (id || '').replace(/^native:/, '');
    const label = models().find(m => m.name === key)?.label || key;
    return (/^claude:/.test(key) && !/claude/i.test(label) ? 'Claude ' : '') + label.replace(/^gpt-/, 'GPT-');
  };
  const button = (text, onclick, cls = '') => el('button', {class: 'route-btn ' + cls, text, onclick});
  const agentsTab = document.querySelector('[data-tab=agents]');
  function focusAgents() {
    $('app').classList.remove('nopanel');
    $('panel').classList.remove('solo');
    agentsTab.click();
    if (cur?.asks.size && matchMedia('(max-width:1000px)').matches) $('app').classList.add('nopanel');
  }
  function mode(simple) {
    $('app').classList.toggle('simple', simple);
    for (const b of document.querySelectorAll('.view-switch button')) {
      b.setAttribute('aria-pressed', String(b.textContent === (simple ? 'Simple' : 'Advanced')));
    }
    if (simple) {
      if (cur) focusAgents();
      else { tab = 'agents'; $('app').classList.add('nopanel'); }
    }
    for (const b of document.querySelectorAll('.tabs [data-tab]')) b.classList.toggle('on', b.dataset.tab === tab);
    if (cur) {
      $('input').placeholder = simple ? 'Message the agent…' : 'Message the agent…  / for commands · @file to attach';
      renderPane();
    }
  }
  function viewSwitch() {
    return el('div', {class:'view-switch', role:'group', 'aria-label':'Interface'},
      ['Simple', 'Advanced'].map(name => button(name, async () => {
        try {
          S.prefs = await api('prefs', {simple: name === 'Simple'});
          mode(S.prefs.simple);
        } catch (e) { alert(e.message); }
      })));
  }
  function update() {
    for (const btn of document.querySelectorAll('.choose-route')) {
      btn.textContent = selection.length ? selection.length + ' agents  ▾' : 'Parallel agents  ▾';
      btn.classList.toggle('selected', !!selection.length);
      btn.title = selection.map(modelName).join(' · ') || 'Choose models for the next message';
    }
  }
  function reset() { selection = []; update(); }
  function choose() {
    const options = models();
    const first = options.find(m => m.name === S.prefs.model) || options[0];
    const second = options.find(m => m.family !== first.family) || options[1] || first;
    let draft = selection.length ? [...selection] : first ? [first.name, second.name] : [];
    const dialog = el('dialog', {class:'route-dialog', 'aria-label':'Parallel agents'});
    const list = el('div', {class:'route-list'});
    const addWorker = button('+ Add worker', () => {
      draft.push(options[draft.length % options.length].name); render();
    });
    function render() {
      list.replaceChildren(...draft.map((name, i) => {
        const select = el('select', {'aria-label':'Worker ' + (i+1), onchange:e => draft[i]=e.target.value},
          options.map(m => el('option', {value:m.name, text:modelName(m.name), selected:m.name === name})));
        const remove = button('×', () => {draft.splice(i, 1); render();});
        remove.disabled = draft.length <= 2;
        remove.setAttribute('aria-label','Remove worker ' + (i+1));
        return el('div', {class:'route-row'}, el('span', {text:i ? 'Worker ' + (i+1) : 'Lead + worker'}), select, remove);
      }));
      addWorker.disabled = draft.length >= 6;
    }
    dialog.append(el('h2', {text:'Parallel agents'}), el('p', {text: first ?
      'The first model plans the work. Workers take independent assignments in order, each in its own copy. Kaos can use fewer workers if files overlap.' :
      'Sign in to a provider or configure a model in Settings first.'}));
    if (first) {
      render();
      dialog.append(list, addWorker, el('p', {text:'For your next message only. Each worker uses your provider quota.'}));
    }
    const actions = el('div', {class:'route-actions'}, button('Single agent', () => {reset();dialog.close();}),
      button('Cancel', () => dialog.close()));
    if (first) actions.append(button('Use agents', () => {
      selection = draft; update(); dialog.close(); (cur ? $('input') : $('first')).focus();
    }, 'selected'));
    dialog.append(actions);
    dialog.onclose = () => dialog.remove();
    document.body.append(dialog); dialog.showModal();
  }
  function init() {
    $('head').prepend(button('+ New', goHome, 'simple-new'));
    $('head').insertBefore(viewSwitch(), $('h-panel'));
    for (const id of ['first', 'input']) {
      const bar = el('div', {class:'route-bar'}, button('', choose, 'choose-route'), id === 'first' && viewSwitch());
      $(id).parentNode.after(bar);
    }
    mode(S.prefs.simple); update();
  }
  function prepare(text) {
    if (!selection.length || text.trimStart().startsWith('/')) return text;
    return '/swarm ' + selection.length + ' ' + selection.map(m => 'native:' + m).join(',') + ' ' + text.trim();
  }
  function message(text) { return text.replace(/^\/swarm \d+ native:\S+ /, ''); }
  const active = a => ['planning','running','testing','ready'].includes(a.phase);
  function receive(d) {
    if (cur.runId !== d.run) {
      cur.runId = d.run; cur.slots = new Map();
      if (!cur.replay || (S.prefs.simple && tab !== 'agents')) focusAgents();
    }
    cur.slots.set(d.slot, {...cur.slots.get(d.slot), ...d});
    if (!cur.replay && !cur.busy && d.phase === 'planning') setBusy(true);
    if (d.slot === 'run') {
      for (const a of cur.slots.values()) if (active(a)) a.phase = 'stopped';
      const workers = [...cur.slots.values()].filter(a => a.slot.startsWith('worker-'));
      const applied = workers.filter(a => a.phase === 'applied');
      const check = cur.slots.get('check');
      const result = check?.phase === 'passed' ? 'Project test passed.' :
        check?.phase === 'failed' ? 'Project test failed.' :
        check?.phase === 'skipped' && applied.length ? 'Untested. Set a test command under Advanced → Changes.' :
        'Project test did not finish.';
      const status = d.phase === 'stopped' ? 'Stopped.' : d.phase === 'failed' ? 'Run failed.' :
        applied.length + ' of ' + workers.length + ' changes applied.';
      add(el('div', {class:'msg run-result'},
        el('strong', {text:status + ' ' + result}),
        ...applied.map(a => el('div', {class:'run-file'}, el('span', {text:a.files?.join(', ') || a.name}),
          el('span', {text:modelName(a.model || a.agent)})))));

    }
    if (tab === 'agents' && !cur.replay && !(S.prefs.simple && d.activity)) draw();
  }
  function card(a) {
    const label = modelName(a.model || a.agent);
    const provider = (a.model || a.agent || '').replace(/^native:/, '').split(':')[0];
    const status = el('span', {class:'agent-state ' + a.phase}, active(a) && el('i', {class:'pulse'}), a.phase);
    const isCheck = a.slot === 'check';
    const title = isCheck ? 'Project check' : label;
    const detail = a.note || a.summary || a.brief;
    const node = el('article', {class:'agent-card', 'data-provider':provider},
      el('div', {class:'agent-top'}, el('strong', {text:title}), status),
      el('div', {class:'agent-job', text:isCheck ? a.name : a.name?.replace(/[-_]/g,' ')}),
      a.files?.length ? el('div', {class:'agent-files',text:a.files.join(' · ')}) : null,
      a.activity && active(a) && !S.prefs.simple ? el('div', {class:'agent-files',text:a.activity}) : null);
    if (detail) {
      const more = el('details', {open:a.open}, el('summary', {text:a.summary || a.note ? 'Worker report' : 'Assignment'}),
        md(detail));
      more.querySelector('summary').onclick = () => { cur.slots.get(a.slot).open = !more.open; };
      node.append(more);
    }
    return node;
  }
  function draw() {
    $('panel').classList.remove('solo');
    const pane = $('pane');
    const specialists = button('Specialist evolution', () => specialistEvolution.open(), 'evo-agents');
    const slots = [...(cur?.slots?.values() || [])];
    if (!slots.length) {
      pane.replaceChildren(el('div', {class:'empty-agents'}, mark(), el('h2', {text:'Agents'}),
        el('p', {text:'Choose models below the message box. Their assignments and the project check will appear here.'}),
        button('Choose models', choose, 'selected'), specialists));
      return;
    }
    const workers = slots.filter(a => a.slot.startsWith('worker-'));
    const checking = cur.slots.get('check')?.phase === 'testing';
    const count = workers.filter(a => a.phase === 'running').length;
    const end = cur.slots.get('run');
    const lead = cur.slots.get('lead');
    const finished = cur.slots.get('check')?.phase === 'passed' ? 'Work complete' : 'Changes untested';
    const heading = end ? {finished,incomplete:'Needs review',failed:'Run failed',stopped:'Stopped'}[end.phase] :
      count ? count + ' running' : checking ? 'Testing changes' : lead?.phase === 'planning' ? 'Planning' : 'Combining changes';
    const y = pane.scrollTop;
    pane.replaceChildren(el('div', {class:'run-heading', 'aria-live':'polite'}, el('h2',{text:heading}),
      el('p',{text:'Lead · ' + modelName(lead?.model || lead?.agent)})),
      ...slots.filter(a => a.slot === 'check').map(card),
      ...slots.filter(a => !['check','run'].includes(a.slot) && (a.slot !== 'lead' || !workers.length)).map(card), specialists);
    pane.scrollTop = y;
  }
  return {init, reset, prepare, message, receive, draw};
})();
