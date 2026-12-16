'use strict';
// A project preference is separate from the current build and from project learning.
// Never insert report text as HTML or infer promotions from a score in the client.
const specialistEvolution = (() => {
  const modes = {
    off: ['Off', 'Skip evolution for this project. Ordinary tests still run.'],
    evaluate: ['Evaluate', 'Measure which changes helped. Keep the current procedure.'],
    review: ['Review', 'Evaluate and suggest improvements. You choose what to adopt.'],
    auto: ['Automatic', 'Apply qualified improvements to future drafts after independent checks.'],
  };
  const labels = {
    evaluating:'Baseline', active:'Active', frozen:'Frozen', retired:'Retired',
    rollback:'Rolled back', review:'Needs review',
    configure:'Project controls saved', freeze:'Frozen', unfreeze:'Unfrozen',
    restore:'Baseline restored', retire:'Retired', promote:'Version promoted',
    accept:'Marked helpful', reject:'Marked unhelpful', withdraw:'Feedback withdrawn',
  };
  const box = (cls,...kids) => el('div',{class:'evo-'+cls},...kids);
  const note = text => el('p',{text});
  const row = (...kids) => box('row',...kids);
  const caption = text => el('span',{class:'evo-caption',text});
  const button = (text, onclick, cls='') => el('button',{type:'button',class:'btn '+cls,text,onclick});
  const date = at => new Date(at*1000).toLocaleString(undefined,{month:'short',day:'numeric',hour:'numeric',minute:'2-digit'});
  const name = item => item.label || item.title || item.role;
  const idLabel = value => value?.slice(-8);
  const version = value => value==='science/3'?'Baseline':value;
  const pathText = path => path.split(/[\\/]/).filter(Boolean).at(-1)||path;
  const levelKey = 'kaos.hide-specialist-levels';
  let hideLevels = false;
  try { hideLevels = localStorage.getItem(levelKey)==='1'; } catch { /* In-memory setting. */ }

  function open(initial=cur?.info?.cwd || $('cwd').value.trim(), tab='', key='') {
    if ($('evo')) return;
    const dialog=el('dialog',{id:'evo','aria-labelledby':'evo-title'});
    const close=button('×',()=>dialog.close(),'evo-close');
    close.setAttribute('aria-label','Close specialist evolution');
    const heading=el('h2',{id:'evo-title',text:'Specialist evolution'});
    const folder=box('folder'), nav=el('nav',{'aria-label':'Specialist evolution views'});
    const content=box('content'), message=el('div',{role:'status','aria-live':'polite'});
    const surface=box('surface',box('header',row(mark(),caption('Software factory')),heading,folder,close),nav,content);
    dialog.append(surface,message);
    document.body.append(dialog);
    let cwd=initial, data=null, saving=false, expand='';
    const announce=(text,bad=false)=>{
      message.className=bad?'evo-error':'evo-notice';
      message.textContent=text;
    };
    dialog.oncancel=e=>{if(saving)e.preventDefault();};
    dialog.onclose=()=>dialog.remove();
    dialog.showModal();

    async function load(path) {
      cwd=path;
      data=null;
      announce('');
      nav.replaceChildren();
      const picker=button('Change project',async()=>{
        try {
          const result=await api('pick-folder',{});
          if(!result.path || !dialog.open || saving)return;
          key=''; load(result.path);
        } catch {
          // The browser build has no native directory picker.
          const path=el('input',{'aria-label':'Project folder',value:cwd,required:true});
          const view=button('View project',()=>{
            if(path.reportValidity()){key='';load(path.value.trim());}
          });
          path.onkeydown=e=>{if(e.key==='Enter')view.click();};
          folder.replaceChildren(row(path,view));
          path.focus();
        }
      }, 'evo-link');
      const project=el('details',{},el('summary',{text:pathText(cwd)||'No project selected',title:cwd}),note(cwd));
      folder.replaceChildren(project,picker);
      const empty=text=>content.replaceChildren(box('empty',note(text),
        button('Choose folder',()=>picker.click(),'primary')));
      if(!cwd)return empty('Choose an existing project to see its results and manage automatic evaluation.');
      content.replaceChildren(note('Reading local evidence…'));
      try {
        const result=await api('factory',{action:'evolution_dashboard',cwd});
        if(!dialog.open || cwd!==path)return;
        data=result;
        if(!tab)tab=data.specialists.length?'specialists':'controls';
        render();
      } catch(e) { if(cwd===path)empty(e.message); }
    }
    async function save(change,fields={}) {
      if(saving || !data || !dialog.open)return;
      saving=true;
      surface.inert=true;
      announce('Saving…');
      try {
        data=await api('factory',{action:'manage_evolution',cwd,change,...fields,approved:true});
        expand=fields.run||'';
        window.dispatchEvent(new CustomEvent('kaos-evolution-change',{detail:{cwd}}));
        announce(labels[change]+' · '+(modes[data.policy.mode]?.[0]||'Off'));
        render();
        if(expand)content.querySelector('.evo-record[open]')?.scrollIntoView({block:'nearest'});
      } catch(e) {announce(e.message,true);}
      finally {surface.inert=false;saving=false;}
    }
    function switchTab(next) {
      tab=next;expand='';
      announce('');
      render();
      nav.querySelector('[aria-current]')?.focus({preventScroll:true});
    }
    function render() {
      const tabs={specialists:'Specialists',controls:'Controls',activity:'Activity'};
      nav.replaceChildren(...Object.entries(tabs).map(([id,text])=>{
        const link=button(text,()=>switchTab(id));
        if(id===tab)link.setAttribute('aria-current','page');
        return link;
      }));
      if(tab!=='controls'){
        const policy=button(modes[data.policy.mode][0],()=>switchTab('controls'),'evo-mode');
        policy.title='Project controls';
        nav.append(policy);
      }
      content.replaceChildren(tab==='controls'?controls():tab==='activity'?activity():specialists());
      dialog.scrollTop=0;
    }

    function controls() {
      const policy=data.policy, disabled=S.prefs.learning==='off';
      const choices=el('fieldset',{class:'evo-choices'},el('legend',{text:'For this project'}));
      const limit=el('input',{type:'number',required:true,min:1,max:100,step:1,value:policy.limit||8});
      const budget=box('budget',el('label',{},'Daily evaluation limit',limit),
        note(policy.used+' used today · One evaluation per eligible worker. Resets at 00:00 UTC.'));
      const apply=button('Save controls',submit,'primary');
      const section=caption('Current setting'), selected=el('h3');
      let mode=policy.mode;
      function sync() {
        limit.disabled=mode==='off';
        selected.textContent=modes[mode][0];
        section.textContent=mode!==policy.mode || (!limit.disabled && Number(limit.value)!==policy.limit)?
          'Unsaved · currently '+modes[policy.mode][0]:'Current setting';
        apply.disabled=disabled && mode!=='off';
        apply.textContent=mode==='off'?'Turn off for this project':'Save controls';
      }
      function submit(){
        if(!limit.disabled&&!limit.reportValidity())return;
        save('configure',{mode,limit:mode==='off'?0:Number(limit.value)});
      }
      for(const [value,[title,summary]] of Object.entries(modes)) {
        const radio=el('input',{type:'radio',name:'project-evolution',value,checked:value===mode,
          'aria-label':title,disabled:disabled&&value!=='off',onchange:()=>{mode=value;sync();}});
        choices.append(el('label',{},radio,box('copy',el('strong',{text:title}),note(summary))));
      }
      limit.oninput=sync;
      sync();
      const intro=disabled?'Project learning is off. Enable it in Settings before turning on evolution.':
        !policy.configured?'No project preference yet. Simple starts with evolution off. Advanced can opt in per build.':
        'This setting applies to eligible Simple builds and limits what Advanced can enable.';
      return box('controls',choices,
        box('settings',section,selected,note(intro),
          budget,note('Kaos repeats your final test in temporary copies. Automatic checks also require Automatic learning.'),
          apply));
    }

    function specialists() {
      const items=data.specialists;
      if(!items.length)return box('empty',el('h3',{text:'No specialist results yet'}),
        note('Use different commands for verification and final acceptance. Kaos compares the project with and without each eligible change. Verified contributions appear after you apply the build.'),
        button('Set up evaluation',()=>switchTab('controls'),'primary'));
      let current=items.find(x=>x.id===key)||items[0];
      const list=box('list'), details=box('details');
      const compact=el('select',{'aria-label':'Project specialist',onchange:()=>choose(items.find(x=>x.id===compact.value))});
      const filter=el('input',{type:'search',placeholder:'Find a specialist','aria-label':'Find a specialist'});
      const toggle=button('',()=>{
        hideLevels=!hideLevels;
        try {localStorage.setItem(levelKey,hideLevels?'1':'0');} catch { /* In-memory setting. */ }
        draw();
      },'evo-link');
      function choose(item) {
        current=item;
        key=item.id;filter.value='';expand='';
        announce('');
        draw();
        if(matchMedia('(max-width:700px)').matches)dialog.scrollTop=0;
      }
      function draw() {
        const term=filter.value.trim().toLowerCase();
        const rows=items.filter(x=>[name(x),x.path,x.model,x.id].some(v=>v?.toLowerCase().includes(term)));
        if(!rows.includes(current)){current=rows[0];expand='';}
        compact.replaceChildren(...items.map(item=>el('option',{value:item.id,
          selected:item===current,text:name(item)+(hideLevels?'':' · Lv '+item.level)})));
        toggle.textContent=hideLevels?'Show levels':'Hide levels';
        list.replaceChildren(...rows.map(item=>{
          const b=button('',()=>choose(item),'evo-pick');
          b.setAttribute('aria-pressed',String(current===item));
          b.append(row(el('strong',{text:name(item)}),
            ...(!hideLevels?[el('span',{class:'evo-badge',text:'Lv '+item.level})]:[])),
            note(item.path || idLabel(item.id)),
            el('small',{text:(labels[item.status]||item.status)+' · '+item.model}));
          return b;
        }));
        details.replaceChildren(current?inspector(current):note('No specialists match your search.'));
      }
      filter.oninput=draw;
      draw();
      return box('split',box('rail',items.length>3&&filter,list,compact,toggle),details);
    }

    function inspector(item) {
      const {verified,failed,candidate,retired,frozen}=item;
      const manage=(action,extra={})=>save(action,{key:item.id,...extra});
      const meter=box('level',caption('Level '+item.level),
        row(...Array.from({length:5},(_,i)=>el('i',{class:i<item.level?'filled':''}))));
      const heading=box('hero',row(caption(labels[item.status]||item.status),!hideLevels&&meter),
        el('h3',{text:name(item)}),note([item.model,item.path].filter(Boolean).join(' · ')),
        box('stats',...[[verified,'Verified'],[failed,'Failed'],[item.score??'Pending','Score / 100']].map(
          ([v,k])=>box('stat',el('b',{text:String(v)}),el('small',{text:k})))));
      const recent=item.recent, target=recent?.next_level;
      const explanation=el('details',{},el('summary',{text:'How Kaos evaluates this specialist'}),
        note('Kaos repeats the final test with and without the change. Repeated inputs count once. A level describes the evidence for this project and model. It grants no permissions.'),
        note('Scoring weighs completion (40%), repeatability (20%), regression checks (20%), efficiency (10%) and feedback (10%). The score uses up to 50 distinct inputs from the last 90 days. Level 1 needs five verified changes and two qualifying evaluations.'),
        recent?.deliveries
          ? note(recent.verified+' of '+recent.deliveries+' recent deliveries verified ('+recent.pass_percent+'%). Changing one result would move that rate by '+recent.one_result_points+' percentage points.')
          : note('No recent deliveries. Earlier results remain in the history.'),
        ...(!hideLevels&&target?[note('Level '+target.level+' requires '+target.verified+' verified deliveries and a score of '+target.score+' or higher in two consecutive evaluations.')]:[]),
        ...(!hideLevels?item.levels.slice().reverse().map(change=>row(caption('Level '+change.level),
          note('Score '+change.score+' · '+date(change.at)))):[]));
      const actions=row();
      const confirmAction=(action,text,question,extra={})=>button(text,()=>{
        if(confirm(question))manage(action,extra);
      });
      if(!retired) {
        actions.append(frozen?button('Unfreeze',()=>manage('unfreeze')):
          button('Freeze',()=>manage('freeze')),
          confirmAction('retire','Retire','Retire this specialist for future drafts? Its history will remain available.'));
      }
      if(retired || item.status==='rollback' || item.active)
        actions.append(confirmAction('restore','Restore baseline','Return to the baseline procedure for future drafts?'));
      const procedure=box('version',row(caption('Procedure'),el('code',{text:version(item.version)}),actions));
      if(frozen||retired)procedure.append(note('Future builds use the standard draft. Previous results stay here.'));
      if(item.stale)procedure.append(note('These results are over 90 days old. A fresh evaluation is required.'));
      if(item.status==='rollback')procedure.append(note('An evaluation or review failed. Kaos uses the standard draft until you restore the baseline.'));
      if(item.rule){
        const rule=box('rule',caption(candidate?'Proposed correction':'Active correction'),
          row(el('code',{text:item.rule.target}),'→',el('code',{text:item.rule.replacement})),
          note('Verified in two files and confirmed on '+item.confirmations+' new '+(item.confirmations===1?'input.':'inputs.')),
          note('Kaos can correct this call in future drafts. Edit approval and project checks still apply.'));
        if(candidate && ['review','auto'].includes(data.policy.mode) && S.prefs.learning!=='off'){
          const approve=confirmAction('promote','Promote version','Use this correction on eligible drafts in this project?',{candidate});
          approve.classList.add('primary');
          rule.append(approve);
        }
        procedure.append(rule);
      }
      const evidence=box('evidence',caption('Recent results'));
      const records=item.evidence || [];
      for(const r of records) {
        const passed=r.verdict==='verified';
        const verdict=el('span',{class:passed?'evo-pass':'evo-fail',text:passed?'Verified':'Failed'});
        const record=el('details',{class:'evo-record',open:r.run===(expand||item.latest)},
          el('summary',{},verdict,el('small',{text:date(r.at)}),el('code',{text:idLabel(r.run),title:r.run})),
          note(passed&&r.repeat&&r.control?'Passed twice with this change. Failed twice without it.':
            passed?'The project accepted this contribution.':'The independent acceptance test failed.'),
          el('small',{text:version(r.version)+' · '+(r.efficient?'Within efficiency target':'Efficiency target unconfirmed')}));
        if(passed) {
          const review=row();
          if(r.feedback)review.append(note(labels[r.feedback]),button('Withdraw',()=>manage('withdraw',{run:r.run}),'evo-link'));
          else review.append(note('Was this change helpful?'),
            button('Yes',()=>manage('accept',{run:r.run})),button('No',()=>{
              if(!item.active||confirm('Negative feedback also restores the baseline for this specialist. Continue?'))
                manage('reject',{run:r.run});
            }));
          record.append(review);
        }
        evidence.append(record);
      }
      return box('inspector',heading,explanation,procedure,evidence);
    }

    function activity() {
      const index=new Map(data.specialists.map(item=>[item.id,item]));
      if(!data.history.length)return box('empty',el('h3',{text:'No activity yet'}),
        note('Changes to project controls, feedback and specialist versions appear here.'));
      return box('events',...data.history.map(event=>{
        const item=index.get(event.key);
        return box('event',el('time',{text:date(event.at)}),box('copy',
          el('strong',{text:labels[event.action]||event.action}),
          note(item?[name(item),item.path].filter(Boolean).join(' · '):'Project')),
          event.version&&el('code',{text:version(event.version)}));
      }));
    }
    load(initial);
  }
  return {open};
})();
