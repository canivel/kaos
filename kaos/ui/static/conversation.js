'use strict';
const chat = (() => {
  const drafts = new Map();
  const draft = input => drafts.get(input);
  let timer;
  function toast(message) {
    let node = $('chat-feedback');
    if (!node) {
      node = el('div', { id:'chat-feedback', role:'status' });
      document.body.append(node);
    }
    clearTimeout(timer);
    node.textContent = message;
    timer = setTimeout(() => { node.textContent = ''; }, 3400);
  }

  async function copy(text) {
    try {
      await navigator.clipboard.writeText(text);
    } catch {
      const temp = el('textarea', { class:'copy-source' });
      temp.value = text;
      const previous = document.activeElement;
      (document.querySelector('dialog[open]') || document.body).append(temp);
      temp.select();
      let ok = false;
      try { ok = document.execCommand('copy'); }
      finally { temp.remove(); previous?.focus({preventScroll:true}); }
      if (!ok) { toast('Select the text and use the Copy shortcut.'); return false; }
    }
    toast('Copied');
    return true;
  }

  function share(text) {
    const field = el('textarea', { 'aria-label':'Text to share', spellcheck:'false' });
    field.value = text;
    const dialog = el('dialog', { class:'message-share', 'aria-label':'Share message' },
      el('h2', {text:'Share message'}),
      el('p', {text:'Review the text below. Remove anything private before sharing.'}), field);
    const done = () => dialog.close();
    const status = el('p', {role:'status'});
    dialog.append(status, el('div', {class:'share-actions'},
      el('button', {class:'btn', text:'Cancel', onclick:done}),
      el('button', {class:'btn', text:'Copy text', onclick:async () => {
        if (await copy(field.value)) done(); else { field.select(); status.textContent = 'Use your Copy shortcut.'; }
      }}),
      el('button', {class:'btn', text:'Save Markdown', onclick:() => {
        const url = URL.createObjectURL(new Blob([field.value], {type:'text/markdown'}));
        const link = el('a', {href:url, download:'Kaos-message.md'});
        dialog.append(link); link.click(); link.remove();
        setTimeout(() => URL.revokeObjectURL(url), 30000);
        status.textContent = 'If your window blocks file downloads, use Copy text.';
      }}),
      navigator.share && el('button', {class:'btn primary', text:'Share…', onclick:async () => {
        try { await navigator.share({text:field.value}); done(); }
        catch (e) { if (e.name !== 'AbortError') status.textContent = 'Use Copy text or Save Markdown on this device.'; }
      }})));
    dialog.onclose = () => dialog.remove();
    dialog.onkeydown = e => e.stopPropagation();
    document.body.append(dialog);
    dialog.showModal();
  }

  function cancelFork() {
    const input = $('input'), d = draft(input);
    if (!d.fork || d.sending) return;
    input.value = d.saved;
    // A file attached to a cancelled edit must never travel with the restored draft.
    reset(input);
    grow(input);
    input.focus();
  }
  function fork(message, edit) {
    const input = $('input'), d = draft(input);
    if (cur.busy || d.sending) return toast('Wait for the current reply to finish.');
    if (d.fork || d.files.length || d.reading) return toast('Finish the current draft or remove its attachments first.');
    d.saved = input.value;
    d.fork = {id:cur.id, seq:message.seq, original:message.raw, edit};
    input.value = edit ? message.display() : '';
    closeChoice();
    $('slashmenu').classList.add('hidden');
    routes.reset();
    paint(input); grow(input);
    input.focus();
    input.setSelectionRange(input.value.length,input.value.length);
  }
  function action(name, hint, run) {
    return el('button', {type:'button', title:hint, text:name, onclick:run});
  }
  function message(raw, user, seq, files=[], live=false) {
    const node = el('div', {class:user ? 'msg user' : 'msg'});
    const body = el('div', {class:user ? 'b' : 'reply'});
    const state = {raw, seq, node, display:() => user ? routes.message(state.raw) : state.raw};
    let dirty = false;
    const render = () => {
      state.pending = false;
      if (!node.isConnected && live) return;
      const selection = window.getSelection();
      if (selection && !selection.isCollapsed && selection.containsNode(body, true)) {
        if (!dirty) {
          dirty = true;
          const resume = () => {
            if (node.isConnected && !selection.isCollapsed && selection.containsNode(body,true)) return;
            document.removeEventListener('selectionchange',resume);
            dirty = false;
            render();
          };
          document.addEventListener('selectionchange',resume);
        }
        return;
      }
      const stick = atBottom();
      body.replaceChildren(user ? state.display() : md(state.raw));
      for (const pre of body.querySelectorAll('pre')) {
        const code = pre.querySelector('code');
        if (code) pre.before(el('div', {class:'code-tools'},action('Copy code','Copy this code block',() => copy(code.textContent))));
      }
      node.hidden = !state.raw;
      if (stick && live) $('log').scrollTop = $('log').scrollHeight;
    };
    state.update = (text, seq) => {
      state.raw = text;
      state.seq = seq;
      if (!state.pending) { state.pending = true; requestAnimationFrame(render); }
    };
    if (user) node.append(el('div',{class:'who', text:'you'}));
    node.append(body);
    if (files.length) node.append(el('div',{class:'sent-files'},files.map(text=>el('span',{text}))));
    const buttons = el('div',{class:'message-actions',role:'group','aria-label': user ? 'Your message actions' : 'Reply actions'},
      action('Copy','Copy the original text, including Markdown',()=>copy(state.display())),
      user && action('Edit','Revise this request in a new conversation',()=>fork(state,true)),
      action('Quote','Insert selected text or the whole message as a quote',()=>{
        const sel = window.getSelection();
        const text = sel && body.contains(sel.anchorNode) && body.contains(sel.focusNode) && !sel.isCollapsed ? sel.toString() : state.display();
        const input = $('input');
        input.value += (input.value ? '\n\n' : '') + text.replace(/^/gm,'> ') + '\n\n';
        grow(input); input.focus(); input.setSelectionRange(input.value.length,input.value.length);
      }),
      action('Fork','Start a new conversation through this message',()=>fork(state,false)),
      action('Share','Review this text before sharing',()=>share(state.display())));
    // Keep the current selection when using Quote with a mouse.
    buttons.onmousedown = e => { if (e.target.textContent === 'Quote') e.preventDefault(); };
    node.append(buttons);
    if (live) node.hidden = true; else render();
    return state;
  }

  function paint(input) {
    const d = draft(input);
    d.bar.replaceChildren();
    if (d.fork) d.bar.append(el('div',{class:'fork-banner'},
      el('div',{},el('b',{text:d.fork.edit ? 'Editing in a new conversation' : 'Fork from this message'}),
        el('div',{text:'Send to start a separate chat with recent text. Project files stay as they are. Reattach any files you need.'})),
      action('Cancel','Restore the previous draft',cancelFork)));
    if (d.files.length) {
      const tray = el('div',{class:'attachment-tray'});
      for (const file of d.files) {
        const image = file.url.startsWith('data:image/');
        const btn = action(file.name, image ? 'Copy image' : 'Copy file contents',async () => {
          try {
            if (!image) return await copy(file.text);
            if (!window.ClipboardItem || !navigator.clipboard?.write) throw Error('Copy unavailable');
            const bitmap = new Image();
            bitmap.src = file.url;
            const png = bitmap.decode().then(()=>new Promise((resolve,reject)=>{
              const canvas = el('canvas',{width:bitmap.width,height:bitmap.height});
              if (bitmap.width * bitmap.height > 25000000) return reject(new Error('Image too large'));
              canvas.getContext('2d').drawImage(bitmap,0,0);
              canvas.toBlob(blob => blob ? resolve(blob) : reject(new Error('Cannot copy')));
            }));
            await navigator.clipboard.write([new ClipboardItem({'image/png':png})]);
            toast('Image copied');
          } catch { toast('Image copying is unavailable in this window.'); }
        });
        if (image) btn.prepend(el('img',{src:file.url,alt:''}));
        const remove = action('×','Remove '+file.name,()=>{ d.files.splice(d.files.indexOf(file),1);paint(input);input.focus(); });
        remove.setAttribute('aria-label','Remove '+file.name);
        tray.append(el('div',{class:'attachment-chip'},btn,remove));
      }
      d.bar.append(tray,el('div',{class:'attachment-note',text:'Sent with this message to the selected model. Click a file to copy its contents.'}));
    }
    if (d.reading) d.bar.append(el('div',{class:'attachment-note',text:'Reading files…'}));
    if (d.error) d.bar.append(el('div',{class:'attachment-error',role:'alert'},d.error,action('Dismiss','Dismiss error',()=>{d.error='';paint(input);})));
  }
  async function attach(input, files) {
    const d = draft(input);
    if (!files.length || d.reading || d.sending) return;
    const next = [...d.files];
    d.reading = true;
    d.error = '';
    paint(input);
    try {
      if (next.length + files.length > 6 || [...next.map(f=>f.blob),...files].reduce((n,f)=>n+f.size,0)>6*1024*1024)
        throw Error('Choose up to six files totaling 6 MiB or less.');
      for (const blob of files) {
        if (!blob.size) throw Error('Choose a nonempty file.');
        const url = await new Promise((resolve,reject)=>{
          const reader = new FileReader();
          reader.onerror = () => reject(Error('Unable to read this file.'));
          reader.onload = () => resolve(reader.result);
          reader.readAsDataURL(blob);
        });
        if (/^data:image\//.test(url) && !/^data:image\/(jpeg|png|webp);/.test(url))
          throw Error('Choose a PNG, JPEG or WebP image.');
        let content;
        if (!/^data:image\//.test(url)) {
          try { content = new TextDecoder('utf-8',{fatal:true}).decode(await blob.arrayBuffer()); } catch {}
          if (!content || content.includes('\0') || content.startsWith('%PDF-'))
            throw Error('Choose a UTF-8 text file or a PNG, JPEG or WebP image.');
          if (content.length + next.reduce((n,f)=>n+(f.text?.length || 0),0)>48000) throw Error('Choose text files totaling 48,000 characters or less.');
        }
        next.push({name:blob.name || 'clipboard.png',blob,url,text:content});
      }
      d.files = next;
    } catch (e) { d.error = e.message; }
    finally {
      d.reading = false;
      if (d===draft(input)) { paint(input); input.focus(); }
    }
  }
  function reset(input) {
    const bar = draft(input)?.bar || el('div',{class:'chat-draft'});
    if (!bar.isConnected) input.parentNode.before(bar);
    drafts.set(input,{bar,files:[],error:''});
    paint(input);
  }
  function choose(input) {
    const chooser = el('input',{type:'file', multiple:true});
    chooser.onchange = () => attach(input, Array.from(chooser.files));
    chooser.click();
  }
  function init() {
    for (const input of [$('first'),$('input')]) {
      reset(input);
      input.addEventListener('paste', event=>{
        const files = Array.from(event.clipboardData?.files || []);
        if (!files.length) return;
        event.preventDefault();
        attach(input,files);
      });
      const box = input.parentNode;
      for (const name of ['dragover','drop']) box.addEventListener(name,event=>{
        if (!Array.from(event.dataTransfer.types).includes('Files')) return;
        event.preventDefault();
        if (name==='drop') attach(input,Array.from(event.dataTransfer.files));
      });
      input.addEventListener('keydown',e=>{
        if (e.key==='Escape' && draft(input).fork) { e.preventDefault(); e.stopImmediatePropagation(); cancelFork(); }
      },true);
    }
    for (const name of ['dragover','drop']) window.addEventListener(name,e=>{
      if (Array.from(e.dataTransfer.types).includes('Files')) e.preventDefault();
    });
  }
  function payload(input) {
    const d = draft(input);
    if (d.reading || d.sending) return null;
    const files = d.files.map(f=>({name:f.name,data:f.url.split(',')[1]}));
    return {...(d.fork ? {fork:d.fork} : {}), ...(files.length ? {files} : {})};
  }
  return {init, message, reset, choose, payload, draft, toast};
})();
