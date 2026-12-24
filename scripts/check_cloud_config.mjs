// Use a loopback Studio. No generation requests leave this browser.
import assert from 'node:assert/strict';
import {launchBrowser} from '../runtime/js/cdp.mjs';
const base = process.argv[2] || 'http://127.0.0.1:7816';
assert.match(base, /^http:\/\/127\.0\.0\.1:\d+$/);
const tab = await launchBrowser({width:1260,height:920});
const evaluate = expression => tab.evalJson(expression);
async function waitFor(expression) {
  for (let i=0; i<100; i++) {
    if (await evaluate(expression)) return;
    await new Promise(resolve=>setTimeout(resolve, 50));
  }
  assert.fail('Timed out waiting for '+expression);
}
try {
  await tab.send('Page.navigate', {url:base + '/create?mode=normal'});
  await waitFor('document.readyState==="complete" && !!document.getElementById("provider-note")?.textContent');
  const missing = await evaluate(`document.documentElement.dataset.missingConfig.split(' ').filter(Boolean)`);
  if (process.argv.includes('--empty')) assert.ok(missing.includes('OPENROUTER_API_KEY'));
  await evaluate(`
    window.elById = id=>document.getElementById(id);
    window.changeField = (id,value)=>{
      const el=elById(id);
      if (typeof value==='boolean') el.checked=value;
      else el.value=value;
      el.dispatchEvent(new Event('change'));
    };
    window.calls = [];
    const realFetch=window.fetch;
    window.fetch=(url,init)=>{
      if(init?.method==='POST'){
        calls.push([url,init.body.includes?.('image_b64') ?? true]);
        if(!url.endsWith('/preflight')) throw Error('unexpected submission');
      }
      return realFetch(url,init);
    };
  `);
  async function checkHint(mode,keys) {
    const shown = await evaluate(`elById('${mode}-config').textContent`);
    const absent = keys.filter(key=>missing.includes(key));
    assert.equal(await evaluate(`elById('${mode}-config').hidden`), !absent.length);
    assert.deepEqual(shown.match(/[A-Z_]+_(?:KEY|ENDPOINT)/g)||[], absent);
    if (absent.length) assert.match(shown,/\.env.*重启/);
  }
  async function review(button, key='OPENROUTER_API_KEY') {
    await evaluate(`elById('${button}').click()`);
    await waitFor('elById("cloud-review").open');
    if (missing.includes(key)) {
      assert.equal(await evaluate('elById("cloud-accept").hidden'),true);
      assert.ok((await evaluate('elById("cloud-errors").textContent')).includes(key));
    } else {
      assert.equal(await evaluate('elById("cloud-accept").hidden'),false);
      assert.equal(await evaluate('elById("cloud-accept").disabled'),true);
    }
    await evaluate(`new Promise(done=>{
      elById('cloud-review').addEventListener('close',()=>done(true),{once:true});
      elById('cloud-cancel').click();
    })`);
    await waitFor(`!elById('${button}').disabled`);
  }
  await checkHint('normal',['OPENROUTER_API_KEY']);
  await evaluate("elById('in-topic').value='test'");
  assert.equal(await evaluate('elById("in-tts").value'), 'edge');
  await review('btn-submit');
  assert.match(await evaluate('elById("cloud-items").textContent'),/Edge-TTS/);
  await evaluate("changeField('in-provider','deepseek')");
  await checkHint('normal',['DEEPSEEK_API_KEY']);
  assert.match(await evaluate('elById("provider-note").textContent'),/DeepSeek/);
  await review('btn-submit','DEEPSEEK_API_KEY');
  assert.match(await evaluate('elById("cloud-items").textContent'),/DeepSeek/);
  await evaluate("changeField('in-image-mode','illustrate')");
  await checkHint('normal',['DEEPSEEK_API_KEY','OPENROUTER_API_KEY']);
  await evaluate("changeField('in-provider','openrouter')");
  await evaluate("changeField('in-tts','minimax');changeField('in-image-mode','illustrate_svg')");
  await checkHint('normal',['OPENROUTER_API_KEY','QIANFAN_API_KEY','MINIMAX_API_KEY']);
  await evaluate(`elById('mode-creative').click();
    const files = new DataTransfer();
    files.items.add(new File(['fixture'],'input.png',{type:'image/png'}));
    elById('creative-file').files=files.files;
    elById('creative-file').dispatchEvent(new Event('change'));`);
  await checkHint('creative',['OPENROUTER_API_KEY']);
  async function checkPaperMode(portrait) {
    assert.equal(await evaluate("elById('paper-portrait').getAttribute('aria-pressed')"), String(portrait));
    assert.equal(await evaluate("elById('paper-direct').getAttribute('aria-pressed')"), String(!portrait));
    assert.equal(await evaluate("elById('portrait-box').hidden"), !portrait);
    assert.equal(await evaluate("elById('creative-direct').hidden"), portrait);
    assert.equal(await evaluate("elById('creative-topic').required"), !portrait);
  }
  await checkPaperMode(true);
  await review('portrait-start');
  await evaluate("elById('paper-direct').click()");
  await checkPaperMode(false);
  assert.equal(await evaluate("new URLSearchParams(location.search).get('paper')"), 'direct');
  await review('creative-submit');
  await evaluate("elById('paper-portrait').click()");
  await checkPaperMode(true);
  await evaluate("elById('mode-svg').click()");
  await checkHint('svg',[]);
  await evaluate("changeField('svg-engine','qianfan');changeField('svg-planner','openrouter')");
  await checkHint('svg',['QIANFAN_API_KEY','OPENROUTER_API_KEY']);
  await evaluate("changeField('svg-stylize',true)");
  await checkHint('svg',['OPENROUTER_API_KEY','QIANFAN_API_KEY']);
  await evaluate("changeField('svg-engine','mlx-q8');changeField('svg-planner','local')");
  await checkHint('svg',['OPENROUTER_API_KEY']);
  await evaluate("changeField('svg-engine','mlx-q8');changeField('svg-planner','local');changeField('svg-stylize',false)");
  await checkHint('svg',[]);
  await evaluate("changeField('svg-planner','deepseek')");
  await checkHint('svg',['DEEPSEEK_API_KEY']);
  assert.ok(await evaluate("svgEl('driver').value==='skill' && svgEl('ai').hidden && !svgEl('agent').hidden"));
  await evaluate("changeField('svg-stylize',true)");
  await checkHint('svg',['OPENROUTER_API_KEY','DEEPSEEK_API_KEY']);
  await evaluate("changeField('svg-stylize',false);changeField('svg-planner','local')");
  await checkHint('svg',[]);
  await evaluate("changeField('rig-provider','openai')");
  await checkHint('rig',['OPENAI_API_KEY']);
  await evaluate("changeField('rig-provider','local')");
  await checkHint('rig',[]);
  assert.deepEqual(await evaluate('calls'),[
    ['/api/generate/preflight',false], ['/api/generate/preflight',false],
    ['/api/creative/preflight',false], ['/api/creative/preflight',false]
  ]);
  if (!missing.includes('OPENROUTER_API_KEY')) {
    // Exercise both consent paths with simulated submissions. No file reaches the server.
    await evaluate(`
      window.submissions=[];
      const preflightOnly=window.fetch;
      window.fetch=(url,init)=>{
        if(init?.method!=='POST' || url.endsWith('/preflight')) return preflightOnly(url,init);
        const {provider,cloud_consent,approved_services,image_b64}=JSON.parse(init.body);
        submissions.push([url,provider,cloud_consent,approved_services,!!image_b64]);
        return Response.json({error:'fixture stop'},{status:400});
      };
      elById('mode-creative').click();
      elById('paper-direct').click();
    `);
    for (const [button,path] of [['creative-submit','/api/creative'],['portrait-start','/api/paper-portrait/start']]) {
      await evaluate(`elById('${button}').click()`);
      await waitFor('elById("cloud-review").open');
      await evaluate(`document.querySelector('#cloud-items input').click();elById('cloud-accept').click()`);
      await waitFor('submissions.length>0');
      assert.deepEqual(await evaluate('submissions.shift()'),[path,'OpenRouter',true,['creative'],true]);
      if (button==='creative-submit') await evaluate("elById('paper-portrait').click()");
    }
    // Simulate a confirmed drawing. Real preflight, no model request or render.
    await waitFor('!elById("portrait-start").disabled');
    await evaluate(`
      window.films=[];
      const checkedFetch=window.fetch;
      window.fetch=(url,init)=>{
        if (init?.method!=='POST' || !url.startsWith('/api/paper-portrait/') ||
            url.endsWith('/preflight')) return checkedFetch(url,init);
        if (url.endsWith('/start')) return Response.json({token:'test'});
        if (url.endsWith('/preview')) return Response.json({
          sha:'proof',svg:'<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"/>'
        });
        if (url.endsWith('/confirm')) return Response.json({sha:'proof'});
        if (url.endsWith('/film')) {
          films.push(JSON.parse(init.body));
          return Response.json({error:'fixture stop'},{status:400});
        }
        return Response.json({});
      };
      elById('portrait-start').click();
    `);
    const approve = () => evaluate("document.querySelector('#cloud-items input').click();elById('cloud-accept').click()");
    await waitFor('elById("cloud-review").open');
    await approve();
    await waitFor('!elById("portrait-confirm").hidden && !elById("portrait-confirm").disabled');
    await evaluate("elById('portrait-confirm').click()");
    await waitFor('!elById("portrait-film").hidden && !elById("portrait-render").disabled');
    assert.ok(await evaluate("elById('portrait-voice').hidden"));
    await evaluate("elById('portrait-render').click()");
    await waitFor('films.length===1 && !elById("portrait-render").disabled');
    const silent = await evaluate('films.shift()');
    assert.equal(silent.tts, 'none');
    assert.ok(!silent.cloud_consent);
    await evaluate(`
      elById('portrait-dialogue').value='你好';
      elById('portrait-dialogue').dispatchEvent(new Event('input'));
    `);
    assert.ok(await evaluate("!elById('portrait-voice').hidden && elById('portrait-tts').value==='edge'"));
    await review('portrait-render', null);
    assert.equal(await evaluate('films.length'), 0);
    await evaluate("changeField('portrait-tts','minimax')");
    await checkHint('portrait',['MINIMAX_API_KEY']);
    await review('portrait-render','MINIMAX_API_KEY');
    await evaluate("changeField('portrait-tts','edge');elById('portrait-render').click()");
    await waitFor('elById("cloud-review").open');
    await approve();
    await waitFor('films.length===1');
    const voiced = await evaluate('films.shift()');
    assert.deepEqual(voiced, {...silent, tts:'edge', dialogue:'你好', approved_services:['edge'], cloud_consent:true});
    assert.equal(voiced.image_b64, undefined);
    assert.deepEqual(await evaluate('calls.slice(-3)'), Array(3).fill(['/api/paper-portrait/preflight',false]));
  }
  console.log('Cloud checks OK: generation, creative, portrait, SVG, voice, rig. No uploads or jobs.');
} finally { await tab.close(); }
