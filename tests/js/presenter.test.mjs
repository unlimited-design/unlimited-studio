import {test} from 'node:test';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {portraitRig} from '../../runtime/js/paper_portrait.mjs';
import {makePresenter,presenterLayout} from '../../runtime/js/presenter.mjs';

test('every width keeps host, diagram and subtitles disjoint',()=>{
  for (const side of ['left','right']) for (let size=20;size<=38;size++) {
    const {actor:a,diagram:d}=presenterLayout({side,size},true);
    assert.ok(a.x+a.width<d.x || d.x+d.width<a.x);
    assert.ok(a.y>=70 && a.y+a.width<=580 && d.y>=70 && d.y+d.height<=590);
    assert.ok(Math.abs(d.width/d.height-16/9)<.001);
  }
});

test('film-clock face stays fixed across cuts and respects visibility',()=>{
  const profile={hairColor:'#140c32',skin:'#ffa875',iris:'#160c24',coat:'#343451',collar:'#fffddd'};
  const sha=createHash('sha256').update(portraitRig(profile).preview()).digest('hex');
  const host={profile,sha,size:30,side:'left',sync:true,appear:'ends',expressions:false,
    drive:Array(720).fill({open:0,round:0,accent:0})};
  host.drive[601]={open:.82,round:.54,accent:.2};
  const draw=makePresenter(host,24,720,3);
  assert.equal(draw(250,1).svg,'');
  assert.deepEqual(draw(0,0),draw(600,2));
  assert.notEqual(draw(600,2).svg,draw(601,2).svg);
  assert.equal(draw(601,2).svg.match(/id="smileMask"/g).length,1);
  assert.throws(()=>makePresenter({...host,sha:'other'},24,720,3));
  assert.throws(()=>makePresenter(host,30,900,3));
});
