import assert from 'node:assert/strict';
import {writeFile} from 'node:fs/promises';
import {launchBrowser} from '../runtime/js/cdp.mjs';

const base = process.argv[2] || 'http://127.0.0.1:7816';
assert.match(base, /^http:\/\/127\.0\.0\.1:\d+$/);
const tab = await launchBrowser({width:1440, height:940});
const check = expression => tab.evalJson(expression);

async function waitFor(expression) {
  for (let i=0; i<130; i++) {
    if (await check(expression)) return;
    await new Promise(resolve => setTimeout(resolve, 60));
  }
  assert.fail('Timed out waiting for ' + expression);
}

async function checkTabs() {
  assert.equal(await check('document.querySelector("header h1").textContent'), 'Unlimited Studio');
  assert.match(await check('document.title'), /Unlimited Studio/);
  const tabs = await check(`Array.from(document.querySelectorAll('header nav a'))
    .filter(a => a.getClientRects().length).map(a => [a.pathname, a.innerText.trim()])`);
  assert.deepEqual(tabs, [
    ['/create', '新建生成'], ['/library', '作品库'], ['/rig', '自动骨骼'], ['/editor', '剪辑台'],
  ]);
}

async function checkNavigation() {
  await checkTabs();
  for (const id of ['library', 'rig', 'create']) {
    await check(`document.querySelector('nav [data-tab="${id}"]').click()`);
    assert.deepEqual(await check(`[location.pathname, document.querySelector('nav [aria-current="page"]').dataset.tab,
      ...Array.from(document.querySelectorAll('.view.active'), view => view.id)]`), ['/' + id, id, 'view-' + id]);
    assert.ok(await check("document.documentElement.scrollWidth <= innerWidth"));
  }
}

async function checkEditor(width) {
  await check("document.querySelector('nav a[href=\"/editor\"]').click()");
  await waitFor("!!document.querySelector('#strip .clip')");
  assert.deepEqual(await check(`[location.pathname,document.querySelector('nav [aria-current=page]').pathname,
    getComputedStyle(document.documentElement).colorScheme,document.documentElement.scrollWidth<=innerWidth]`),
    ['/editor','/editor','dark',true]);
  await checkTabs();
  if(process.argv[3]) await writeFile(process.argv[3] + '/editor-' + width + '.png',await tab.screenshotPng());
  for(const action of ['projects','history','library','generated','import','new','collect']) {
    await check(`document.querySelector('[data-act="${action}"]').click()`);
    await waitFor("!!document.querySelector('#modal[open]')");
    assert.ok(await check("document.querySelector('#modal').scrollWidth <= document.querySelector('#modal').clientWidth"));
    await check("document.querySelector('#close').click()");
  }
  await check("document.querySelector('nav a[href=\"/create\"]').click()");
  await waitFor("location.pathname==='/create' && !!document.querySelector('nav [aria-current=page]')");
  assert.equal(await check("document.querySelector('.view.active').id"), 'view-create');
}

try {
  await tab.send('Page.navigate', {url:base + '/'});
  await waitFor("document.querySelector('#queue-count')?.textContent.length > 0");
  assert.deepEqual(await check(`[location.pathname,document.querySelector('.view.active').id,
    document.querySelector('nav [aria-current=page]').pathname,getComputedStyle(document.documentElement).colorScheme]`),
    ['/','view-create','/create','dark']);
  assert.equal(await check('document.querySelectorAll("input[type=password]").length'), 0);
  assert.deepEqual(await check("Array.from(document.querySelectorAll('#in-provider option'), o=>o.value)"),
                   ['openrouter', 'deepseek']);
  assert.match(await check("document.querySelector('#provider-note').textContent"), /OpenRouter/);
  assert.deepEqual(await check("Array.from(document.querySelectorAll('#in-tts option'), o=>o.value)"),
                   ['edge', 'minimax']);
  assert.equal(await check("document.querySelector('#in-tts').value"), 'edge');
  assert.match(await check("document.querySelector('#voice-note').textContent"), /Microsoft/);
  assert.deepEqual(await check("Array.from(document.querySelectorAll('#svg-planner option'), o=>o.value)"),
                   ['basic', 'local', 'openrouter', 'deepseek']);
  for (const mode of ['svg','creative','normal']) {
    await check(`document.querySelector('#mode-${mode}').click()`);
    assert.equal(await check(`document.getElementById('${mode}-form').hidden`), false);
  }
  await checkNavigation();
  if (process.argv[3]) await writeFile(process.argv[3] + '/desktop.png', await tab.screenshotPng());
  await checkEditor(1440);
  await tab.send('Emulation.setDeviceMetricsOverride', {width:390, height:844, deviceScaleFactor:1, mobile:true});
  await checkNavigation();
  if (process.argv[3]) await writeFile(process.argv[3] + '/mobile.png', await tab.screenshotPng());
  await checkEditor(390);
  await tab.send('Page.navigate', {url:base + '/create#tech'});
  await waitFor("location.hash === '#tech' && !!document.querySelector('nav [data-tab=create][aria-current=page]')");
  assert.equal(await check("document.querySelector('.view.active').id"), 'view-create');
  console.log('Unlimited Studio OK: home, desktop/mobile editor and dialogs, creation modes, library, rig, legacy link fallback');
} finally {
  await tab.close();
}
