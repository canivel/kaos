'use strict';
(() => {
  const dialog=$('phone-pair'), body=$('phone-content'), error=$('phone-error');
  const buttons=[$('phone-head'),$('phone-home')];
  const action=(text,onclick,cls='btn')=>el('button',{text,onclick,class:cls,type:'button'});
  const line=(text,tag='p')=>el(tag,{text});
  let grant, port, timer, serial=0, previous='', linked, fromHome, sending=false;
  const target = () => fromHome ? {cwd:$('cwd').value.trim()} : {id:cur?.id};
  function render(data) {
    const peer=data.devices?.[0];
    if(peer || !data.id) grant=null;
    const label=!data.id?'Phone':!peer?'Pairing…':peer.confirmed?'Phone · Live':'Check ID';
    for(const b of buttons) {
      b.textContent=label;
      b.classList.toggle('linked',!!data.id);
    }
    if(linked && data.id && data.id!==linked && cur?.id===linked && !$('input').value
        && !cur.busy && !dialog.open && !document.querySelector('dialog[open]')){
      openConv(data.id).then(()=>refresh()).catch(()=>chatToast());
    }
    linked=data.id;
    if(!dialog.open)return;
    const snapshot=JSON.stringify([data.id,data.devices,data.title,grant]);
    if(snapshot===previous)return;
    previous=snapshot;
    body.replaceChildren();
    if(!data.id) {
      const path=fromHome?target().cwd:cur?.info?.cwd;
      body.append(line(path||'Choose a project on this computer first.','strong'),
        line('Your phone can read recent messages, send prompts, start tasks in this project and answer permission requests. The agent runs here and uses your configured budget.'),
        line('Local preview · iOS Simulator or Android Emulator. Use Ask, Plan or Read only mode.'),
        action('Create phone invitation',()=>update('invite',target()),'btn phone-primary'));
      return;
    }
    body.append(line(data.project+' · '+data.agent,'strong'),line(data.title||'New conversation'));
    if(!peer && grant){
      body.append(line('Enter port '+port+' in Kaos Review, then paste this private code. It expires in two minutes.'),
        el('input',{readonly:true,value:grant,'aria-label':'Phone invitation',onclick:e=>e.target.select()}));
    }else if(!peer){
      body.append(line('Waiting for the phone. End access to create another invitation.'));
    }else if(!peer.confirmed){
      body.append(line('Compare this ID with the one on '+peer.name+'. Confirm only if both match.'),
        line(peer.device,'code'),line('This device can request work and allow or deny individual actions.'),
        action('Confirm matching ID',()=>update('confirm',{device:peer.device}),'btn phone-primary'));
    }else{
      body.append(line('Connected · '+peer.name+' · '+peer.device,'code'),
        line('Access ends by '+new Date(data.expires*1000).toLocaleTimeString()+'. Ending access leaves work running here.'),
        action('Open active chat',()=>{dialog.close();openConv(data.id).catch(chatToast);}));
    }
    body.append(action(peer&&!peer.confirmed?'Reject device':'End phone access',()=>update('disconnect'),'btn phone-end'));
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
      if(data.invite){grant=data.invite;port=data.port;}
      if(change!=='status')error.textContent='';
      render(data);
    }catch(e){
      if(serial===seq)error.textContent=e.message;
    }finally{
      if(seq===serial){
        sending=false;
        if(dialog.open||linked)timer=setTimeout(()=>update(),dialog.open?1200:2200);
      }
    }
  }
  for(const b of buttons)b.onclick=()=>{
    fromHome=b.id==='phone-home';previous='';error.textContent='';
    body.replaceChildren(line('Checking this computer…'));dialog.showModal();update();
  };
  $('phone-close').onclick=()=>dialog.close();
  dialog.onclose=()=>{body.replaceChildren();previous='';};
  update();
})();
