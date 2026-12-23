'use strict';
const $ = s => document.querySelector(s);
const esc = t => String(t).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const attr = esc;
const media = (id, name) => '/media/' + encodeURIComponent(id) + '/' + name;
let lib, project, current = 0, busy = false, noteTimer;
let savedSnapshot;
const previews = new Map();
const perf = id => lib.performances.find(x => x.id === id);
const selected = () => project?.shots[current];
const duration = s => perf(s.performance).duration / s.tempo;
const seconds = n => Number(n.toFixed(2)) + ' 秒';
const btn = (act, label, id='') => '<button class="option" data-act="'+act+'" data-id="'+attr(id)+'">'+label+'</button>';
function note(msg, sticky=false) { clearTimeout(noteTimer); $('#status').textContent=msg; if(!sticky) noteTimer=setTimeout(()=>$('#status').textContent='',4500); }
async function request(op, fields={}) {
  const r=await fetch('/api/command',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({...fields,op})});
  const data=await r.json(); if(!r.ok) throw Error(data.error); return data;
}
async function reload(id) {
  const r=await fetch('/api/library'); if(!r.ok) throw Error('无法打开工作区');
  lib=await r.json();
  // Keep the current project when returning from the other workbench pages.
  try { id ??= sessionStorage.getItem('studio.editor.project'); } catch {}
  project=lib.projects.find(x=>x.id===id)||lib.projects[0];
  try { sessionStorage.setItem('studio.editor.project', project.id); } catch {}
  savedSnapshot=JSON.stringify(project);
  current=Math.min(Math.max(current,0),Math.max(project.shots.length-1,0)); draw();
}
async function save() {
  project=await request('save',project);
  savedSnapshot=JSON.stringify(project);
  lib.projects=lib.projects.map(p=>p.id===project.id?project:p);
}
function open(title, html) { $('#modalTitle').textContent=title; $('#modalBody').innerHTML=html; if(!$('#modal').open) $('#modal').showModal(); }
const emptyPlayer = `
  <div class="placeholder">
    <svg width="44" height="44" viewBox="0 0 32 32" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round" aria-hidden="true">
      <rect x="2.5" y="5.5" width="27" height="21" rx="4"/>
      <path d="m13 11 8 5-8 5z"/>
    </svg>
    <strong>添加第一个镜头</strong>
    <div class="tools">
      <button data-act="generated">从作品库添加</button>
      <button class="mainbtn" data-act="library">从表演库添加</button>
    </div>
  </div>`;

function drawInspector(s, p) {
  const inspector = $('#inspector');
  if (!s) {
    inspector.innerHTML='<p class="empty">添加镜头后，可在这里调整播放速度、<br>动作幅度和台词。</p>';
    return;
  }
  inspector.innerHTML = `
    ${p.media ? '<p class="clipnote">视频片段可调速、加字幕和配音。动作和运镜已固定。</p>' : ''}
    <label for="shotname">镜头名称</label>
    <input type="text" id="shotname" maxlength="80" value="${attr(s.title)}">
    <div class="twocol">
      <div><label for="tempo">播放速度</label>
        <input id="tempo" type="number" min=".5" max="2" step=".05" value="${s.tempo}"></div>
      <div><label for="gain">动作幅度</label>
        <input id="gain" type="number" min="0" max="1.5" step=".05" value="${s.amplitude}"></div>
    </div>
    <label for="camera">摄像机</label>
    <select id="camera"><option value="original">原有运镜</option><option value="locked">固定机位</option></select>
    <label for="caption">台词 / 字幕</label>
    <textarea id="caption" maxlength="300" placeholder="可选，输入本镜台词或字幕">${esc(s.caption)}</textarea>
    <label for="voice">配音</label>
    <select id="voice"><option value="">仅字幕</option>${lib.voices.map(v=>'<option>'+esc(v)+'</option>').join('')}</select>
    <div class="rowtools">
      <button data-act="apply">保存修改</button>
      <button class="mainbtn" data-act="preview">生成预览</button>
      <button data-act="collect">收藏表演</button>
    </div>
    <div class="rowtools">
      <button data-act="left" ${current===0?'disabled':''}>前移</button>
      <button data-act="right" ${current===project.shots.length-1?'disabled':''}>后移</button>
      <button data-act="remove">移出</button>
    </div>`;
  $('#camera').value=s.camera;
  $('#voice').value=s.voice||'';
  if (p.media) {
    for(const field of ['#gain','#camera','[data-act="collect"]']) $(field).disabled=true;
  }
}

function draw(){
  const s=selected(), p=s && perf(s.performance);
  $('#projectName').textContent=project.name;
  $('#aspect').value=project.aspect || '16:9';
  $('#summary').textContent=project.shots.length+' 个镜头　·　'+seconds(project.shots.reduce((n,x)=>n+duration(x),0))+'　·　24 fps';
  $('#index').textContent=s?(current+1)+' / '+project.shots.length:'';
  $('#monitor').textContent=s?lib.actors.find(x=>x.id===p.actor).name+' / '+p.name:'';
  const clip=s && (previews.get(JSON.stringify(s)) || (s.tempo===1 && s.amplitude===1 && s.camera==='original'?p.preview:null));
  $('#player').innerHTML=clip?'<video controls playsinline preload="none" poster="'+media(clip,'poster.jpg')+'" src="'+media(clip,'film.mp4')+'"></video>':(s?'镜头已修改，点击生成预览':emptyPlayer);
  drawInspector(s, p);
  $('#strip').innerHTML=project.shots.map((x,i)=>'<button class="clip '+(i===current?'active':'')+'" data-act="select" data-id="'+i+'"><img alt="" src="'+media(perf(x.performance).preview,'poster.jpg')+'"><span>'+esc(x.title)+'<small>'+String(i+1).padStart(2,'0')+' / '+seconds(duration(x))+'</small></span></button>').join('')||'<p class="empty">镜头序列为空。</p>';
  $('#cast').innerHTML=lib.actors.map(a=>'<button class="tile" data-act="actor" data-id="'+attr(a.id)+'"><img alt="" src="'+media(a.preview,'poster.jpg')+'"><span><strong>'+esc(a.name)+'</strong><small>'+lib.performances.filter(p=>p.actor===a.id).length+' 段表演</small></span></button>').join('');
}
function readShot(){
  const s=selected(); if(!s || !$('#shotname')) return false;
  const prev=JSON.stringify(s), name=$('#shotname').value.trim(), t=Number($('#tempo').value), a=Number($('#gain').value);
  if(!name||!$('#tempo').value||!$('#gain').value||t<.5||t>2||a<0||a>1.5)throw Error('请检查镜头名称、播放速度与幅度');
  Object.assign(s,{title:name,tempo:t,amplitude:a,camera:$('#camera').value,caption:$('#caption').value,voice:$('#voice').value});
  return prev!==JSON.stringify(s);
}
async function task(op,fields,msg) {
  note(msg,true);const {task:id}=await request(op,fields);
  for(;;){await new Promise(r=>setTimeout(r,650));const r=await (await fetch('/api/task/'+id)).json();
    if(r.status==='done')return r.result; if(r.status==='error')throw Error(r.error);}
}
function library(actor){const ps=lib.performances.filter(p=>!actor||p.actor===actor);
  open(actor?lib.actors.find(a=>a.id===actor).name:'添加表演',ps.map(p=>btn('add',esc(p.name)+'<small>'+esc(lib.actors.find(a=>a.id===p.actor).name)+' · '+seconds(p.duration)+'</small>',p.id)).join(''));}
async function generated(runId) {
  const response=await fetch('/api/runs');
  if(!response.ok) throw Error('成片列表加载失败');
  const {runs}=await response.json();
  const clips=runId ? runs.filter(x=>x.id===runId) : runs;
  const targets=lib.projects.map(x=>'<option value="'+attr(x.id)+'" '+(project.id===x.id?'selected':'')+'>'+esc(x.name)+'</option>').join('');
  open('添加成片到工程',clips.length ?
    '<label for="target">目标工程</label><select id="target">'+targets+'</select>'+
    clips.map(x=>btn('use-generated',esc(x.title)+'<small>'+seconds(x.duration)+' · '+(x.planner==='agent'?'可编辑表演':'视频片段')+'</small>',x.id)).join('') :
    '<p>暂时没有可添加的成片。<a href="/create">新建生成</a></p>');
}
function setBusy(value) {
  busy=value;
  $('#inspector').inert=value;
  $('#aspect').disabled=value;
  $('[data-act="export"]').disabled=value;
}
async function act(action,id){
  if(busy)return;
  setBusy(true);
  try{
    if (!project) return;
    readShot();
    if (action==='aspect') project.aspect=$('#aspect').value;
    if (JSON.stringify(project) !== savedSnapshot) await save();
    if (action === 'apply') { draw(); note('镜头已保存'); return; }
    const s=selected();
    if(action==='aspect'){note('已保存导出画幅');return;}
    if(action==='generated') await generated();
    if(action==='use-generated'){
      const target=lib.projects.find(p=>p.id===$('#target').value);
      const result=await task('add-generated',{run:id,id:target.id,revision:target.revision},'正在复制成片到工程…');
      $('#modal').close();
      current=target.shots.length;
      await reload(result.project);
      note(result.media?'已添加视频片段':'已添加可编辑表演');
    }
    if(action==='select'){current=Number(id);draw();}
    if(action==='actor'||action==='library')library(action==='actor'?id:null);
    if(action==='add'){
      const p=perf(id);
      project.shots.push({id:crypto.randomUUID().replaceAll('-',''),performance:id,title:p.name,tempo:1,amplitude:1,camera:'original',caption:'',voice:''});
      current=project.shots.length-1;await save();$('#modal').close();draw();}
    if(action==='projects')open('制作项目',lib.projects.map(p=>btn('switch',esc(p.name)+'<small>'+p.shots.length+' 镜</small>',p.id)).join('')+btn('duplicate','复制当前工程'));
    if(action==='switch'){$('#modal').close();current=0;await reload(id);}
    if(['new','duplicate','collect'].includes(action))open({new:'新工程',duplicate:'复制工程',collect:'收藏这段表演'}[action],'<label for="newname">名称</label><input type="text" id="newname" maxlength="80" value="'+attr(action==='duplicate'?project.name+' 副本':action==='collect'?s.title:'')+'"><div class="rowtools"><button class="mainbtn" data-act="confirm-'+action+'">保存</button></div>');
    if(action==='confirm-new'||action==='confirm-duplicate'){
      const p=await request(action==='confirm-new'?'new-project':'duplicate',{id:project.id,name:$('#newname').value});$('#modal').close();current=0;await reload(p.id);}
    if(action==='confirm-collect'){
      const name=$('#newname').value;if(!name.trim())throw Error('请填写表演名称');
      $('#modal').close();await task('save-performance',{shot:s,name},'正在渲染并收藏表演…');await reload(project.id);note('已存入角色的表演库');}
    if(action==='preview'){
      const r=await task('preview',{shot:s},'正在渲染镜头…');previews.set(JSON.stringify(s),r.preview);draw();note('预览已更新');}
    if(action==='left'||action==='right'){
      const next=current+(action==='left'?-1:1);if(next>=0&&next<project.shots.length){
        [project.shots[current],project.shots[next]]=[project.shots[next],project.shots[current]];current=next;await save();draw();}}
    if(action==='remove'&&confirm('从本片移出这个镜头？角色与收藏的表演仍可使用。')){
      project.shots.splice(current,1);current=Math.max(0,Math.min(current,project.shots.length-1));await save();draw();}
    if(action==='export'){
      if(!project.shots.length)throw Error('先添加一个镜头');
      if(project.shots.some(x=>x.voice&&x.caption)&&!confirm('将所选镜头的台词发给 MiniMax 生成配音并导出？'))return;
      await task('export',{id:project.id,revision:project.revision},'正在合成影片…');await reload(project.id);historyView();note('影片已导出');}
    if(action==='history')historyView();
    if(action==='import')open('导入角色','<label for="aname">角色名称</label><input type="text" id="aname" maxlength="80"><label for="kind">角色类型</label><select id="kind"><option value="human">人物</option><option value="animal">动物</option><option value="object">物件</option></select><label for="file">角色图 · SVG / PNG / JPEG</label><input type="file" id="file" accept=".svg,.png,.jpg,.jpeg"><p class="muted">位图导入会调用本地 Unlimited-SVG 推理。</p><button class="mainbtn" data-act="upload">导入并建立绑定</button>');
    if(action==='upload'){
      const f=$('#file').files[0], name=$('#aname').value.trim(), kind=$('#kind').value;
      if(!f||!name||f.size>12*1024**2)throw Error('请填写角色名称并选择 12 MB 以内的图片');
      const encoded=await new Promise((res,rej)=>{const r=new FileReader();r.onload=()=>res(r.result.split(',')[1]);r.onerror=rej;r.readAsDataURL(f);});
      $('#modal').close();await task('import',{name,kind,suffix:f.name.split('.').pop(),data:encoded},'正在准备角色和第一段表演…');await reload(project.id);note('已加入角色库');}
  }catch(e){note(e.message||String(e));}finally{setBusy(false);}
}
function historyView(){open('导出记录',lib.exports.filter(x=>x.project===project.id).map(x=>'<div class="historyrow"><b>'+esc(x.name)+'</b><small>v'+x.revision+' · '+seconds(x.duration)+'</small><a class="action" download="film.mp4" href="'+media(x.id,'film.mp4')+'">MP4 ↓</a><a class="action" download="project.json" href="'+media(x.id,'project.json')+'">工程 ↓</a></div>').join('')||'<p class="empty">这个工程还没有导出影片。</p>');}
document.addEventListener('click',e=>{const b=e.target.closest('[data-act]');if(b)act(b.dataset.act,b.dataset.id);});
$('#close').onclick=()=>$('#modal').close();
$('#inspector').addEventListener('input', () => note('镜头有修改，点击保存或生成预览'));
$('#aspect').onchange=()=>act('aspect');
reload().then(async()=>{
  const clip=new URLSearchParams(location.search).get('clip');
  if(clip){history.replaceState({},'',location.pathname);await generated(clip);}
}).catch(e=>note(e.message,true));
