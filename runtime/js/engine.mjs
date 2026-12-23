import path from 'node:path';
import {existsSync,realpathSync} from 'node:fs';
import {fileURLToPath,pathToFileURL} from 'node:url';

function resolveRuntime() {
  if (process.env.MOTION_WORKER_JS) return process.env.MOTION_WORKER_JS;
  const parent = fileURLToPath(new URL('../../../', import.meta.url));
  const core = path.join(parent,'unlimited-motion-core');
  const root = process.env.UNLIMITED_MOTION_ROOT || (existsSync(core) ? core : path.join(parent,'unlimited-motion'));
  const resolved = realpathSync(path.join(root,'runtime','js'));
  if (resolved.includes('*') || !existsSync(path.join(resolved, 'walk.mjs'))) {
    throw Error('Motion JS runtime missing. Check UNLIMITED_MOTION_ROOT.');
  }
  return resolved;
}
export const motionJS = resolveRuntime();
export function motionModule(name) {
  if (!['walk','track_audit','eye_lens','subject_svg'].includes(name)) throw Error('Unexpected Motion module');
  return import(pathToFileURL(path.join(motionJS,name+'.mjs')).href);
}
