// Exercise the real form and its preflight contract without sending any jobs to providers.
import assert from 'node:assert/strict';
import {launchBrowser} from '../runtime/js/cdp.mjs';
const base = process.argv[2] || 'http://127.0.0.1:7816';
assert.match(base, /^http:\/\/127\.0\.0\.1:\d+$/);
const tab = await launchBrowser({width:1340, height:900});
try {
  await tab.send('Page.navigate', {url:base+'/create?mode=svg'});
  for (let n=0;n<100;n++) {
    if (await tab.evalJson('!!document.querySelector("#svg-planner") && document.readyState==="complete"')) break;
    await new Promise(resolve=>setTimeout(resolve,60));
  }
  const matrix = await tab.evalJson(`(async()=>{
    const input=svgEl('file'), dt=new DataTransfer();
    dt.items.add(new File(['fixture'],'cat.jpg',{type:'image/jpeg'}));
    input.files=dt.files; input.dispatchEvent(new Event('change'));
    svgEl('kind').value='animal';
    svgEl('prompt').value='测试';
    const original=window.fetch;
    const rows=[];
    try {
      window.fetch=async(url,init)=>{
        if(url==='/api/svg-motion') throw new Error('Unexpected job');
        if(url!=='/api/svg-motion/preflight') return original(url,init);
        const req=JSON.parse(init.body);
        const res=await original(url,init);
        const check=await res.json();
        if (!res.ok) throw new Error(check.error);
        rows.push([req.engine,req.recognizer,req.planner,req.driver,req.provider,
          check.services.map(s=>s.id), 'image_b64' in req, svgEl('route').textContent,
          req.preset, req.topic, svgEl('ai').hidden, svgEl('prompt').disabled, svgEl('basic').hidden,
          req.background, req.audio, svgEl('bg').disabled, svgEl('submit').textContent]);
        return Response.json({error:'fixture stop'},{status:400});
      };
      const values=id=>[...svgEl(id).options].map(o=>o.value);
      for(const engine of values('engine')) for(const recognizer of values('recognizer'))
        for(const planner of values('planner')) for(const driver of values('driver')) {
          if (planner === 'basic' && driver !== 'both') continue;
          if (planner === 'deepseek' && driver !== 'skill') continue;
          if ((planner === 'basic' || driver === 'skill') && recognizer !== 'openrouter') continue;
          for(const [id,v] of Object.entries({engine,recognizer,planner,driver})) {
            svgEl(id).value=v;
            svgEl(id).dispatchEvent(new Event('change'));
          }
          await svgEl('form').onsubmit({preventDefault(){}});
        }
      svgEl('planner').value='basic';
      svgSettings();
      svgEl('bg').value='dark';
      svgSettings();
      for(const model of ['local','openrouter','deepseek']){
        svgEl('planner').value=model;
        svgEl('driver').value='skill';
        svgSettings();
        for(const bg of ['skill','studio','dark','mountain','transparent']){
          svgEl('bg').value=bg;
          svgSettings();
          await svgEl('form').onsubmit({preventDefault(){}});
        }
      }
      svgEl('planner').value='basic';
      svgSettings();
      if(svgEl('bg').value!=='dark'||svgEl('audio').disabled)throw Error('lost basic mode settings');
      return rows;
    } finally {window.fetch=original;}
  })()`);
  assert.equal(new Set(matrix.map(row=>row.slice(0,5).join('/'))).size,66);
  const extra=matrix.slice(-15);
  assert.equal(new Set(extra.map(row=>[row[4],row[13]].join('/'))).size,15);
  for(const row of extra){
    assert.equal(row[2],'agent');
    assert.equal(row[15],false);
    if(row[13]==='transparent')assert.equal(row[14],'none');
    assert.ok(row[16].endsWith(row[13]==='transparent'?'WebM':'MP4'));
  }
  for(const [engine,recognizer,planner,driver,provider,services,uploaded,hint,preset,topic,hidden,disabled,presetsHidden] of matrix){
    assert.equal(uploaded,false);
    assert.deepEqual([hidden,disabled,presetsHidden], [['basic','agent'].includes(planner),planner==='basic',planner!=='basic']);
    if(planner==='basic') assert.deepEqual([recognizer,driver,preset,topic],['structure','rig','hop','小跳后落地']);
    else assert.deepEqual([preset,topic],[null,'测试']);
    const expected=[];
    if(engine==='qianfan')expected.push('svg-qianfan');
    if(engine==='gpt-6.3')expected.push('svg-vector');
    if(recognizer==='openrouter')expected.push('svg-recognition');
    if(planner==='openrouter')expected.push('svg-director');
    if(planner==='agent'){
      assert.ok(['local','openrouter','deepseek'].includes(provider));
      if(provider !== 'local')expected.push('agent-director-'+provider);
      assert.deepEqual([recognizer,driver],['structure','rig']);
    }
    assert.deepEqual(services,expected);
    assert.equal(hint.startsWith('全程本地'),!expected.length);
  }
  const available = await tab.evalJson(`(()=>{
    svgEl('planner').value='basic';
    const rows = [];
    for(const kind of ['animal','human','object']) {
      svgEl('kind').value=kind;
      svgSettings();
      rows.push([...svgEl('preset').options].filter(o=>!o.disabled).map(o=>o.value));
    }
    svgEl('preset').value='float';
    svgEl('kind').value='animal';
    svgSettings();
    rows.push(svgEl('preset').value, svgEl('kind').options[3].disabled);
    svgEl('planner').value='local';
    svgSettings();
    rows.push(svgEl('kind').options[3].disabled);
    svgEl('kind').value='multi-object';
    svgSettings();
    rows.push(svgEl('driver').value,svgEl('planner').querySelector('[value=deepseek]').disabled);
    return rows;
  })()`);
  assert.deepEqual(available, [['hop','tilt','nod'],['hop','tilt','wave'],['hop','sway','float'],'hop',true,false,'gpt',true]);
  console.log('SVG form and live preflight OK for', matrix.length, 'combinations');
} finally {
  await tab.close();
}
