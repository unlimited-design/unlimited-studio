import fs from 'node:fs';
import path from 'node:path';
import {motionModule} from './engine.mjs';
/** Only this child process evaluates generated code. It receives data, never job paths or keys. */
import vm from 'node:vm';
import { createInterface } from 'node:readline';
const { makeEyeLens } = await motionModule('eye_lens');
const { makeRenderAnimatedSubject, makeRenderSubjectSvg, makeSpeechActivity } = await motionModule('subject_svg');

if (!process.permission || process.permission.has('child') || process.permission.has('fs.write', process.cwd())) {
  throw new Error('Restricted Node process required');
}

function compile({code, sharedBaseCode, ctx, actorFrames}) {
  const context = vm.createContext(Object.create(null), {
    codeGeneration: {strings: false, wasm: false}, microtaskMode: 'afterEvaluate'
  });
  const limit = {timeout: 1500};
  const shared = sharedBaseCode ? vm.runInContext(sharedBaseCode + '\n;({' +
    'fn: typeof renderSharedBase === "function" ? renderSharedBase : null,' +
    'coords: typeof SHARED_COORDS === "object" && SHARED_COORDS ? SHARED_COORDS : {},' +
    'hero: typeof renderHero === "function" ? renderHero : null })', context, limit) : {};
  if (sharedBaseCode && !shared.fn) throw new Error('Missing renderSharedBase');
  const runtime = {
    ...ctx, sharedCoords: shared.coords || {},
    sharedBase: shared.fn ? (opts = {}) => shared.fn(runtime, opts) : undefined,
    renderHero: shared.hero ? (x, y, pose = {}) => shared.hero(x, y, pose) : undefined,
    renderSubjectSvg: makeRenderSubjectSvg(ctx.assets),
    speechActivity: makeSpeechActivity(ctx.words),
    renderEyeLens: makeEyeLens(ctx.assets, ctx.duration),
    renderAnimatedSubject: makeRenderAnimatedSubject(ctx.assets, ctx.speechDrive, ctx.fps, actorFrames, name => {
      if (!actorFrames?.dir || !/^f_[0-9]+[.]png$/.test(name)) return null;
      const file = path.join(actorFrames.dir, name);
      return fs.existsSync(file) ? 'data:image/png;base64,'+fs.readFileSync(file).toString('base64') : null;
    }),
  };
  vm.runInContext(code, context, limit);
  context.__motionContext = runtime;
  const sample = new vm.Script('renderShot(__motionTime, __motionContext)');
  return t => {
    context.__motionTime = t;
    const svg = sample.runInContext(context, limit);
    if (typeof svg !== 'string') throw new Error('renderShot must return an SVG string');
    return svg;
  };
}

let render;
for await (const line of createInterface({input:process.stdin, crlfDelay:Infinity})) {
  try {
    const req = JSON.parse(line);
    if (!render) render = compile(req.init);
    process.stdout.write(JSON.stringify({svg:render(req.t)})+'\n');
  } catch (error) {
    process.stdout.write(JSON.stringify({error:String(error.message).slice(0,300)})+'\n');
    break;
  }
}
