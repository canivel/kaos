'use strict';
(() => {
  const dialog=$('phone-pair'), body=$('phone-content'), error=$('phone-error');
  const buttons=[$('phone-head'),$('phone-home')];
  const action=(text,onclick,cls='btn')=>el('button',{text,onclick,class:cls,type:'button'});
  const line=(text,tag='p')=>el(tag,{text});
  let qr, grant, port, timer, serial=0, previous='', linked, fromHome, sending=false;
  let projectFolder;
  const target = () => fromHome ? {cwd:projectFolder ?? $('cwd').value.trim()} : {id:cur?.id};
  const apps=$('phone-apps');
  const names={slack:'Slack',whatsapp:'WhatsApp',telegram:'Telegram',discord:'Discord'};
  const actions={start:'Start a new task',update:'Send a follow-up',stop:'Stop this task'};
  const selected=()=>linked?{id:linked}:target();
  function setupApps() {
    const choose=el('select',{'aria-label':'Messaging app'},
      ...Object.entries(names).map(([value,text])=>el('option',{value,text})));
    const fields=el('div',{class:'app-fields'});
    const transport=el('select',{name:'transport','aria-label':'Connection method'});
    function method(){
      const direct=['slack','telegram'].includes(choose.value);
      transport.replaceChildren(
        ...(direct?[el('option',{value:'direct',text:choose.value==='slack'?'Socket Mode · direct':'Long polling · direct'})]:[]),
        el('option',{value:'webhook',text:'Webhook · existing HTTPS forwarder'}));
      transport.hidden=!direct;
      configure();
    }
    function configure(){
      const direct=transport.value==='direct';
      const app=choose.value;
      const input=(name,text,type='text',placeholder='')=>el('label',{},text,
        el('input',{name,type,required:true,placeholder,autocomplete:'off',spellcheck:'false'}));
      const replies=el('input',{type:'checkbox',name:'replies'});
      const extra=el('div',{class:'app-fields'});
      replies.onchange=()=>extra.replaceChildren(...(replies.checked && !(direct && app==='telegram')?[
        input('token',app==='whatsapp'?'Access token':'Bot token','password'),
        ...(app==='whatsapp'?[input('version','Graph API version')]:[])
      ]:[]));
      fields.replaceChildren(
        line(!direct?'Forward only the temporary webhook URL using an existing trusted HTTPS endpoint.':
          app==='slack'?'Use a dedicated Slack app with Socket Mode and message.im. No public URL required.':
          'Use a dedicated bot. Kaos consumes its update queue, including ignored messages. An existing webhook prevents linking.'),
        input('app',({telegram:'Bot ID',whatsapp:'Phone number ID'})[app]||'App ID'),
        input('sender',app==='slack'?'Workspace ID and user ID':'Sender ID','text',app==='slack'?'T123:U456':''),
        ...(['slack','discord'].includes(app)?[input('channel','Private channel ID')]:[]),
        input('secret',direct?(app==='slack'?'App token (xapp-)':'Bot token'):({discord:'Public key (hex)',telegram:'Webhook secret token',whatsapp:'App secret'})[app]||'Signing secret','password'),
        ...(app==='whatsapp'?[input('verify','Webhook verification token','password')]:[]),
        el('label',{class:'app-toggle'},replies,'Send status replies to this DM'),extra);
    }
    choose.onchange=method;
    transport.onchange=configure;
    method();
    const form=el('form',{autocomplete:'off'},choose,transport,fields,
      el('button',{class:'btn',text:'Link private messages',type:'submit'}));
    form.onsubmit=e=>{
      e.preventDefault();
      const values=Object.fromEntries(new FormData(form));
      for(const key of Object.keys(values))values[key]=values[key].trim();
      update('link',{...selected(),provider:choose.value,...values,replies:values.replies==='on'});
    };
    apps.replaceChildren(el('details',{},el('summary',{text:'Link a messaging app'}),
      line('Slack, WhatsApp, Telegram or Discord · Local preview'),
      line('Review each task here or on a paired phone. Optional replies share only the task status. Access lasts up to one hour.'),
      form));
  }
  function showRequests(data) {
    for(const item of data.incoming||[]){
      const decide=accepted=>update(accepted?'accept_message':'decline_message',{ticket:item.id});
      body.append(el('article',{class:'app-review'},
        line(names[item.provider]+' · '+actions[item.action],'strong'),
        line(item.action==='stop'?'Stop the current turn on this computer?':item.text,'pre'),
        line('Expires at '+new Date(item.expires*1000).toLocaleTimeString()+'. Project permissions and budget apply.'),
        action('Accept message',()=>decide(true),'btn phone-primary'),
        action('Decline message',()=>decide(false))));
    }
    for(const channel of data.channels||[]){
      body.append(el('article',{class:'app-review'},
        line(names[channel.provider]+' · '+(channel.replies?'Status replies on':'Receive only'),'strong'),
        channel.transport==='direct'?line(channel.online?'Connected directly':'Reconnecting…'):
        el('input',{value:'http://127.0.0.1:'+channel.port+'/webhook',readonly:true,'aria-label':names[channel.provider]+' webhook',onclick:e=>e.target.select()}),
        line('Send “start” or “update” followed by a task, or “stop” to request a stop.'+
          (channel.replies?' Send “status” or “result” to check progress.':'')),
        line('Expires at '+new Date(channel.expires*1000).toLocaleTimeString()+'.'),
        action('Unlink '+names[channel.provider],()=>update('unlink',{provider:channel.provider}))));
    }
  }
  function render(data) {
    const peer=data.devices?.[0];
    if(peer || !data.inviting) grant=qr=null;
    const count=data.incoming?.length;
    const label=count?'Review · '+count:peer?(peer.confirmed?'Phone · Live':'Check ID'):
      data.inviting?'Pairing…':data.saved?(data.online?'Phone · Ready':'Phone · Offline'):data.channels?.length?(data.channels.some(c=>!c.online)?'Apps · Reconnecting':'Apps · Live'):'Phone & apps';
    for(const b of buttons) {
      b.textContent=label;
      b.classList.toggle('linked',!!data.id);
    }
    if(linked && data.id && data.id!==linked && cur?.id===linked && !$('input').value
        && !cur.busy && !dialog.open && !document.querySelector('dialog[open]')){
      openConv(data.id).then(()=>refresh()).catch(()=>chatToast());
    }
    if(dialog.open && linked && data.id!==linked)setupApps();
    linked=data.id;
    if(!dialog.open)return;
    const snapshot=JSON.stringify([data.id,data.devices,data.title,data.qrAvailable,data.restoreError,data.saved,data.online,qr,data.notice,data.inviting,data.incoming,data.channels,grant]);
    if(snapshot===previous)return;
    previous=snapshot;
    body.replaceChildren();
    if(data.restoreError){
      body.append(line(data.restoreError),action('Remove saved pairing',()=>update('disconnect'),'btn phone-end'));
      return;
    }
    if(!data.id) {
      const path=fromHome?target().cwd:cur?.info?.cwd;
      body.append(line(path||'Choose a project on this computer first.','strong'),
        line('Your phone can read recent messages, send prompts, start tasks in this project and answer permission requests. The agent runs here and uses your configured budget.'),
        ...(data.qrAvailable ? [
          action('Pair with QR code',()=>update('register',target()),'btn phone-primary'),
          line('Scan once to save this computer for 90 days. You can revoke access here at any time.')
        ] : []),
        line('Local preview · iOS Simulator or Android Emulator. Use Ask, Plan or Read only mode.'),
        action('Create phone invitation',()=>update('invite',target()),'btn phone-primary'));
      return;
    }
    body.append(line(data.project+' · '+data.agent+' · '+data.mode,'strong'),line(data.title||'New conversation'));
    if(data.notice)body.append(line(data.notice));
    showRequests(data);
    if(!peer && qr && data.inviting){
      body.append(line('Open Kaos Remote on your phone and tap Scan computer QR code. This code expires in two minutes.'),
        el('img',{src:qr,alt:'Private pairing code',class:'remote-code'}),
        line('Keep the code private. Compare the IDs on both screens before confirming.'));
    }else if(!peer && data.saved){
      body.append(line(data.online?'Ready for your saved phone':'Reconnecting to the relay…','strong'),
        line('Choose this computer in Kaos Remote. Access ends '+new Date(data.expires*1000).toLocaleDateString()+'.'),
        action('Open active chat',()=>{dialog.close();openConv(data.id).catch(chatToast);}));
    }else if(!peer && grant){
      body.append(line('Enter port '+port+' in Kaos Review, then paste this private code. It expires in two minutes.'),
        el('input',{readonly:true,value:grant,'aria-label':'Phone invitation',onclick:e=>e.target.select()}));
    }else if(!peer && !data.inviting){
      body.append(action('Create phone invitation',()=>update('invite',selected())));
    }else if(!peer){
      body.append(line('Waiting for the phone. End access to create another invitation.'));
    }else if(!peer.confirmed){
      body.append(line('Compare this ID with the one on '+peer.name+'. Confirm only if both match.'),
        line(peer.device,'code'),...(data.registering?[line('Confirm to remember this phone for 90 days. Only the selected project will be available.')]:[]),line('This device can request work and allow or deny individual actions.'),
        action('Confirm matching ID',()=>update('confirm',{device:peer.device}),'btn phone-primary'));
    }else{
      body.append(line('Connected · '+peer.name+' · '+peer.device,'code'),
        line(data.saved?'Saved until '+new Date(data.expires*1000).toLocaleDateString()+'. Revoke access below to forget this phone.':'Access ends by '+new Date(data.expires*1000).toLocaleTimeString()+'. Ending access leaves work running here.'),
        action('Open active chat',()=>{dialog.close();openConv(data.id).catch(chatToast);}));
    }
    if(data.channels?.length){
      if(peer && !data.saved)body.append(action(peer.confirmed?'End phone access':'Reject device',()=>update('revoke',{device:peer.device})));
      if(!peer?.confirmed && !data.saved)body.append(line('Access ends by '+new Date(data.expires*1000).toLocaleTimeString()+'.'));
      if(!peer?.confirmed && !data.saved)body.append(action('Open active chat',()=>{dialog.close();openConv(data.id).catch(chatToast);}));
    }
    const end=data.saved?(data.channels?.length?'Revoke phone and end all access':'Revoke saved phone'):data.channels?.length?'End all access':peer&&!peer.confirmed?'Reject device':'End phone access';
    body.append(action(end,()=>update('disconnect'),'btn phone-end'));
  }
  function chatToast(){chat.toast('Open the new conversation from the sidebar.');}
  async function update(change='status',args={}) {
    if(sending && change!=='status')return;
    clearTimeout(timer);
    const seq=++serial;
    sending=change!=='status';
    try{
      const data=await api('phone',{...args,change,approved:change!=='status'});
      if(seq!==serial)return;
      if(change==='link' && dialog.open){setupApps();dialog.scrollTop=0;}
      if(data.qr)qr=data.qr;
      if(data.invite){grant=data.invite;port=data.port;}
      if(change!=='status')error.textContent='';
      render(data);
    }catch(e){
      if(serial===seq){error.textContent=e.message;if(dialog.open)error.scrollIntoView({block:'nearest'});}
    }finally{
      if(seq===serial){
        sending=false;
        if(dialog.open||linked)timer=setTimeout(()=>update(),dialog.open?1200:2200);
      }
    }
  }
  function openPhone(home,folder){
    if(dialog.open)return;
    projectFolder=folder;
    fromHome=home;previous='';error.textContent='';
    body.replaceChildren(line('Checking this computer…'));setupApps();dialog.showModal();update();
  }
  for(const b of buttons)b.onclick=()=>openPhone(b.id==='phone-home');
  window.addEventListener('kaos-project-phone',e=>openPhone(true,e.detail.cwd));
  $('phone-close').onclick=()=>dialog.close();
  dialog.onclose=()=>{apps.replaceChildren();body.replaceChildren();previous='';};
  update();
})();
