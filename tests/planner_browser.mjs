// Isolated Chrome only. All external requests are fulfilled by this fixture or aborted.
import {chromium} from 'playwright-core';
import {spawn} from 'node:child_process';
import {createServer} from 'node:net';
import {once} from 'node:events';
import {join,resolve} from 'node:path';
import {pathToFileURL} from 'node:url';
import assert from 'node:assert/strict';

const portProbe=createServer().listen(0,'127.0.0.1');
await once(portProbe,'listening');
const port=portProbe.address().port;
portProbe.close();
const browser=await chromium.launch({
 executablePath:process.env.MMU_PREVIEW_BROWSER||join(process.env.LOCALAPPDATA,'ms-playwright/chromium-1254/chrome-win64/chrome.exe'),
 args:['--remote-debugging-port='+port,'--remote-debugging-address=127.0.0.1']
});
const page=await browser.newPage();
const errors=[];
page.on('pageerror',e=>errors.push(e.message));
page.on('console',m=>{if(m.type()==='error')errors.push(m.text())});
const start='<div data-student-id="101" data-selected-term="Dec 2026">Student</div>';
const planner=start+'<h1>My Planner</h1><table><tr><td>AAA1234</td></tr><tr><td>BBB1234</td></tr></table><button onclick="search()">Class Search</button>';
const fixture=start+'<main></main>'+String.raw`<script>
let main=document.querySelector('main'), forbidden=0;
function search(){
 main.innerHTML='<h1>Class Search</h1><input aria-label="Course Code"><button onclick="result(1)">Search</button>';
}
let code;
function result(index){
 if(index===1)code=document.querySelector("input").value;
 const type=index===1?'Lecture':'Tutorial';
 main.innerHTML='<h1>Class Search Results</h1><p>Required components: Lecture, Tutorial</p><p>Page '+index+' of 2</p>'+
 '<table><tr><th>Course</th><th>Component</th><th>Section</th><th>Days & Times</th></tr><tr><td>'+code+'</td><td>'+type+'</td><td>S'+index+'</td><td>Mo 09:00-10:00</td></tr></table>'+
 (index===1?'<button onclick="result(2)">Next Page</button>':'')+'<button onclick="search()">New Search</button><button onclick="forbidden++">Enroll</button>';
}
function reset(html){main.innerHTML=html;}
</script>`;
async function run(options){
 const proc=spawn(process.execPath,['mmu_agent/planner_search.mjs','http://127.0.0.1:'+port],{windowsHide:true});
 let out='';
 proc.stdout.on('data',b=>out+=b);
 proc.stderr.on('data',b=>process.stderr.write(b));
 proc.stdin.end(JSON.stringify(options));
 assert.equal((await once(proc,'close'))[0],0);
 return JSON.parse(out);
}
try{
 await page.route('**/*',r=>r.request().url()==='https://clic.mmu.edu.my/fixture'?r.fulfill({body:fixture,contentType:'text/html'}):r.abort());
 await page.goto('https://clic.mmu.edu.my/fixture');
 const reset=html=>page.evaluate(s=>window.reset(s),html);
 await reset(planner.slice(start.length));
 const answer=await run({planner:true});
 assert.equal(answer.status,'ok',JSON.stringify(answer));
 assert.deepEqual(answer.results.map(r=>[r.course,r.tables.length]),[['AAA1234',2],['BBB1234',2]]);
 assert.equal(await page.evaluate(()=>forbidden),0);
 await page.evaluate(()=>search());
 const opts={term:'Dec 2026',courses:['AAA1234']};
 assert.equal((await run(opts)).status,'ok');
 assert.equal((await run({...opts,term:'Wrong'})).status,'term_mismatch');
 await page.evaluate(()=>{
  search();
  document.querySelector('[data-selected-term]').removeAttribute('data-selected-term');
  document.body.insertAdjacentHTML('afterbegin','<select aria-label="Term"><option>Aug 2026</option><option>Dec 2026</option></select>');
 });
 assert.equal((await run(opts)).status,'ok');
 await reset('<h1>My Planner</h1><table><tr><td>AAA1234</td><td><button onclick="details()">View Classes</button></td></tr></table>');
 await page.evaluate(()=>{
  window.details=()=>window.reset('<h1>Course Details</h1><p>Course Code: AAA1234</p><button onclick="openOne()">View Classes</button>');
  window.openOne=()=>window.reset('<h1>Class Options</h1><p>Course Code: AAA1234</p><button aria-expanded="false" onclick="expand(this)">Expand Lab</button>');
  window.expand=el=>{
   el.setAttribute('aria-expanded','true');
   el.insertAdjacentHTML('afterend','<table><tr><th>Section</th><th>Component</th></tr><tr><td>TL1</td><td>Lab</td></tr></table>');
  };
 });
 const expanded=await run({planner:true});
 assert.equal(expanded.status,'ok',JSON.stringify(expanded));
 assert.equal(expanded.results[0].detail,'AAA1234');
 assert.equal(expanded.results[0].tables[0][1][0],'TL1');
 await reset('<h1>Class Search</h1><input aria-label="Course Code"><button id="enroll" onclick="forbidden++">Search</button>');
 assert.equal((await run(opts)).status,'unsafe_control');
 assert.equal(await page.evaluate(()=>forbidden),0);
 await reset('<h1>Class Search</h1><input aria-label="Course Code"><button onclick="document.querySelector(\'[data-student-id]\').dataset.studentId=202;result(1)">Search</button>');
 assert.equal((await run(opts)).status,'account_mismatch');
 await reset('<h1>Class Search</h1><p>Confirm Your Enrollment</p>');
 assert.equal((await run(opts)).status,'unsafe_page');
 await reset('Session expired');
 assert.equal((await run(opts)).status,'clic_session_expired');
 await reset('<h1>Other page</h1>');
 assert.equal((await run(opts)).status,'unsupported_layout');
 console.log('Synthetic My Planner, search, pagination, account, term and prohibited controls OK');
 if(process.argv[2]){
  await page.unrouteAll();
  await page.goto(pathToFileURL(resolve(process.argv[2])).href);
  const count=await page.locator('section').count();
  assert(count>=2);
  for(const width of [1440,820,375]){
   await page.setViewportSize({width,height:850});
   assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
   assert(await page.evaluate(()=>[...document.querySelectorAll('button,select,summary')].every(el=>el.getBoundingClientRect().height>=44)));
   await page.screenshot({path:'dist/preview/film/qa/week-'+width+'.png'});
   await page.selectOption('#view','2');
   assert.equal(await page.locator('section:visible').count(),1);
   await page.locator('button[data-key]:visible').first().click();
   assert(await page.locator('#locks button').count());
   await page.click('#reset');
   assert.equal(await page.locator('section:visible').count(),count);
  }
  console.log('Weekly views, lock/reset, 44 px targets and viewport widths OK');
 }
 assert.deepEqual(errors,[]);
}finally{await browser.close()}
