/* Local Web Tool Starter — vanilla JS, no dependencies. */
(() => {
  'use strict';
  const $ = (s) => document.querySelector(s);
  const audio = $('#audio');
  const state = { items: [], current: null, state: { notes: '', plays: 0, last_id: null }, saveTimer: null };

  async function api(url, options) {
    const res = await fetch(url, options);
    const data = await res.json().catch(() => null);
    if (!res.ok || !data || data.ok === false) throw new Error((data && data.error) || ('HTTP ' + res.status));
    return data;
  }
  const fmtTime = (s) => { if (!Number.isFinite(s) || s < 0) s = 0; s = Math.floor(s); return Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0'); };
  const fmtBytes = (n) => n >= 1048576 ? (n / 1048576).toFixed(1) + ' MB' : Math.max(1, Math.round(n / 1024)) + ' KB';

  function renderItems() {
    $('#grid').innerHTML = state.items.map((it) => `<button class="card" data-id="${it.id}" title="${it.name}">
      <img src="${it.art}" loading="lazy" alt="" width="200" height="200">
      <strong>${it.name}</strong><small>${it.kind.toUpperCase()} · ${fmtBytes(it.size)} · 演示合成音</small></button>`).join('');
    $('#count').textContent = state.items.length + ' 个文件';
  }

  function selectItem(it, autoplay) {
    if (!it) return;
    state.current = it;
    document.querySelectorAll('.card').forEach((c) => c.classList.toggle('active', c.dataset.id === it.id));
    $('#art').src = it.art; $('#art').hidden = false;
    $('#now').textContent = it.name; $('#sub').textContent = '本地演示音频 · ' + fmtBytes(it.size);
    $('#play').disabled = false; $('#play').textContent = autoplay ? '❚❚' : '▶';
    audio.src = it.url; audio.load();
    if (autoplay) start();
  }

  async function start() {
    try {
      await api('/api/state', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ played_id: state.current.id }) })
        .then((r) => { state.state = r.state; $('#plays').textContent = r.state.plays; });
      await audio.play();
    } catch (_) { $('#sub').textContent = '播放启动失败，请再点一次'; }
  }

  async function saveNotes() {
    const notes = $('#notes').value;
    try { const r = await api('/api/state', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ notes }) }); state.state = r.state; } catch (_) { /* offline note stays local UI */ }
  }

  $('#grid').addEventListener('click', (e) => {
    const card = e.target.closest('.card'); if (!card) return;
    const it = state.items.find((x) => x.id === card.dataset.id); if (!it) return;
    if (state.current && state.current.id === it.id) { if (audio.paused) audio.play().catch(() => {}); else audio.pause(); return; }
    selectItem(it, true);
  });
  $('#play').addEventListener('click', () => { if (!state.current) return; if (audio.paused) audio.play().catch(() => {}); else audio.pause(); });
  audio.addEventListener('play', () => { $('#play').textContent = '❚❚'; });
  audio.addEventListener('pause', () => { $('#play').textContent = '▶'; });
  audio.addEventListener('timeupdate', () => {
    if (document.activeElement !== $('#seek')) $('#seek').value = String(audio.currentTime || 0);
    $('#clock').textContent = fmtTime(audio.currentTime) + ' / ' + fmtTime(audio.duration);
  });
  audio.addEventListener('loadedmetadata', () => { $('#seek').max = String(audio.duration || 100); $('#clock').textContent = fmtTime(0) + ' / ' + fmtTime(audio.duration); });
  audio.addEventListener('error', () => { $('#sub').textContent = '音频读取失败（看启动窗口日志）'; });
  $('#seek').addEventListener('input', () => { try { if (Number.isFinite(audio.duration)) audio.currentTime = Number($('#seek').value) || 0; } catch (_) { /* noop */ } });
  $('#notes').addEventListener('input', () => { clearTimeout(state.saveTimer); state.saveTimer = setTimeout(saveNotes, 350); });

  async function boot() {
    try {
      const [info, st] = await Promise.all([api('/api/info'), api('/api/state')]);
      state.items = info.items || []; state.state = st.state;
      $('#title').textContent = info.title; document.title = info.title;
      $('#subtitle').textContent = `演示目录「${info.root}」里有 ${state.items.length} 个本地文件；试着点一张卡片、拖一下进度、在这里写几个字——全部只在本机。`;
      renderItems(); $('#notes').value = state.state.notes || ''; $('#plays').textContent = String(state.state.plays || 0);
      if (state.state.last_id) { const last = state.items.find((x) => x.id === state.state.last_id); if (last) selectItem(last, false); }
    } catch (e) { $('#subtitle').textContent = '读取失败：' + e.message; }
  }
  boot();
})();
