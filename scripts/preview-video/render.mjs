import { chromium } from 'playwright-core';
import { spawn, spawnSync } from 'node:child_process';
import { once } from 'node:events';
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { parseArgs } from 'node:util';

const here = dirname(fileURLToPath(import.meta.url)), root = resolve(here, '../..');
const out = join(root, 'dist/preview'), poster = join(root, 'docs/assets/preview-poster.png');
const board = JSON.parse(readFileSync(join(here,'storyboard.json'),'utf8'));
const {width, height, fps, scenes} = board;
const seconds = scenes.reduce((sum,s)=>sum+s.seconds,0);
const {values} = parseArgs({options:{bgm:{type:'string'},voiceover:{type:'string'},ffmpeg:{type:'string'},
  browser:{type:'string'},stills:{type:'boolean'},frames:{type:'boolean'}}});
mkdirSync(out, {recursive:true});
const bundled = join(out, 'tools/ffmpeg.exe');
const ffmpeg = values.ffmpeg || (existsSync(bundled) ? bundled : 'ffmpeg');
const canMux = spawnSync(ffmpeg,['-hide_banner','-encoders'],{encoding:'utf8',windowsHide:true}).stdout?.includes('libx264');
const decode = url => Buffer.from(url.split(',')[1],'base64');
const movie = join(out,'mmu-academic-agent-preview.mp4');
const sound = join(out,'mix.wav');

// Short plucked chords, a soft pulse and action cues. Timed on a 120 bpm grid.
function score() {
  const rate=48000, mix=new Float32Array(seconds*rate);
  function tone(start,freq,duration,level,decay,slide=0) {
    const offset=Math.floor(start*rate);
    for(let i=0;i<duration*rate && i+offset<mix.length;i++){
      const t=i/rate;
      const env=Math.min(1,t*160,(duration-t)*32)*Math.exp(-decay*t);
      mix[i+offset]+=level*env*Math.sin(2*Math.PI*(freq*t+slide*t*t));
    }
  }
  const chords=[[146.83,220,277.18,329.63],[123.47,185,220,293.66],[98,146.83,185,246.94],[110,164.81,220,277.18]];
  if(!values.bgm){
    for(let beat=0;beat<seconds*2;beat++){
      const t=beat*.5, chord=chords[Math.floor(beat/4)%4];
      if(beat%4===0)for(const f of chord)tone(t,f,2,.049,1.4);
      if(beat%2===0)tone(t,81,.21,.13,15,-100);
      tone(t+.24,chord[[2,3,1,3,2,1,2,3][beat%8]]*2,.42,.035,6);
    }
  }
  let start=0;
  for(const s of scenes){
    tone(start+.02,554,.4,.086,8);tone(start+.14,830,.35,.064,9);start+=s.seconds;
  }
  for(const t of [7.42,7.73,8.04,8.35,20.2,20.6,21,21.4,26.75,33.2,34.5])tone(t,880,.13,.07,22);
  const wave=Buffer.alloc(44+mix.length*2);
  wave.write('RIFF');wave.writeUInt32LE(wave.length-8,4);wave.write('WAVEfmt ',8);wave.writeUInt32LE(16,16);
  wave.writeUInt16LE(1,20);wave.writeUInt16LE(1,22);wave.writeUInt32LE(rate,24);wave.writeUInt32LE(rate*2,28);
  wave.writeUInt16LE(2,32);wave.writeUInt16LE(16,34);wave.write('data',36);wave.writeUInt32LE(mix.length*2,40);
  mix.forEach((v,i)=>wave.writeInt16LE(Math.round(32767*Math.tanh(v*(values.bgm || values.voiceover ? 1.5 : 3))*Math.min(1,(mix.length-i)/rate)),44+2*i));
  writeFileSync(sound,wave);
}

function muxArgs(input) {
  const args=['-hide_banner','-loglevel','error','-y','-framerate',String(fps),'-i',input,'-i',sound];
  const filters=['[1:a]aformat=sample_rates=48000:channel_layouts=stereo[fx]'];
  let bed='fx';
  if(values.bgm){
    args.push('-stream_loop','-1','-i',resolve(values.bgm));
    filters.push('[2:a]volume=0.24,afade=t=out:st='+(seconds-1)+':d=1[music]',
      '[fx][music]amix=inputs=2:normalize=0:duration=first[bed]');
    bed='bed';
  }
  if(values.voiceover){
    args.push('-i',resolve(values.voiceover));
    filters.push('['+(values.bgm?3:2)+':a]apad,asplit=2[voice][key]',
      '['+bed+'][key]sidechaincompress=threshold=0.028:ratio=7:attack=15:release=260[low]',
      '[low][voice]amix=inputs=2:normalize=0:duration=first,alimiter=limit=0.94[final]');
    bed='final';
  }
  return args.concat(['-filter_complex',filters.join(';'),'-map','0:v','-map','['+bed+']','-t',String(seconds),
    '-c:v','libx264','-preset','veryfast','-crf','16','-pix_fmt','yuv420p','-threads','4',
    '-c:a','aac','-b:a','192k','-movflags','+faststart',movie]);
}

const executablePath = values.browser || process.env.MMU_PREVIEW_BROWSER ||
  [chromium.executablePath(), ...['PROGRAMFILES','PROGRAMFILES(X86)','LOCALAPPDATA'].flatMap(key=>
    ['Google/Chrome/Application/chrome.exe','Microsoft/Edge/Application/msedge.exe'].map(rel=>join(process.env[key]||'',rel)))].find(existsSync);
const browser=await chromium.launch({executablePath,headless:true});
try {
  const page=await browser.newPage({viewport:{width,height}});
  await page.route('**/*',r=>r.abort());
  await page.setContent('<canvas></canvas>');
  await page.addScriptTag({path:join(here,'art.js')});
  await page.evaluate(b=>{
    const canvas=document.querySelector('canvas');
    canvas.width=b.width;canvas.height=b.height;
    window.frame=([i,t,png])=>{
      drawFrame(canvas,b,i,t);
      return png?canvas.toDataURL():canvas.toDataURL('image/jpeg',.975);
    };
  },board);
  const images=[];
  for(const [i,s] of scenes.entries()){
    const png=await page.evaluate(args=>window.frame(args),[i,s.key,true]);
    images.push(png);
    writeFileSync(join(out,'scene-'+i+'.png'),decode(png));
    if(i===0)writeFileSync(poster,decode(png));
  }
  // Include the MFA destination and the original clash alongside the final state.
  images.splice(5, 0, await page.evaluate(args=>window.frame(args),[4,4.8,true]),
                      await page.evaluate(args=>window.frame(args),[5,2.1,true]));
  const sheet=await page.evaluate(async urls=>{
    const sheet=document.createElement('canvas');sheet.width=1728;sheet.height=972;
    const ctx=sheet.getContext('2d');ctx.fillStyle='#091b3b';ctx.fillRect(0,0,1728,972);
    ctx.imageSmoothingQuality='high';
    for(const [i,url] of urls.entries()){
      const img=new Image();img.src=url;await img.decode();
      ctx.drawImage(img,i%3*576,Math.floor(i/3)*324,576,324);
    }
    return sheet.toDataURL();
  },images);
  writeFileSync(join(out,'keyframes.png'),decode(sheet));
  score();
  console.log('Poster and contact sheet:',out);
  if(!canMux || values.frames){
    console.log('Generate JPEGs with --frames, then run from PowerShell:');
    console.log('& "ffmpeg" '+muxArgs(join(out,'frames/%05d.jpg')).map(v=>'"'+v+'"').join(' '));
  }
  if(!values.stills && (canMux || values.frames)){
    if(values.frames)mkdirSync(join(out,'frames'),{recursive:true});
    const child=values.frames?null:spawn(ffmpeg,muxArgs('pipe:0'),{stdio:['pipe','ignore','inherit'],windowsHide:true});
    const done=child && once(child,'close');
    child?.stdin.on('error',()=>{}); // Error propagates through each write callback and the exit status.
    let frame=0;
    try {
      for(const [i,scene] of scenes.entries()){
        for(let j=0;j<Math.round(scene.seconds*fps);j++){
          const data=decode(await page.evaluate(args=>window.frame(args),[i,j/fps,false]));
          if(child)await new Promise((res,rej)=>child.stdin.write(data,err=>err?rej(err):res()));
          else writeFileSync(join(out,'frames',String(frame).padStart(5,'0')+'.jpg'),data);
          frame++;
        }
        console.log(scene.id,frame);
      }
    } finally {
      child?.stdin.end();
    }
    if(child && (await done)[0]!==0)throw Error('FFmpeg failed');
    if(child)console.log(movie);
  }
} finally {
  await browser.close();
}
