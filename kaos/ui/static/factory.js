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
  const live = r => ['building','preparing','verifying','applying','publishing'].includes(r.state);
  const states = {publishing:'Publishing draft',paused:'Paused', preparing:'Preparing', building:'Building', verifying:'Verifying', review:'Ready for review',
    applied:'Applied', applying:'Applying', failed:'Blocked', stopped:'Stopped', interrupted:'Interrupted',
    blocked:'Blocked', retrying:'Reassigned', running:'Working', waiting:'Queued', finished:'Finished'};
  const chip = state => el('span', {class:'fx-state ' + state, text:states[state]});
  const elapsed = n => Math.floor(n / 60) + 'm ' + (Math.floor(n) % 60) + 's';
  const total = usage => (usage.input + usage.output).toLocaleString() + ' tokens';
  const modes = {auto:'Automatic', review:'Review first', off:'Off'};
  let previewTimer, previewOnReview = '';
  let planningId = '', preserved = false;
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

  // Resolve the folder at click time. Simple can switch folders without a rebuild.
  const defaultFolder = () => cur?.info?.cwd || $('cwd').value.trim();
  let evolutionFolder = defaultFolder, watchEvolution;
  // Show the saved project policy before approval without loading full evidence.
  function projectPolicy(path, simple=false) {
    const label=small('');
    label.className='evo-policy';
    label.hidden=true;
    const {signal}=watchEvolution;
    let last, sequence=0;
    async function refresh(force=false){
      const cwd=path();
      if(signal.aborted||(!force&&last===cwd))return;
      const current=++sequence;
      label.hidden=true;
      last=cwd;
      if(!cwd)return;
      try {
        const policy=await request('evolution_policy',{cwd});
        if(signal.aborted||current!==sequence||cwd!==path()||!policy.configured)return;
        const name={off:'Off',evaluate:'Evaluate',review:'Review',auto:'Automatic'}[policy.mode];
        const remaining=Math.max(0,policy.limit-policy.used);
        label.textContent=(simple?'Specialist evolution':'Project limit')+' · '+name+
          (policy.mode==='off'?'':S.prefs.learning==='off'?' · Paused while learning is off':
          ' · '+remaining+' of '+policy.limit+' evaluations left today');
        label.hidden=false;
      } catch {/* An empty or incomplete path is validated when the user submits. */}
    }
    window.addEventListener('kaos-evolution-change',()=>refresh(true),{signal});
    refresh();
    return {label,refresh};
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
    history.prepend(button('◷  Build queue', showQueue, 'fx-queue-open'),
      button('Specialist evolution',()=>specialistEvolution.open(evolutionFolder()),'fx-evolution-open'));
  }

  function teamReport(panel, team, folder) {
    panel.replaceChildren();
    if(!team) return;
    const {jobs, budget, spent, held=0, reserved, available, pending, revision, passed}=team;
    const stat=(number,label)=>node('team-metric',el('strong',{text:number.toLocaleString()}),small(label));
    const waiting=(jobs.queued||0), active=(jobs.running||0)+(jobs.leased||0);
    const ready=jobs.approved||0, uncertain=jobs.uncertain||0;
    const bar=node('team-meter');
    for(const [kind,count] of [['spent',spent],['held',held],['reserved',reserved],['free',available]]) {
      if(!count)continue;
      const part=node('team-'+kind);
      part.style.flexGrow=String(count);
      bar.append(part);
    }
    bar.setAttribute('aria-hidden','true');
    const group=node('team-card',
      line(node('cap','Team runners · Local host'),small('Checks v'+revision)),
      title(folder.split(/[\\/]/).filter(Boolean).at(-1)||folder),
      node('team-stats',stat(waiting,'Awaiting approval'),stat(ready,'Ready to start'),
        stat(active,'In progress'),stat(passed,'Passed review checks')),
      line(el('strong',{text:available.toLocaleString()+' calls available'}),small(budget.toLocaleString()+' total')),
      bar,line(small(spent.toLocaleString()+' used'),held>0&&small(held.toLocaleString()+' held'),small(reserved.toLocaleString()+' reserved')),
      pending>0&&node('hint',pending===1?'One check update needs review.':pending+' check updates need review.'),
      uncertain>0&&node('team-alert',title('Confirm runner usage'),
        small(uncertain+' interrupted. Kaos holds the full call allowance until an administrator checks the receipt.')));
    panel.append(group);
  }

  async function showQueue() {
    const folder=evolutionFolder();
    const team=node('stack');
    const ticket = reset();
    const list = node('stack');
    const filter = el('input',{placeholder:'Project, goal or issue', 'aria-label':'Filter schedules'});
    const owners = el('select',{'aria-label':'Runner'},...['All runners','Desktop','CLI'].map(text=>el('option',{text})));
    const summary = small('Loading schedules…');
    body.replaceChildren(node('intro',node('cap','Software factory'),el('h2',{text:'Build queue'})),
      team,line(filter,owners,button('New build',()=>newBuild())),summary,list);
    const source = j => j.issue_key ? (j.tracker==='linear'?'Linear ':'GitHub #')+j.issue_key : '';
    let jobs=[];
    function render(){
      const visible=jobs.filter(j=>(!owners.selectedIndex||j.owner===owners.value.toLowerCase())
        && (j.goal+' '+j.cwd+' '+source(j)).toLowerCase().includes(filter.value.toLowerCase()));
      summary.textContent=jobs.length ? visible.length+' of '+jobs.length+' schedules · Times are local. Every patch waits for review.' :
        'No schedules yet. Choose Schedule in a new build to run it later.';
      list.replaceChildren(...visible.map(j=>{
        const controls=line();
        if(['waiting','paused'].includes(j.state)){
          for(const change of [j.state==='paused'?'resume':'pause','cancel']){
            controls.append(button(change==='cancel'?'Cancel schedule':change==='resume'?'Resume':'Pause', async()=>{
              if(change==='cancel'&&!confirm('Cancel future runs of this plan?'))return;
              try { await request('schedule_change',{id:j.id,change,approved:true});await refresh(); }
              catch(e){ error(e); }
            }));
          }
        }
        for(const [i,id] of j.runs.entries())controls.append(button('Build '+(i+1),()=>openRun(id)));
        const active=['waiting','paused','running'].includes(j.state);
        return node('box',line(node('tag',j.state),j.issue_key && node('tag',source(j)),small(j.owner==='cli'?'CLI runner':'Desktop'),small(j.mode)),
          title(j.goal),small(j.cwd),
          active && small(new Date(j.due*1000).toLocaleString()+' · '+j.remaining+' remaining'+(j.interval?' · every '+j.interval+' min':'')+(j.ceiling?' · '+j.ceiling:'')),
          j.error && node('hint',j.error),controls);
      }));
    }
    filter.oninput=render; owners.onchange=render;
    async function refresh(){
      clearTimeout(timer);
      try {
        const [data,view]=await Promise.all([request('queue'),folder
          ?request('team_status',{cwd:folder}).catch(()=>({unavailable:true})) :{}]);
        if(ticket!==epoch)return;
        jobs=data.jobs;render();
        teamReport(team,view.team,folder);
        if(view.messaging?.length) {
          const providers={slack:'Slack',whatsapp:'WhatsApp',discord:'Discord',telegram:'Telegram'};
          const clock=epoch=>new Date(epoch*1000).toLocaleTimeString([], {hour:'numeric',minute:'2-digit',second:'2-digit'});
          team.append(node('team-card',
            line(node('cap','Messaging'),small('Local pilot')),
            node('channel-list',...view.messaging.map(row=>node('channel',
              line(el('strong',{text:providers[row.provider]||'Custom adapter'}),
                small(row.links===1?'1 link':row.links+' links')),
              small(row.waiting?row.waiting+' waiting · First expires at '+clock(row.earliest):'No messages waiting'),
              ...(row.replies?[small('Replies · '+Object.entries(row.replies)
                .map(([state,count])=>count+' '+state).join(' · '))]:[]),
              ...(row.replies?.uncertain?[small('Delivery unknown. Ask for a fresh status.')]:[]),
              small('Link expires at '+clock(row.expires))))),
            small('Simulated delivery. No live messages are sent.')));
        }
        if(view.unavailable)team.append(small('Team status unavailable. Local schedules are still shown.'));
      } catch(e) {if(ticket===epoch)error(e);}
      if(ticket===epoch)timer=setTimeout(refresh,5000);
    }
    await refresh();
  }

  function reset(id = '') {
    clearTimeout(timer); clearTimeout(previewTimer);
    if(id!==previewOnReview)previewOnReview='';
    selected = id;
    evolutionFolder = defaultFolder;
    watchEvolution?.abort();
    watchEvolution = new AbortController();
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

  function demandPlot(item) {
    const series = item.series || item.profile?.map((v,i)=>[i,v]);
    if(!series) return null;
    const plot=el('canvas',{width:1120,height:290,role:'img',
      'aria-label':item.profile?'Median training demand by hour':'Observed and forecast demand across the first paired hours'});
    const ctx=plot.getContext('2d'),colors=['#a98aff','#f4bb72','#6de0cc'];
    const top=Math.ceil(Math.max(...series.flatMap(r=>r.slice(1))))||1;
    const keys=item.profile?['Median kW']:['Observed','Last week','Candidate'].slice(0,series[0].length-1);
    ctx.font='21px system-ui';
    for (let i=0;i<=4;i++) {
      const y=18+57*i;
      ctx.fillStyle='#393343';ctx.fillRect(72,y,1040,1);
      ctx.fillStyle='#bcb6cf';ctx.fillText((top*(1-i/4)).toFixed(1),0,y+7);
    }
    keys.forEach((k,j)=>{
      ctx.strokeStyle=colors[j];ctx.lineWidth=j===0?4:3;ctx.lineJoin='round';ctx.beginPath();
      series.forEach((row,i)=>{
        const x=72+i*1038/Math.max(1,series.length-1);
        const y=246-row[j+1]*228/top;
        if(i===0 || row[0]!==series[i-1][0]+1) ctx.moveTo(x,y); else ctx.lineTo(x,y);
        if(i%(item.profile?4:12)===0)ctx.fillText(item.profile?i+'h':'#'+(i+1),x,282);
      });
      ctx.stroke();
    });
    return node('chart',line(...keys.map((k,i)=>el('span',{style:'color:'+colors[i],text:'●  '+k}))),
      plot,small(item.profile?'Training hours · kW':'kW · First '+series.length+' paired hours in time order'));
  }

  async function demand(cwd='',source='sample',id='') {
    const ticket=reset(), current=()=>ticket===epoch;
    let run,plan,busy=false,auto=false,focus=-1;
    const trail=$('fx-trail');
    trail.replaceChildren(node('cap','Data Science  /  Local preview'));
    const action=async (job)=>{
      if(busy)return;
      busy=true;error('');
      try{await job();}catch(e){if(current())error(e);auto=false;}
      finally{busy=false;}
    };
    const recent=node('stack');
    const loadHistory=async()=>{
      const list=(await request('demand_history')).runs;
      if(!current())return;
      recent.replaceChildren(...list.map(x=>button((x.source==='sample'?'UCI':x.source==='peak'?'July':'Project')+' · '+
        new Date(x.updated*1000).toLocaleTimeString()+' · '+(x.state==='running'?'Resume':x.state),
        ()=>demand('','sample',x.id),x.id===run?.id?'selected':'')));
      if(list.length&&!recent.isConnected)history.append(node('cap','Forecasts'),recent);
      return list;
    };
    async function advance(stop=false){
      await action(async()=>{
        if(!run)run=await request('demand_start',{source,cwd,lock:plan.lock,approved:true});
        if(!current())return;
        run=await request(stop?'demand_stop':'demand_step',{id:run.id,index:run.steps.length});
        if(!current())return;
        focus=run.steps.length-1;
        if(run.state!=='running')auto=false;
        draw();
        if(run.steps.length===1||run.state!=='running')await loadHistory();
      });
      if(auto&&current())timer=setTimeout(()=>advance(),650);
    }
    function draw(){
      const steps=run?.steps||[],n=steps.length,active=run?.state==='running',done=run?.state==='review';
      const pick=run||plan;
      const controls=line();
      if(!run){
        controls.append(button('Step through',()=>advance()),button('Run forecast',()=>{auto=true;advance();},'primary'));
      } else if(active){
        controls.append(button('Stop',()=>{auto=false;clearTimeout(timer);advance(true);}),
          auto?button('Pause',()=>{auto=false;clearTimeout(timer);draw();}):
          button('Run remaining',()=>{auto=true;advance();}),
          !auto?button('Next stage →',()=>advance(),'primary'):small('Running…'));
      } else controls.append(button('New forecast',()=>demand(cwd,source)));
      if((!run||!active)&&source!=='project')controls.prepend(button(
        source==='peak'?'Main example':'Try July data',()=>demand('',source==='peak'?'sample':'peak')));
      const selected=focus>=0?steps[focus]:null;
      const list=node('dslist',...pick.stages.map(([name,desc],i)=>{
        const b=button('',()=>{focus=i;draw();},'dsstep'+(focus===i?' active':''));
        const passed=steps[i]&&steps[i].passed!==false;
        b.disabled=!steps[i];b.title=desc;
        b.append(el('b',{text:passed?'✓':steps[i]?'×':String(i+1).padStart(2,'0')}),
          el('span',{text:name}));
        if(passed)b.classList.add('passed');
        return b;
      }));
      const test=steps[5];
      const overview=test&&node('dsmetrics',...[['Last week',test.baseline],['Candidate',test.candidate]].map(([label,x])=>
        node('metric',small(label+' · MAE'),el('strong',{text:x.toFixed(3)+' kW'}))),
        node('metric',small('Holdout'),el('strong',{text:test.passed?'Passed':'Blocked',style:test.passed?'':'color:#ffb486'})));
      const panel=node('box');
      if(selected){
        panel.append(node('cap','Stage '+(focus+1)+' / '+pick.stages[focus][0]),title(selected.summary));
        const plot=demandPlot(selected)||((focus>=6)&&demandPlot(test));
        if(plot)panel.append(plot);
        for(const [key,value] of Object.entries(selected.facts)){
          panel.append(node('dsfact',small(key),el('span',{text:String(value)})));
        }
      }else{
        panel.append(node('cap','Review the plan'),title('Forecast 24 hourly readings at midnight.'),
          small('Kaos trains three statistical models locally. The winner must beat last week’s forecast on average without increasing error from 5 to 10 pm.'),
          ...pick.stages.map(([name,desc])=>node('dsdesc',el('b',{text:name}),small(desc))),
          small('Run forecast approves all eight stages. Step through lets you inspect each result. No deployment or paid model calls.'));
      }
      body.replaceChildren(...[node('intro',line(node('cap','Factory  /  Data Science'),small('demand/1  ·  CPU only')),
        el('h2',{text:'Day-ahead electricity demand'}),
        line(small((pick.source==='sample'?'UCI · Household power':pick.source==='peak'?'UCI · July 2010':'Project · demand.csv')+'  /  '+n+' of 8 stages'+
          (done?'  /  Ready for review':'')),controls)),
        run?.error&&run.error!==selected?.summary&&node('box',title(run.error)),overview,
        node('dsgrid',list,panel),
        !auto&&line(button('Build with specialists',()=>edit(null,'',true)),
          small('Open a draft to write forecast code in your project. Review four assignments and choose models.')),
        line(small('Input SHA-256 · '+pick.sha256.slice(0,14)+'…'),small('Local only · No files changed in your project')),
        pick.source!=='project'&&small('Georges Hebrail & Alice Berard · UCI 235 · CC BY 4.0 · Hourly means, recorded clock.'),
        run&&details('Run details',el('pre',{text:JSON.stringify(run,null,2)}))].filter(Boolean));
    }
    body.replaceChildren(node('cap','Checking the data…'));
    await action(async()=>{
      const saved=await loadHistory();
      if(!current())return;
      if(!id){
        const active=saved.find(x=>x.state==='running');
        if(active){
          const pending=await request('demand_show',{id:active.id});
          if(pending.state==='running')id=active.id;
        }
      }
      if(id){
        run=await request('demand_show',{id});focus=run.state==='review'?5:run.steps.length-1;
        source=run.source;cwd=run.cwd;
      }else plan=await request('demand_plan',{source,cwd});
      if(current())draw();
    });
  }

  let simpleMode=true;
  function modeSwitch(simple,onSwitch){
    const control=label=>{
      const active=(label==='Simple')===simple;
      const b=button(label,()=>{if(!active&&!planningId)onSwitch();});
      b.setAttribute('aria-pressed',String(active));
      return b;
    };
    return node('modes',control('Simple'),control('Advanced'));
  }
  function newBuild(){
    if(!simpleMode||draft)return edit();
    simpleBuild(cur?.info?.cwd||$('cwd').value,$('first').value);
  }
  function modulePlan(item,compact=false) {
    const spec=item.module;
    const stages=spec.stages.map((s,i)=>node('module-stage',
      line(node('cap',String(i+1).padStart(2,'0')),small(s.after.length?'After '+s.after.join(' + '):'Starts first')),
      el('strong',{text:s.title}),s.output&&small(s.output),
      !compact&&s.proof&&small(s.proof)));
    const view=node('module',line(title(item.name),node('tag',spec.version)),
      node('module-grid',...stages));
    if(compact&&spec.stages.some(s=>s.proof)){
      view.append(details('What to verify',node('stack',...spec.stages.filter(s=>s.proof).map(s=>node('rule',el('strong',{text:s.title}),small(s.proof))))));
    }else view.append(small('Review these checks against the project’s independent acceptance test. Module '+spec.digest.slice(0,12)));
    return view;
  }

  // HTML maxlength truncates pasted requirements and counts many emoji twice.
  // Keep the entire draft, and count code points like Factory.plan on the host.
  const requestLimit=4000;
  const requestLength=value=>value.length<3600?value.length:Array.from(value).length;
  const goalTask=goal=>requestLength(goal)>3000?'Implement the full project goal above.':goal;
  function requestRoom(input){
    const hint=node('hint');
    hint.id='fx-request-room';
    hint.setAttribute('role','status');
    input.setAttribute('aria-describedby',hint.id);
    function update(){
      const length=requestLength(input.value),over=length-requestLimit;
      const issue=over>0?'Remove '+over.toLocaleString('en-US')+' character'+(over===1?'':'s')+' to continue.':'';
      input.setCustomValidity(issue);
      input.setAttribute('aria-invalid',String(!!issue));
      hint.classList.toggle('fx-block',!!issue);
      hint.textContent=issue||(length>=3600?length.toLocaleString('en-US')+' of 4,000 characters':'');
    }
    input.addEventListener('input',update);
    update();
    return hint;
  }

  function environmentPanel(read,ticket,selectable=false,initial='auto'){
    const choice=el('select',{'aria-label':'Preview target'},...Object.entries({
      auto:'Choose from the request and project',static:'Static browser page',node:'Node server',
      'python-web':'Python server',python:'Model playground',ios:'iPhone Simulator',android:'Android Emulator',manual:'Manual launch'
    }).map(([value,text])=>el('option',{value,text,selected:value===initial})));
    const list=node('changes');
    const card=node('route',line(title('Run plan'),button('Check again',()=>refresh(0))),selectable&&choice,list);
    let check,seq=0;
    function refresh(delay=320){
      clearTimeout(check);
      const i=++seq;
      const {goal,cwd}=read();
      card.hidden=!goal.trim()||requestLength(goal)>requestLimit;card.style.display=card.hidden?'none':'';
      if(card.hidden)return;
      list.replaceChildren(small('Checking local tools and project files…'));
      check=setTimeout(async()=>{
        try{
          const result=await request('preview_plan',{goal,cwd,target:choice.value});
          if(epoch!==ticket||i!==seq)return;
          list.replaceChildren(small(result.reason),...result.targets.map(t=>node('change',
            line(el('strong',{text:t.label}),node(t.missing.length?'tag':'green',t.missing.length?'Setup needed':'Planned')),
            small(t.check),...t.missing.map(m=>node('skip',m)))),
            ...(!selectable?[node('proof',node('cap','Verification'),...result.checks.map(check=>small(check)))]:[]),
            ...(!result.ready?[small('Check again after setup, or turn off the preview to build without launching. Kaos won’t install tools.')]:[]));
        }catch(e){if(i===seq)list.replaceChildren(small(e.message));}
      },delay);
    }
    choice.onchange=()=>refresh(0);
    refresh();
    return {card,choice,refresh};
  }

  function previewOption(enabled) {
    return el('label',{class:'fx-consent'},el('input',{type:'checkbox',checked:enabled}),
      'Preview supported projects after verification. Run local apps and models, or compile and launch a disposable simulator. Node previews may download verified ws from npm.');
  }

  function retryOption(){
    const control=el('input',{type:'checkbox'});
    const label=el('label',{class:'fx-consent'},control,
      'Retry once if a separate acceptance test fails and Kaos can identify a worker. Rebuild dependent work within the same budget. Workers under evaluation need a new review instead.');
    return {control,label};
  }
  function simpleBuild(path='',text=''){
    const ticket=reset();
    steps();
    simpleMode=true;
    evolutionFolder=()=>path;
    const models=native()?.models||[];
    const model=models.find(m=>m.name===S.prefs.model)||native()?.order?.map(name=>models.find(m=>m.name===name)).find(Boolean)||models[0];
    const disabled=!model?'Connect a model in Settings first.':
      !['ask','auto'].includes(S.prefs.mode)?'Choose Ask before edits or Allow everything in Settings.':
      S.sandbox==='none'&&S.platform!=='win32'?'Install the project sandbox to build here.':'';
    const prompt=el('textarea',{rows:3,required:true,'aria-label':'Project request',
      placeholder:'Describe the app, feature or fix you want. What should it do?'},text);
    const progress=node('hint');
    const location=small('');
    const explain=small('');
    const project=button('Change folder',async()=>{
      try{
        const result=await api('pick-folder',{});
        if(result.path&&epoch===ticket&&!planningId){path=result.path;describe();}
      }catch(e){error(e);}
    });
    const fresh=button('New folder',()=>{path='';describe();});
    const room=requestRoom(prompt);
    const environment=environmentPanel(()=>({goal:prompt.value,cwd:path}),ticket);
    const moduleCard=el('div',{hidden:true});
    const skipPattern=el('input',{type:'checkbox'});
    const policy=projectPolicy(()=>skipPattern.checked?'':path,true);
    skipPattern.onchange=()=>describe();
    let change=0;
    function describe(){
      policy.refresh();
      environment.refresh();
      location.textContent=path||'New folder in ~/Kaos Projects';
      fresh.hidden=!path;
      explain.textContent='Auto-detect · Kaos will plan the work and choose tests.';
      moduleCard.hidden=true;moduleCard.replaceChildren();
      const id=++change;
      if(prompt.validity.customError){explain.textContent='';return;}
      if(skipPattern.checked){
        explain.textContent='General · Kaos plans from your request and files. Saved patterns and file specialists are off for this build.';
        return;
      }
      setTimeout(async()=>{
        if(ticket!==epoch||id!==change||planningId)return;
        try{
          const data=await request('patterns',{cwd:path,goal:prompt.value});
          if(ticket!==epoch||id!==change||planningId)return;
          const item=data.patterns.find(p=>p.id===data.suggested);
          if(item)explain.textContent=data.reason+' · Kaos will adapt “'+item.name+'” to your request.';
          if(item?.module&&prompt.value.trim()){
            moduleCard.hidden=false;
            moduleCard.append(modulePlan(item,true),small('Proposed stages · Kaos adapts the work to your files and checks.'));
          }else if(!item&&data.reason!=='General')explain.textContent=data.reason+' · Using General.';
        }catch(e){if(id===change&&ticket===epoch)error(e);}
      },260);
    }
    const options=modeSwitch(true,()=>{
      simpleMode=false;
      edit({...(draft?.cwd===path?draft:{workers:[{task:''}]}),cwd:path,goal:prompt.value});
    });
    const retry=retryOption();
    const autoPreview=previewOption(true);
    const launch=button('Plan and build →',async()=>{
      if(planningId||disabled||!prompt.reportValidity())return;
      if(!prompt.value.trim()){prompt.focus();return;}
      error('');
      const id=planningId=crypto.randomUUID(),began=performance.now();
      const controls=[launch,project,fresh,prompt,skipPattern,retry.control,autoPreview.querySelector('input'),$('fx-new'),...options.querySelectorAll('button')];
      controls.forEach(n=>n.disabled=true);
      history.inert=true;
      const label=title('Reading the project'),clock=small('0m 00s');
      const stop=button('Stop planning',async()=>{
        stop.disabled=true;
        try{const r=await request('cancel_plan',{id});if(r.phase==='idle')stop.disabled=false;}catch(e){error(e);stop.disabled=false;}
      });
      const stats=node('line'), files=node('files'), hint=small('Kaos is preparing a read-only copy of your project.');
      progress.replaceChildren(node('planner',line(node('orbit',el('i'),el('i'),el('i'),el('img',{src:'/static/kaos.svg',alt:''})),
        label,clock,stop),node('sweep'),stats,files,hint));
      progress.scrollIntoView({block:'center'});
      const poll=setInterval(async()=>{
        clock.textContent=elapsed(Math.floor((performance.now()-began)/1000));
        try{
          const data=await request('plan_status',{id});
          if(data.phase==='model'){
            label.textContent='Planning assignments with '+model.label;
            const calls=data.usage?.calls||0, lookups=data.lookups||[];
            stats.replaceChildren(...[plural(data.inventory||0,'project file'),plural(data.checks||0,'active check'),
              plural(lookups.length,'lookup'),plural(calls,'model response')].map(v=>node('tag',v)));
            files.replaceChildren(...(data.categories||[]).map(text=>el('code',{text})));
            const latest={read_file:'Read a project file',glob:'List matching files',grep:'Search project text'}[lookups.at(-1)];
            hint.textContent=latest?'Last request · '+latest:
              calls?'Organizing assignments and deciding which tasks must run first.':
              'Waiting for the planner’s first response. The plan will include assignments, file ownership and dependencies.';
          }
          if(data.phase==='stopping')label.textContent='Stopping…';
        }catch{/* The build request reports failures. */}
      },1000);
      try{
        const run=await request('simple',{id,cwd:path,retry_acceptance:retry.control.checked,general:skipPattern.checked,goal:prompt.value.trim(),approved:true,autoPreview:autoPreview.querySelector('input').checked});
        if(ticket!==epoch)return;
        if(run.cancelled){progress.replaceChildren(small('Planning stopped. No build started.'));return;}
        draft=null;
        if(modal.open){if(autoPreview.querySelector('input').checked)previewOnReview=run.id;openRun(run.id,run);}
        else preserved=false;
      }catch(e){
        if(ticket===epoch)progress.replaceChildren(node('box',title('Build could not start'),small(e.message),
          small('Switch to Advanced to adjust the plan or checks.')));
      }finally{
        clearInterval(poll);planningId='';history.inert=false;
        controls.forEach(n=>n.disabled=false);
      }
    },'primary');
    launch.disabled=!!disabled;
    prompt.oninput=()=>{progress.replaceChildren();describe();};
    prompt.onkeydown=e=>{if(e.key==='Enter'&&(e.ctrlKey||e.metaKey)){e.preventDefault();launch.click();}};
    progress.setAttribute('role','status');
    describe();
    body.replaceChildren(node('intro',line(node('cap','New build'),options)),
      node('simple',el('h2',{text:'What should we build?'}),
        line(location,project,fresh),prompt,room,explain,moduleCard,
        el('label',{class:'fx-consent'},skipPattern,'Use General for this build'),policy.label,environment.card,
        autoPreview,retry.label,
        line(small(model?.label||'No model connected'),launch),
        small(disabled||'Use a trusted folder. This sends context and matching pattern instructions to your model and allows edits and shell commands in temporary copies. Review the patch before applying it.'),
        progress));
    prompt.focus();
  }

  function edit(initial, revisionText='', useTeam=false) {
    const ticket = reset();
    steps();
    const models = native()?.models || [];
    const fallback = S.prefs.model || native()?.order?.[0] || models[0]?.name;
    const plan = initial || draft || {cwd:cur?.info?.cwd || $('cwd').value, goal:$('first').value,
      workers:[{task:'', model:fallback}]};
    const cwd = el('input', {value:plan.cwd, placeholder:'Choose a local project', required:true, spellcheck:false});
    evolutionFolder=()=>cwd.value.trim();
    const goal = el('textarea', {rows:2, placeholder:'What should work when this build is done?', required:true}, plan.goal);
    const room=requestRoom(goal);
    const environment=environmentPanel(()=>({cwd:cwd.value.trim(),goal:goal.value}),ticket,true,plan.target||plan.delivery?.choice);
    goal.addEventListener('input',()=>environment.refresh());
    cwd.addEventListener('input',()=>environment.refresh());
    const command = el('input', {value:plan.verify || '', maxlength:300, required:true,
      placeholder:'e.g. npm test', spellcheck:false});
    const acceptance = el('input', {value:plan.acceptance || '',maxlength:300,spellcheck:false,
      placeholder:'Optional independent test command'});
    const scenario = el('textarea',{rows:6,spellcheck:false,'aria-label':'Browser scenario JSON',
      placeholder:'Paste your scenario JSON here'},plan.scenarioText || (plan.scenario ? JSON.stringify(plan.scenario,null,2) : ''));
    const sample = button('Use photo example',()=>{
      scenario.value=JSON.stringify({name:'One photo after a lost response',page:'index.html',dropFirstUpload:true,
        steps:[{click:'#publish'},{uploads:1},{expect:'#result',text:'1 photo saved'}]},null,2);
      remember();
    });
    const install=button('Install browser runner',async()=>{
      if (!confirm('Install Playwright Core 1.66.0 with npm in your Kaos data folder? This requires Node and Chrome.')) return;
      install.disabled=true;
      try { await request('install_browser',{approved:true});install.textContent='Runner installed'; }
      catch(e) { error(e);install.disabled=false; }
    });
    const scenarios=node('stack');
    const browserOptions=details('Browser checks',node('stack',
      small('Test a trusted static site in Chrome. Use sample data only. Kaos keeps screenshots locally and simulates requests to /uploads.'),
      scenarios,field('New scenario · optional',scenario),line(sample,install),
      small('For a saved scenario, leave the new scenario field empty. Active checks run automatically.')),!!scenario.value);
    let issue=plan.issue || null, issueTimer, issueFetch=0;
    const linearKey=el('input',{placeholder:'APP-123',value:issue?.provider==='linear'?issue.number:''});
    const issueLabel=t=>t.provider==='linear'?'Linear · '+t.number:t.repo+' #'+t.number;
    const githubList=node('stack'), linearList=node('stack'), watch=el('input',{type:'checkbox'});
    const selectedIssue=node('stack');
    function describeIssue(){
      selectedIssue.replaceChildren();
      if(issue) selectedIssue.append(node('route',node('cap','Linked issue'),line(el('b',{text:issueLabel(issue)}),
        button('Unlink',()=>{approval.checked=false;issue=null;describeIssue();remember();})),
        small('Describe the fix in your own words. Supply an independent acceptance command that exits 1 before the fix. Kaos checks it twice before work starts.')));
    }
    describeIssue();
    async function refreshIssues(linear=null) {
      clearTimeout(issueTimer);
      if(epoch!==ticket || !modal.getClientRects().length) return;
      const path=cwd.value.trim(), fetchId=++issueFetch;
      const inbox=linear?linearList:githubList;
      (linear?githubList:linearList).replaceChildren();
      inbox.replaceChildren(small(linear?'Checking Linear…':'Checking GitHub…'));
      try {
        const {items}=await request('issues',{cwd:path,linear});
        if(epoch!==ticket || path!==cwd.value.trim() || fetchId!==issueFetch || (linear&&linear!==linearKey.value.trim())) return;
        if(issue && (issue.provider==='linear')===!!linear && !items.some(x=>x.repo===issue.repo && x.number===issue.number && x.revision===issue.revision)) {
          approval.checked=false;
          error('The linked issue changed or left the recent list. Review it before continuing.');
        }
        inbox.replaceChildren(...items.map(item=>node('rule',el('strong',{text:issueLabel(item)+'  '+item.title}),
          button('Link issue',()=>{approval.checked=false;issue=item;describeIssue();remember();}))));
        if(!items.length) inbox.append(small('No open issues in the latest 50 entries.'));
      } catch(e) {if(fetchId===issueFetch)inbox.replaceChildren(small(e.message));}
      if(watch.checked && epoch===ticket && fetchId===issueFetch) issueTimer=setTimeout(refreshIssues,60000);
    }
    watch.onchange=()=>{clearTimeout(issueTimer);if(watch.checked)refreshIssues();};
    cwd.addEventListener('input',()=>{issue=null;describeIssue();watch.checked=false;clearTimeout(issueTimer);issueFetch++;linearList.replaceChildren();githubList.replaceChildren();});
    const issueOptions=details('GitHub issues',node('stack',
      small('Use a clean checkout of the default branch and sign in with GitHub CLI. Only your instructions go to the workers.'),
      line(button('Load issues',()=>refreshIssues()),el('label',{class:'fx-consent'},watch,'Refresh every minute while planning')),
      githubList),!!issue&&!issue.provider);
    const linearOptions=details('Linear issue',node('stack',
      small('Sign in to Linear in Connectors. Use a clean GitHub checkout. Review and apply the fix locally.'),
      field('Issue key',line(linearKey,button('Look up in Linear',()=>{
        const key=linearKey.value.trim();
        if(!key){error('Enter a Linear issue key.');return;}
        watch.checked=false;refreshIssues(key);
      }))),
      linearList),issue?.provider==='linear');
    linearKey.oninput=()=>{linearList.replaceChildren();};
    const assignments = node('assignments');
    const memory = node('memory');
    const planning = node('hint');
    const fields = [];
    let catalog=plan.catalog||plan.workers.filter(w=>w.role).map(w=>({
      id:w.role,title:w.title||w.role,procedure:w.procedure,description:'Review this saved assignment before rerunning.'
    }));
    const read = () => ({cwd:cwd.value.trim(), goal:goal.value.trim(),target:environment.choice.value, verify:command.value.trim(), schedule:snapshot(),
      acceptance:acceptance.value.trim(),scenarioText:scenario.value,issue,
      catalog,workers:fields.map(f => ({task:f.task.value.trim(),...(f.label.value.trim()?{label:f.label.value.trim()}:{}),
        ...(f.deliverable.value.trim()?{deliverable:f.deliverable.value.trim()}:{}),
        ...(f.criteria.value.trim()?{criteria:f.criteria.value.trim()}:{}),model:f.model.value,
        ...(f.evolution?{evolution:f.evolution,evolution_revision:f.evolution_revision}:{}),
        ...(f.role?{role:f.role.id,procedure:f.role.procedure,
          outputs:f.outputs.value.split(',').map(p=>p.trim()).filter(Boolean)}:{}),
        auto_route:f.auto.checked, fallback:f.retry.value, acceptance:f.gate.value.trim(),
        after:fields.flatMap((other,i) => f.needs.has(other) ? [i+1] : [])}))});
    const review = el('div',{class:'fx-preflight',role:'status','aria-live':'polite'});
    let revision = 0;
    const remember = () => {
      draft = read(); approval.checked = false;
      revision++; recommend(); review.replaceChildren();decision.replaceChildren();showPlan();renderHandoff();
    };
    const checkPlan = button('Check assignments', async () => {
      if(goal.validity.customError){goal.reportValidity();return;}
      const {cwd:path, goal:objective, workers} = read();
      const useGoal = workers.length === 1 && !workers[0].task;
      if (useGoal) workers[0].task = goalTask(objective);
      if (!path || workers.some(w => !w.task)) {
        review.replaceChildren(small('Choose a project and fill in each assignment first.'));
        return;
      }
      const current = ++revision;
      review.replaceChildren(small('Checking local test paths…'));
      try {
        const report = await request('preflight',{cwd:path, goal:objective, assignments:workers.map(({task,role,outputs,procedure})=>({task,role,outputs,procedure}))});
        if (current !== revision || epoch !== ticket) return;
        if (report.clear) {
          review.replaceChildren(el('div',{class:'fx-outcome ready'},el('i',{text:'✓'}),
            el('div',{},el('strong',{text:'No protected test edits detected'}),
              small('Checked explicit file names only. No workers started or tests run.'))));
          const cases=report.suggestions||[];
          if(cases.length){
            const labels={lower:'Minimum',upper:'Maximum',order:'Order and ties',repeat:'Repeated actions',
              interval:'Time boundary',empty:'Empty inputs',scope:'Isolation'};
            const cards=cases.map(item=>{
              const field=fields[item.worker-1].criteria;
              const add=button('Add to criteria',()=>{
                const value=[field.value.trim(),item.text].filter(Boolean).join('\n');
                if(value.length>field.maxLength){
                  field.closest('details').open=true;
                  field.focus();
                  return error('Shorten the existing review criteria first.');
                }
                field.value=value;
                field.closest('details').open=true;
                field.dispatchEvent(new Event('input',{bubbles:true}));
                field.focus();
              });
              add.disabled=field.value.includes(item.text);
              return node('rule',title('Worker '+item.worker+' · '+(labels[item.kind]||'Review')),small(item.text),add);
            });
            review.append(node('box',title('Suggested cases'),
              small('These are review prompts. Set your own criteria to replace them. Add executable tests to enforce the result.'),...cards));
          }
          return;
        }
        review.replaceChildren(...report.issues.map(issue => {
          const edit = button('Revise assignment', () => {
            const field = useGoal ? goal : fields[issue.worker-1]?.task;
            if (!field) return;
            field.focus();
            const start = field.value.replaceAll('\\','/').indexOf(issue.path);
            if (start >= 0) field.setSelectionRange(start,start+issue.path.length);
          });
          return el('div',{class:'fx-outcome problem'},el('i',{text:'!'}),
            el('div',{},el('strong',{text:'Worker ' + issue.worker + ' · ' + issue.path}),
              small('This test already exists. Put new coverage in a separate file and include it in the test command.'),edit));
        }));
      } catch (e) {
        if (current === revision && epoch === ticket) review.replaceChildren(small(e.message));
      }
    });
    const choose = button('Browse', async () => {
      try {
        const result = await api('pick-folder', {});
        if (result.path) { cwd.value = result.path; cwd.dispatchEvent(new Event('input')); remember(); }
      } catch { cwd.focus(); error('Type or paste the project path.'); }
    });
    const approval = el('input', {type:'checkbox', required:true});
    const add = button('＋ Add worker', () => { append({}); remember(); fields.at(-1).task.focus(); });
    function renumber() {
      fields.forEach((f,i) => {
        f.number.textContent = (i+1).toString().padStart(2,'0');
        f.model.setAttribute('aria-label','Worker ' + (i+1) + ' model');
        f.task.setAttribute('aria-label','Worker ' + (i+1) + ' assignment');
        f.links.replaceChildren(...fields.flatMap((other,k) => {
          if (other === f) return [];
          const toggle = el('input',{type:'checkbox',checked:f.needs.has(other)});
          toggle.oninput = () => toggle.checked ? f.needs.add(other) : f.needs.delete(other);
          return [el('label', {class:'fx-link'}, toggle, 'After ' + (k+1))];
        }));
        f.links.hidden = fields.length === 1;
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
      const retry = el('select',{},el('option',{value:'',text:'Stop on failure'}),
        ...models.map(m=>el('option',{value:m.name,text:'Retry with ' + m.label,selected:m.name===w.fallback})));
      const gate = el('input',{value:w.acceptance || '',maxlength:300,placeholder:'Optional test command',spellcheck:false});
      const links = line();
      const auto = el('input',{type:'checkbox',checked:!!w.auto_route});
      const role=w.role==='component'?{id:w.role,title:w.outputs[0].split('/').at(-1)+' developer',
        procedure:w.procedure,description:'One owned source file. Kaos verifies the draft in a temporary copy.'}:
        catalog.find(role=>role.id===w.role&&role.procedure===w.procedure);
      const outputs=el('input',{value:(w.outputs||[]).join(', '),required:true,spellcheck:false});
      const label=el('input',{value:w.label||'',maxlength:60,placeholder:'Role or step name'});
      const deliverable=el('input',{value:w.deliverable||'',maxlength:300});
      const criteria=el('textarea',{rows:2,maxlength:500,'aria-label':'What to verify'},w.criteria||'');
      const f = {label,deliverable,criteria,number, model, task, remove, retry, gate, auto, links, role,outputs,evolution:w.evolution,evolution_revision:w.evolution_revision,needs:new Set()};
      const row = node('assignment',role&&line(title(role.title),node('tag',role.procedure)),
        role&&small(role.description),line(number, model, remove), task,
        details('Stage details',node('stack',field('Role or step name',label),field('Expected result',deliverable),
          field('What to verify',criteria),small('These notes guide the worker. Configure executable tests separately.')),!!(w.criteria||w.deliverable)),
        role&&field('Required outputs · comma separated',outputs),links,
        details('Worker options',node('options', field('If this worker fails',retry),
          field('Acceptance test',gate)),!!(w.fallback||w.acceptance||w.auto_route)),
        el('label',{class:'fx-consent'},auto,'Choose between these two models using past acceptance results'),
        small('Requires two different models and an acceptance test. Kaos keeps your first choice until both models have enough results.'));
      fields.push(f); assignments.append(row); renumber();
    }
    function populate(workers) {
      workers.forEach(append);
      workers.forEach((w,i) => fields[i].needs = new Set((w.after || []).map(n=>fields[n-1])));
      renumber();
    }
    populate(plan.workers);
    async function inspect() {
      const path = cwd.value.trim();
      const id = ++inspector;
      waiting=true;showPlan();
      if (!path) { memory.replaceChildren(small('Choose a folder to load its active checks.')); return; }
      try {
        const data = await request('inspect', {cwd:path});
        if (epoch !== ticket || id !== inspector || path !== cwd.value.trim()) return;
        scenarios.replaceChildren(...(data.scenarios||[]).map(item=>node('rule',
          el('strong',{text:item.spec.name}),small(item.status),details('View steps',el('pre',{text:JSON.stringify(item.spec,null,2)})),
          button(item.status==='active'?'Retire':'Enable',async()=>{
            try {await request('scenario',{id:item.id,cwd:path,status:item.status==='active'?'retired':'active',approved:true});
              remember();inspect();}catch(e){error(e);}
          }))));
        browsers=(data.scenarios||[]).filter(x=>x.status==='active').map(x=>x.spec.name);
        memory.replaceChildren(rules({...data, mode:S.prefs.learning}));
        proposal=data.proposal;
        if(!manual){
          command.value=proposal.verify;acceptance.value=proposal.acceptance;
        }
        approval.checked=false;waiting=false;showPlan();
        if(messageOnOpen){const msg=messageOnOpen;messageOnOpen='';await changeChecks(msg);}
      } catch (e) {
        if(id===inspector&&epoch===ticket){
          memory.replaceChildren(small(e.message));note.textContent='Check the project folder.';waiting=true;showPlan();
        }
      }
    }
    inspector = 0;
    let inspectDelay;
    cwd.addEventListener('input', () => {
      inspector++;command.value='';acceptance.value='';scenario.value='';manual=false;
      proposal=null;waiting=true;browsers=[];scenarios.replaceChildren();log.replaceChildren();examples.replaceChildren();
      note.textContent='Looking for project checks…';setTime({delay:0,count:1,interval:0});
      messageOnOpen='';showPlan();clearTimeout(inspectDelay);inspectDelay=setTimeout(inspect,300);
    });
    const suggest = button('Suggest plan', async () => {
      if (planningId || pendingEdit || !cwd.reportValidity() || !goal.reportValidity()) return;
      const model = fields[0].model.value;
      const id = planningId = crypto.randomUUID();
      const began = performance.now();
      const seconds = () => Math.floor((performance.now() - began) / 1000);
      const clock = el('time', {text:'00:00', 'aria-hidden':'true'});
      const heading = el('strong', {text:'Preparing project copy', role:'status'});
      const hint = small('The planner can read this copy. Your files stay unchanged.');
      const emblem = node('orbit', el('i'), el('i'), el('i'), el('img', {src:'/static/kaos.svg',alt:''}));
      const activity = el('details', {class:'fx-activity'}, el('summary', {text:'Live activity'}));
      const feed = node('feed');
      activity.append(feed);
      activity.ontoggle = () => {
        if (activity.open && modal.open) panel.scrollIntoView({block:'nearest'});
      };
      const log = (icon, text) => {
        feed.append(line(el('i',{text:icon,'aria-hidden':'true'}),small(text)));
        feed.scrollTop = feed.scrollHeight;
        if (activity.open && modal.open) panel.scrollIntoView({block:'nearest'});
      };
      log('↳', 'Requested a plan from ' + modelLabel(model));
      let stopped = false, copied = false, seen = 0, calls = 0, poll;
      const stop = button('Stop', async () => {
        stopped = true;
        stop.disabled = true;
        heading.textContent = 'Stopping planner';
        try {
          const r = await request('cancel_plan',{id});
          if (r.phase === 'idle' && planningId === id) throw Error('Still connecting. Try Stop again.');
        } catch (e) {
          stopped = false; stop.disabled = false; heading.textContent = 'Planning'; hint.textContent = e.message;
          clearTimeout(poll); poll = setTimeout(update,900);
        }
      });
      const panel = node('planner', line(emblem, node('identity',heading,small(modelLabel(model) + ' · Read only')),clock),
        hint, line(activity,stop), node('sweep'));
      const locked = [cwd,goal,choose,add,approval,start,suggest,browse,suggested,savePlan,scenario,install,sample,watch,$('fx-new'),
        ...assignments.querySelectorAll('button,input,textarea,select')].filter(n=>!n.disabled);
      locked.forEach(n=>n.disabled=true);
      history.inert = verification.inert = true;
      approval.checked = false;
      assignments.setAttribute('aria-busy','true');
      modal.classList.add('fx-planning');
      suggest.textContent = 'Planning…';
      planning.replaceChildren(panel);
      planning.scrollIntoView({block:'nearest'});
      const tips = [
        'The planner is deciding which changes can run together and which need to wait.',
        'You can edit the test commands now. They stay out of the planner’s prompt.',
        'When the plan is ready, you can choose a different model for each assignment.',
        'You can close Factory and return while Kaos plans. No workers will start until you approve the build.'
      ];
      const tick = setInterval(()=>{
        clock.textContent = [Math.floor(seconds()/60),seconds()%60].map(n=>String(n).padStart(2,'0')).join(':');
        if (!stopped && copied && seconds() % 8 === 0) {
          hint.textContent = tips[Math.floor(seconds()/8) % tips.length];
        }
      },500);
      async function update() {
        if (planningId !== id || stopped) return;
        const p = await request('plan_status',{id}).catch(()=>null);
        if (planningId !== id || stopped) return;
        if (!p) hint.textContent = 'Waiting for a status update from Kaos…';
        if (p?.phase === 'model') {
          if (!copied) {
            copied = true;
            log('✓','Project copy ready · ' + plural(p.checks,'active check'));
            if(p.categories?.length)log('↳', 'In this project · '+p.categories.join(', '));
            heading.textContent = 'Drafting assignments · '+plural(p.inventory||0,'project file');
            hint.textContent = tips[0];
          }
          const names = {read_file:'Read a file',glob:'List matching files',grep:'Search project text'};
          for (const tool of p.lookups.slice(seen)) log('⌕', 'Requested · ' + names[tool]);
          seen = p.lookups.length;
          if (p.usage.calls > calls) {
            calls = p.usage.calls;
            hint.textContent = plural(calls,'model response') + ' · ' + plural(seen,'project lookup') + ' requested';
            log('↳', plural(calls,'model response') + ' · ' + p.usage.tokens.toLocaleString() + ' tokens so far');
          }
        }
        poll = setTimeout(update,900);
      }
      poll = setTimeout(update,300);
      const result = (kind, icon, message, detail) => planning.replaceChildren(
        el('div',{class:'fx-outcome ' + kind,role:'status'},el('i',{text:icon,'aria-hidden':'true'}),
          el('div',{},el('strong',{text:message}),small(detail))));
      try {
        const data = await request('plan', {id,cwd:cwd.value.trim(),goal:goal.value,model,target:environment.choice.value});
        if (epoch !== ticket) return;
        if (stopped || data.cancelled) {
          result('stopped','■','Planning stopped','Your original assignments are unchanged.');
          return;
        }
        fields.length = 0; assignments.replaceChildren(); populate(data.assignments); active=''; remember();
        result('ready','✓','Plan ready · ' + plural(fields.length,'assignment'),
          elapsed(seconds()) + ' · ' + (data.usage.tokens || 0).toLocaleString() + ' tokens. Review the assignments below.');
        planning.append(line(button('Save plan as pattern',fromPlan),small('Review these steps for reuse in other projects.')));
        if(data.file_agents)planning.append(line(
          button('Create file agents',()=>specialize()),
          small('Each assignment names one source file. Kaos can gather its inputs and verify a draft.')));
      } catch(e) {
        result('problem','!', 'Couldn’t finish the plan', e.message || 'Try again or edit assignments below.');
      } finally {
        clearInterval(tick); clearTimeout(poll);
        planningId = '';
        locked.forEach(n=>n.disabled=false);
        renumber();
        history.inert = verification.inert = false;showPlan();
        assignments.removeAttribute('aria-busy');
        modal.classList.remove('fx-planning');
        suggest.textContent = 'Suggest plan';
        if(evolution.value!=='off' && fields.some(f=>f.task.value.trim()) && !stopped)await selectAgents();
        if (modal.open) suggest.focus({preventScroll:true});
      }
    });
    suggest.title = 'Ask the first model for a read-only plan. Planning uses a separate conversation budget.';
    const start = el('button', {type:'submit', class:'btn primary',text:'Start build →'});
    const retry=retryOption();
    const fullTurns=el('input',{type:'checkbox'});
    retry.control.onchange=fullTurns.onchange=()=>{approval.checked=false;};
    const autoPreview=previewOption(false);
    const timing=el('select',{'aria-label':'When to run'},el('option',{text:'Start now'}),el('option',{text:'Schedule'}));
    const number=(value,min,max)=>el('input',{type:'number',value,min,max,step:1,required:true});
    const delay=number(5,0,43200), interval=number(60,5,43200), count=number(1,1,30);
    const clock=node('stack',line(field('Start in minutes',delay),field('Runs',count)),field('Minutes between runs',interval),
      small('Desktop must be open. Repeats need a per-build budget. A changed checkout or failed build stops the schedule.'));
    const adjust=()=>{
      autoPreview.style.display=timing.selectedIndex?'none':'';
      retry.label.style.display=autoPreview.style.display;
      fullTurns.disabled=!!timing.selectedIndex;
      clock.hidden=!timing.selectedIndex;
      delay.disabled=count.disabled=clock.hidden;
      interval.disabled=clock.hidden||Number(count.value)<=1;
      start.textContent=clock.hidden?'Start build →':'Schedule build →';
      approval.checked=false;
    };
    timing.onchange=count.oninput=adjust;adjust();
    const unsupported = S.sandbox === 'none' && S.platform !== 'win32';
    const disabled = !models.length ? 'Connect a Kaos model in Settings.' : unsupported ?
      'Builds require sandbox-exec on macOS or bubblewrap on Linux.' :
      !['auto','ask'].includes(S.prefs.mode) ? 'Choose Ask before edits or Allow everything in Settings.' : '';
    start.disabled = !!disabled;
    suggest.disabled = !models.length || unsupported;
    const snapshot=()=>({delay:timing.selectedIndex?Number(delay.value):0,
      count:timing.selectedIndex?Number(count.value):1,interval:interval.disabled?0:Number(interval.value)});
    const setTime=t=>{
      timing.selectedIndex=t.delay||t.count>1?1:0;
      delay.value=t.delay;count.value=t.count;interval.value=t.interval||60;
      adjust();
    };
    if(plan.schedule)setTime(plan.schedule);
    const ledger=node('timeline'), note=small('Looking for project checks…');
    const log=el('div',{class:'fx-conversation',role:'log','aria-live':'polite'});
    const message=el('input',{'aria-label':'Change the verification plan',placeholder:'Run in 30 minutes…',maxlength:400});
    const update=button('Send',()=>changeChecks(message.value));
    const advanced=details('Advanced',node('stack',field('Test command',command),
        field('Final acceptance test',acceptance),
        el('label',{class:'fx-consent'},fullTurns,'Keep General workers running after a verified single-file submission'),
        browserOptions,field('When to run',timing),clock,
        small('Acceptance commands run offline, outside worker prompts. Review project scripts before approving.')));
    const examples=node('ideas');
    let proposal, browsers=[],pendingEdit=false,manual=!!(plan.verify||plan.acceptance),
        waiting=true, messageOnOpen=revisionText;
    const missing=()=>!command.value.trim() || ((!!issue||fields.some(f=>f.role))&&!acceptance.value.trim());
    const describeScenario=()=>{
      if(!scenario.value.trim())return '';
      try{
        const spec=JSON.parse(scenario.value);
        return spec.page+' · '+spec.steps.map(s=>s.click?'Click '+s.click:s.expect?s.expect+' shows “'+s.text+'”':'Other step').join(' → ');
      }catch{return 'Review scenario in Advanced';}
    };
    const showPlan=()=>{
      const t=snapshot(), extra=t.count>1?' · '+t.count+' runs, '+t.interval+' min apart':'';
      const when=t.delay?'In '+t.delay+' min after approval'+extra:'After approval'+extra;
      const entry=(text,value)=>node('when',small(text),el('strong',{text:value}));
      ledger.replaceChildren(entry('Start build',when),
        entry('Test combined changes',command.value.trim()||'Choose a test in Advanced'),
        entry(issue?'Reproduce issue + final check':'Final acceptance',
          acceptance.value.trim()||(issue?'Required for this issue':fields.some(f=>f.role)?'Required for the team':'No separate check selected')),
        entry('Browser replay after tests',[...browsers,describeScenario()].filter(Boolean).join(', ')||'No active scenarios'));
      if(t.count>1&&!S.prefs.budget)ledger.append(small('Set a per-build budget in Settings before scheduling repeats.'));
      start.disabled=!!disabled||waiting||pendingEdit||missing()||!!planningId||(t.count>1&&!S.prefs.budget);
      update.disabled=waiting||pendingEdit||!!planningId;
      command.required=false;
      if(missing()&&!waiting)advanced.open=true;
      if(proposal){
        note.textContent=manual?'Edited draft · Review before starting':proposal.reason;
        examples.replaceChildren(...['Run in 30 minutes','Run now',...Object.keys(proposal.choices)
          .filter(k=>!['tests','project'].includes(k)&&![command.value,acceptance.value].includes(proposal.choices[k]))
          .map(k=>'Use '+k+' as final'),...(acceptance.value?['Skip final test']:[]),'Reset'].slice(0,6)
          .map(text=>button(text,()=>changeChecks(text))));
      }
    };
    async function changeChecks(text){
      text=text.trim();
      if(!text||pendingEdit||waiting||planningId)return;
      const path=cwd.value.trim(),rev=revision;
      approval.checked=false;pendingEdit=true;message.value='';showPlan();
      log.append(node('question',text));
      try{
        const patch=await request('revise_checks',{cwd:path,message:text});
        if(epoch!==ticket||cwd.value.trim()!==path||revision!==rev||planningId){
          log.append(small('Draft changed. Ask again to update it.'));return;
        }
        const verify=patch.verify??command.value.trim(), final=patch.acceptance??acceptance.value.trim();
        if(verify&&verify===final)throw Error('Choose different tests for the main and final checks.');
        if((issue||fields.some(f=>f.role))&&!final&&'acceptance' in patch)throw Error('This build needs an independent acceptance test.');
        command.value=verify;acceptance.value=final;
        if(patch.schedule)setTime(patch.schedule);
        if('scenario' in patch)scenario.value=patch.scenario?JSON.stringify(patch.scenario,null,2):'';
        if(patch.browser||patch.scenario){advanced.open=true;browserOptions.open=true;}
        manual=!('verify' in patch&&'schedule' in patch);remember();
        log.append(small(patch.browser?'Saved active scenarios run after acceptance. Review them below.':
          'Draft only · '+ledger.firstChild.lastChild.textContent+' · '+(verify||'Choose a test')+(final?' → '+final:'')));
      }catch(e){log.append(small(e.message));}
      finally{pendingEdit=false;showPlan();log.scrollTop=log.scrollHeight;}
    }
    message.onkeydown=e=>{
      if(e.key==='Enter'&&!e.isComposing){e.preventDefault();changeChecks(message.value);}
    };
    for(const field of [command,acceptance,scenario,delay,count,interval,timing]){
      field.addEventListener('input',()=>{manual=true;showPlan();});
    }
    timing.onchange=count.oninput=()=>{adjust();showPlan();};
    const verification=node('box',title('Verification plan'),note,ledger,log,
      node('editchecks',message,update),examples,details('What can I ask?',node('stack',
        small('Use integration as final · Run in 2 hours · Every 30 minutes for 3 runs'),
        small('On index.html click #save then expect #status to say "Saved"'),
        small('Use one request per message. Only detected targets can be selected in chat.'))),advanced);

    const replaceOK=()=>!fields.some(f=>f.task.value.trim()||f.gate.value.trim()||f.retry.value||f.role)&&fields.length===1||
      confirm('Replace assignments and their worker options? Your goal and project checks stay in place.');
    const team=button('Forecast assignments',async()=>{
      if(planningId||team.disabled)return;
      if(!replaceOK())return;
      const revisionAtClick=revision;
      team.disabled=true;
      try{
        const data=await request('specialists',{model:fields[0].model.value||fallback});
        if(epoch!==ticket||revisionAtClick!==revision||planningId)return;
        active='Electricity forecast';catalog=data.roles;
        if(!goal.value.trim())goal.value='Build a day-ahead electricity forecast. At midnight predict the next 24 hours in kW. Keep the seasonal baseline if evening error increases.';
        fields.length=0;assignments.replaceChildren();populate(data.assignments);
        planning.replaceChildren();
        remember();
        if(evolution.value!=='off')await selectAgents();
      }catch(e){error(e);}
      finally{team.disabled=false;}
    });
    const general=button('Use General',()=>{
      active='';
      evolution.value='off';decision.replaceChildren();
      const jobs=read().workers.map(({role,procedure,evolution,evolution_revision,outputs,...job})=>job);
      fields.length=0;assignments.replaceChildren();populate(jobs);
      remember();
    });
    let restoredFrom='';
    const library=node('stack');
    const pool=details('Project agents and local pool',library);
    function useAgents(jobs){
      if(planningId)return;
      const current=read().workers;
      evolution.value=jobs.find(w=>w.evolution)?.evolution||'off';
      catalog=jobs.filter(w=>w.role).map(w=>({id:w.role,procedure:w.procedure,module:w.module,
        title:w.title||({data:'Data engineer',model:'Model developer',evaluation:'Evaluation engineer',serving:'Serving engineer'})[w.role]||'Component developer',
        description:'Kaos supplies the assigned source and its prerequisites, then runs your check.'}));
      fields.length=0;assignments.replaceChildren();
      populate(jobs.map((w,i)=>({model:current[i]?.model||fallback,...w})));
      pool.open=false;planning.replaceChildren();remember();
    }
    async function specialize(team){
      const at=revision,{cwd,workers}=read();
      try{
        const data=await request('specialize',{cwd,assignments:workers,team});
        if(epoch===ticket&&at===revision)useAgents(data.assignments);
      }catch(e){error(e);}
    }
    async function loadTeams(){
      const path=cwd.value.trim();
      library.replaceChildren(small('Loading project agents…'));
      try{
        const data=await request('teams',{cwd:path});
        if(epoch!==ticket||path!==cwd.value.trim())return;
        library.replaceChildren(
          small('Start each assignment with “Edit only src/file.py.” using your own path. Kaos can create an agent per file without a planning call.'),
          line(button('Create agents from assignments',()=>specialize())),
          node('cap','This project · verified teams'));
        if(!data.project.length)library.append(small('Teams appear here after all checks pass with verified drafts.'));
        for(const item of data.project){
          const label=item.assignments.map(w=>w.outputs[0]).join(' · ');
          library.append(node('rule',small(label),line(button('Load assignments',()=>{
            if(cwd.value.trim()===path&&confirm('Replace the current assignments with this saved team? Review its tasks before starting.')){restoredFrom=path;useAgents(item.assignments);}
          }),button(item.shared?'Withdraw':'Add to pool',async()=>{
            if(cwd.value.trim()!==path||!confirm(item.shared?'Withdraw this build’s team from the local pool?':
              'Share roles, file types, procedure and dependencies with other projects on this device? Tasks, file names and commands stay here.'))return;
            try{await request('share_team',{cwd:path,id:item.id,enabled:!item.shared,approved:true});await loadTeams();}
            catch(e){error(e);}
          }))));
        }
        library.append(node('cap','Local pool'),small('Use your current assignments and models with the saved roles and dependencies. The file types must match in order.'));
        for(const item of data.pool)library.append(line(button('Use team',()=>specialize(item.id)),
          small(item.steps.map(s=>s.role+' ('+s.type+')'+(s.after.length?' after '+s.after.join('+'):'')).join(' · '))));
        if(!data.pool.length)library.append(small('No shared teams on this device.'));
      }catch(e){library.replaceChildren(small(e.message));}
    }
    pool.ontoggle=()=>{if(pool.open)loadTeams();};
    cwd.addEventListener('input',()=>{
      pool.open=false;library.replaceChildren();
      if(restoredFrom&&cwd.value.trim()!==restoredFrom){
        restoredFrom='';catalog=[];fields.length=0;assignments.replaceChildren();
        populate([{}]);remember();
      }
    });
    const handoff=node('handoff');
    function renderHandoff(){
      const specialists=fields.some(f=>f.role);
      general.hidden=!specialists;
      add.hidden=suggest.hidden=specialists;
      if(!specialists){handoff.replaceChildren();return;}
      const stages=fields.map(f=>button('',()=>f.task.focus(),'stage'));
      fields.forEach((f,i)=>{
        const needs=fields.flatMap((other,j)=>f.needs.has(other)?[j+1]:[]);
        stages[i].append(node('cap',String(i+1).padStart(2,'0')),el('strong',{text:f.role.title}),
          small(needs.length?'After '+needs.join(' + '):'Starts first'));
      });
      const direct=fields.every(f=>['science/2','science/3'].includes(f.role.procedure));
      handoff.replaceChildren(node('cap','Project build · '+(fields[0].role.module||fields[0].role.procedure)),node('chain',...stages),
        small('Each specialist uses the model on its assignment. Kaos passes prerequisite files to the next worker and checks their hashes on the combined patch.'),
        small('Review the targets, final test and budget. Model calls can send project context to the selected providers. No model runs until approval.'));
      if(direct)handoff.append(small('Verified drafts · Kaos checks each eligible file. The agent can use tools if it needs more context.'));
      else handoff.append(line(button('Try verified drafts',()=>useAgents(read().workers.map(w=>({...w,procedure:'science/2'})))),
        small('Let Kaos gather inputs and run your check for each small source file.')));
    }
    const evolution=el('select',{'aria-label':'Agent evolution'},
      ...[['off','Off'],['evaluate','Evaluate contributions'],['review','Review learned checks'],['auto','Automatic checks']].map(([value,text])=>el('option',{value,text})));
    evolution.value=plan.workers.find(w=>w.evolution)?.evolution||'off';
    const decision=node('stack');
    const inspectEvidence=()=>specialistEvolution.open(cwd.value.trim(),'specialists');
    const invalidate=event=>{
      if(ticket===epoch && event.detail.cwd===cwd.value.trim())remember();
    };
    window.addEventListener('kaos-evolution-change',invalidate,{signal:watchEvolution.signal});
    async function selectAgents(){
      if(planningId||evolution.value==='off')return;
      const at=revision,{cwd,workers,verify,acceptance}=read();
      decision.replaceChildren(small('Checking local results…'));
      try{
        if(issue)throw Error('Use an unlinked project for evolution.');
        const data=await request('evolve',{cwd,assignments:workers,verify,acceptance,mode:evolution.value});
        if(epoch!==ticket||at!==revision)return;
        useAgents(data.assignments);
        const sources={new:'Created',project:'Reused here',pool:'From local pool',rollback:'Previous check failed · standard draft',frozen:'Frozen · standard draft',retired:'Retired · standard draft'};
        decision.replaceChildren(...data.selection.map((r,i)=>line(node('tag',sources[r.source]||r.source),small((i+1)+' · '+r.role+' · '+r.procedure))));
      }catch(e){if(at===revision)decision.replaceChildren(small(e.message));}
    }
    evolution.onchange=()=>{if(evolution.value==='off')general.click();else selectAgents();};
    const policy=projectPolicy(()=>cwd.value.trim());
    let policyTimer;
    cwd.addEventListener('input',()=>{
      policy.label.hidden=true;
      clearTimeout(policyTimer);
      policyTimer=setTimeout(()=>policy.refresh(true),350);
    });
    const evolutionBox=node('box',field('Agent evolution',evolution),policy.label,
      small('Give each agent one file. Kaos selects a role and repeats your final test with and without that file’s change.'),
      small('Automatic evolution needs Automatic learning. A correction must work in two files and predict a fix on a fresh input before you can promote it.'),
      line(button('Select specialists',selectAgents),button('View results',inspectEvidence)),decision);
    const savePlan=button('Save as pattern',fromPlan);
    const form = el('form', {class:'fx-grid', oninput:e => { if (e.target !== approval && e.target!==message) remember(); }},
      node('work', field('Project folder', line(cwd, choose)), issueOptions,linearOptions,selectedIssue,field('Build goal',goal),room,
        line(title('Assignments'),general,suggest,add,savePlan),handoff,pool,planning,
        small('Workers start together unless you select a prerequisite. Each worker owns different files. Choose a model for one automatic retry in a fresh copy.'),
        assignments,line(checkPlan,small('Local check · no model calls')),review),
      node('aside',environment.card, verification, evolutionBox, node('box',
        line(title('Learning'), node('tag', modes[S.prefs.learning])), memory,
        small('A new regression test must fail twice on the original code and pass twice on the combined change.')),
      node('box', line(title('Run limits'), small('30 steps per worker')), S.prefs.budget && small('Shared budget · ' + S.prefs.budget),
        autoPreview,retry.label,el('label',{class:'fx-consent'},approval,'Allow automatic edits and shell commands in temporary copies of this trusted project.'),
        start, small(disabled || 'You review the patch before Kaos changes your files.'))));
    form.onsubmit = async e => {
      e.preventDefault();
      if (planningId || pendingEdit || waiting || missing() || disabled || start.disabled) return;
      const data = read();
      if(evolution.value!=='off'&&data.workers.some(w=>w.evolution!==evolution.value&&w.procedure!=='science/2'))
        return error('Select specialists again or turn off evolution.');
      if (data.workers.length === 1 && !data.workers[0].task) data.workers[0].task = goalTask(data.goal);
      if (data.workers.some(w => !w.task)) return error('Fill in each assignment or remove unused workers.');
      start.disabled = true;
      try {
        const {workers,scenarioText,schedule,catalog, ...spec} = data;
        if(scenarioText.trim()) spec.scenario=JSON.parse(scenarioText);
        if(timing.selectedIndex){
          await request('schedule',{...spec,assignments:workers,approved:approval.checked,
            delay:Number(delay.value),interval:interval.disabled?0:Number(interval.value),count:Number(count.value)});
          draft=null;
          if(epoch===ticket)await showQueue();
          return;
        }
        if(retry.control.checked&&(!spec.acceptance||spec.acceptance===spec.verify||spec.issue||workers.some(w=>w.evolution))){
          throw Error('Choose a separate final acceptance test for this retry. Issue and evolution builds require a fresh review instead.');
        }
        const r = await request('start', {...spec,retry_acceptance:retry.control.checked,full_turns:fullTurns.checked, assignments:workers, approved:approval.checked,autoPreview:autoPreview.querySelector('input').checked});
        draft = null;
        if (epoch === ticket) {if(autoPreview.querySelector('input').checked)previewOnReview=r.id;openRun(r.id, r);}
      } catch(e) { error(e); start.disabled = false; }
    };
    // Only open the library on request. Discovery cannot change the current build.
    const picker=node('patterns');
    const summary=small('Auto-detect');
    const browse=button('Patterns',()=>libraryView());
    const suggested=button('Review suggestion',()=>previewPattern(match));
    suggested.hidden=true;
    let match='', routeRevision=0, panelRev=0, active='';
    cwd.addEventListener('input',()=>{active='';});
    const context=()=>({cwd:cwd.value,goal:goal.value,tasks:fields.map(f=>f.task.value)});
    function recommend(){
      const rev=++routeRevision;
      match='';suggested.hidden=true;
      summary.textContent=active?'Pattern · '+active:'Auto-detect';
      if(active||goal.validity.customError)return;
      setTimeout(async()=>{
        if(ticket!==epoch||rev!==routeRevision)return;
        try{
          const res=await request('patterns',context());
          if(ticket!==epoch||rev!==routeRevision)return;
          const item=res.patterns.find(p=>p.id===res.suggested);
          match=res.suggested;
          summary.textContent='Auto-detect · '+(item?item.name+' · '+res.reason:res.reason);
          suggested.hidden=!item;
        }catch(e){if(ticket===epoch&&rev===routeRevision)error(e);}
      },260);
    }
    const closePicker=()=>{
      panelRev++;picker.replaceChildren();form.inert=modesControl.inert=false;
      browse.disabled=false;suggested.disabled=false;error('');
    };
    const panel=(label,...kids)=>{
      error('');form.inert=modesControl.inert=true;browse.disabled=true;suggested.disabled=true;
      picker.replaceChildren(node('box',line(title(label),button('Close',closePicker)),...kids));
      picker.querySelector('button').focus({preventScroll:true});
      picker.scrollIntoView({block:'start'});
      return ++panelRev;
    };
    const valid=rev=>ticket===epoch&&rev===panelRev;
    async function libraryView(){
      if(planningId)return;
      const list=node('stack');
      const rev=panel('Build patterns',small('Choose a draft, or design a reusable sequence of assignments.'),
        line(button('Create pattern',()=>editor({assignments:[{task:'',after:[]}]}),'primary'),
          button('Save current plan',fromPlan),button('Auto-detect',()=>{active='';closePicker();recommend();})),list);
      try{
        const res=await request('patterns',context());
        if(!valid(rev))return;
        if(res.pinned?.id)list.append(line(node('tag',res.reason),button('Remove project pin',async()=>{
          try{
            await request('pin_module',{id:'auto',approved:true,cwd:cwd.value});
            if(valid(rev)){active='';recommend();libraryView();}
          }catch(e){error(e);}
        })));
        for(const item of res.patterns){
          list.append(line(button(item.name,()=>previewPattern(item.id),'pattern-name'),
            small(item.module?item.module.stages.map(s=>s.title).join(' · '):(item.built_in?'Built in':'On this device')+' · '+item.steps+(item.steps===1?' step':' steps')),
            item.id===res.suggested&&node('tag','Suggested')));
        }
      }catch(e){if(valid(rev))error(e);}
    }
    async function previewPattern(id){
      if(planningId||!id)return;
      const details=node('stack');
      const rev=panel('Review pattern',details);
      try{
        const item=await request('pattern',{id});
        if(!valid(rev))return;
        const science=id==='science';
        const actions=line(button('Use pattern',async()=>{
          if(item.assignments.some(w=>w.task.includes('{{goal}}'))&&!goal.value.trim()){
            closePicker();goal.focus();error('Enter a build goal first, then choose this pattern again.');return;
          }
          if(!replaceOK())return;
          try{
            const plan=await request('pattern',{id,goal:goal.value});
            if(!valid(rev))return;
            active=plan.name;closePicker();
            useAgents(plan.assignments.map((w,i)=>({...w,model:fallback,title:plan.module?.stages[i]?.title,module:plan.module?.version})));
            const first=fields[0].task;
            first.scrollIntoView({block:'center'});first.focus({preventScroll:true});
          }catch(e){if(valid(rev))error(e);}
        },'primary'),button(item.built_in?'Make a copy':'Edit pattern',()=>editor(item)),
          button('All patterns',()=>libraryView()));
        if(item.module&&cwd.value.trim())actions.append(button('Pin to this project',async()=>{
          try{
            await request('pin_module',{cwd:cwd.value,id,digest:item.module.digest,approved:true});
            if(valid(rev)){active='';recommend();libraryView();}
          }catch(e){error(e);}
        }));
        if(item.module)details.append(modulePlan(item));
        if(!item.built_in)actions.append(button('Delete',async()=>{
          if(!confirm('Delete “'+item.name+'” from this device? Existing builds will stay unchanged.'))return;
          try{
            await request('delete_pattern',{id,approved:true});
            if(valid(rev)){if(active===item.name)active='';recommend();libraryView();}
          }catch(e){if(valid(rev))error(e);}
        }));
        details.append(line(title(item.name),node('tag',item.built_in?'Built in':'On this device')),
          small('Review the assignment text and files. Your goal and project checks stay in place. You choose models and approve the build separately.'));
        for(const [i,w] of item.assignments.entries()){
          details.append(node('rule',el('strong',{text:(i+1)+' · '+(w.label||w.outputs?.join(', ')||'Worker '+(i+1))+
            (w.after.length?' · After '+w.after.join(', '):' · Starts first')}),node('brief',w.task)));
        }
        details.append(actions);
        if(science){
          const examples=line(button('Try UCI example',()=>{remember();demand();}),
            button('Forecast assignments',()=>{closePicker();team.click();}));
          details.append(node('cap','Electricity forecast example'),examples);
          const data=await request('workflow',{cwd:cwd.value,goal:goal.value});
          if(valid(rev)&&data.project_data)examples.append(button('Use demand.csv',()=>{remember();demand(cwd.value,'project');}));
        }
      }catch(e){if(valid(rev))error(e);}
    }
    function fromPlan(){
      const jobs=read().workers;
      const original=goal.value.trim();
      for(const job of jobs)if(original)job.task=job.task.replaceAll(original,'{{goal}}');
      if(jobs.length===1&&!jobs[0].task&&original)jobs[0].task='{{goal}}';
      editor({assignments:jobs});
    }
    function editor(item){
      if(planningId)return;
      const updating=item.id&&!item.built_in;
      const name=el('input',{maxlength:64,value:updating?item.name:'',placeholder:'e.g. Subscription billing'});
      const terms=el('input',{value:(item.terms||[]).join(', '),placeholder:'e.g. subscriptions, recurring billing'});
      const rows=node('steps'),steps=item.assignments;
      const source=el('select',{'aria-label':'Stage to import'},el('option',{value:'',text:'Choose a step from another pattern'}));
      const importStep=button('Import step',async()=>{
        if(!source.value||steps.length>=4||steps[0].role)return;
        const [id,index]=source.value.split(':');
        try{
          const other=await request('pattern',{id});
          if(!valid(rev)||steps.length>=4)return;
          const {task,label,deliverable,criteria}=other.assignments[Number(index)];
          steps.push({task,label,deliverable,criteria,after:[]});
          draw();
        }catch(e){if(valid(rev))error(e);}
      });
      const unbind=button('Use flexible assignments',()=>{
        steps.forEach(step=>{delete step.role;delete step.outputs;delete step.procedure;});
        draw();
      });
      const importRow=line(source,importStep);
      const addStep=button('Add step',()=>{steps.push({task:'',after:[]});draw();});
      const draw=()=>{
        rows.replaceChildren();
        steps.forEach((step,i)=>{
          const text=el('textarea',{rows:2,maxlength:3000,'aria-label':'Step '+(i+1),'placeholder':'What should this worker deliver?'},step.task);
          text.oninput=()=>step.task=text.value;
          const links=line();
          steps.forEach((_,j)=>{
            if(i===j)return;
            const box=el('input',{type:'checkbox',checked:step.after.includes(j+1)});
            box.onchange=()=>step.after=box.checked?[...step.after,j+1]:step.after.filter(n=>n!==j+1);
            links.append(el('label',{class:'fx-link'},box,'After '+(j+1)));
          });
          const remove=button('Remove',()=>{
            steps.splice(i,1);
            for(const w of steps)w.after=w.after.filter(n=>n!==i+1).map(n=>n>i+1?n-1:n);
            draw();
          });
          const label=el('input',{maxlength:60,value:step.label||''});
          label.oninput=()=>step.label=label.value;
          const output=el('input',{maxlength:300,value:step.deliverable||''});
          output.oninput=()=>step.deliverable=output.value;
          const criteria=el('textarea',{rows:2,maxlength:500,'aria-label':'What to verify'},step.criteria||'');
          criteria.oninput=()=>step.criteria=criteria.value;
          const row=node('rule',line(title('Step '+(i+1)),step.role&&node('tag',step.role),steps.length>1&&remove),
            node('pair',field('Role or step name',label),field('Expected result',output)),text,field('What to verify',criteria),links);
          if(step.role){
            const paths=el('input',{value:step.outputs.join(', ')});
            paths.oninput=()=>step.outputs=paths.value.split(',').map(s=>s.trim());
            row.append(field('Outputs',paths));
          }
          rows.append(row);
        });
        addStep.disabled=steps.length===4||!!steps[0].role;
        importRow.hidden=addStep.disabled;
        unbind.hidden=!steps[0].role;
      };
      draw();
      const save=button('Save pattern',async()=>{
        save.disabled=true;
        try{
          const result=await request('save_pattern',{approved:true,name:name.value,
            id:updating?item.id:undefined,terms:terms.value.split(',').map(s=>s.trim()).filter(Boolean),
            assignments:steps.map(({label,deliverable,criteria,task,role,outputs,after})=>({label,deliverable,criteria,task,role,outputs,after}))});
          if(valid(rev)){recommend();previewPattern(result.id);}
        }catch(e){if(valid(rev))error(e);}
        finally{save.disabled=false;}
      },'primary');
      const rev=panel(updating?'Edit pattern':'New pattern',
        small('Saved on this device. Remove project details and secrets. Use {{goal}} for the next build goal. Match phrases let Simple send these steps to your model.'),
        node('pair',field('Pattern name',name),field('Suggest for these phrases · optional',terms)),
        rows,importRow,small('Up to four assignments per build. Choose dependencies after importing a step. Review criteria are notes. Add test commands when you run the build.'),
        line(unbind,addStep,save,button('Cancel',closePicker)));
      request('patterns',context()).then(data=>{
        if(!valid(rev))return;
        for(const p of data.patterns)for(const [i,step] of p.module.stages.entries()){
          source.append(el('option',{value:p.id+':'+i,text:p.name+' · '+step.title}));
        }
      }).catch(e=>{if(valid(rev))error(e);});
      name.focus();
    }
    recommend();
    const modesControl=modeSwitch(false,()=>{
      if(form.inert)return;
      if((fields.some(f=>f.task.value.trim())||issue||timing.selectedIndex||manual)&&
        !confirm('Simple creates a new plan from your goal. It ignores manual assignments, issue links and schedules. Continue?'))return;
      draft=read();simpleBuild(cwd.value,goal.value);
    });
    body.replaceChildren(node('intro',line(node('cap','Local workspace'),modesControl),line(el('h2',{text:'New build'}),browse,summary,suggested)),picker,form);
    renderHandoff();inspect();
    if(useTeam||new URLSearchParams(location.hash.slice(1)).get('specialists')==='1'){
      window.history.replaceState(null,'',location.pathname+'#tab=factory');
      team.click();
    }
  }

  function details(label, content, open=false) {
    return el('details', {open}, el('summary',{text:label}),content);
  }
  function replayCard(e,r) {
    const picture=el('img',{alt:e.name+' browser step',class:'fx-frame'});
    const info=small(''), screen=node('stack',picture,info);
    const choices=[];
    const rows=[];
    for (const [label,result] of [['Original',e.before],['Combined',e.after]]) {
      if(!result) continue;
      const controls=line();
      for (const [idx,step] of result.steps.entries()) {
        const select=()=>{
          choices.forEach(b=>b.classList.remove('chosen'));
          b.classList.add('chosen');
          picture.hidden=!step.image;
          if(step.image) picture.src='data:image/jpeg;base64,'+step.image;
          info.textContent=label+' · '+(step.action==='uploads'?'Expected '+step.target+' saved':step.action+' '+step.target)+(step.requests?' · '+step.requests+' requests · '+step.saved+' saved':'');
        };
        const b=button((step.passed?'✓ ':'× ')+(idx+1)+' '+step.action,select);
        choices.push(b); controls.append(b);
      }
      rows.push(line(title(label),node(result.passed?'green':'red',result.passed?'Passed':'Failed')),controls);
    }
    choices.at(-1)?.click();
    return node('box',node('cap',e.replay?'Saved browser check':'Browser check'),title(e.name),screen,...rows,
      small(e.replay?'Selected automatically for this project.':!e.qualified?'No repeatable change in the original failure.':
        r.mode==='off'?'Learning is off.':r.savedScenario?'Scenario '+r.savedScenario+'.':'Two failures before and two passes after. Apply to save this scenario.'));
  }
  function issueCard(r){
    const t=r.issue;
    const send=button('Open draft PR',async()=>{
      if(!confirm('Publish the full reviewed files to a new branch on '+t.repo+' and open a draft pull request?\n\n'+r.files.join('\n')))return;
      send.disabled=true;
      try {const {url}=await request('draft',{id:r.id,approved:true});r.draft=url;view(r);}
      catch(e){send.disabled=false;error(e);}
    });
    return node('box',line(title(t.provider==='linear'?'Linear · '+t.number:t.repo+' #'+t.number),node('tag',r.reproduced?'Reproduced twice':'Checking issue')),
      r.baseline && details('Original failure',el('pre',{text:r.baseline})),
      r.draft ? el('a',{href:r.draft,text:'View draft on GitHub ↗',target:'_blank',rel:'noopener'}) :
        !t.provider && r.state==='review' && line(send,small('Publishes changed files and test verdicts. Images and logs stay local. Open the draft before applying locally.')));
  }
  function preview(r) {
    const box = node('box'), heading = title('Local preview');
    const short = id => id ? id.slice(0,10) : 'None';
    async function update(action='delivery', opts={}) {
      error('');
      box.replaceChildren(heading,small(action==='stage'?'Replaying the browser checks…':'Checking the local preview…'));
      try {
        const data = await request(action,{id:r.id, ...opts});
        const t = data.target, id = data.id;
        const controls = line();
        function confirmChange(label, change, percent=0) {
          return button(label, () => {
            const target = change==='rollback' ? (t.canary ? t.stable : t.previous) : id;
            if (confirm(label + '? Local preview only. Revision ' + t.revision +
                ', target ' + short(target) + '. This can affect a running local preview server.'))
              update('delivery_change',{revision:t.revision,bundle:id,change,percent,approved:true});
          });
        }
        box.replaceChildren(heading,small('Static files only. Changes stay on this computer.'),
          line(node('tag','Revision ' + t.revision), small('Stable · ' + short(t.stable))),
          ...(t.canary ? [small('Preview · ' + short(t.canary) + ' · ' + t.percent + '% of local visitors')] : []));
        if (!id) {
          controls.append(button('Stage verified files',()=>{
            if (confirm('Rerun the browser checks and save a local copy of all eligible static assets? This does not start a server.'))
              update('stage',{approved:true});
          }));
        } else {
          box.append(details('Staged files · ' + short(id),el('pre',{text:data.files.join('\n')}),true));
          if (!t.stable) controls.append(confirmChange('Set as baseline','promote'));
          else if (t.canary===id) controls.append(confirmChange('Promote to 100%','promote'),confirmChange('End trial','rollback'));
          else if (!t.canary && id!==t.stable) controls.append(confirmChange('Try with 10%','canary',10));
          else if (!t.canary && t.previous) controls.append(confirmChange('Restore previous','rollback'));
          else if (t.canary) box.append(small('Open the trial build to promote it or end the trial.'));
          if (t.stable) box.append(small('To view these files, run this from the project with the same Kaos database.'),
            el('code',{text:'kaos factory rollout serve --approve'}));
        }
        controls.append(button('Refresh',()=>update()));
        box.append(controls);
      } catch(e) {
        box.replaceChildren(heading,node('red',e.message),button('Reload preview',()=>update()));
      }
    }
    box.append(heading,small('Recheck the browser result before testing a new version on this computer.'),
      button('Inspect staging',()=>update()));
    return box;
  }
  // Leave a way to revoke even after the host closes the pairing panel.
  const remoteBadge = button('Manage review',()=>remoteReview(shared));
  remoteBadge.hidden=true;
  $('fx-new').before(remoteBadge);
  let shared, remoteTimer;
  function reflectSharing(r, data){
    clearTimeout(remoteTimer);
    if(data?.port){
      shared=r;
      const n=data.devices.filter(d=>d.confirmed).length;
      remoteBadge.textContent=data.devices.some(d=>!d.confirmed)?'Pairing request':'Review · '+n+' connected';
      remoteBadge.hidden=false;
    }else if(!data?.other){
      shared=null;remoteBadge.hidden=true;
    }
    if(shared)remoteTimer=setTimeout(async()=>{
      const owner=shared;
      if(!owner)return;
      try{
        const status=await request('remote_review',{id:owner.id});
        if(shared===owner)reflectSharing(owner,status);
      }catch{
        if(shared===owner)remoteBadge.textContent='Check review';
      }
    },4000);
  }

  function remoteReview(r) {
    const dialog = el('dialog',{class:'fx-review', 'aria-label':'Pair a device'});
    const role = el('select',{'aria-label':'Device access'},
      ...Object.entries({observe:'Observe · progress and test results', review:'Review · add verified diff and discussion',
        evidence:'Evidence · add browser screenshots',control:'Control · progress, discussion and optional handoff'})
        .map(([value,text])=>el('option',{value,text})));
    const info = node('stack'), peers = node('stack'), notes = node('stack');
    const note = el('input', {placeholder:'Send a note to reviewers and controllers',maxlength:480});
    const alerts = el('p',{role:'alert'});
    const invite = button('Create invitation',()=>send('invite',{role:role.value}),'primary');
    const stop = button('End review',()=>send('disconnect'));
    const post = button('Send',()=>send('note',{text:note.value}));
    const discussion = node('stack',notes,line(note,post));
    let timer, previous='', queue=Promise.resolve(), invitation='', deadline=0;
    function send(change='status',args={}) {
      clearTimeout(timer);
      queue=queue.then(()=>update(change,args));
    }
    async function update(change,args){
      if(!dialog.open && change==='status')return;
      clearTimeout(timer);
      try {
        const data=await request('remote_review',{id:r.id,change,approved:change!=='status',...args});
        reflectSharing(r,data);
        if(!dialog.open)return;
        alerts.textContent='';
        if(change==='disconnect'){dialog.close();return;}
        if(change==='note')note.value='';
        if(data.invite){invitation=data.invite;deadline=Date.now()+120000;}
        if(!data.inviting || Date.now()>=deadline)invitation='';
        stop.hidden=!data.port;
        invite.disabled=!!data.other;
        const snapshot=JSON.stringify([data.port,data.other,data.devices,data.notes,invitation]);
        if(snapshot===previous)return;
        previous=snapshot;
        info.replaceChildren();peers.replaceChildren();notes.replaceChildren();
        discussion.hidden=!data.devices?.some(d=>d.confirmed&&d.role!=='observe');
        if(data.other){
          info.append(small('Another build has an active review.'),button('Manage that review',()=>{
            dialog.close();openRun(data.other);
          }));
        }
        if(!data.port)return;
        info.append(small('On the second computer, replace user@host with your trusted SSH login.'),
          el('code',{text:'kaos factory connect user@host --port '+data.port}),
          small('Then open http://127.0.0.1:48731/ in a private window. On this computer, use http://127.0.0.1:'+data.port+'/ directly.'),
          small('Review ends at '+new Date(data.expires*1000).toLocaleTimeString()+'. Closing this panel keeps it active.'));
        if(invitation)info.append(field('One-time code · expires in 2 minutes',el('input',{readonly:true,value:invitation,onclick:e=>e.target.select()})));
        for(const d of data.devices){
          const ask=(change,label,question)=>button(label,()=>{
            if(confirm(question+'\n'+d.name+' · '+d.role+' · '+d.device))send(change,{device:d.device});
          });
          peers.append(node('box',line(title(d.name),node('tag',d.controller?'Controller':d.role)),
            el('code',{text:d.device}),d.endorsed&&small('Endorsed a verified diff. Apply remains local.'),line(
              !d.confirmed&&ask('confirm','Confirm ID','Does the full ID match the intended device? Confirm the access shown below.'),
              d.confirmed&&d.role==='control'&&!d.controller&&ask('handoff','Give control','Allow this device to pause or cancel this build and replace any other controller?'),
              button(d.confirmed?'Revoke':'Reject',()=>send('revoke',{device:d.device})))));
        }
        for(const n of data.notes)notes.append(small(n.author+' · '+n.text));
      }catch(e){alerts.textContent=e.message;}
      finally{if(dialog.open)timer=setTimeout(()=>send(),1500);}
    }
    dialog.append(line(title('Pair a device'),button('Close',()=>dialog.close())),
      small('Only this build · '+r.id),el('strong',{text:r.goal}),
      small('Only invite a trusted person. Diffs, images and discussion may contain sensitive information. A new code replaces the previous one.'),
      role,line(invite,stop),info,peers,discussion,alerts);
    dialog.onclose=()=>{clearTimeout(timer);dialog.remove();};
    modal.append(dialog);dialog.showModal();send();
  }

  function assignment(w) {
    return w.label || w.title || w.task.split(/[.\n]/)[0].slice(0,82) || 'Worker '+w.number;
  }

  function activity(r) {
    const done=r.workers.filter(w=>w.state==='finished').length;
    const phase={preparing:'Preparing project copies',building:'Building your project',
      verifying:'Running checks on the combined changes',applying:'Saving and comparing files',publishing:'Creating a draft pull request'};
    return node('planner',line(node('orbit',el('i'),el('i'),el('i'),el('img',{src:'/static/kaos.svg',alt:''})),
      title(phase[r.state]),small(done+' of '+r.workers.length+' assignments finished')),
      node('sweep'),...r.workers.map(w=>{
        const age=Math.max(0,Date.now()/1000-w.last_action);
        const since=age<5?'just now':elapsed(age)+' ago';
        const note=w.state==='finished'?plural(w.files.length,'file')+' · '+w.files.slice(0,4).join(', '):
          w.state==='waiting'?(w.after?.length?'Waiting for '+w.after.map(i=>assignment(r.workers[i-1])).join(', '):'Waiting to start'):
          w.error || (w.actions?plural(w.actions,'action')+' · Last request '+since+' · '+w.activity:'Waiting for the first model response');
        return node('track',chip(w.state),node('progressname',el('strong',{text:assignment(w)}),small(note)),small(modelLabel(w.actual||w.current||w.model)));
      }), r.state==='verifying'&&el('code',{text:r.verify}));
  }

  const targetInfo={
    python:['Model results','Run example','Run the project’s kaos_preview.py in a temporary, offline copy. Changing the sample runs the code again.'],
    forecast:['Forecast','Run forecast','Run the project’s model, evaluator and serving code on synthetic hourly data. Change the example and compare the next 24 hours.'],
    ios:['iPhone Simulator','Open in Simulator','Compile the SwiftUI files with Xcode and launch them on a new, temporary iPhone simulator.'],
    android:['Android Emulator','Open in Emulator','Compile MainActivity.java with the Android SDK and launch it in a new, temporary emulator.'],
    'python-web':['Web app','Run app','Start the Python server on this Mac. The preview uses a temporary copy and a local port.']
  };

  function modelView(report,runtime,rerun) {
    const display=v=>v==null?'—':typeof v==='number'?v.toLocaleString(undefined,{maximumFractionDigits:5}):String(v);
    const metrics=node('metrics',...Object.entries(report.metrics).map(([name,value])=>
      node('key',small(name),el('strong',{text:display(value)}))));
    const columns=[...new Set(report.predictions.flatMap(row=>Object.keys(row)))];
    const table=el('table',{},el('thead',{},el('tr',{},...columns.map(text=>el('th',{text})))),
      el('tbody',{},...report.predictions.map(row=>el('tr',{},...columns.map(key=>el('td',{text:display(Object.hasOwn(row,key)?row[key]:null)}))))));
    const form=el('form',{class:'fx-inputs'});
    if(report.inputs){
      const inputs=Object.entries(report.inputs).map(([key,value])=>{
        const input=el('input',{type:'text',required:true,maxlength:502,value:JSON.stringify(value)});
        form.append(field(key.replaceAll('_',' '),input));
        return [key,input];
      });
      const warning=small('');
      form.append(el('button',{type:'submit',class:'btn primary',text:'Run again'}),warning);
      form.onsubmit=e=>{
        e.preventDefault();
        try{rerun(Object.fromEntries(inputs.map(([key,input])=>[key,JSON.parse(input.value)])));}
        catch{warning.textContent='Use a number, true, false or a quoted string.';}
      };
    }
    return node('changes',small(targetInfo[runtime][2]),form,metrics,report.decision&&line(node('tag','Decision'),el('strong',{text:report.decision})),
      report.total>0&&node('changes',title('Predictions · '+report.predictions.length+' of '+report.total),node('results',table)));
  }

  function launchPanel(r) {
    let {runtime,game}=r.result;
    const panel=node('stage'),ticket=epoch, id=r.id;
    const target=targetInfo[runtime], mobile=['ios','android'].includes(runtime), model=['python','forecast'].includes(runtime);
    const server=runtime!=='static', startText=target?.[1]||(game?'Play game':'Run preview');
    const current=()=>ticket===epoch && modal.open && selected===id;
    const note=target?.[2] || (server?'Runs generated Node code on this Mac in a temporary copy. Requires Node 26+.'+
      (runtime==='node-ws'?' Downloads and verifies ws 8.23.2 from npm.':''):'Runs the generated page from a temporary copy on this computer.');
    const other=(r.result.runtimes||[]).find(k=>k!==runtime);
    const switchDevice=other&&button('Launch '+targetInfo[other][0],()=>{
      previewOnReview=r.id;
      panel.replaceWith(launchPanel({...r,result:{...r.result,runtime:other}}));
    });
    const message=el('div',{role:'status',class:'fx-tag',text:'Checking preview…'});
    panel.append(message);
    function idle(reason){
      panel.replaceChildren(line(title(target?.[0]||(game?'Play locally':'Local preview')),switchDevice,button(startText,()=>update('preview_start'),'primary')),
        reason&&node('block',reason),small(note+' Starting a preview stops any previous one.'));
    }
    async function update(action,inputs){
      if(!current())return;
      clearTimeout(previewTimer);
      if(action!=='preview_status'){
        message.textContent=action==='preview_stop'?'Stopping preview…':mobile?(action==='preview_capture'?'Taking a screenshot…':'Preparing a temporary device…'):model?'Running the example in a fresh project copy…':server?'Preparing files and waiting for the server to return a page…':'Opening the verified page…';
        panel.replaceChildren(message,node('sweep'));
      }
      let waiting=true;
      async function progress(){
        if(!waiting||!current())return;
        const state=await request('preview_status',{id}).catch(()=>null);
        if(!waiting||!current())return;
        if(state?.progress)message.textContent=state.progress+'…';
        previewTimer=setTimeout(progress,1800);
      }
      if(mobile&&action==='preview_start')previewTimer=setTimeout(progress,1000);
      try {
        const {url,report,picture,device,progress:step}=await request(action,{id,runtime,inputs,approved:true});
        waiting=false;
        clearTimeout(previewTimer);
        if(!current())return;
        if(step){
          message.textContent=step+'…';
          previewTimer=setTimeout(()=>update('preview_status'),1800);
          return;
        }
        if(device&&device!==runtime&&device===other){
          panel.replaceWith(launchPanel({...r,result:{...r.result,runtime:other}}));return;
        }
        if(report||picture){
          const stop=button('Stop preview',()=>update('preview_stop'));
          panel.replaceChildren(line(node('green',report?'Example completed':'App launched'),title(target[0]),
            switchDevice,picture&&button('Refresh screenshot',()=>update('preview_capture')),stop),
            report?modelView(report,runtime,data=>update('preview_start',data)):
              node('phone',el('img',{src:'data:image/png;base64,'+picture,alt:target[0]+' screenshot'}),
                node('changes',title('Try it in '+target[0]),small('Use the separate device window to interact with your app. Refresh this screenshot to see the latest screen here.'),small('This temporary device is removed when the preview stops.'))),
            small('One preview at a time · Stops after one hour or when Kaos exits.'));
          if(action==='preview_start')panel.scrollIntoView({block:'nearest'});
          return;
        }
        if(!url)return idle('');
        if(!/^http:\/\/127\.0\.0\.1:\d+\//.test(url))throw Error('Invalid local address.');
        const frame=el('iframe',{src:url,title:'Project preview',sandbox:'allow-scripts allow-same-origin allow-forms',referrerpolicy:'no-referrer'});
        const link=el('a',{class:'btn',href:url,target:'_blank',rel:'noopener noreferrer',text:game?'Play in new tab ↗':'Open in new tab ↗'});
        panel.replaceChildren(line(node('green',server?'●  Server responded':'●  Local preview'),link,
          frame.requestFullscreen&&button('Full screen',()=>frame.requestFullscreen().catch(error)),
          button('Stop preview',()=>update('preview_stop'))),frame,
          small('Temporary copy · Stops in one hour or when Kaos exits. '+(game?'Click inside the game to use the keyboard.':'')));
        if(action==='preview_start' && panel.isConnected)panel.scrollIntoView({block:'center'});
        async function check(){
          if(!current())return;
          try {
            const reply=await request('preview_status',{id});
            if(!current())return;
            if(reply.url!==url)return idle('The preview stopped. You can start it again.');
            previewTimer=setTimeout(check,5000);
          }catch(err){if(current())idle(err.message);}
        }
        previewTimer=setTimeout(check,5000);
      }catch(err){waiting=false;if(current())idle('Preview unavailable. '+err.message);}
    }
    const desired=r.delivery?.targets||[];
    const matches=desired.length===0||desired.some(t=>t.kind==='auto'||t.kind===runtime||
      (t.kind==='node'&&runtime==='node-ws')||(t.kind==='python'&&runtime==='forecast'));
    const auto=previewOnReview===id&&matches&&r.delivery?.ready!==false;
    previewOnReview='';
    update(auto?'preview_start':'preview_status');
    return panel;
  }

  function outcome(r,verified) {
    const info=r.result||{}, skipped=info.skipped||[], saved=r.state==='applied';
    const location=saved?'Saved in '+r.cwd:verified?'This build is in a temporary copy. Apply the files to save it in '+r.cwd:
      r.write_attempted?'Check which files are in '+r.cwd+' before continuing.':'Your project has not been updated.';
    const test=(r.simple?.generated_test?'Worker smoke test':'Test command')+
      (r.exit==null?' did not finish':r.exit!==0?' failed':skipped.length?' skipped part of the run':' passed');
    const gates=r.gates||[];
    const acceptance=gates.some(g=>!g.worker&&g.passed)?'Final acceptance passed':
      r.acceptance?'Final acceptance did not pass':'No independent final acceptance test';
    const changes=r.workers.filter(w=>w.files.length).map(w=>{
      const paths=w.files.filter(p=>r.files.includes(p));
      if(!paths.length)return null;
      const label=w.label||w.title||(paths.some(p=>p.endsWith('index.html'))?'Browser interface':
        paths.some(p=>p.startsWith('server/'))?'Server':paths.some(p=>p.startsWith('shared/'))?'Shared logic':'Assignment '+w.number);
      const summary=(w.reply||'').replace(/[*#`]/g,'').split(/\n\s*\n/)[0].trim();
      return {label,paths,summary:summary.length>300?summary.slice(0,297)+'…':summary};
    }).filter(Boolean);
    const how=!verified?'Resolve the issue above and verify the project before running it.':targetInfo[info.runtime]?.[2] || (info.has_start?'Review package.json and install the required dependencies before running npm start.':
      info.runtime==='static'?'Open the local preview to serve '+info.entry+' on this computer.':
      'Kaos could not find a supported preview. Check the launch instructions and test output before calling this build complete.');
    const heading=info.title || (verified?(r.workers.length===1&&(r.workers[0].label||r.workers[0].title)||plural(r.files.length,'file')+' changed'):'Build needs attention');
    const controls=info.controls||[];
    const unmet=(r.delivery?.targets||[]).filter(t=>!['auto','manual'].includes(t.kind)&&
      !(info.runtimes||[info.runtime]).some(k=>k===t.kind||(k==='node-ws'&&t.kind==='node')||(k==='forecast'&&t.kind==='python')));
    const text=[heading,info.description,location,r.error,test,acceptance,...skipped,r.verify,
      ...changes.map(c=>[c.label,c.summary,c.paths.join(', ')].join('\n')),how,...controls.map(row=>row.join(' · '))].filter(Boolean).join('\n\n');
    const copy=button('Copy summary',async()=>{
      try{await navigator.clipboard.writeText(text);copy.textContent='Copied';}
      catch{panel.append(el('textarea',{readonly:true,rows:8},text));copy.disabled=true;}
    });
    const reasons=new Set(r.workers.map(w=>w.evaluation?.reason));
    const panel=node('delivery',line(node('cap',saved?'Saved build':verified?'Review build':'Build interrupted'),copy),
      el('h2',{text:heading}),info.description&&node('description',info.description),small(location),
      r.error&&node('block',r.error),line(node(verified&&!skipped.length?'green':'tag',test),small(acceptance)),
      reasons.has('runner_capacity')&&node('skip','Kaos skipped specialist scoring for an affected assignment. Check the runner’s storage, memory and file limits before retrying.'),
      reasons.has('different_failures')&&node('skip','The test failed in different ways without a specialist’s change. Kaos left that assignment unscored. Review the test before relying on it.'),
      ...skipped.map(msg=>node('skip',msg)),
      ...(r.delivery?.targets||[]).flatMap(t=>t.missing.map(msg=>node('skip','At planning time · '+msg))),
      ...unmet.map(t=>node('skip',t.label+' was planned but the required preview files are missing. Review the plan and run the project manually.')),
      verified&&!r.error&&info.runtime&&info.runtime!=='none'&&launchPanel(r),
      info.handoffs?.length>0&&details('Module review · '+info.handoffs.length+' stages',
        node('stack',small('A delivered file can still fail a behavior check. Verify each item before release.'),
        ...info.handoffs.map(s=>node('rule',line(el('strong',{text:s.title}),small(s.delivered?'File hash recorded':'Review required')),s.output&&small(s.output),s.proof&&small(s.proof))))),
      controls.length>0&&node('controls',...controls.map(([action,key,touch])=>node('key',el('strong',{text:action}),small(key),touch&&small(touch)))),
      verified&&node('route',title('How to run it'),how,info.instructions&&el('pre',{text:info.instructions}),info.readme&&small('See README.md in the project for instructions.')),
      changes.length>0&&node('changes',title(verified?'What changed':'Changes prepared'),...changes.map(c=>
        node('change',el('strong',{text:c.label}),c.summary&&small(c.summary),node('files',...c.paths.map(p=>el('code',{text:p})))))),
      details('Original request',node('task',r.goal)));
    return panel;
  }

  function view(r) {
    evolutionFolder=()=>r.cwd;
    steps(r);
    const w = r.workers, count = r.files.length;
    const verified = ['review','applied'].includes(r.state);
    const recurring = (r.learned || []).filter(rule=>!r.candidates.some(c=>c.title===rule.title&&c.proof.path===rule.file));
    const learnedBy = one => [...r.candidates.filter(c => one.files.includes(c.proof.path)),
      ...recurring.filter(rule=>one.files.includes(rule.file))];
    const assessed=w.filter(one=>one.evaluation);
    const contributions=assessed.length?node('box',line(title('Independent evaluation'),node('tag',assessed.filter(x=>x.evaluation.verdict==='verified').length+' of '+assessed.length+' verified')),
      node('chain',...assessed.map(x=>node('proof',small(x.title),node(x.evaluation.verdict==='verified'?'green':'tag',
        ({runner_capacity:'Runner out of resources · no score',different_failures:'Different failures without this change · no score'})[x.evaluation.reason] ||
        ({verified:'Passed twice · failed twice without this change',failed:'Acceptance failed',unattributed:'Model changed · no credit',inconclusive:'Contribution unclear'})[x.evaluation.verdict])))),
      small(reviewMessage())):null;
    function reviewMessage(){
      if(assessed.every(x=>x.evaluation.verdict==='inconclusive'))return 'This build will not affect specialist rankings.';
      if(!verified)return 'Kaos records credit only for applied builds.';
      return (r.state==='applied'?'Applied results count toward future selections.':'Apply the reviewed patch to save evidence for future selections.')+
        ' A verified contribution alone cannot activate a new rule.';
    }
    const violations = w.reduce((n, one) => n + one.hits,0);
    const repaired = w.reduce((n, one) => n + (one.repaired || 0),0);
    const flow = node('flow',
      node('flowcard',node('cap',w.length > 1 ? '01 · Workers' : '01 · Worker'),el('b',{text:w.filter(one=>one.state==='finished').length+' of '+ w.length+' finished'})),
      node('flowcard',node('cap','02 · Repairs'),el('b',{text:violations ? repaired + ' of ' + violations + ' fixed' :
        r.mode==='off' ? 'Learning off' : live(r) ? 'Checking edits' : 'No violations'})),
      node('flowcard',node('cap','03 · Test suite'),el('b',{text:r.exit == null ? 'Waiting' : r.exit===0 ? r.result?.skipped?.length?'Some checks skipped':'Passed' : 'Failed'})),
      node('flowcard',node('cap','04 · Learning'),el('b',{text:r.learned ? plural(r.learned.length, 'check') + ' saved' :
        live(r) ? 'Evaluating' : plural(r.candidates.length,'new check')})));
    flow.classList.toggle('active',live(r));
    const reviewing = r.state === 'review';
    const resumable = ['paused','interrupted'].includes(r.state) && r.resumable;
    async function transition(action,e) {
      e.target.disabled=true;
      try { openRun(r.id,await request(action,{id:r.id,approved:true})); }
      catch(err){error(err);e.target.disabled=false;}
    }
    const pause = ['building','preparing'].includes(r.state) &&
      (r.pausing ? small('Pausing after active workers finish') : button('Pause',e=>transition('pause',e)));
    const primary = resumable ? button('Resume build',e=>transition('resume',e),'primary') : reviewing ? button('Apply ' + plural(count,'file'), async e => {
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
      const status = one.error || (['running','retrying'].includes(one.state) ? one.activity || 'Reading project' : '');
      const attempt=one.attempts?.at(-1);
      async function intervene(change){
        if(!confirm(change==='cancel'?'Discard this worker’s edits? Other independent workers can finish. The build will require a new plan.':'Discard this attempt and start over with '+one.fallback+' using the remaining budget?'))return;
        try {await request('worker_control',{id:r.id,number:i+1,change,token:attempt.active});}
        catch(e){error(e);}
      }
      return node('unit',
        line(node('number',String(i+1).padStart(2,'0')),el('strong',{text:modelLabel(one.actual || one.current || one.model)}),chip(one.state)),
        one.role&&line(node('cap',one.title||one.role),node('tag',one.procedure)),
        one.role&&small('Owns '+one.outputs.join(', ')),
        one.artifacts&&small('Output digest · '+one.artifacts.digest.slice(0,16)),
        details('Assignment',node('task',one.task)),
        one.checkpoint && node('green','✓ Checkpoint saved'),
        one.route && node('route', node('cap','Model selection · ' + one.route.category),
          el('strong',{text:modelLabel(one.route.selected) + ' · ' + one.route.reason}),
          ...Object.entries(one.route.scores).map(([key,v])=>small(modelLabel(key) + ' · ' +
            (v.trials ? v.passed+' of '+v.trials+' accepted' : 'No matching trials')))),
        one.after?.length > 0 && node('tag', 'After worker ' + one.after.join(' + ')),
        ...(one.attempts || []).map((a,j) => a.acceptance ?
          details((j?'Replacement':'Attempt 1') + ' · ' + modelLabel(a.model) + ' · Acceptance ' +
            (a.acceptance.passed?'passed':'failed'), el('pre',{text:a.acceptance.output || 'Exit ' + a.acceptance.exit})) :
          a.error && node('red',modelLabel(a.model) + ' · ' + a.error)),
        status && small(status),
        attempt?.active && r.state==='building' && line(button('Cancel assignment',()=>intervene('cancel')),
          one.fallback && attempt.slot===1 && button('Reassign to '+modelLabel(one.fallback),()=>intervene('reassign'))),
        one.files.length > 0 && node('files', one.files.map(file=>r.patch ?
          button(file, () => {
            const match = Array.from(patch.children).find(child => child.className === 'hunk' &&
              child.textContent.startsWith('diff --git ') && child.textContent.endsWith(' b/' + file));
            patch.closest('details').open = true;
            (match || patch).scrollIntoView({block:'start'});
          }, 'fx-file') : el('code',{text:file}))),
        ...(one.attempts?.length ? one.attempts : [one]).map((a,j) => a.usage?.calls > 0 &&
          small((one.attempts?.length>1 ? 'Attempt ' + (j+1) + ' · ' : '') + plural(a.usage.calls,'model call') + ' · ' + total(a.usage))),
        one.checked > 0 && small(plural(one.checked,'check execution') + ' · ' + plural(one.hits,'violation')),
        verified && r.mode !== 'off' && !one.repaired && !learnedBy(one).length && node('amber','No new check proven'),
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
    const passed = !(r.browser||[]).some(b=>!b.after.passed) && !(r.gates || []).some(g=>!g.passed) && r.exit === 0 && !r.report?.problems.length;
    const learned = node('box',line(title('Learning'),node('tag',modes[r.mode])),
      rules(r), ...r.candidates.map(c => {
        const saved = r.learned?.find(l=>l.file === c.proof.path && l.title === c.title);
        return node('proof', node('cap',saved ? (saved.status==='active' ? 'Active' : 'Pending approval') : 'Proposed'),
          el('strong',{text:c.title}),small(c.proof.path),
          c.proof.extension && node('route',node('cap','Coverage revision ' + c.proof.extension.revision),
            el('strong',{text:'Extends ' + c.proof.extension.title}),
            small('The previous check still catches its original bug. It passed twice before this fix. Both tests stay in the project.')), c.proof.before_failures ?
            line(node('red','2 failed before'),node('green','2 passed after')) :
            small('Violation found before the edit and absent afterward.'));
      }), ...recurring.map(rule=>node('proof',node('cap','Repeated change · Pending approval'),
          el('strong',{text:rule.title}),small(rule.scope),
          small('Two applied builds changed this call in different files. Review both examples in Learning before enabling the check.'))),
      !recurring.length && !r.candidates.length && !r.browser?.some(b=>b.qualified) && r.mode !== 'off' && small(live(r) ?
        'New checks require evidence from the combined changes.' : 'No new check qualified.'),
      r.candidates.length > 0 && reviewing && small(r.mode === 'review' ?
        'Applying sends these checks to Learning for approval.' : 'Applying saves these checks and the test command for future builds.'));
    const expanded = [...body.querySelectorAll('details')].map(d=>d.open);
    const again=(reviewing||r.unconfirmed)&&!r.issue&&button('Recheck on current files',async()=>{
      if(!confirm('Run the saved patch and test commands in a fresh copy of the current project? Review the result before applying.'))return;
      try{const next=await request('recheck',{id:r.id,approved:true});openRun(next.id,next);}
      catch(err){error(err);}
    });
    const finished=verified||r.state==='failed';
    const intro=node('intro', line(chip(r.state),!finished&&small(r.cwd),pause,again,primary),r.reconciled&&small('Independent edits to the same file were combined. Review the merged diff.'),r.recheck_of&&small('Rechecked from '+r.recheck_of),!finished&&node('summary',r.goal),
      line(small(elapsed((r.finished || Date.now()/1000) - r.started)), r.usage.calls>0&&small(plural(r.usage.calls,'model call')),
        button('Pair a device',()=>remoteReview(r)),
        assessed.length>0 && ['applied','failed'].includes(r.state) &&
          button('Review specialists',()=>specialistEvolution.open(r.cwd,'specialists',assessed[0].evaluation.key)),
        r.usage.calls>0&&small(total(r.usage)), r.usage.usd != null && small('$' + r.usage.usd.toFixed(4))));
    const evidence=node('evidence', flow, ...(resumable ? [node('route',title('Resume from saved work'),
        small(w.filter(x=>x.checkpoint).length + ' of ' + w.length + ' patches saved. Resume approves running unfinished work and tests with the same models and commands.'),
        el('code',{text:[r.verify,r.acceptance,...w.map(x=>x.acceptance)].filter(Boolean).join(' · ')}))] : []),
      ...(contributions?[contributions]:[]),node('grid',node('work',!finished&&r.error && node('block',r.error), r.issue && issueCard(r),...(r.browser||[]).map(e=>replayCard(e,r)),title('Workers'), ...workers,
        r.patch && details('Combined patch · ' + plural(count,'file'),patch,!live(r))),
      node('aside',node('box',line(title('Verification'),r.report && node(!passed?'red':r.state==='verifying'?'tag':'green', !passed?'Failed':r.state==='verifying'?'Running':verified?r.result?.skipped?.length?'Skips':'Passed':'Incomplete')),
        r.simple?.pattern&&small('Planned with '+r.simple.pattern),
        r.simple?.generated_test&&small('Worker-written smoke test.'+(r.acceptance?'':' This build has no independent acceptance test.')),
        el('code',{text:r.verify}), !r.report ? small(live(r)?'Waiting for the combined patch.':'Verification did not complete.') :
          small((r.report.checked ? plural(r.report.checked,'saved check') + ' run · ' : '')+'exit ' + r.exit),
        ...(r.report?.problems || []).map(p=>node('red',p)),
        r.report?.recovered?.length > 0 && small('Recovered from local proof · ' + r.report.recovered.join(', ')),
        ...(r.gates || []).map(g => node('proof',
          node(g.passed?'green':'red',(g.worker?'Worker ' + g.worker:'Final') + ' acceptance ' + (g.passed?'passed':'failed')),
          el('code',{text:g.worker?w[g.worker-1].acceptance:r.acceptance}),
          g.output && details('Output',el('pre',{text:g.output})))),
        r.output && details('Test output',el('pre',{text:r.output}), !passed)),
        ...((r.state==='applied' && r.browser?.length && !r.error) ? [preview(r)] : []),
        learned, node('box', small(reviewing?'Review the combined diff. Apply writes the patch to your project.':
          live(r)?'You can leave this view while the build runs.': r.state==='applied'?'Files updated locally. No commits created.' :r.write_attempted?'Inspect the project before retrying.':'Project files unchanged.'),
          reviewing && button('Edit plan',()=>edit(r))))));
    const retry=r.recovery, reason=r.diagnosis||retry;
    if(reason){
      const names={dependency:'Check imports and missing names',interface:'Check types and public interfaces',syntax:'Check source syntax',behavior:'Check the requested behavior'};
      const label=retry?.status==='passed'?'Retry passed verification':retry?.status==='running'?'Retrying the failed build':
        retry?'Retry stopped':'Acceptance needs attention';
      const category={dependency:'a missing name or dependency',interface:'an interface or input error',syntax:'a syntax error',behavior:'unexpected behavior'};
      const info=node('box',line(title(label),node(retry?.status==='passed'?'green':'tag',retry?'1 of 1 retries':'No automatic retry')));
      if(retry){
        const kept=w.filter(one=>!retry.rerun.includes(one.number)).map(one=>one.number);
        const reported=category[retry.category]||'an error';
        info.append(small('The first acceptance test reported '+reported+'. '+(retry.status==='passed'?'The new build passed the project and acceptance checks.':'The original budget still applies.')),
          line(node('tag','Retry · '+retry.rerun.map(i=>'Worker '+i).join(', ')),kept.length>0&&node('green','Kept · '+kept.map(i=>'Worker '+i).join(', '))));
      }
      if(r.diagnosis)info.append(small((reason.worker?'Worker '+reason.worker+' · ':'No single worker identified. ')+(names[reason.category]||'Review the evidence')+'.'));
      intro.append(info);
    }
    body.replaceChildren(intro,...(finished?[outcome(r,verified),details('Build details · workers, patch and tests',evidence,!verified || !!r.issue)]:
      live(r)?[activity(r),evidence]:[evidence]));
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
    if (planningId || preserved) { preserved = false; return; }
    const requested = new URLSearchParams(location.hash.slice(1)).get('run');
    try {
      latest = (await request('history')).runs;
      const forecast=new URLSearchParams(location.hash.slice(1)).get('forecast');
      if(forecast) {
        window.history.replaceState(null,'',location.pathname+'#tab=factory');
        return demand('', 'sample', forecast==='new'?'':forecast);
      }
      if(new URLSearchParams(location.hash.slice(1)).get('specialists')==='1')return edit();
      const after = latest.find(live) || latest.find(r=>r.id === (selected || requested)) || (!draft && latest.find(r=>['review','paused','interrupted'].includes(r.state)));
      if (after) openRun(after.id); else newBuild();
    } catch(e) { error(e); }
  }
  for (const id of ['factory-head','factory-home','factory-side']) $(id).onclick = show;
  window.addEventListener('kaos-checks', async e=>{
    if(planningId||preserved)return show();
    const {cwd,text}=e.detail;
    modal.showModal();
    const token=reset();
    try{latest=(await request('history')).runs;}catch(err){error(err);}
    if(token!==epoch)return;
    const current=draft?.cwd===cwd?draft:{cwd,goal:'',workers:[{task:''}]};
    edit(current,text);
  });
  window.addEventListener('kaos-open-build',async e=>{
    if(planningId||preserved)return show();
    modal.showModal();
    try {latest=(await request('history')).runs;await openRun(e.detail);}
    catch(err){error(err);}
  });
  $('fx-new').onclick = () => {draft = null; newBuild();};
  $('fx-close').onclick = () => modal.close();
  modal.onclose = () => {
    if (modal.open) return;
    if (planningId) { preserved = true; return; }
    epoch++; clearTimeout(timer); clearTimeout(previewTimer); previewOnReview='';
  };
})();
