/* Local software factory. Model output, commands and patches are text nodes. */
(() => {
  const modal = $('factory'), body = $('fx-body'), history = $('fx-history');
  const request = (action, data = {}) => api('factory', {action, ...data});
  const node = (cls, ...kids) => el('div', {class: 'fx-' + cls}, ...kids);
  const small = text => el('small', {text});
  const button = (text, onclick, cls = '') => el('button', {type:'button', text, onclick, class:'btn ' + cls});
  const title = text => el('h3', {text});
  const field = (name, ...kids) => el('label', {}, el('span', {text:name}), ...kids);
  const line = (...kids) => node('line', ...kids);
  const error = e => { $('fx-error').textContent = e?.message || e || ''; };
  const live = r => ['building','preparing','verifying','applying'].includes(r.state);
  const states = {preparing:'Preparing', building:'Building', verifying:'Verifying', review:'Ready for review',
    applied:'Applied', applying:'Applying', failed:'Blocked', stopped:'Stopped', interrupted:'Interrupted',
    running:'Working', waiting:'Queued', finished:'Finished'};
  const chip = state => el('span', {class:'fx-state ' + state, text:states[state]});
  const elapsed = n => Math.floor(n / 60) + 'm ' + (Math.floor(n) % 60) + 's';
  const total = usage => (usage.input + usage.output).toLocaleString() + ' tokens';
  const modes = {auto:'Automatic', review:'Review first', off:'Off'};
  let timer, epoch = 0, selected = '', draft, latest = [], inspector;
  const native = () => S.agents.find(a => a.name === 'native');
  const modelLabel = name => native()?.models.find(m => m.name === name)?.label || name;

  function steps(r) {
    const index = !r ? 0 : r.state === 'applied' ? 4 : r.state === 'review' ? 3 :
      r.report || r.state === 'verifying' ? 2 : 1;
    $('fx-trail').replaceChildren(...['Plan', 'Build', 'Verify', 'Review', 'Apply'].map((name, i) =>
      el('span', {class: i === index ? 'now' : i < index ? 'done' : ''},
        el('i', {text:i < index || index === 4 ? '✓' : String(i+1)}), name)));
  }

  function drawHistory() {
    history.replaceChildren(node('cap', 'Recent builds'), ...latest.map(r =>
      button('', () => openRun(r.id), r.id === selected ? 'selected' : '')));
    latest.forEach((r, i) => {
      const b = history.children[i + 1];
      b.title = r.cwd + ' · ' + r.goal;
      const path = r.cwd.split(/[\\/]/).filter(Boolean);
      const folder = path.at(-1) === 'repo' ? path.at(-2) || 'repo' : path.at(-1);
      b.append(node('project',folder),node('summary', r.goal), line(chip(r.state), small(new Date(r.updated*1000)
        .toLocaleDateString(undefined, {month:'short', day:'numeric'}))));
    });
    if (!latest.length) history.append(small('Builds you start here stay on this computer.'));
  }

  function reset(id = '') {
    clearTimeout(timer);
    selected = id;
    epoch++;
    error('');
    drawHistory();
    modal.querySelector('.fx-scroll').scrollTop = 0;
    return epoch;
  }

  function rules(info) {
    const items = info.checks || [];
    return node('rules', line(title(info.id ? 'Active at start' : 'Project checks'), el('b', {text:String(items.length)})),
      ...items.map(c => node('rule', el('strong', {text:c.title}), small(c.scope))),
      !items.length && small(info.mode === 'off' ? 'Learning is disabled for this build.' :
        info.id ? 'This build started without saved rules.' : 'Kaos can learn its first check from this build.'));
  }

  function edit(initial) {
    const ticket = reset();
    steps();
    const models = native()?.models || [];
    const fallback = S.prefs.model || native()?.order?.[0] || models[0]?.name;
    const plan = initial || draft || {cwd:cur?.info?.cwd || $('cwd').value, goal:$('first').value,
      workers:[{task:'', model:fallback}]};
    const cwd = el('input', {value:plan.cwd, placeholder:'Choose a local project', required:true, spellcheck:false});
    const goal = el('textarea', {rows:2, maxlength:4000, placeholder:'What should work when this build is done?', required:true}, plan.goal);
    const command = el('input', {value:plan.verify || '', maxlength:300, required:true,
      placeholder:'e.g. npm test', spellcheck:false});
    const assignments = node('assignments');
    const memory = node('memory');
    const planning = node('hint');
    const fields = [];
    const read = () => ({cwd:cwd.value.trim(), goal:goal.value.trim(), verify:command.value.trim(),
      workers:fields.map(({task,model}) => ({task:task.value.trim(),model:model.value}))});
    const remember = () => { draft = read(); approval.checked = false; };
    const choose = button('Browse', async () => {
      try {
        const result = await api('pick-folder', {});
        if (result.path) { cwd.value = result.path; command.value = ''; remember(); inspect(); }
      } catch { cwd.focus(); error('Type or paste the project path.'); }
    });
    const approval = el('input', {type:'checkbox', required:true});
    const add = button('＋ Add worker', () => { append({}); remember(); fields.at(-1).task.focus(); });
    function renumber() {
      fields.forEach((f,i) => {
        f.number.textContent = (i+1).toString().padStart(2,'0');
        f.model.setAttribute('aria-label','Worker ' + (i+1) + ' model');
        f.task.setAttribute('aria-label','Worker ' + (i+1) + ' assignment');
        f.remove.hidden = fields.length === 1;
      });
      add.disabled = fields.length === 4;
    }
    function append(w) {
      const model = el('select', {required:true}, models.map(m =>
        el('option', {value:m.name, text:m.label, selected:m.name === (w.model || fallback)})));
      const task = el('textarea', {rows:2, maxlength:3000, placeholder:'Describe this worker’s change and the files it owns.'}, w.task || '');
      const number = node('number');
      const remove = button('×', () => {
        row.remove(); fields.splice(fields.indexOf(f),1); renumber(); remember();
      }, 'fx-remove');
      remove.setAttribute('aria-label','Remove assignment');
      const f = {number, model, task, remove};
      const row = node('assignment', line(number, model, remove), task);
      fields.push(f); assignments.append(row); renumber();
    }
    plan.workers.forEach(append);
    async function inspect() {
      const path = cwd.value.trim();
      if (!path) { memory.replaceChildren(small('Choose a folder to load its active checks.')); return; }
      const id = ++inspector;
      try {
        const data = await request('inspect', {cwd:path});
        if (id !== inspector || path !== cwd.value.trim()) return;
        memory.replaceChildren(rules({...data, mode:S.prefs.learning}));
        if (!command.value && data.verify) { command.value = data.verify; approval.checked = false; }
      } catch (e) { memory.replaceChildren(small(e.message)); }
    }
    inspector = 0;
    cwd.addEventListener('change', () => { command.value = ''; inspect(); });
    const suggest = button('Suggest plan', async () => {
      if (!cwd.reportValidity() || !goal.reportValidity()) return;
      const snapshot = JSON.stringify(read());
      suggest.disabled = true;
      planning.textContent = 'Reading the project with ' + modelLabel(fields[0].model.value) + '…';
      try {
        const data = await request('plan', {cwd:cwd.value.trim(),goal:goal.value,model:fields[0].model.value});
        if (epoch !== ticket) return;
        if (snapshot !== JSON.stringify(read())) throw Error('Your plan changed. Request a new suggestion.');
        fields.length = 0; assignments.replaceChildren(); data.assignments.forEach(append); remember();
        planning.textContent = 'Review the suggested assignments. Planning used ' + total(data.usage) + '.';
      } catch(e) { planning.textContent = e.message; }
      finally { suggest.disabled = false; }
    });
    suggest.title = 'Ask the first model for a read-only plan. Planning uses a separate conversation budget.';
    const start = el('button', {type:'submit', class:'btn primary',text:'Start build →'});
    const disabled = !models.length ? 'Connect a Kaos model in Settings.' : S.sandbox === 'none' ?
      'Builds require sandbox-exec on macOS or bubblewrap on Linux.' :
      !['auto','ask'].includes(S.prefs.mode) ? 'Choose Ask before edits or Allow everything in Settings.' : '';
    start.disabled = !!disabled;
    suggest.disabled = !models.length || S.sandbox === 'none';
    const form = el('form', {class:'fx-grid', oninput:e => { if (e.target !== approval) remember(); }},
      node('work', field('Project folder', line(cwd, choose)), field('Build goal',goal),
        line(title('Assignments'),suggest,add), planning,
        small('Workers run in parallel. Give each one different files. A single worker can use the goal as its assignment.'),
        assignments),
      node('aside', node('box', title('Verification'), field('Test command',command),
        small('Kaos tests the combined changes in a fresh copy with no network access.'),
        line(title('Learning'), node('tag', modes[S.prefs.learning])), memory,
        small('A new regression test must fail twice on the original code and pass twice on the combined change.')),
      node('box', line(title('Run limits'), small('30 steps per worker')), S.prefs.budget && small('Shared budget · ' + S.prefs.budget),
        el('label',{class:'fx-consent'},approval,'Allow automatic edits and shell commands in temporary copies of this trusted project.'),
        start, small(disabled || 'You review the patch before Kaos changes your files.'))));
    form.onsubmit = async e => {
      e.preventDefault();
      const data = read();
      if (data.workers.length === 1 && !data.workers[0].task) data.workers[0].task = data.goal;
      if (data.workers.some(w => !w.task)) return error('Fill in each assignment or remove unused workers.');
      start.disabled = true;
      try {
        const {workers, ...spec} = data;
        const r = await request('start', {...spec, assignments:workers, approved:approval.checked});
        draft = null;
        if (epoch === ticket) openRun(r.id, r);
      } catch(e) { error(e); start.disabled = false; }
    };
    body.replaceChildren(node('intro', node('cap','Local workspace'),el('h2',{text:'New build'})), form);
    inspect();
  }

  function details(label, content, open=false) {
    return el('details', {open}, el('summary',{text:label}),content);
  }
  function view(r) {
    steps(r);
    const w = r.workers, count = r.files.length;
    const verified = ['review','applied'].includes(r.state);
    const learnedBy = one => r.candidates.filter(c => one.files.includes(c.proof.path));
    const unproven = w.filter(one => !learnedBy(one).length);
    const warning = verified && r.mode !== 'off' && unproven.length ?
      node('warning', el('strong',{text:'Test coverage and learning'}),
        'The suite passed. ' + (unproven.length === 1 ? 'One assignment produced' :
          unproven.length + ' assignments produced') + ' no new reusable check. Review the evidence before relying on future detection.') : null;
    const violations = w.reduce((n, one) => n + one.hits,0);
    const repaired = w.reduce((n, one) => n + (one.repaired || 0),0);
    const flow = node('flow',
      node('flowcard',node('cap',w.length > 1 ? '01 · Parallel work' : '01 · Worker'),el('b',{text:w.filter(one=>one.state==='finished').length+' of '+ w.length+' finished'})),
      node('flowcard',node('cap','02 · Repairs'),el('b',{text:violations ? repaired + ' of ' + violations + ' fixed' :
        r.mode==='off' ? 'Learning off' : live(r) ? 'Checking edits' : 'No violations'})),
      node('flowcard',node('cap','03 · Test suite'),el('b',{text:r.exit == null ? 'Waiting' : r.exit===0 ? 'Passed' : 'Failed'})),
      node('flowcard',node('cap','04 · Learning'),el('b',{text:r.learned ? plural(r.learned.length, 'check') + ' saved' :
        live(r) ? 'Evaluating' : plural(r.candidates.length,'new check')})));
    flow.classList.toggle('active',live(r));
    const reviewing = r.state === 'review';
    const primary = reviewing ? button('Apply ' + plural(count,'file'), async e => {
      e.target.disabled = true;
      try { openRun(r.id, await request('apply', {id:r.id,approved:true})); }
      catch (err) { error(err); e.target.disabled = false; }
    },'primary') : live(r) ? button('Stop build', async e => {
      e.target.disabled = true;
      try { await request('stop',{id:r.id}); } catch (err) { error(err); }
    },'fx-stop') : button('Edit and rerun', () => edit(r),'primary');
    primary.classList.add('fx-action');
    if (reviewing) primary.title = 'Write this patch to the project and save eligible checks';
    const patch = node('diff');
    const workers = w.map((one,i) => {
      const status = one.error || (one.state === 'running' ? one.activity || 'Reading project' : '');
      return node('unit',
        line(node('number',String(i+1).padStart(2,'0')),el('strong',{text:modelLabel(one.actual || one.model)}),chip(one.state)),
        node('task',one.task), status && small(status),
        one.files.length > 0 && node('files', one.files.map(file=>r.patch ?
          button(file, () => {
            const match = Array.from(patch.children).find(child => child.className === 'hunk' &&
              child.textContent.startsWith('diff --git ') && child.textContent.endsWith(' b/' + file));
            patch.closest('details').open = true;
            (match || patch).scrollIntoView({block:'start'});
          }, 'fx-file') : el('code',{text:file}))),
        one.usage?.calls > 0 && small(plural(one.usage.calls,'model call') + ' · ' + total(one.usage)),
        one.checked > 0 && small(plural(one.checked,'check execution') + ' · ' + plural(one.hits,'violation')),
        verified && r.mode !== 'off' && !learnedBy(one).length && node('amber','No new check proven'),
        ...one.notes.map(note=>small(note)),
        one.repaired > 0 && node('green',plural(one.repaired,'violation') + ' fixed on retry'),
        one.impact != null && small(one.impact > 0 ? 'Independent tests failed before repair and passed afterward.' :
          one.impact < 0 ? 'The repair broke an independent test.' : 'Independent tests showed no change.'),
        one.reply && details('Worker summary', node('reply',one.reply)));
    });
    if (r.patch) {
      for (const text of r.patch.split('\n')) {
        patch.append(el('div',{text, class:text.startsWith('+')?'plusline':text.startsWith('-')?'minusline':
          text.startsWith('diff ') || text.startsWith('@@') ? 'hunk':''}));
      }
    }
    const passed = r.exit === 0 && !r.report?.problems.length;
    const learned = node('box',line(title('Learning'),node('tag',modes[r.mode])),
      rules(r), ...r.candidates.map(c => {
        const saved = r.learned?.find(l=>l.file === c.proof.path && l.title === c.title);
        return node('proof', node('cap',saved ? (saved.status==='active' ? 'Active' : 'Pending approval') : 'Proposed'),
          el('strong',{text:c.title}),small(c.proof.path), c.proof.before_failures ?
            line(node('red','2 failed before'),node('green','2 passed after')) :
            small('Violation found before the edit and absent afterward.'));
      }), !r.candidates.length && r.mode !== 'off' && small(live(r) ?
        'New checks require evidence from the combined changes.' : 'No new check qualified.'),
      r.candidates.length > 0 && reviewing && small(r.mode === 'review' ?
        'Applying sends these checks to Learning for approval.' : 'Applying saves these checks and the test command for future builds.'));
    const expanded = [...body.querySelectorAll('details')].map(d=>d.open);
    body.replaceChildren(node('intro', line(chip(r.state),small(r.cwd), primary),el('h2',{text:r.goal}),
      line(small(elapsed((r.finished || Date.now()/1000) - r.started)), small(plural(r.usage.calls,'model call')),
        small(total(r.usage)), r.usage.usd != null && small('$' + r.usage.usd.toFixed(4)))),
      flow, ...(warning ? [warning] : []), node('grid',node('work',r.error && node('block',r.error), title('Workers'), ...workers,
        r.patch && details('Combined patch · ' + plural(count,'file'),patch,!live(r))),
      node('aside',node('box',line(title('Verification'),r.report && node(passed?'green':'red',passed?'Passed':'Failed')),
        el('code',{text:r.verify}), !r.report ? small(live(r)?'Waiting for the combined patch.':'Verification did not complete.') :
          small((r.report.checked ? plural(r.report.checked,'saved check') + ' run · ' : '')+'exit ' + r.exit),
        ...(r.report?.problems || []).map(p=>node('red',p)),
        r.report?.recovered?.length > 0 && small('Recovered from local proof · ' + r.report.recovered.join(', ')),
        r.output && details('Test output',el('pre',{text:r.output}), !passed)),
        learned, node('box', small(reviewing?'Review the combined diff. Apply writes the patch to your project.':
          live(r)?'You can leave this view while the build runs.': r.state==='applied'?'Files updated locally. No commits created.':'Project files unchanged.'),
          reviewing && button('Edit plan',()=>edit(r))))));
    if (live(r)) body.querySelectorAll('details').forEach((d,i)=>{d.open=!!expanded[i];});
  }
  async function openRun(id, first) {
    const ticket = reset(id);
    async function poll(initial) {
      try {
        const r = initial || await request('get',{id});
        if (epoch !== ticket || !modal.open) return;
        const slot = latest.findIndex(x=>x.id===id);
        if (slot < 0) latest.unshift(r); else latest[slot] = r;
        drawHistory(); view(r);
        if (live(r)) timer = setTimeout(poll,1250);
      } catch(e) { error(e); }
    }
    await poll(first);
  }
  async function show() {
    if (!S) return;
    modal.showModal();
    const requested = new URLSearchParams(location.hash.slice(1)).get('run');
    try {
      latest = (await request('history')).runs;
      const after = latest.find(live) || latest.find(r=>r.id === (selected || requested)) || (!draft && latest.find(r=>r.state==='review'));
      if (after) openRun(after.id); else edit();
    } catch(e) { error(e); }
  }
  for (const id of ['factory-head','factory-home','factory-side']) $(id).onclick = show;
  $('fx-new').onclick = () => {draft = null; edit();};
  $('fx-close').onclick = () => modal.close();
  modal.onclose = () => {epoch++;clearTimeout(timer);};
})();
