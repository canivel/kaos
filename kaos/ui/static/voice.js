'use strict';
const voice = (() => {
  let current;
  // Only normalize new speech. Keep literal identifiers and ordinary uses of “chaos”.
  function transcript(text) {
    return text.trim().replace(/\b(?:kaos|chaos)\b/gi, (word, index, line) => {
      const before = line.slice(0, index);
      const after = line.slice(index + word.length);
      if (/[\w./@\\`-]$/.test(before) || /^(?:[\w/@\\`-]|\.\w)/.test(after)) return word;
      if (/^kaos$/i.test(word)) return 'Kaos';
      if (/^\s+(?:engineering|monkey|mesh|theory|testing|tests?|experiments?)\b/i.test(after)) return word;
      const product = /\b(?:ask|tell|use|using|open|launch|run|install|start|update|restart|in|with|hey)\s+$/i;
      const action = /^(?:[,!:]?\s+)(?:please|can you|could you|help|build|create|run|fix|check|write|show|deploy|review|refactor|desktop|harness|agent|app)\b/i;
      return product.test(before) || action.test(after) || (!before && /^[.!?,]?$/.test(after))
        ? 'Kaos' : word;
    });
  }
  function release(rec) {
    clearTimeout(rec.timer);
    rec.stream?.getTracks().forEach(t => t.stop());
    rec.context?.close().catch(() => {});
    rec.btn.classList.remove('listening');
    rec.btn.setAttribute('aria-pressed', 'false');
    rec.btn.title = 'Dictate a message (Ctrl/⌘ Shift M)';
  }
  function cancel() {
    const rec = current;
    if (!rec) return;
    current = null;
    release(rec);
    rec.recognition?.abort();
    rec.abort.abort();
    rec.note.textContent = '';
  }
  function finish(rec, text, error) {
    if (current !== rec) return;
    current = null;
    release(rec);
    rec.note.textContent = error || (text ? 'Review before sending' : 'No speech detected');
    if (text) {
      const input = rec.input;
      input.value += (input.value && !/\s$/.test(input.value) ? ' ' : '') + transcript(text);
      input.dispatchEvent(new Event('input'));
      input.focus();
    }
  }
  async function offline(rec) {
    const context = rec.context = new AudioContext({sampleRate:16000});
    await context.resume();
    const stream = await navigator.mediaDevices.getUserMedia({audio:true});
    if (current !== rec) { stream.getTracks().forEach(t => t.stop()); return; }
    rec.stream = stream;
    if (context.sampleRate !== 16000) throw Error('16 kHz recording unavailable');
    const chunks = new Int16Array(16000 * 60);
    let length = 0;
    const source = context.createMediaStreamSource(stream);
    const node = context.createScriptProcessor(4096, 1, 1);
    node.onaudioprocess = e => {
      for (const x of e.inputBuffer.getChannelData(0)) {
        if (length === chunks.length) { rec.stop?.(); break; }
        chunks[length++] = Math.round(32767 * Math.max(-1, Math.min(1, x)));
      }
    };
    source.connect(node); node.connect(context.destination);
    rec.note.textContent = 'Listening locally · click to stop';
    rec.stop = async () => {
      rec.stop = null;
      release(rec);
      rec.note.textContent = 'Transcribing locally…';
      try {
        const response = await fetch('/api/desk/dictate', {method:'POST',
          headers:{'X-Kaos-Token':TOKEN,'Content-Type':'application/octet-stream'},
          body:chunks.slice(0,length), signal:rec.abort.signal});
        const data = await response.json();
        finish(rec, data.text, data.error);
      } catch { finish(rec, '', 'Could not transcribe audio'); }
    };
    rec.timer = setTimeout(rec.stop, 60000);
  }
  function browserSpeech(rec, Speech) {
    const r = rec.recognition = new Speech();
    r.lang = navigator.language; r.interimResults = true; r.continuous = true;
    let result = '';
    r.onresult = e => {
      if (current !== rec) return;
      result = transcript(Array.from(e.results).map(x => x[0].transcript).join(' '));
      rec.note.textContent = result || 'Listening…';
    };
    r.onerror = e => finish(rec, '', 'Dictation failed (' + e.error + '). Check microphone and speech permissions.');
    r.onend = () => finish(rec, result);
    r.onstart = () => { if (current === rec) rec.note.textContent = 'Listening · click to stop'; };
    r.start();
    rec.stop = () => { rec.stop = null; r.stop(); };
    rec.timer = setTimeout(rec.stop, 60000);
  }
  async function toggle(btn, input, note) {
    if (current) { if (current.stop) current.stop(); else cancel(); return; }
    if (S.voice_setup && !S.offline_voice) {
      if (!confirm('Download Whisper Tiny (78 MB) from Hugging Face for local dictation? Audio stays on this computer.')) return;
      note.textContent = 'Downloading and verifying Whisper…';
      btn.disabled = true;
      try {
        const result = await api('voice-model', {download:true});
        S.offline_voice = result.offline_voice;
        S.voice_setup = false;
        note.textContent = 'Ready · click the microphone to start';
      } catch (e) { note.textContent = e.message; }
      finally { btn.disabled = false; }
      return;
    }
    const Speech = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!S.offline_voice) {
      if (!Speech) {
        note.textContent = 'Use system dictation or configure local Whisper in Kaos.';
        input.focus(); return;
      }
      if (!confirm('Your browser may send audio to its speech service. Start dictation?')) return;
    }
    const rec = current = {btn, input, note, abort:new AbortController()};
    btn.classList.add('listening'); btn.title = 'Stop dictation';
    btn.setAttribute('aria-pressed','true'); note.textContent = 'Starting microphone…';
    try {
      if (S.offline_voice) await offline(rec);
      else browserSpeech(rec, Speech);
    } catch { finish(rec, '', 'Microphone unavailable. Check permissions and try again.'); }
  }
  function init() {
    for (const id of ['first','input']) {
      const input = $(id);
      const note = el('span', {class:'voice-note', role:'status'});
      const btn = el('button', {class:'mic', title:'Dictate a message (Ctrl/⌘ Shift M)','aria-label':'Dictate a message (Ctrl/⌘ Shift M)',
        'aria-pressed':'false', onclick:() => toggle(btn, input, note)});
      input.after(btn);
      input.parentNode.nextElementSibling.append(note);
      input.addEventListener('input', () => { if (!current && !input.value) note.textContent=''; });
    }
    window.addEventListener('pagehide',cancel);
    document.addEventListener('keydown', e => {
      if (e.repeat || !(e.metaKey || e.ctrlKey) || !e.shiftKey || e.code !== 'KeyM') return;
      const input = cur ? $('input') : $('first');
      if (input !== document.activeElement) return;
      e.preventDefault();
      input.parentElement.querySelector('.mic').click();
    });
    document.addEventListener('keydown', e => {
      if (current && e.key === 'Escape') { e.stopImmediatePropagation(); cancel(); }
    },true);
  }
  return {init, cancel, busy:() => !!current};
})();
