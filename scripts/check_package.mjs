// Exercise only a freshly unpacked Studio source package. The home is always temporary.
import assert from 'node:assert/strict';
import {spawn, execFileSync} from 'node:child_process';
import {mkdtemp, mkdir, readFile, rm, writeFile} from 'node:fs/promises';
import {once} from 'node:events';
import {tmpdir} from 'node:os';
import {join, resolve} from 'node:path';
import {launchBrowser} from '../runtime/js/cdp.mjs';

const root = resolve(process.argv[2]);
const image = await readFile(join(root, 'unlimited-motion/assets/cast/compass.svg'));
const home = await mkdtemp(join(tmpdir(), 'studio-browser-'));
const env = {PATH:process.env.PATH, HOME:home, UNLIMITED_STUDIO_HOME:home,
  UNLIMITED_MOTION_HOME:join(home, 'cache'), MOTION_PYTHON:process.env.MOTION_PYTHON || 'python3'};
const proc = spawn(join(root, 'unlimited-studio/scripts/studio'), ['--port','0'],
                   {cwd:home, env, stdio:['ignore','pipe','inherit']});
const exited = once(proc,'exit');
let tab;
const delay = ms=>new Promise(r=>setTimeout(r,ms));
const wait = async check=>{
  for(let i=0;i<400;i++) { if(await check()) return; await delay(100); }
  throw Error('Timeout during project integration: '+check);
};
try {
  const [log] = await Promise.race([once(proc.stdout,'data'),exited]);
  const url = String(log).match(/http:\/\/127\.0\.0\.1:\d+/)?.[0];
  assert(url, 'Packaged Studio did not start');
  async function request(path, body) {
    const res = await fetch(url+path, {method:body?'POST':'GET',headers:{Origin:url,'Content-Type':'application/json'},
      body:body ? JSON.stringify(body) : undefined});
    const data=await res.json();
    assert(res.ok, JSON.stringify(data));
    return data;
  }
  await request('/api/svg-motion', {planner:'basic',kind:'object',preset:'hop',duration:1,
    aspect:'9:16',audio:'none',image_name:'compass.svg',image_b64:image.toString('base64')});
  await wait(async()=>{
    const job=(await request('/api/jobs')).jobs[0];
    if (job.status==='failed') throw Error(job.error);
    return job.status==='ok';
  });
  tab=await launchBrowser({width:1440,height:940});
  const js=expression=>tab.evalJson(expression);
  await tab.send('Page.navigate',{url:url+'/'});
  await wait(()=>js("!!document.querySelector('#view-create.active')"));
  await wait(()=>js("!!document.querySelector('#jobs-list a[href^=\"/library?run=\"]')"));
  await js("document.querySelector('#jobs-list a[href^=\"/library?run=\"]').click()");
  await wait(()=>js("!!document.querySelector('#run-detail video')"));
  assert.equal(await js('location.pathname'), '/library');
  assert.equal(await js('document.querySelectorAll("nav a").length'), 3);
  const video=await fetch(await js('document.querySelector("#run-detail a[download]").href'), {headers:{Range:'bytes=0-31'}});
  assert.equal(video.status,206);
  assert.equal((await video.arrayBuffer()).byteLength,32);

  // A short silent, editable local fixture. Only the caption submit may reach the renderer.
  const job = 'studio_jobs/job-text';
  const folder = join(home, 'generation',job);
  await mkdir(join(folder,'audio'), {recursive:true});
  await mkdir(join(folder,'shots'));
  const code = 'function renderShot(){return \x60<svg viewBox="0 0 1280 720"><rect width="1280" height="720" fill="#123456"/></svg>\x60}';
  await writeFile(join(folder,'shots/s1.js'),code);
  const shot = {id:'s1',title:'第一镜',start_s:0,duration:1,words:[],anchors:{},narration:'原台词',cues:[{text:'原台词',start:0,end:1}]};
  const save=(name,obj)=>writeFile(join(folder,name),JSON.stringify(obj));
  const audio=join(folder,'audio/master.wav');
  execFileSync('ffmpeg',['-v','error','-f','lavfi','-i','anullsrc=r=24000:cl=mono','-t','1',audio]);
  await writeFile(join(folder,'film.mp4'), await readFile(join(root,'unlimited-studio/examples/last-light.mp4')));
  await save('timeline.json',{title:'双仓联调',master_wav:audio,shots:[shot],theme:{bg:'#123456'},fps:24,total_duration:1});
  await save('storyboard.json',{shots:[shot]});
  await save('evidence.json',{});
  await tab.send('Page.navigate',{url:url+'/editor?clip='+encodeURIComponent(job)});
  await wait(()=>js("!!document.querySelector('.change-shot')"));
  assert.equal(await js("document.querySelector('.film-bar h2').textContent"), '双仓联调');
  await js("document.querySelector('.change-shot').click()");
  assert.equal(await js("document.querySelector('.shot-form textarea').value"), '原台词');
  await js("document.querySelector('.revise').click()");
  await wait(()=>js("document.querySelector('#cloud-review').open"));
  assert.deepEqual(await js("Array.from(document.querySelectorAll('#cloud-items input'),i=>i.value)"),['edge']);
  await js("document.querySelector('#cloud-cancel').click()");
  await wait(()=>js("!document.querySelector('.revise').disabled"));
  await js("document.querySelector('[data-mode=caption]').click()");
  await js("document.querySelector('.shot-form textarea').value='新字幕';document.querySelector('.revise').click()");
  await wait(()=>js("!!document.querySelector('.shot-form [role=status] a')"));
  await js("document.querySelector('.shot-form [role=status] a').click()");
  await wait(()=>js("document.querySelector('#run-detail')?.innerText.includes('新字幕')"));
  assert.equal(await js("document.querySelector('.shot-text').textContent"), '原台词');
  await tab.send('Emulation.setDeviceMetricsOverride',{width:390,height:844,deviceScaleFactor:1,mobile:true});
  await js("document.querySelector('.change-shot').click()");
  assert.ok(await js("document.documentElement.scrollWidth<=innerWidth"));
  assert.equal((await request('/api/runs')).runs.length,3);
  console.log('Package OK: SVG, library, range download, voice consent, local caption, new version, mobile');
} finally {
  if(tab) await tab.close();
  proc.kill();
  await exited;
  await rm(home,{recursive:true,force:true});
}
