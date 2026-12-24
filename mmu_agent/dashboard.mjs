// Month calendar for `mmu.cmd dashboard`. Reads the embedded JSON and builds every node with
// textContent, so cached titles can never become markup. No network requests, no storage.
const data = JSON.parse(document.getElementById("mmu-data").textContent);
const T = data.text;
const grid = document.getElementById("cal-grid");
const label = document.getElementById("cal-label");
const detail = document.getElementById("cal-detail");
const byDate = new Map();
for (const item of data.calendar) {
  if (!byDate.has(item.date)) byDate.set(item.date, []);
  byDate.get(item.date).push(item);
}
const pad = (n) => String(n).padStart(2, "0");
const iso = (y, m, d) => `${y}-${pad(m)}-${pad(d)}`;
const parts = (key) => key.split("-").map(Number);
const fill = (template, values) => template.replace(/\{(\w+)\}/g, (all, name) => (name in values ? String(values[name]) : all));
const node = (tag, cls, text) => {
  const el = document.createElement(tag);
  if (cls) el.className = cls;
  if (text !== undefined) el.textContent = text;
  return el;
};
const dayText = (key) => {
  const [y, m, d] = parts(key);
  return fill(T.day_fmt, { y, month: T.months[m - 1], d });
};
const shift = (key, days) => {
  const [y, m, d] = parts(key);
  const t = new Date(Date.UTC(y, m - 1, d + days));
  return iso(t.getUTCFullYear(), t.getUTCMonth() + 1, t.getUTCDate());
};

let [year, month] = parts(data.today);
let selected = data.today;

function itemNode(item) {
  const li = node("li");
  li.append(node("span", "item-title", (item.course ? `[${item.course}] ` : "") + item.title));
  const badge = item.verified ? T.verified : item.kind === "event" ? T.unverified_event : T.unverified;
  li.append(node("span", item.verified ? "badge" : "badge warn", badge));
  const meta = [];
  if (item.time) meta.push(item.time);
  if (item.status) meta.push(fill(T.submission, { v: item.status }));
  if (meta.length) li.append(node("span", "meta", meta.join(" · ")));
  if (typeof item.url === "string" && item.url.startsWith("https://ebwise.mmu.edu.my/")) {
    const link = node("a", null, T.open);
    link.href = item.url;
    link.rel = "noopener noreferrer";
    link.target = "_blank";
    li.append(link);
  }
  return li;
}

function showDetail() {
  const items = byDate.get(selected) || [];
  const out = [node("h3", null, dayText(selected))];
  if (!items.length) {
    out.push(node("p", null, T.day_empty));
  } else {
    const list = node("ul", "list");
    for (const item of items) list.append(itemNode(item));
    out.push(list);
  }
  detail.replaceChildren(...out);
}

function render(focusKey) {
  label.textContent = fill(T.month_fmt, { month: T.months[month - 1], y: year });
  const cells = [];
  for (const name of T.weekdays) {
    const head = node("div", "dow", name);
    head.setAttribute("aria-hidden", "true");
    cells.push(head);
  }
  const offset = (new Date(Date.UTC(year, month - 1, 1)).getUTCDay() + 6) % 7;
  for (let i = 0; i < offset; i += 1) cells.push(node("div", "pad"));
  const last = new Date(Date.UTC(year, month, 0)).getUTCDate();
  const selectedHere = selected.startsWith(`${year}-${pad(month)}-`);
  for (let d = 1; d <= last; d += 1) {
    const key = iso(year, month, d);
    const items = byDate.get(key) || [];
    const unverified = items.some((item) => !item.verified);
    const button = node("button", "day");
    button.type = "button";
    button.dataset.date = key;
    if (items.length) button.classList.add("has");
    if (unverified) button.classList.add("unv");
    if (key === data.today) button.setAttribute("aria-current", "date");
    button.setAttribute("aria-pressed", String(key === selected));
    button.tabIndex = (selectedHere ? key === selected : d === 1) ? 0 : -1;
    let name = `${dayText(key)}: ${items.length ? fill(T.items, { n: items.length }) : T.no_items}`;
    if (unverified) name += `, ${T.has_unverified}`;
    button.setAttribute("aria-label", name);
    button.append(node("span", "num", String(d)));
    const weekday = (new Date(Date.UTC(year, month - 1, d)).getUTCDay() + 6) % 7;
    button.append(node("span", "day-week", T.weekdays[weekday]));
    if (items.length) {
      const count = node("span", "count", String(items.length));
      count.setAttribute("aria-hidden", "true");
      button.append(count);
    }
    cells.push(button);
  }
  grid.replaceChildren(...cells);
  if (focusKey) grid.querySelector(`button[data-date="${focusKey}"]`)?.focus();
}

function select(key, focus) {
  selected = key;
  [year, month] = parts(key);
  render(focus ? key : null);
  showDetail();
}

function moveMonth(step) {
  const t = new Date(Date.UTC(year, month - 1 + step, 1));
  year = t.getUTCFullYear();
  month = t.getUTCMonth() + 1;
  render(null);
}

grid.addEventListener("click", (event) => {
  const button = event.target.closest("button.day");
  if (button) select(button.dataset.date, true);
});
grid.addEventListener("keydown", (event) => {
  const button = event.target.closest("button.day");
  const columns = window.matchMedia("(max-width: 480px)").matches ? 4 : 7;
  const step = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -columns, ArrowDown: columns }[event.key];
  if (!button || !step) return;
  event.preventDefault();
  select(shift(button.dataset.date, step), true);
});
document.getElementById("cal-prev").addEventListener("click", () => moveMonth(-1));
document.getElementById("cal-next").addEventListener("click", () => moveMonth(1));
document.getElementById("cal-today").addEventListener("click", () => select(data.today, true));

render(null);
showDetail();
