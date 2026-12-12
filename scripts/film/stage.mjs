import * as T from 'three';
import {RoundedBoxGeometry} from '../../dist/preview/film/node_modules/three/examples/jsm/geometries/RoundedBoxGeometry.js';

const screen=document.querySelector('canvas'), ctx=screen.getContext('2d',{alpha:false});
const renderer=new T.WebGLRenderer({antialias:true,alpha:true,preserveDrawingBuffer:true});
renderer.setSize(1920,1080);
const scene=new T.Scene(),camera=new T.PerspectiveCamera(31,16/9,.1,80);
const colors={ink:'#071021',ice:'#a1e6ff',mist:'#b4cce6',white:'#f7faff',blue:'#125bc8'};
const clamp=x=>Math.max(0,Math.min(x,1)), ease=x=>clamp(x)**2*(3-2*clamp(x));
const images={};
for(const [k,name] of Object.entries({mmu:'mmu.png',eb:'ebwise.png',mcp:'mcp.svg'})){
 const im=new Image(); im.src='./assets/'+name; await im.decode(); images[k]=im;
}
function text(g,s,x,y,size,c=colors.white,weight=600,align='left',max=1700){
 g.fillStyle=c; g.textAlign=align; g.font=weight+' '+size+'px "Segoe UI", Arial';g.fillText(s,x,y,max);
}
function rect(g,x,y,w,h,r,c){g.fillStyle=c;g.beginPath();g.roundRect(x,y,w,h,r);g.fill()}
function glow(g,x,y,r,col){
 const q=g.createRadialGradient(x,y,0,x,y,r);q.addColorStop(0,col);q.addColorStop(1,'transparent');
 g.fillStyle=q;g.fillRect(x-r,y-r,r*2,r*2);
}
function calendar(g,x,y,s){
 g.save();g.translate(x,y);g.scale(s/100,s/100);
 rect(g,0,0,100,100,10,'#fff');rect(g,0,0,100,21,5,'#4285f4');rect(g,0,15,20,85,4,'#1967d2');
 rect(g,80,1,20,81,4,'#fbbc04');rect(g,19,80,62,20,2,'#34a853');rect(g,80,80,20,20,4,'#ea4335');
 text(g,'31',50,64,38,'#2967ce',650,'center');g.restore();
}
function surface(w,h){const a=document.createElement('canvas');a.width=w;a.height=h;return a.getContext('2d')}
const bg=surface(1920,1080);
bg.fillStyle='#050b16';bg.fillRect(0,0,1920,1080);
glow(bg,1260,452,990,'#15447c');glow(bg,1800,460,550,'#572844');glow(bg,875,1000,640,'#092945');
for(let x=-1200;x<2600;x+=130){
 bg.strokeStyle='#accdfa12';bg.lineWidth=1;bg.beginPath();bg.moveTo(x,95);bg.lineTo(x+1210,950);bg.stroke();
 bg.beginPath();bg.moveTo(x+1210,95);bg.lineTo(x,950);bg.stroke();
}
for(let i=0;i<1350;i++)rect(bg,Math.abs(Math.sin(45*i))*1920,Math.abs(Math.sin(i*.127+4))*1080,1,1,0,'#d6eaff35');
const fade=bg.createLinearGradient(0,0,1670,0);fade.addColorStop(0,'#050b16');fade.addColorStop(.38,'#050b16d9');fade.addColorStop(1,'#08142b00');
bg.fillStyle=fade;bg.fillRect(0,0,1920,1080);
scene.add(new T.HemisphereLight(0xf3fbff,0x688cba,1.9));
function key(col,x,y,z,i){const l=new T.DirectionalLight(col,i);l.position.set(x,y,z);scene.add(l);return l}
const rim=key(0xc8eeff,3,5,4,2.7);key(0x518dff,-4,-1,1,2);key(0xff9886,5,2,-4,2);
const rig=new T.Group();scene.add(rig);
const tiles=[],wires=[];
function plate(w,h,paint,metal=false){
 const obj=new T.Group();rig.add(obj);
 const geo=new RoundedBoxGeometry(w,h,.235,4,Math.min(.099,h*.08));
 const m=new T.MeshPhysicalMaterial({color:metal?0x96adc5:0x9acbf7,metalness:metal?.65:.33,roughness:.21,clearcoat:1});
 obj.add(new T.Mesh(geo,m));
 const g=surface(960,Math.round(960*h/w)),H=g.canvas.height;
 const q=g.createLinearGradient(0,0,960,H);
 q.addColorStop(0,metal?'#fff':'#f6fcff');q.addColorStop(.4,metal?'#a8b6c8':'#d0e7ff');q.addColorStop(1,metal?'#e1e8f2':'#96b9e5');
 rect(g,0,0,960,H,35,q);
 paint(g,H);
 const gloss=g.createLinearGradient(0,0,840,H);
 gloss.addColorStop(0,'#ffffff63');gloss.addColorStop(.32,'#ffffff00');gloss.addColorStop(.7,'#ffffff00');gloss.addColorStop(1,'#ffffff27');
 rect(g,0,0,960,H,34,gloss);
 g.beginPath();g.roundRect(4,4,952,H-8,34);g.strokeStyle='#ffffffce';g.lineWidth=8;g.stroke();
 const map=new T.CanvasTexture(g.canvas);map.colorSpace=T.SRGBColorSpace;map.anisotropy=4;
 const face=new T.Mesh(new T.PlaneGeometry(w-.105,h-.105),new T.MeshBasicMaterial({map,transparent:true}));
 face.position.z=.121;obj.add(face);tiles.push(obj);return obj;
}
function place(o,x,y,z,ry=0,rx=0,rz=0,scale=1){
 o.visible=true;o.position.set(x,y,z);o.rotation.set(rx,ry,rz);o.scale.setScalar(scale);
}
const word=(s,sub='',w=2.6,h=1.25)=>plate(w,h,(g,H)=>{
 text(g,s,480,H*(sub?.48:.63),Math.min(141,H*.405),colors.ink,700,'center',838);
 if(sub)text(g,sub,480,H*.83,Math.min(67,H*.208),'#174a82',600,'center',845);
});
const mmu=plate(2.74,1.34,g=>g.drawImage(images.mmu,90,96,780,282));
const eb=plate(2.72,1.35,g=>g.drawImage(images.eb,100,66,760,323));
const clic=word('CLiC','CAMPUS PORTAL');
const outlook=word('Outlook','OPTIONAL');
const cal=plate(2.72,1.35,g=>{calendar(g,60,133,208);text(g,'Google',312,227,99,colors.ink);text(g,'Calendar',312,339,99,colors.ink)});
const core=plate(1.65,1.65,g=>{
 for(let i=0;i<8;i++)for(const a of [0,1,2,3]){g.save();g.translate(480,480);g.rotate(Math.PI*a/2);rect(g,-310+i*85,-476,32,113,12,'#52637c');g.restore()}
 rect(g,100,100,760,760,85,'#192d42');rect(g,120,120,720,720,66,'#d5e2ef');
 g.drawImage(images.mcp,0,0,195,195,232,153,496,496);text(g,'MCP',480,760,145,colors.ink,680,'center')
},true);
const local=word('Local data','WINDOWS   /   DPAPI',2.95,1.35);
function date(n,label,brand){
 return plate(3,3.15,(g,H)=>{
 rect(g,30,30,900,H-60,42,'#f8fbff');
 if(brand==='eb')g.drawImage(images.eb,264,48,432,184);
 else {calendar(g,145,82,110);text(g,'Google Calendar',292,165,66,colors.ink)}
 text(g,n,480,681,485,colors.ink,680,'center');text(g,label,480,831,72,colors.blue,650,'center');
 });
}
const a=date('13','SUN   /   DEC','eb'),b=date('10','THU   /   DEC','g'),moved=date('13','SUN   /   DEC','g');
const tasks=[word('Lab notes','FRI    /    16:00',4.45,1.18),word('Project report','SUN    /    23:59',4.45,1.18),word('Reading','MON    /    09:00',4.45,1.18)];
const classCards=[word('Next class','10:00   /   ROOM  A2',4.5,1.22),word('Attendance','RECORDS   /   CLiC',4.5,1.22),word('Exams','WHEN RELEASED',4.5,1.22)];
const toast=plate(5.8,2.45,(g,H)=>{
 rect(g,16,16,928,H-32,28,'#0d213e');text(g,'MMU Academic Agent',65,92,43,'#92d8ff');text(g,'eBwise session expired',65,194,65);
 rect(g,65,248,480,95,20,'#e1f4ff');text(g,'Open eBwise login',98,312,41,colors.ink);
});
const login=word('Approve sign-in','MANUAL VERIFICATION',5.2,1.66);
const week=plate(6.35,3.95,(g,H)=>{
 text(g,'Weekly options',50,89,53,colors.ink);text(g,'ALPHA',890,86,38,'#854520',670,'right');
 ['MON','TUE','WED','THU','FRI'].forEach((d,i)=>{
  text(g,d,129+i*176,179,38,colors.blue,700,'center');
  for(let j=0;j<3;j++)rect(g,48+i*176,216+j*110,163,101,15,i===4?'#c3e7d9':'#eef6ff');
 });
});
const blocks=['LEC','LAB','TUT'].map((s,i)=>plate(1.07,.65,(g,H)=>{
 rect(g,5,5,950,H-10,80,['#1451af','#18365e','#00746c'][i]);text(g,s,480,H*.65,260,'white',680,'center')
}));
const dotGeo=new T.SphereGeometry(.052,16,12);
function wire(x1,y1,x2,y2){
 const curve=new T.CubicBezierCurve3(new T.Vector3(x1,y1,-.32),new T.Vector3(x1,(y1+y2)/2,-.5),new T.Vector3(x2,(y1+y2)/2,-.5),new T.Vector3(x2,y2,-.3));
 const tube=new T.Mesh(new T.TubeGeometry(curve,48,.013,6,false),new T.MeshBasicMaterial({color:0x9bcffe}));
 const dot=new T.Mesh(dotGeo,new T.MeshBasicMaterial({color:0xffffff}));rig.add(tube,dot);wires.push({tube,dot,curve});
}
for(const [x,y] of [[-1.99,1.75],[1.65,1.68],[-2,-1.65],[1.72,-1.68]])wire(x,y,0,0);
const headings=[
 ['Two dates.','One report.','Which one is right?'],
 ['One week.','Three places.','Coursework, classes and mail'],
 ['MMU','Academic Agent','A local assistant for Windows'],
 ['What changed','this week?','Ask a trusted AI assistant'],
 ['Same report.','New date.','Google Calendar  /  Optional'],
 ['Before you','leave home.','Check your CLiC snapshot'],
 ['Back in','one click.','You complete the sign-in'],
 ['A Friday','without class?','Timetable Planner  /  Alpha'],
 ['Your data.','Your choice.','Read-only campus access'],
 ['MMU','Academic Agent','github.com/wingkit123/MMU-Academic-Agent']
];
function gridNetwork(t,p,idx){
 const d=idx===1?1.035:1;
 place(idx===1?outlook:mmu,-1.99*d,1.75*d,.05,.19,-.22,.12);
 place(eb,1.65*d,1.68*d,.13,-.18,-.17,-.13);
 place(clic,-2*d,-1.65*d,.1,.18,-.26,-.09);
 place(cal,1.72*d,-1.68*d,.12,-.27,-.21,.11);
 if(idx===1)place(local,0,0,.26,.04,-.08,0,.85);
 if(idx!==1)place(core,0,0,.4,.06,-.13,.04,1+.045*Math.sin(p*Math.PI));
}
function animate(f,idx,p,t,line,beat,brand=false){
 tiles.forEach(o=>o.visible=false);
 const network=[1,2,9].includes(idx);
 for(const [j,w] of wires.entries()){
  w.tube.visible=w.dot.visible=(network && (idx===1 || j!==3)) || (idx===8 && j>1);
  w.dot.position.copy(w.curve.getPoint((t*.59+j*.26)%1));
 }
 rig.position.set(2.42,.09,0);
 rig.scale.setScalar(idx===0?1:idx===7?.91:.92);
 rig.rotation.set(-.07+.05*Math.sin(.6*t),-.17+.145*Math.sin(.42*t),.025*Math.sin(t*.5));
 camera.position.set(.23*Math.sin(t*.4),.14*Math.cos(t*.6),13.2+.42*Math.cos(t*.56)+.36*Math.cos(Math.PI*p));
 camera.lookAt(.02,0,0);rim.position.x=4*Math.cos(.92*t);
 const enter=ease(p*8), exit=ease((p-.933)*15);
 rig.position.z+=idx? (enter-1)*3-exit*2:-exit*2;
 rig.rotation.y+=.42*(1-enter)-.35*exit;
 if(idx===2||idx===9){
  rig.rotation.x-=.21*Math.sin(Math.PI*p);
  rig.rotation.y+=.28*Math.sin(2*Math.PI*p);
 }
 if(idx===4)camera.position.z+=.82*Math.sin(Math.PI*p);
 if(idx===0)rig.rotation.y-=.42*(1-enter);
 const closeUp=idx===2?1-ease((p-.08)/.35):idx===4?ease((p-.14)/.145)*(1-ease((p-.45)/.14)):
   idx===7?ease((p-.12)/.14)*(1-ease((p-.54)/.14)):0;
 if(closeUp){
  rig.position.x-=2.42*closeUp;
  rig.position.y-=.14*closeUp;
  rig.rotation.x-=.28*closeUp;
  rig.rotation.y+=.26*closeUp;
  camera.position.z-=closeUp*(idx===2?9.4:idx===4?3.1:3.8);
  camera.lookAt(0,0,0);
 }
 if(brand){
  rig.rotation.set(-.38,-.27,.055);rig.position.set(2.55,.04,0);
  rig.scale.setScalar(.97);camera.position.set(0,0,13.4);camera.lookAt(0,0,0);
 }

 if(network)gridNetwork(t,p,idx);
 else if(idx===0){
  place(a,-1.35,.54,.4,.14,-.07,.07,1.03);
  place(b,1.27,-.5,.88,-.23,-.06,-.09,1);
 }else if(idx===3||idx===5){
  place(idx===3?core:clic,-2.05,0,.17,.23,-.14,.09,idx===3?.97:.66);
  (idx===3?tasks:classCards).forEach((obj,j)=>{
   const reveal=ease(p*6-j*.55);
   place(obj,.95+1.9*(1-reveal),1.62-j*1.57,.05+.3*Math.cos(2*t+j),-.13,-.15,.025,.91+.035*Math.cos(t+j));
  });
 }else if(idx===4){
  const q=ease((p-.214)*5.1);
  place(cal,0,1.84,0,.03,-.04,.02,1.22);
  place(q<.5?b:moved,-1.42+q*2.83,-.6,1+1.1*Math.sin(q*Math.PI),.08+Math.sin(q*Math.PI)*1.24,-.1,-.15+.24*q,.84);
  place(tasks[1],1.39-2.78*q,-.58,.18,.05,-.07,.01,.60);
 }else if(idx===6){
  const q=ease((p-.54)*6);
  place(eb,-.6,1.85,0,.1,-.03,.05);
  place(toast,0,.02+.45*q,.43,-.14,-.04,-.04,1-.14*q);
  place(login,.19,-4.8+3*q,-.15,.06,-.2,.02,q*.82+.001);
 }else if(idx===7){
  const q=ease((p-.28)*4.5);
  place(week,0,0,.1,-.04,-.12,.018);
  place(blocks[0],-2.3,.21,.46,0,-.12);
  place(blocks[1],.03,-.52,.46,0,-.12);
  const clash=ease((p-.265)*12)*(1-ease((p-.39)*9));
  place(blocks[2],2.3-3.45*q-.61*clash,-.55+.76*q-.33*clash,.46+.68*Math.sin(q*Math.PI),0,-.12);
 }else{
  place(local,0,.68,.1,.03,-.19,.03,1.3);place(core,-1.68,-1.55,.32,.19,-.05,.1,1.16);
  place(cal,1.44,-1.56,.28,-.13,-.17,-.09,1.12);
 }
 renderer.render(scene,camera);
 ctx.drawImage(bg.canvas,0,0);
 glow(ctx,1290,480,400+40*beat,'#259dff50');
 ctx.drawImage(renderer.domElement,0,0);
 for(const w of wires)if(w.dot.visible){
  const pos=w.dot.getWorldPosition(new T.Vector3()).project(camera);
  glow(ctx,960+pos.x*960,540-pos.y*540,34,'#a0ebffcf');
 }
 const [a1,a2,sub]=headings[idx];
 const left=108;
 if(brand){
  rect(ctx,left,246,80,5,2,colors.ice);
  text(ctx,'WINDOWS    /    OPEN SOURCE',left+106,259,28,colors.ice);
  text(ctx,'MMU Academic',left,430,103,colors.white,690,'left',690);
  text(ctx,'Agent',left,542,103,colors.white,690);
  text(ctx,'Deadlines, classes and calendar',left,661,44,colors.mist,450);
  text(ctx,'updates for MMU students.',left,722,44,colors.mist,450);
  text(ctx,'Local snapshots     /     Read-only campus access',left,877,30,colors.ice,500);
  return;
 }
 if(idx===2&&closeUp>.1){rect(ctx,84,49,450,72,18,'#061326ed');rect(ctx,1310,49,542,72,18,'#061326ed');rect(ctx,150,919,1620,108,28,'#061326ed')}
 text(ctx,'MMU   /   ACADEMIC AGENT',left,100,24,colors.mist,650);
 text(ctx,'ILLUSTRATION   /   SYNTHETIC DATA',1812,100,23,colors.mist,600,'right');
 ctx.save();ctx.globalAlpha=1-ease(closeUp*3);ctx.translate(-220*closeUp,idx?24*(1-enter):0);
 rect(ctx,left,282,60+beat*12,5,2,colors.ice);
 text(ctx,(idx+1).toString().padStart(2,'0')+'     /     '+['DEADLINES','SOURCES','THE AGENT','MCP','CALENDAR','CAMPUS','WINDOWS','PLANNING','PRIVACY','OPEN SOURCE'][idx],left+82,295,27,colors.ice,650);
 text(ctx,a1,left,434,106,colors.white,700,'left',745);
 text(ctx,a2,left,550,106,colors.white,700,'left',730);
 text(ctx,sub,left,641,idx===9?30:37,colors.mist,450,'left',755);
 if(idx===7){
  text(ctx,'Live CLiC compatibility unverified',left,839,30,'#ffd791',600);
 }else if(idx===9){
  text(ctx,'Independent student project',left,799,28,colors.mist,500);
 }
 if(idx!==9){
  rect(ctx,left,698,Math.min(736,line.label.length*20+72),72,21,'#132f4e');
  text(ctx,line.label,left+27,745,31,colors.ice,600,'left',Math.min(680,line.label.length*20+14));
 }
 ctx.restore();
 if(closeUp>.98 && idx===7){
  rect(ctx,82,172,343,60,20,'#152c46');
  text(ctx,'ALPHA  /  SIMULATION',106,212,27,'#ffd791',630);
 }
 const caption=f>=line.start&&f<line.end+12?line.en:'';
 if(caption){
  ctx.font='500 40px "Segoe UI"';
  let lines=[''];
  for(const word of caption.split(' ')){
   let s=(lines.at(-1)+' '+word).trim();
   if(ctx.measureText(s).width>1610)lines.push(word);else lines[lines.length-1]=s;
  }
  lines.forEach((s,i)=>text(ctx,s,960,1000-(lines.length-1-i)*48,40,colors.white,500,'center'));
 }
}
window.init=(data,beats)=>{
 window.render=(f,format='jpeg',brand=false)=>{
  const v=f<30?0:f, idx=data.scenes.findIndex(s=>s.end>v),s=data.scenes[idx];
  const line=data.lines.filter(l=>l.scene===s.id).findLast(l=>l.start<=v)||data.lines.find(l=>l.scene===s.id);
  const pulse=beats.findLast(b=>b.frame<=v);
  animate(v,idx,(v-s.start)/(s.end-s.start),Math.max(0,v-30)/60,line,pulse?Math.exp((pulse.frame-v)/7):0,brand);
  return screen.toDataURL('image/'+format,.94).split(',')[1];
 };
};
