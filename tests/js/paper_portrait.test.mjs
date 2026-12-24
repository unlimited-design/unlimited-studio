import assert from 'node:assert/strict';
import test from 'node:test';
import {paperPortrait, portraitRig} from '../../runtime/js/paper_portrait.mjs';

const look = {
  hair:'waves', bangs:'center', glasses:'round', outfit:'shirt', pin:'none',
  beard:'none', face:'round', eyes:'round', hairColor:'#3a2f23', skin:'#ffdeb9',
  iris:'#553227', coat:'#526685', collar:'#fcfcfc'
};

function lip(svg) {
  assert.doesNotMatch(svg, /<image\b|NaN|undefined/);
  assert.equal(svg.match(/id="smileMask"/g)?.length, 1);
  const path = svg.match(/<clipPath id="smileMask"><path d="([^"]+)"/)[1];
  // The tongue clip, fill and lip outline use exactly the same geometry.
  assert.equal(svg.split('d="'+path+'"').length - 1, 3);
  return path;
}

test('standalone rig shares the paper proof, animates after 12s and isolates expression controls', () => {
  const rig=portraitRig(look);
  assert.equal(rig.preview(),paperPortrait(look,'jade','nod').preview());
  const quiet={open:0,round:0,accent:0}, talk={open:1,round:.4,accent:.7};
  const a=rig.frame(18,quiet), b=rig.frame(18,talk);
  assert.doesNotMatch(a,/gate|lattice|papergrain|<image/);
  assert.notEqual(lip(a),lip(b));
  assert.notEqual(a,rig.frame(19,quiet));
  const still={expressions:false};
  assert.equal(rig.frame(0,quiet,still),rig.frame(22,quiet,still));
  assert.notEqual(lip(rig.frame(0,quiet,still)),lip(rig.frame(0,talk,still)));
  assert.notEqual(rig.frame(2,quiet),rig.frame(2,quiet,{side:'right'}));
});

test('speech reshapes the original paths without changing the approved portrait', () => {
  const rest = {open:0, round:0, accent:0};
  const drive = Array(360).fill(rest);
  drive[91] = {open:1, round:0, accent:1};
  drive[92] = {open:1, round:1, accent:1};
  for (const [scene, motion] of [['plum','butterfly'], ['jade','nod'], ['night','blink']]) {
    const original = paperPortrait(look, scene, motion);
    const rig = paperPortrait(look, scene, motion, drive);
    assert.equal(rig.preview(), original.preview());
    const pose = Object.fromEntries(Object.entries(rig.TRACKS).map(([k,v]) => [k,v[0][1]]));
    const [a,b,c,d] = [90,91,92,93].map(i => rig.render(i/30,pose));
    assert.equal(lip(a), lip(d));
    assert.notEqual(lip(a), lip(b));
    assert.notEqual(lip(b), lip(c));
    const coords = frame => lip(frame).match(/[\d.]+/g).map(Number);
    const [closed, open, round] = [a,b,c].map(coords);
    assert.equal(closed[3], closed[9]);
    assert.ok(open[3] < open[9]);
    assert.ok(round[6]-round[0] < open[6]-open[0]);
    assert.ok(!b.includes('d="'+lip(original.render(91/30,pose))+'"'));
    const jaw = s => s.match(/<path d="M132 215Q[^"]+/)[0];
    const brow = s => s.match(/<g transform="translate\(0 [^"]+\)" ><path d="M-47 -52/)[0];
    assert.notEqual(jaw(a), jaw(b));
    assert.notEqual(brow(a), brow(b));
  }
});
