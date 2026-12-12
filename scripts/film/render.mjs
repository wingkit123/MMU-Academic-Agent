import {chromium} from 'playwright-core';
import {readFileSync,writeFileSync,existsSync} from 'node:fs';
import {spawn} from 'node:child_process';
import {once} from 'node:events';
import {resolve,join} from 'node:path';
import {pathToFileURL} from 'node:url';
const out=resolve('dist/preview/film'), ff=resolve('dist/preview/tools/ffmpeg.exe');
const load=n=>JSON.parse(readFileSync(join(out,n),'utf8'));
const data=load('manifest.json'),beats=load('beatmap.json').beats;
const executablePath=process.env.MMU_PREVIEW_BROWSER||join(process.env.LOCALAPPDATA,'ms-playwright/chromium-1254/chrome-win64/chrome.exe');
const preview=process.argv.includes('--proof');
const jobs=data.scenes.filter(s=>!process.env.SCENES||process.env.SCENES.split(',').includes(s.id));
const browser=await chromium.launch({executablePath,args:['--enable-gpu','--allow-file-access-from-files']});
async function worker(){
 const page=await browser.newPage();
 page.on('pageerror',e=>console.error(e));
 await page.route(/^https?:/,r=>r.abort());
 await page.goto(pathToFileURL(resolve('scripts/film/stage.html')).href);
 await page.waitForFunction(()=>typeof window.init==='function',null,{timeout:10000});
 await page.evaluate(([d,b])=>window.init(d,b),[data,beats]);
 const frame=async(f,fmt)=>Buffer.from(await page.evaluate(([i,fmt])=>window.render(i,fmt),[f,fmt]),'base64');
 while(jobs.length){
  const s=jobs.shift(),path=join(out,s.id+'.mp4');
  if(preview){
   writeFileSync(join(out,s.id+'.png'),await frame(s.start+Math.floor((s.end-s.start)*.58),'png'));
   if(s.id==='dates')writeFileSync(join(out,'cover.png'),await frame(0,'png'));
   if(s.id==='hero')writeFileSync(join(out,'hero-brand.png'),Buffer.from(await page.evaluate(f=>window.render(f,'png',true),s.start+230),'base64'));
   if(['hero','planner','calendar'].includes(s.id))
    writeFileSync(join(out,s.id+'-close.png'),await frame(s.start+Math.floor((s.end-s.start)*(s.id==='hero'?.1:.36)),'png'));
   continue;
  }
  if(process.argv.includes('--resume')&&existsSync(path+'.ok')&&existsSync(path))continue;
  const proc=spawn(ff,['-y','-loglevel','error','-f','image2pipe','-framerate','60','-vcodec','mjpeg','-i','pipe:0','-c:v','libx264','-threads','3','-preset','veryfast','-crf','16','-pix_fmt','yuv420p',path],{windowsHide:true,stdio:['pipe','ignore','inherit']});
  const done=once(proc,'close');
  for(let i=s.start;i<s.end;i++){
   if(!proc.stdin.write(await frame(i)))await once(proc.stdin,'drain');
  }
  proc.stdin.end();
  if((await done)[0]!==0)throw Error(s.id);
  writeFileSync(path+'.ok',String(s.end-s.start));console.log(s.id,s.end-s.start);
 }
}
try{await Promise.all(Array.from({length:preview?1:2},worker))}finally{await browser.close()}
