// The library works on generation files. Every accepted change creates a new run.
let allRuns = [], selectedRunId = null;
let voiceChoices = {}, refreshSequence = 0;
const runList = document.getElementById('run-list');
const runDetail = document.getElementById('run-detail');
const editLabels = {speech:'台词与配音', caption:'仅改字幕', visual:'精修画面'};
const runLink = id => '/library?run=' + encodeURIComponent(id);

async function refreshRuns() {
  const sequence = ++refreshSequence;
  const res = await fetch('/api/runs');
  if (!res.ok) return;
  const data = await res.json();
  if (sequence !== refreshSequence) return;
  allRuns = data.runs || [];
  voiceChoices = data.voices || {};
  const linked = new URLSearchParams(location.search).get('run');
  const selected = allRuns.find(r=>r.id===linked) || allRuns.find(r=>r.id===selectedRunId) || allRuns[0];
  if (selected?.id !== selectedRunId || !selected) {
    selectedRunId = selected?.id || null;
    renderRunDetail(selected);
  }
  const rows = allRuns.map((r,i) => `
    <button type="button" class="run-row" data-index="${i}" aria-pressed="${r.id === selectedRunId}">
      <span class="run-row-title">${esc(r.title)}</span>
      <span class="run-row-meta">${r.revision?'修改版 · ':''}${esc(r.mtime)} · ${Number(r.duration).toFixed(1)} 秒</span>
      <span class="run-row-meta">${runMode(r)}${r.shots.length?' · '+r.shots.length+' 镜':''}</span>
    </button>`).join('');
  if (runList.innerHTML !== rows) {
    runList.innerHTML = rows;
    const current = runList.querySelector('[aria-pressed=true]');
    if (current) {
      if (runList.scrollHeight > runList.clientHeight) runList.scrollTop = current.offsetTop - runList.offsetTop;
      else runList.scrollLeft = current.offsetLeft - runList.offsetLeft;
    }
  }
  const archive = document.getElementById('older-exports');
  archive.hidden = !data.exports?.length;
  if (!archive.hidden) {
    const links = data.exports.map(r=>`<a href="${esc(r.url)}" download>${esc(r.name)} · v${Number(r.revision)} ↓</a>`).join('');
    if (archive.lastElementChild.innerHTML !== links) archive.lastElementChild.innerHTML = links;
  }
}

function runMode(run) {
  if (run.driver) return driverLabel(run.driver, run.planner, run.skill_provider);
  if (run.mode === 'creative') return '图片创意动画';
  if (run.mode === 'svg-motion') return 'SVG 动效';
  return run.image_mode === 'q_presenter' ? 'Q 版讲解员' : '常规生成';
}

runList.onclick = event => {
  const button = event.target.closest('[data-index]');
  if (!button) return;
  const run = allRuns[Number(button.dataset.index)];
  if (run.id === selectedRunId) return;
  history.replaceState(null, '', runLink(run.id));
  selectedRunId = run.id;
  for (const el of runList.children) el.setAttribute('aria-pressed', String(button === el));
  renderRunDetail(run);
};

function renderRunDetail(run) {
  runDetail.querySelector('video')?.pause();
  if (!run) {
    runDetail.innerHTML = '<h2>还没有作品</h2><a class="badge accent" href="/create">新建生成</a>';
    return;
  }
  const modes = run.edit_modes || [];
  runDetail.innerHTML = `
    <div class="film-bar">
      <div><h2>${esc(run.title)}</h2>
        <div class="run-row-meta">${runMode(run)} · ${Number(run.duration).toFixed(2)} 秒 · ${Number(run.fps)} fps · ${Number(run.mp4_size_mb)} MB</div>
      </div>
      <div class="film-tools">${downloadMovie(run.mp4_url,run.id)}${deleteButton(run.mp4_url)}</div>
    </div>
    <video controls playsinline preload="metadata" src="${esc(run.mp4_url)}"></video>
    ${run.topic && run.topic !== run.title ? '<details class="film-topic"><summary>生成描述</summary><p>'+esc(run.topic)+'</p></details>' : ''}
    ${run.shots.length ? '<h2 class="shots-title">分镜 · '+run.shots.length+' 镜</h2>' : ''}
    ${run.shots.map((s,i)=>`
      <section class="shot-card">
        <div class="film-bar">
          <div><strong>${String(i+1).padStart(2,'0')}　${esc(s.title || s.id)}</strong>
          <span class="shot-time">${Number(s.start_s).toFixed(1)} – ${(Number(s.start_s)+Number(s.duration)).toFixed(1)} 秒</span></div>
          <div class="film-tools">
            <button type="button" class="btn btn-ghost play-shot">播放此镜</button>
            ${modes.length ? '<button type="button" class="btn btn-ghost change-shot" aria-expanded="false">修改此镜</button>' : ''}
          </div>
        </div>
        <p class="shot-text">${esc(s.narration)}</p>
        ${s.caption !== s.narration ? '<p class="shot-text">字幕　'+(esc(s.caption)||'已隐藏')+'</p>' : ''}
        <div class="shot-form" hidden></div>
      </section>`).join('')}`;
  const player = runDetail.querySelector('video');
  let activeButton, stopAt;
  function release() {
    if (activeButton) activeButton.textContent = '播放此镜';
    activeButton = null;
    clearTimeout(stopAt);
  }
  player.onpause = release;
  player.onended = release;
  runDetail.querySelectorAll('.shot-card').forEach((card,index) => {
    const shot = run.shots[index];
    const play = card.querySelector('.play-shot');
    play.onclick = async () => {
      if (activeButton === play) { player.pause(); release(); return; }
      release();
      activeButton = play;
      play.textContent = '暂停';
      const end = Number(shot.start_s) + Number(shot.duration);
      player.currentTime = Number(shot.start_s);
      if (player.getBoundingClientRect().top < 65) player.scrollIntoView({block:'center'});
      try { await player.play(); } catch { release(); return; }
      function check() {
        if (activeButton !== play || !player.isConnected) return;
        if (player.currentTime >= end || player.currentTime < Number(shot.start_s)-.1) {
          player.pause();
          release();
        } else stopAt = setTimeout(check, 30);
      }
      check();
    };
    if (!modes.length) return;
    const toggle = card.querySelector('.change-shot'), form = card.querySelector('.shot-form');
    toggle.onclick = () => {
      if (!form.childElementCount) setupShotForm(form, run, shot);
      form.hidden = !form.hidden;
      toggle.setAttribute('aria-expanded',String(!form.hidden));
      toggle.textContent = form.hidden ? '修改此镜' : '收起';
      if (!form.hidden) card.scrollIntoView({block:'center'});
    };
  });
}

function setupShotForm(form, run, shot) {
  const modes = run.edit_modes;
  const voices = Object.entries(voiceChoices).flatMap(([engine, choices]) =>
    Object.entries(choices).map(([id,name])=>({engine,id,name})));
  const initial = voices.find(v=>v.id===shot.voice) || voices.find(v=>v.engine===shot.tts) || voices[0];
  form.innerHTML = `
    <div class="revision-modes">${modes.map(k=>`<button type="button" data-mode="${k}">${editLabels[k]}</button>`).join('')}</div>
    <label><span></span><textarea rows="3"></textarea></label>
    <label>配音音色<select>${voices.map((v,i)=>`<option value="${i}" ${v===initial?'selected':''}>${v.engine==='edge'?'Edge-TTS':'MiniMax'} · ${esc(v.name)}</option>`).join('')}</select></label>
    <div class="revision-note"></div>
    <div class="film-bar"><span role="status"></span><button type="button" class="btn revise">生成新版本</button></div>`;
  const input=form.querySelector('textarea'), voice=form.querySelector('select');
  const submit=form.querySelector('.revise'), status=form.querySelector('[role=status]');
  const buttons=[...form.querySelectorAll('[data-mode]')];
  const drafts={speech:shot.narration,caption:shot.caption,visual:''};
  let mode;
  function choose(key) {
    if (mode) drafts[mode]=input.value;
    mode=key;
    buttons.forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.mode===mode)));
    input.previousElementSibling.textContent = {speech:'本镜台词',caption:'本镜字幕',visual:'画面修改要求'}[mode];
    input.maxLength=mode==='visual'?1200:300;
    input.value=drafts[mode] ?? '';
    input.placeholder = mode==='visual'?'例如，让右侧的行星轨道更明显':'';
    voice.parentElement.hidden=mode!=='speech';
    form.querySelector('.revision-note').textContent={
      speech:'只重配本镜，字幕随台词更新。'+(run.image_mode==='q_presenter'?'讲解员口型按新配音同步。':'')+'保留原片。',
      caption:'在本机替换本镜字幕，保留原声和口型。清空可隐藏字幕。',
      visual:'保留旁白和时长，只让模型修改这一镜的画面。'
    }[mode];
    status.textContent='';
  }
  buttons.forEach(b=>b.onclick=()=>choose(b.dataset.mode));
  choose(modes[0]);
  submit.onclick=async()=>{
    const body={edit:true,edit_kind:mode,run_dir:run.id,shot_id:shot.id};
    const text=input.value.trim();
    if (mode!=='caption' && !text) { status.textContent='请先填写内容';input.focus();return; }
    if (mode==='visual') body.note=text;
    else body.text=text;
    if (mode==='speech') {
      const v=voices[voice.selectedIndex];
      body.tts=v.engine;
      body.voice=v.id;
    }
    const fields=[...buttons,input,voice,submit];
    fields.forEach(el=>el.disabled=true);
    status.textContent='';
    try {
      const consent=await confirmServices(body);
      if (!consent || !form.isConnected || selectedRunId!==run.id) return;
      const result=await fetch('/api/edit',{method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({...body,...consent})});
      const data=await result.json();
      if (!result.ok) throw Error(data.error||'提交失败');
      status.textContent='已提交，可在任务队列查看';
      while (form.isConnected) {
        await new Promise(resolve=>setTimeout(resolve,1500));
        const response=await fetch('/api/jobs?ids='+encodeURIComponent(data.job.id));
        if (!response.ok) throw Error('请到任务队列查看状态');
        const job=(await response.json()).jobs[0];
        if (!job || job.status==='failed') throw Error(job?.error||'任务已移除');
        if (job.status==='ok') {
          const link=document.createElement('a');
          link.href=runLink('studio_jobs/'+job.id);
          link.textContent='查看新版本 →';
          status.replaceChildren(link);
          if (!document.hidden) await refreshRuns();
          return;
        }
        status.textContent=job.progress_pct+'% · '+job.stage;
      }
    } catch(error) { status.textContent=error.message; }
    finally { fields.forEach(el=>el.disabled=false); }
  };
}
