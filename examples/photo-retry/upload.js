document.querySelector('#publish').onclick = async () => {
  const status = document.querySelector('#result');
  status.textContent = 'Uploading…';
  for (let attempt = 0; attempt < 2; attempt++) {
    try {
      const key = crypto.randomUUID();
      const response = await fetch('/uploads', {method:'POST', body:'cover.jpg', headers:{'Idempotency-Key':key}});
      const {saved} = await response.json();
      status.textContent = saved === 1 ? '1 photo saved' : saved + ' photos saved';
      return;
    } catch { status.textContent = 'Retrying…'; }
  }
  status.textContent = 'Upload failed';
};
