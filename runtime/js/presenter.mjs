import {portraitRig} from './paper_portrait.mjs';
import {createHash} from 'node:crypto';

// Fixed 1280×720 stage. Keep the entire diagram intact, even for a scene that
// fills its own viewBox. The top labels and caption band stay outside both layers.
export function presenterLayout({size,side},visible) {
  const width=visible?1280*size/100:0;
  const panelWidth=Math.min(1280-width-88, 520*16/9);
  const height=panelWidth*9/16;
  const left=side==='left';
  return {
    actor:{x:left?28:1280-28-width,y:568-width,width},
    diagram:{x:visible?(left?1280-32-panelWidth:32):(1280-panelWidth)/2,
             y:330-height/2,width:panelWidth,height}
  };
}

export function makePresenter(host, fps, frames, shotCount) {
  const rig=portraitRig(host.profile);
  if (createHash('sha256').update(rig.preview()).digest('hex')!==host.sha)
    throw Error('讲解员造型与确认画稿不一致');
  if (host.sync && host.drive?.length!==frames) throw Error('讲解员的音画帧数不一致');
  return (frame,idx)=>{
    const visible=host.appear==='all'||idx===0||(host.appear==='ends' && idx===shotCount-1);
    const voice=host.sync?host.drive[frame]:null;
    const svg=visible?rig.frame(frame/fps,voice,host):'';
    return {...presenterLayout(host,visible),svg};
  };
}
