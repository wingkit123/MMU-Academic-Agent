// Render one absolute point in time. No wall clock, network, external fonts or random state.
function drawFrame(canvas, board, index, t) {
  const c = canvas.getContext('2d');
  const {ink, blue, paper, mint, sky, white, muted} = board.palette;
  const scene = board.scenes[index];
  const clamp = x => Math.max(0, Math.min(x, 1));
  const step = (delay, duration = .5) => clamp((t - delay) / duration);
  const ease = x => 1 - (1 - x) ** 3;
  const spring = x => 1 - Math.cos(x * 7.5) * Math.exp(-6 * x);
  const at = (x, y, fn, scale = 1, r = 0) => {
    c.save(); c.translate(x,y); c.rotate(r); c.scale(scale,scale); fn(); c.restore();
  };
  const pop = (delay,x,y,fn) => {
    const p = step(delay,.68);
    if (!p) return;
    c.save(); c.globalAlpha *= clamp(p*4);
    at(x,y + 58*(1-spring(p)),fn,.93 + .07*spring(p)); c.restore();
  };
  function box(x,y,w,h,r,fill,shadow = false) {
    c.save();
    if (shadow) {c.shadowBlur = 40; c.shadowColor = '#081C4C26'; c.shadowOffsetY = 16;}
    c.fillStyle = fill; c.beginPath(); c.roundRect(x,y,w,h,r); c.fill(); c.restore();
  }
  function text(value,x,y,size,color=ink,weight=600,align='left',font='Segoe UI',max=1800) {
    c.fillStyle=color; c.textAlign=align; c.textBaseline='middle';
    c.font = weight+' '+size+'px "'+font+'", Arial, sans-serif';
    c.fillText(value,x,y,max);
  }
  const mono = (v,x,y,size,color=blue,align='left') => text(v,x,y,size,color,600,align,'Consolas');
  function line(points,color,width=3) {
    c.beginPath(); c.lineWidth=width; c.strokeStyle=color; c.lineCap='round'; c.lineJoin='round';
    points.forEach(([x,y],i)=>i?c.lineTo(x,y):c.moveTo(x,y)); c.stroke();
  }
  function dot(x,y,r,fill) {
    c.beginPath(); c.arc(x,y,r,0,2*Math.PI); c.fillStyle=fill; c.fill();
  }
  const check = (x,y,s,color) => line([[x-s,y],[x-.25*s,y+.7*s],[x+s,y-.75*s]],color,s*.32);
  function badge(x,y,label,w,bg,fg) {
    box(x,y,w,62,31,bg); text(label,x+w/2,y+29,28,fg,700,'center');
  }
  function mark(x,y,s) {
    at(x,y,()=>{
      for(let i=0;i<3;i++) {
        at(i*17,0,()=>box(-5,-22,12,44,5,i===2?mint:white),1,.32);
      }
    },s);
  }
  function miniGrid(x,y,phase) {
    at(x,y,()=>{
      for(let i=0;i<4;i++)for(let j=0;j<5;j++){
        const k=5*i+j;
        const color=[0,6,7,13,12,17].includes(k)?blue:k===9?mint:'#E3ECFF';
        box(j*92,i*68,81,56,13,color);
        if(k===9)check(j*92+40,i*68+28,14,ink);
      }
      const i=Math.floor(phase*2)%5;
      box(i*92,283,80,5,2,blue);
    });
  }
  function cover(){
    for(let i=0;i<7;i++){
      c.strokeStyle='#4774ED';c.lineWidth=2;
      c.beginPath();c.arc(1455,555,353+i*82+15*Math.sin(t*.8),0,Math.PI*2);c.stroke();
    }
    mark(133,125,1.1);mono('WINDOWS   /   STUDENT TOOLS',220,126,29,white);
    text('MMU',119,330,162,mint,800);
    text('Academic',112,491,164,white,800);
    text('Agent',113,653,164,white,800);
    text(scene.caption,126,816,43,white,600);
    text(scene.detail,127,885,36,'#DBE6FF',500);
    at(1418,522+10*Math.sin(t*2),()=>{
      at(4,-6,()=>box(-286,-240,570,514,42,ink,true),1,.27+t*.012);
      at(-10,4,()=>box(-290,-250,580,502,44,sky,true),1,.11);
      at(0,0,()=>{
        box(-290,-248,580,496,40,white,true);
        text('This week',-222,-157,54,ink,750);
        dot(199,-155,31,blue);check(199,-155,13,white);
        miniGrid(-223,-89,t);
        for(const x of [-179,178])box(x,-280,32,73,14,ink);
      },1,-.105+.025*Math.sin(t*1.6));
    },1+.021*t);
    at(1422,838+8*Math.cos(t*2),()=>badge(-232,-30,scene.cue,464,mint,ink),1,-.04);
  }
  function setup(){
    pop(.05,280,305,()=>{
      box(0,0,1360,534,34,ink,true);
      for(let i=0;i<3;i++)dot(54+i*33,48,9,[mint,sky,white][i]);
      mono('PowerShell   /   example after sign-in',1300,50,25,sky,'right');
      line([[0,94],[1360,94]],'#324666',2);
      scene.commands.forEach((s,i)=>{
        const progress=step(.45+i*1.6,1.02);
        if(!progress)return;
        mono('>',65,162+100*i,47,mint);
        mono(s.slice(0,Math.ceil(progress*s.length)),122,162+100*i,46,white);
      });
      ['Python','Node.js','DPAPI','Account'].forEach((s,i)=>{
        pop(3.42+i*.31,70+319*i,348,()=>{
          box(0,0,265,107,20,'#183952');dot(47,53,23,mint);check(47,53,11,ink);text(s,87,50,34,white);
        });
      });
    });
  }
  function sync(){
    function connect(x,y,u,v,delay) {
      const progress=step(delay,.7);
      if (!progress) return;
      const path = new Path2D();
      path.moveTo(x,y);path.bezierCurveTo(x+150,y,u-150,v,u,v);
      c.strokeStyle='#A8C1FB';c.lineWidth=6;c.stroke(path);
      const q = ((t-delay)*.64)%1, b=1-q;
      dot(b**3*x+3*b*b*q*(x+150)+3*b*q*q*(u-150)+q**3*u,b*b*(1+2*q)*y+q*q*(3-2*q)*v,11,blue);
    }
    scene.sources.forEach((s,i)=>connect(511,406+i*159,756,564,.55+i*.25));
    scene.clients.forEach((s,i)=>connect(1160,564,1420,330+i*117,2.5+i*.26));
    scene.sources.forEach((s,i)=>pop(.12+i*.24,128,343+i*159,()=>{
      box(0,0,392,125,24,white,true);box(28,28,70,70,17,blue);
      text(s[0],63,60,41,white,700,'center');text(s,125,59,41);
    }));
    pop(1.45,748,365,()=>{
      box(0,0,424,400,54,blue,true);
      c.beginPath();c.arc(212,126,45,Math.PI,Math.PI*2);c.strokeStyle=white;c.lineWidth=17;c.stroke();
      box(144,122,136,103,21,mint);dot(212,166,13,ink);box(206,166,12,30,3,ink);
      text('Local cache',212,286,48,white,700,'center');mono('DPAPI ENCRYPTED',212,345,29,white,'center');
    });
    scene.clients.forEach((s,i)=>pop(2.8+i*.28,1412,282+i*117,()=>{
      box(0,0,368,96,22,white,true);dot(44,48,10,blue);text(s,80,45,37);
    }));
    mono('READ ONLY',135,294,27,blue);mono('VIA MCP',1420,243,27,blue);
  }
  function calendar(){
    pop(.1,115,309,()=>{
      box(0,0,740,527,35,white,true);
      mono('GOOGLE CALENDAR  /  OPTIONAL',46,64,29);
      scene.commands.forEach((s,i)=>pop(.38+i*1.1,45,125+132*i,()=>{
        box(0,0,650,83,14,i===2?paper:ink);
        mono(s,18,41,31,i===2?blue:white);
      }));
      if(t>1.32)pop(1.32,644,162,()=>{dot(0,0,36,mint);check(0,0,17,ink);});
    });
    pop(.35,928,309,()=>{
      box(0,0,872,527,35,white,true);
      text('Week 04',47,66,49,ink,750);
      badge(443,40,'[MMU-SYNC-KEY]',375,paper,blue);
      ['MON','TUE','WED','THU','FRI'].forEach((d,i)=>{
        mono(d,123+156*i,166,26,muted,'center');
        for(let j=0;j<3;j++)box(49+i*156,208+j*91,146,81,12,paper);
      });
      [['Class',0,0],['Lab',2,1],['Class',3,0],['Due',4,2]].forEach(([name,i,j],k)=>{
        pop(3.2+.4*k,49+156*i,208+91*j,()=>{
          box(0,0,146,81,12,k===3?mint:blue);text(name,73,38,30,k===3?ink:white,700,'center');
        });
      });
    });
  }
  function toast(){
    const phase=ease(step(3,.6));
    at(249,300,()=>{
      box(0,0,1375,525,38,white,true);box(42,32,1290,73,32,paper);
      mono('Dedicated Chrome   /   127.0.0.1:9224',85,69,31,muted);
      text('eBwise',87,210,71,blue,750);
      text(phase>.55?'Sign in to continue':'Session expired',89,316,49);
      badge(87,393,phase>.55?'Sign in':'Login required',281,phase>.55?blue:paper,phase>.55?white:ink);
      if(phase>.55)pop(3.35,852,173,()=>{
        box(0,0,380,276,34,paper);dot(190,99,58,blue);check(190,99,26,white);
        text('Complete MFA',190,210,38,ink,700,'center');
      });
    });
    if(phase<1)pop(.45,960+phase*960,447,()=>{
      box(0,0,773,326,30,ink,true);mark(58,64,.8);
      text('MMU Academic Agent',130,62,32,sky);
      text('eBwise sign-in expired',44,142,47,white,700);
      box(42,212,431,77,18,t>2.7?mint:white);text('Open eBwise Login',255,248,32,ink,700,'center');
      box(492,212,234,77,18,'#304869');text('View Log',609,248,31,white,600,'center');
      const p=ease(step(1.65,1.06));
      at(615-p*284,405-p*140,()=>{
        c.fillStyle=blue;c.strokeStyle=white;c.lineWidth=5;
        const cursor=new Path2D('M0 0 L10 60 L24 44 L39 69 L53 61 L37 36 L58 34 Z');
        c.fill(cursor);c.stroke(cursor);
      },1-.16*Math.sin(step(2.68,.25)*Math.PI));
    });
  }
  function planner(){
    const move=ease(step(2.25,.98));
    const shift=ease(step(3.45,.96));
    pop(.05,122,307,()=>{
      box(0,0,1676,539,34,white,true);
      mono(scene.commands[0],53,63,33,ink);
      badge(1242,36,move<.95?'Time clash':shift<.95?'Moving tutorial':'Friday off  /  0 gaps',380,shift<.95?paper:mint,ink);
      ['MON','TUE','WED','THU','FRI'].forEach((d,i)=>{
        mono(d,295+298*i,151,28,muted,'center');
        for(let j=0;j<3;j++)box(153+i*298,193+j*101,282,92,14,i===4&&shift>.95?'#E4FAD6':paper);
      });
      ['09:00','10:00','11:00'].forEach((s,i)=>mono(s,44,237+i*101,25,muted));
      function block(col,row,name,bg,fg,delay){
        pop(delay,153+298*col,193+101*row,()=>{
          box(0,0,282,92,14,bg);text(name,141,44,30,fg,700,'center');
        });
      }
      block(0,0,'Lecture   TC1L',blue,white,.3);
      block(2,1,'Lecture   TC2L',blue,white,.57);
      block(.23+move*1.77,.24+1.76*move,move<.5?'Lab   TL1L':'Lab   TL2L',move<.9?'#FFCA70':sky,ink,.9);
      block(4-4*shift,1,shift<.5?'Tutorial   TT1L':'Tutorial   TT2L',ink,white,1.22);
      if(shift>.95)pop(4.53,1486,336,()=>{dot(0,0,37,mint);check(0,0,19,ink);});
    });
  }
  function outro(){
    for(let i=0;i<7;i++){
      c.beginPath();c.arc(960,510,660+i*76+t*14,0,Math.PI*2);c.strokeStyle='#426EEF';c.lineWidth=2;c.stroke();
    }
    mark(926,208,2.15);
    pop(.04,960,389,()=>text(scene.label,0,0,120,white,800,'center'));
    pop(.45,960,543,()=>text(scene.caption,0,0,56,mint,600,'center'));
    pop(.8,960,700,()=>{
      box(-690,-62,1380,124,62,ink);mono(scene.url,0,0,49,white,'center');
    });
    text('Read-only portal access    /    DPAPI-encrypted snapshots',960,912,38,white,600,'center');
  }
  const dark=index===0||index===6;
  c.fillStyle=dark?blue:paper;c.fillRect(0,0,1920,1080);
  if(!dark){
    for(let x=0;x<1920;x+=48)for(let y=0;y<1080;y+=48)dot(x,y,1.6,'#CBD9F1');
    box(112,83,85,59,15,blue);mono('0'+index,154,112,30,white,'center');
    mono('MMU   /   ACADEMIC AGENT',224,113,26,muted);
    mono('PRODUCT WALKTHROUGH      0'+index+' / 05',1795,113,25,muted,'right');
    text(scene.label,110,217,82,ink,750);
  }
  const zoom=dark?1:1+.023*(t/scene.seconds);
  at(960,550,()=>{
    c.translate(-960,-550);
    [cover,setup,sync,calendar,toast,planner,outro][index]();
  },zoom);
  if(!dark){
    box(0,925,1920,155,0,ink);
    text(scene.caption,960,999,42,white,600,'center');
    box(0,1070,1920*t/scene.seconds,10,2,mint);
  }
  const wipe=step(scene.seconds-.24,.24);
  if(index<6 && wipe>0){
    const x=2300*(1-wipe*wipe);
    c.fillStyle=mint;c.beginPath();c.moveTo(x-355,1080);c.lineTo(x,0);c.lineTo(x+2300,0);c.lineTo(x+2300,1080);c.fill();
  }
}
