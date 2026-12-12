import {createHash} from 'node:crypto';
import {readFileSync} from 'node:fs';
import {acquireCdpPage, isMatchingOrigin} from './browser_cdp.mjs';

const origin = 'https://clic.mmu.edu.my';
const input = JSON.parse(readFileSync(0, 'utf8'));
const fail = code => { throw new Error(code); };
let session, identity, term = input.term;
const delay = ms => new Promise(resolve => setTimeout(resolve,ms));

// All selectors refer to read surfaces. Unknown layouts must not become arbitrary click targets.
async function inspect(initial=false) {
  await session.verifyControl();
  const found = [];
  for (const frame of session.page.frames()) {
    if (!isMatchingOrigin(frame.url(),origin)) continue;
    if (frame.parentFrame() && !await (await frame.frameElement()).isVisible()) continue;
    const state = await frame.evaluate(() => {
      const visible = el => el.getClientRects().length && getComputedStyle(el).visibility !== 'hidden';
      const all = q => [...document.querySelectorAll(q)].filter(visible);
      const first = q => all(q)[0];
      const body = document.body.innerText;
      if (/session (has )?expired|sign in to peoplesoft/i.test(body) || /cmd=expire|cmd=login/i.test(location.href))
        return {error:'clic_session_expired'};
      if (/shopping cart summary|confirm (your )?enrollment|drop classes confirmation|swap classes|enrollment checkout/i.test(body)
          || first('[role=dialog],input[type=password]')) return {error:'unsafe_page'};
      const heading = all('h1,h2,[role=heading],#PANEL_TITLElbl').map(el=>el.innerText.trim()).join('\n');
      const mode = /class search results|search results for classes|^class options$|^available classes$/im.test(heading)
        ? 'results' : /my planner|manage planner/i.test(heading) ? 'planner'
        : /^(?:search for classes|class search)$/im.test(heading) ? 'search'
        : /^(?:course details|course information|view course)$/im.test(heading) ? 'course' : null;
      const account = first('[data-student-id],#EMPLID,#DERIVED_SSTSNAV_PERSON_NAME,[aria-label="Student ID"]');
      const user = account?.dataset.studentId || account?.innerText.trim() || account?.value ||
        body.match(/Student (?:ID|Number)\s*[:#]?\s*(\d{5,16})\b/i)?.[1];
      if (!mode) return {user};
      const selected = first('select[aria-label="Term"],select[name="term"],#TERM_VAL_TBL_DESCR,[data-selected-term]');
      const term = selected?.dataset.selectedTerm || selected?.selectedOptions?.[0]?.text.trim() ||
        selected?.innerText.trim() || body.match(/^(?:Term|Trimester|Semester)\s*:\s*([^\n]+)/im)?.[1]?.trim();
      const codes = all('[id^=SSR_PLNR_FL_WRK_SSR_CLASSNAME_LONG], [data-course-code], tr').map(el =>
        (el.dataset.courseCode || el.innerText).match(/\b[A-Z]{2,8}\s?\d{3,6}[A-Z]?\b/i)?.[0]?.replace(/\s/g,'').toUpperCase()).filter(Boolean);
      const requirement = body.match(/^Required components?\s*:\s*([^\n]+)/im)?.[1];
      const tables = all('table').map(table=>[...table.rows].filter(visible).map(row=>[...row.cells].filter(visible)
        .map(cell=>(cell.innerText.trim() || cell.querySelector('img[alt]')?.alt || '').trim())));
      return {mode,user,term,canSelect:mode==='search' && selected?.tagName==='SELECT',codes:[...new Set(codes)],tables,requirement,
        empty:/no classes (?:found|available)|no results found/i.test(body),
        busy:!!first('[aria-busy=true],#WAIT_win0[style*="visible"]'),
        page:body.match(/page\s+(\d+)\s+of\s+(\d+)/i)?.slice(1),
        detail:body.match(/^(?:Course|Subject)(?: Code)?\s*:\s*([A-Z]{2,8}\s?\d{3,6}[A-Z]?)\b/im)?.[1]?.replace(/\s/g,'').toUpperCase()};
    });
    if (state.error) fail(state.error);
    found.push({...state,frame});
  }
  const users = [...new Set(found.map(s=>s.user).filter(Boolean))];
  if (users.length !== 1) fail('clic_identity_unverified');
  const hash = createHash('sha256').update(users[0]).digest('hex');
  if (identity && identity !== hash) fail('account_mismatch');
  identity = hash;
  const views = found.filter(s=>s.mode);
  if (views.length!==1) fail(views.length?'ambiguous_page':'unsupported_layout');
  const view = views[0];
  if (initial && !input.planner && term && view.term!==term && view.canSelect && !view.busy) {
    const selector=view.frame.locator('select[aria-label="Term"]:visible,select[name="term"]:visible');
    if (await selector.count()!==1 || await selector.getByRole('option',{name:term,exact:true}).count()!==1)
      fail('term_mismatch');
    await session.verifyControl();
    await selector.selectOption({label:term},{timeout:3000});
    return waitFor(x=>x.mode==='search');
  }
  if (!view.term) fail('term_unverified');
  if (term && term!==view.term) fail('term_mismatch');
  term = view.term;
  return view;
}

async function waitFor(test) {
  for (let n=0;n<20;n++){
    await delay(300);
    const v=await inspect();
    if (!v.busy && test(v)) return v;
  }
  fail('incomplete_page');
}
const controls = {
  search:/^Search(?: for Classes)?$/i, next:/^Next(?: Page)?$/i,
  back:/^(?:Back to (?:My )?Planner|Return to (?:My )?Planner|New Search|Back to Class Search)$/i,
  details:/^(?:View Classes|Show Class Details|Expand (?:Lecture|Tutorial|Lab))$/i,
  catalog:/^(?:Class Search|Search for Classes)$/i
};
function control(v,key) {
  const name=controls[key];
  return v.frame.getByRole('button',{name}).or(v.frame.getByRole('link',{name})).filter({visible:true});
}
async function click(v,button) {
  const current=await inspect();
  if(current.busy || current.mode!==v.mode || current.frame!==v.frame || await button.count()!==1)fail('ambiguous_control');
  await delay(250);
  const handle=await button.elementHandle({timeout:2500});
  const safe=await handle.evaluate(el=>{
    const target=[el.id,el.name,el.title,el.getAttribute('aria-label'),el.innerText,el.getAttribute('href'),el.getAttribute('onclick')].join(' ');
    if(/enroll|cart|swap|drop|confirm|add.class|submit.registration|delete|save|register|remove/i.test(target))return false;
    if (el.closest('form') && /enroll|cart|swap|drop|register/i.test(el.closest('form').action))return false;
    if(el.target && el.target!=='_self')return false;
    if(el.form && new URL(el.form.action,location.href).origin!==location.origin)return false;
    return !el.href || new URL(el.href,location.href).origin===location.origin;
  });
  if (!safe) fail('unsafe_control');
  const check = await inspect();
  if(check.mode!==v.mode || check.frame!==v.frame || check.busy)fail('session_changed');
  await handle.click({timeout:3500});
}
async function plannerCourses(v) {
  const courses=new Set();
  for(let index=1;index<=20;index++){
    if(!v.codes.length || (v.page && Number(v.page[0])!==index))fail('incomplete_page');
    for (const code of v.codes) courses.add(code);
    const next=control(v,'next');
    if(!await next.count() || await next.first().isDisabled()){
      if(v.page && Number(v.page[1])!==index)fail('incomplete_page');
      return {courses:[...courses],v};
    }
    const previous=v.codes.join();
    await click(v,next);
    v=await waitFor(x=>x.mode==='planner' && x.codes.join()!==previous);
  }
  fail('incomplete_page');
}
async function openCourse(v,course) {
  if(v.mode==='planner'){
    const link=v.frame.getByRole('link',{name:new RegExp('^'+course+'(?:\\b|$)','i')});
    if(await link.count()===1){
      await click(v,link);
      return classDetails(course);
    }
    const cell=v.frame.getByRole('cell',{name:new RegExp('^'+course+'(?:\\b|$)','i')});
    const row=v.frame.getByRole('row').filter({has:cell});
    const detail=row.getByRole('button',{name:/^View Classes$/i}).or(row.getByRole('link',{name:/^View Classes$/i}));
    if(await detail.count()===1){
      await click(v,detail);
      return classDetails(course);
    }
    await click(v,control(v,'catalog'));
    v=await waitFor(x=>x.mode==='search');
  }
  if(v.mode!=='search')fail('class_search_required');
  const field=v.frame.getByRole('textbox',{name:/^(Course Code|Course Number|Search for Classes|Keyword)$/i});
  if(await field.count()!==1)fail('unsupported_layout');
  await field.fill(course,{timeout:3000});
  await click(v,control(v,'search'));
  return classDetails(course);
}
async function classDetails(course){
  const v=await waitFor(x=>x.mode==='results'||x.mode==='course');
  if(v.mode==='results')return v;
  if(v.detail!==course)fail('course_mismatch');
  await click(v,control(v,'details'));
  return waitFor(x=>x.mode==='results');
}
async function collect(v,course){
  const tables=[], seen=new Set(),required=new Set();
  for(let page=1;page<=20;page++){
    if(v.detail && v.detail!==course)fail('course_mismatch');
    if(v.empty && page===1)return {course,status:'no_offering'};
    for(let i=0;i<12;i++){
      const expand=control(v,'details').and(v.frame.locator('[aria-expanded=false]'));
      const count=await expand.count();
      if(!count)break;
      await click(v,expand.first());
      v=await waitFor(x=>x.mode==='results');
    }
    if(await control(v,'details').and(v.frame.locator('[aria-expanded=false]')).count())fail('incomplete_page');
    if(v.detail && v.detail!==course)fail('course_mismatch');
    if(!v.tables.length || (v.page && Number(v.page[0])!==page))fail('incomplete_page');
    const signature=JSON.stringify(v.tables);
    if(seen.has(signature))fail('incomplete_page');
    seen.add(signature);
    if(v.requirement)for(const c of v.requirement.split(/[,/+&]/))required.add(c.trim().toLowerCase());
    tables.push(...v.tables);
    const next=control(v,'next');
    if(!await next.count() || await next.first().isDisabled()){
      if(v.page && page!==Number(v.page[1]))fail('incomplete_page');
      return {course,tables,detail:v.detail,required:[...required],status:'ok'};
    }
    await click(v,next);
    v=await waitFor(x=>x.mode==='results' && JSON.stringify(x.tables)!==signature);
  }
  fail('incomplete_page');
}
try {
  session=await acquireCdpPage({cdpUrl:process.argv[2],origin,allowBlank:false,notFoundError:'clic_tab_not_found'});
  let v=await inspect(true);
  if(v.busy)v=await waitFor(()=>true);
  if(input.planner && v.mode!=='planner')fail('planner_required');
  let courses=input.courses;
  if(input.planner)({courses,v}=await plannerCourses(v));
  if(!courses?.length || courses.length>16 || !courses.every(c=>/^[A-Z]{2,8}\d{3,6}[A-Z]?$/.test(c)))fail('invalid_courses');
  const results=[];
  for(const code of courses){
    if(v.mode==='results'){
      await click(v,control(v,'back'));
      v=await waitFor(x=>['planner','search'].includes(x.mode));
    }
    v=await openCourse(v,code);
    results.push(await collect(v,code));
    v=await inspect();
  }
  await inspect();
  console.log(JSON.stringify({status:'ok',term,identity,results}));
} catch(e) {
  const status=/^(?:cdp_unavailable|invalid_cdp_url|ambiguous_page|session_changed|browser_dependency_missing|clic_tab_not_found|unsafe_page|unsupported_layout|class_search_required|account_mismatch|term_mismatch|term_unverified|invalid_courses|planner_required|planner_pages_unverified|clic_identity_unverified|incomplete_page|ambiguous_control|course_mismatch|unsafe_control|clic_session_expired)$/.test(e.message)?e.message:'collection_failed';
  console.log(JSON.stringify({status}));
} finally {await session?.close()}
