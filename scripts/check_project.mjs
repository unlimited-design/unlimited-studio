// Exercise only a freshly unpacked Studio source package. The home is always temporary.
import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {mkdtemp, readFile, rm, writeFile} from 'node:fs/promises';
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
  const p = await request('/api/command',{op:'new-project', name:'镜头测试'});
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
  await js("document.querySelector('nav a[href=\"/editor\"]').click()");
  await wait(()=>js("!!document.querySelector('#strip .clip')"));
  await js("document.querySelector('[data-act=projects]').click()");
  await wait(()=>js("!!document.querySelector('#modal[open] [data-act=switch]')"));
  await js(`document.querySelector('[data-act="switch"][data-id="${p.id}"]').click()`);
  await wait(()=>js("document.querySelector('#projectName').textContent==='镜头测试' && !!document.querySelector('#player .placeholder')"));
  if (process.argv[3]) await writeFile(join(process.argv[3],'empty.png'),await tab.screenshotPng());
  await js("document.querySelector('#player [data-act=library]').click()");
  await wait(()=>js("!!document.querySelector('#modal[open] [data-act=add]')"));
  await js("document.querySelector('#close').click()");
  await js("document.querySelector('#player [data-act=generated]').click()");
  await wait(()=>js("!!document.querySelector('#modal[open] [data-act=use-generated]')"));
  await js("document.querySelector('#close').click()");
  await js("document.querySelector('nav a[href=\"/library\"]').click()");
  await wait(()=>js(`!!document.querySelector('a[href^="/editor?clip="]')`));
  await js(`document.querySelector('a[href^="/editor?clip="]').click()`);
  await wait(()=>js(`!!document.querySelector('#modal[open] #target')`));
  assert.equal(await js('location.pathname'), '/editor');
  assert.equal(await js('document.querySelector("nav [aria-current=page]").pathname'), '/editor');
  assert.equal((await request('/api/library')).projects.find(x=>x.id===p.id).revision,1);
  assert.equal(await js("document.querySelector('#target').value"),p.id);
  await js(`document.querySelector('#target').value='${p.id}';document.querySelector('[data-act="use-generated"]').click()`);
  await wait(()=>js(`document.querySelector('#projectName').textContent==='镜头测试' && !!document.querySelector('#gain')?.disabled`));
  assert.equal(await js(`document.querySelectorAll('#strip .clip').length`),1);
  assert.equal(await js(`document.querySelector('#camera').disabled`),true);
  // The server can persist the new aspect before the editor receives the
  // updated revision. Wait for the editor to accept the next command.
  assert.equal(await js(`(()=>{
    const aspect=document.querySelector('#aspect');
    aspect.value='9:16';
    aspect.dispatchEvent(new Event('change'));
    return aspect.disabled && document.querySelector('[data-act="export"]').disabled;
  })()`),true);
  await wait(()=>js(`!document.querySelector('[data-act="export"]').disabled && !document.querySelector('#aspect').disabled`));
  assert.equal((await request('/api/library')).projects.find(x=>x.id===p.id).aspect,'9:16');
  if(process.argv[3]) await writeFile(join(process.argv[3],'editor.png'),await tab.screenshotPng());
  assert.equal(await js(`(()=>{
    const button=document.querySelector('[data-act="export"]');
    button.click();
    return button.disabled;
  })()`),true);
  await wait(()=>js(`!document.querySelector('[data-act="export"]').disabled`));
  assert.ok(await js(`!!document.querySelector('#modal[open] a[download="film.mp4"]')`),
            await js(`document.querySelector('#status').textContent`));
  const record=(await request('/api/library')).exports.find(x=>x.project===p.id);
  const video=await fetch(url+'/media/'+record.id+'/film.mp4',{headers:{Range:'bytes=0-31'}});
  assert.equal(video.status,206);
  assert.equal((await video.arrayBuffer()).byteLength,32);
  console.log('Package OK: generate, open editor, empty project tools, restore selection, choose project, import, change aspect, export, play');
} finally {
  if(tab) await tab.close();
  proc.kill();
  await exited;
  await rm(home,{recursive:true,force:true});
}
