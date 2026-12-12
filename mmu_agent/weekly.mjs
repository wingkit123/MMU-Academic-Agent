const view = document.querySelector('#view');
const selected = new Set();
const plans = [...document.querySelectorAll('section')];
const buttons = [...document.querySelectorAll('button[data-key]')];
const locks = document.querySelector('#locks');

function toggle(key) {
  if (selected.has(key)) selected.delete(key);
  else selected.add(key);
  view.value = '';
  paint();
}
function paint() {
  locks.replaceChildren();
  for (const key of selected) {
    const [course, component, section] = JSON.parse(key);
    const chip = document.createElement('button');
    chip.textContent = 'Unlock ' + [course,component,section].join(' · ');
    chip.onclick = () => toggle(key);
    locks.append(chip);
  }
  for (const b of buttons) {
    const active = selected.has(b.dataset.key);
    b.setAttribute('aria-pressed', String(active));
    b.textContent = (active ? 'Unlock ' : 'Lock ') + JSON.parse(b.dataset.key)[2];
  }
  let count = 0;
  plans.forEach((p,i) => {
    const keys = new Set([...p.querySelectorAll('[data-key]')].map(b => b.dataset.key));
    const matches = [...selected].every(k => keys.has(k));
    view.options[i+1].disabled = !matches;
    p.hidden = !matches || Boolean(view.value && view.value !== p.dataset.rank);
    if (!p.hidden) count++;
  });
  document.querySelector('#status').textContent = count ?
    count + ' of ' + plans.length + ' options shown' : 'No match in this shortlist. Clear a lock to see more options.';
}
if (view) {
  for (const button of buttons) button.onclick = () => toggle(button.dataset.key);
  document.querySelector('#reset').onclick = () => {selected.clear(); view.value = ''; paint();};
  view.onchange = paint;
  paint();
}
