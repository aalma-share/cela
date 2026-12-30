// The activity: what the agent asked, live, and everything there is of each request. The
// page's server filters it; here it is drawn, and only what changed, so a search being
// typed, a selection and a scroll stay where they are.

import { charts } from './charts.js';
import { $, chip, clock, dayName, el, fill, get, part, picture, sign } from './dom.js';

const VIEWS = [['requests', 'Requests'], ['ran', 'What ran'], ['steps', 'Every step'], ['charts', 'Charts']];
const DAYS = [['1', 'Today'], ['7', '7 days'], ['30', '30 days'], ['0', 'All days']];
const TABS = [['', 'All', 'all'], ['problems', 'Problems', 'problems'], ['refused', 'Refused', 'refused'], ['changes', 'Changes something', 'changes']];
const HEADS = {
  requests: ['Time', 'Status', 'Connection', 'Request', 'Changes', 'Took', 'Rows'],
  ran: ['Time', 'Status', 'Connection', 'What ran', 'Program', 'Request', 'Took'],
  steps: ['Time', 'Step', 'Connection', 'Request', 'Detail'],
};
const CLASSES = { requests: '', ran: 'ran', steps: 'ev' };
const STEPS = {
  received: ['ask', 'ask'], started: ['off', 'pc'], ended: ['off', 'pc'],
};
const KEYS = [
  ['/', 'Search'], ['Esc', 'Clear the search, or go back to the newest'], ['↑ ↓', 'Move through the list'],
  ['s', 'Only problems'], ['b', 'Only what was refused'], ['x', 'Only what changes something'], ['t', 'Next system'],
  ['e', 'Next connection'], ['d', 'Today, 7 days, 30 days, all'], ['o', 'Newest or oldest first'],
  ['v', 'Requests, what ran, every step, charts'], ['f', 'Follow on or off'], ['r', 'Read again now'], ['j', 'Details or JSON'],
  ['y', 'Copy the request, or its JSON'], ['c', 'Clear every filter'], ['?', 'This list'],
];
// Those that do something in the charts, where there is no list nor a request.
const CHARTS_KEYS = ['t', 'e', 'd', 'v', 'f', 'r', 'c', '?'];
// What was asked of a connection that there is not, as the page's server says it.
const NO_TYPE = 'none';
const OPENED = Date.now();

const fresh = () => ({ days: '7', text: '', problems: '', refused: '', changes: '', type: '', connection: '', environment: '', agent: '', reason: '' });
let filters = fresh();
let view = 'requests';
let oldest = '';
let follow = true;
// The row that was chosen, and what it was when it was last in the list; with none, it is
// the first one, whichever comes.
let pin = null;
let pinned = null;
let json = false;
let keys = false;
let note = '';
let closed = null;

// What the page's server last said of the list and of the request chosen, how many came
// since when nothing is followed, and what each part of the page was drawn from.
let shown = null;
let chosen = null;
let newer = 0;
let turn = 0;
let drawn = {};
// What the rest of the page gives: what it knows, and how to go to a connection.
let page = null;

const problem = () => {
  const last = page.state().problem;
  return last && new Date(last.at) > OPENED ? last : null;
};
export const unseen = (state, seen) => Boolean(state.problem && new Date(state.problem.at) > OPENED && state.problem.id !== seen);

export function activity(given) {
  page = given;
  drawn = {};
  const select = (name, options) => el('select', { id: `f-${name}`, 'aria-label': name, change: (event) => choose({ [name]: event.target.value }) }, options);
  const labelled = (label, name) => el('label', {}, label, select(name));
  load(true);
  return el('div', { class: 'mon' },
    el('div', { class: 'one' }, el('h1', {}, 'Activity'),
      el('span', { class: 'seg', role: 'group', 'aria-label': 'View', id: 'views' }),
      el('input', {
        type: 'search', id: 'find', 'aria-label': 'Search in everything', placeholder: 'Search in everything  ( / )', value: filters.text,
        input: (event) => choose({ text: event.target.value }),
      }),
      select('days', DAYS.map(([value, text]) => el('option', { value }, text))),
      el('details', { class: 'pop', id: 'more' }, el('summary', {}, 'Filters'), el('div', {},
        labelled('System', 'type'), labelled('Connection', 'connection'), labelled('Environment', 'environment'),
        el('label', { id: 'order' }, 'Order', el('select', { id: 'f-oldest', change: (event) => { oldest = event.target.value; load(true); } },
          el('option', { value: '' }, 'Newest first'), el('option', { value: '1' }, 'Oldest first'))))),
      el('button', { id: 'follow', title: 'New requests appear by themselves (f)', click: () => act('f') }),
      el('button', { class: 'sq', title: 'Keys (?)', 'aria-label': 'Keys', click: () => act('?') }, '?')),
    el('div', { class: 'tabs', id: 'tabs' }),
    el('div', { id: 'mn' }), el('div', { id: 'mk' }),
    el('div', { class: 'charts', id: 'mc' }),
    el('div', { class: 'split', id: 'split' },
      el('div', { class: 'mt', id: 'mr', role: 'table', 'aria-label': 'Requests', tabindex: '0' }),
      el('div', { class: 'secs', id: 'md' })));
}

// Something was written: what is followed is read again, and what is not only says it.
export async function refresh() {
  if (follow) {
    await load();
    return;
  }
  const now = await ask();
  newer = Math.max(0, now.total - (shown?.total ?? 0));
  paint();
}

const ask = async () => {
  const from = view;
  return { ...await get(`${from === 'charts' ? 'charts' : 'activity'}?${new URLSearchParams({ ...filters, view, oldest })}`), view: from };
};

async function load(top = false) {
  turn += 1;
  const mine = turn;
  const answer = await ask();
  // Another filter was chosen meanwhile, or another part of the page.
  if (mine !== turn || !$('mr')) return;
  shown = answer;
  newer = 0;
  if (view === 'charts') {
    paint(top);
    return;
  }
  pinned = shown.rows.find((row) => row.key === pin) ?? (top ? null : pinned);
  if (!pinned) pin = null;
  paint(top);
  await detail();
}

function choose(changes) {
  filters = { ...filters, ...changes };
  note = '';
  load(true);
}

const current = () => (pin ? pinned : shown?.rows[0]);

async function detail() {
  const row = current();
  const full = row ? await get(`request?id=${row.id}`) : null;
  if (!$('md') || row?.key !== current()?.key) return;
  chosen = full;
  put('md', [full, json, row?.key], () => (full ? request(full, row) : el('div', { class: 'bd off' }, 'No request here: the filters keep none.')));
}

// Draws a part again only if what it is drawn from changed.
function put(id, from, make) {
  const now = JSON.stringify(from);
  if (drawn[id] === now) return;
  drawn[id] = now;
  fill($(id), make());
}

function paint(top = false) {
  // What was read for another view is not drawn as if it were of this one.
  if (!$('mr') || shown?.view !== view) return;
  const isCharts = view === 'charts';
  for (const [id, hides] of [['split', isCharts], ['mc', !isCharts], ['find', isCharts], ['order', isCharts]]) $(id).hidden = hides;
  if (isCharts) {
    put('mc', [shown, page.state().types.length], () => charts(shown, { nameOf, only: listed, days: filters.days }));
    if (top) $('mc').scrollTop = 0;
  } else paintList(top);
  paintRest();
}

function paintList(top) {
  const list = $('mr');
  // What is being read: the rows from the first that is seen, and where each one is.
  const read = list.scrollTop > 0 ? placed(list).filter(([, at]) => at >= list.scrollTop) : [];
  const key = current()?.key;
  put('mr', [view, oldest, key, shown.rows, shown.days], () => table(key));
  // What comes or goes above what is being read does not move it.
  const now = new Map(placed(list));
  const still = read.find(([name]) => now.has(name));
  if (top) list.scrollTop = 0;
  else if (still) list.scrollTop += now.get(still[0]) - still[1];
}

function paintRest() {
  put('views', view, () => VIEWS.map(([name, text]) => el('button', { 'aria-pressed': String(view === name), click: () => turnTo(name) }, text)));
  put('tabs', [filters, shown.counts, shown.total, view], tabs);
  put('mn', [problem(), closed, note, follow, newer, shown.broken], notices);
  put('mk', [keys, view], () => keys && el('div', { class: 'keys' }, KEYS.filter(([name]) => view !== 'charts' || CHARTS_KEYS.includes(name)).map(([name, text]) => el('span', {}, el('kbd', {}, name), ' ', text))));
  options('type', 'Every system', [...shown.types, ...(filters.type === NO_TYPE ? [NO_TYPE] : [])].map((type) => [type, nameOf(type)]));
  options('connection', 'Every connection', shown.connections.map((name) => [name, name]));
  options('environment', 'Every environment', shown.environments.map((name) => [name, name.toUpperCase()]));
  $('f-days').value = filters.days;
  $('f-oldest').value = oldest;
  if ($('find').value !== filters.text) $('find').value = filters.text;
  $('follow').textContent = follow ? 'Live' : 'Paused';
  $('follow').setAttribute('aria-pressed', String(follow));
  const some = ['type', 'connection', 'environment'].filter((name) => filters[name]).length;
  $('more').firstElementChild.textContent = `Filters${some ? ` ${some}` : ''}`;
}

const placed = (list) => [...list.querySelectorAll('[data-key]')].map((row) => [row.dataset.key, row.offsetTop]);

const nameOf = (type) => (type === NO_TYPE ? 'Not a connection here' : null) ?? page.state().types.find((each) => each.id === type)?.name ?? type;

function options(name, all, there) {
  put(`f-${name}`, there, () => [['', all], ...there].map(([value, text]) => el('option', { value }, text)));
  $(`f-${name}`).value = filters[name];
}

// The list of what a part of a chart counts, with what the charts were filtered by.
function listed(more) {
  view = 'requests';
  pin = null;
  choose({ text: '', problems: '', refused: '', changes: '', reason: '', agent: '1', ...more });
}

function tabs() {
  const isCharts = view === 'charts';
  const names = { type: nameOf(filters.type), connection: filters.connection, environment: filters.environment.toUpperCase(), ...(!isCharts && { text: `“${filters.text}”`, agent: 'Asked by the agent, and over', reason: filters.reason }) };
  const on = Object.keys(names).filter((name) => filters[name]);
  const none = !filters.problems && !filters.refused && !filters.changes;
  return [
    !isCharts && TABS.map(([name, text, count]) => el('button', {
      'aria-pressed': String(name ? filters[name] === '1' : none),
      click: () => (name ? only(name) : choose({ problems: '', refused: '', changes: '' })),
    }, `${text} ${shown.counts[count]}`)),
    on.map((name) => el('button', { class: 'fx', title: `${names[name]}: take this filter off`, click: () => choose({ [name]: '' }) }, el('span', {}, names[name]), ' ×')),
    on.length > 1 && el('button', { click: () => act('c') }, 'Clear all'),
    isCharts ? el('small', {}, 'What the agent asked of a system, and is over. Neither your tests nor cela list count.') : el('small', {}, `${shown.total} ${view === 'requests' ? 'shown' : 'lines'}${shown.total > shown.rows.length ? `, the first ${shown.rows.length} drawn` : ''}`),
  ];
}

const only = (name) => choose({ [name]: filters[name] ? '' : '1' });

function notices() {
  const last = problem();
  return [
    last && last.id !== closed && el('div', { class: 'msg b', role: 'status' }, el('div', { class: 'head' },
      el('div', {}, el('b', {}, `${last.connection ?? 'A request'}: ${last.state}.`), ' ', last.why && `${last.why}.`),
      el('div', { class: 'acts' }, el('button', { click: () => show(last.id) }, 'Show it'), el('button', { class: 'link', click: () => { closed = last.id; paint(); } }, 'Close')))),
    note && el('div', { class: 'msg', role: 'status' }, note),
    Object.entries(shown.broken).map(([file, why]) => el('div', { class: 'msg w', role: 'status' }, `${file}: ${why}. The rest shows.`)),
    !follow && el('div', { class: 'offnote' }, `Follow is off, so this list does not change${newer ? `. ${newer} newer` : ''}. `, el('button', { class: 'link', click: () => act('r') }, 'Read again')),
  ];
}

export function show(id) {
  filters = { ...fresh(), days: '0' };
  view = 'requests';
  oldest = '';
  pin = id;
  closed = id;
  load(true);
}

export const onlyOn = (connection) => {
  filters = { ...fresh(), connection };
  pin = null;
};

// The list

function table(key) {
  const numbers = new Set(['Took', 'Rows']);
  const head = el('div', { class: `m h ${CLASSES[view]}`, role: 'row' }, HEADS[view].map((name) => el('span', { class: numbers.has(name) ? 'num' : '' }, name)));
  if (!shown.rows.length) return [head, el('div', { class: 'm' }, el('span', { class: 'off all' }, 'Nothing matches.'))];
  let day = null;
  return [head, shown.rows.map((row) => {
    const first = row.day !== day;
    day = row.day;
    return [first && dayLine(row), line(row, row.key === key)];
  })];
}

function dayLine(row) {
  const there = Object.entries(shown.days[row.day]).sort((a, b) => b[1] - a[1]);
  const count = there.reduce((sum, [, n]) => sum + n, 0);
  return el('div', { class: 'day' }, dayName(new Date(row.at)), ' ', view === 'requests'
    ? there.map(([state, n]) => el('span', { class: `st ${colourOf(state)}` }, sign(signOf(state)), `${n} ${state}`))
    : el('small', {}, count));
}

const colourOf = (state) => ({ done: 'OK', running: 'warn', repeated: 'off' }[state] ?? 'bad');
const signOf = (state) => ({ done: 'ok', running: 'time', repeated: 'off' }[state] ?? (/^refused/.test(state) ? 'no' : 'bad'));
const stateOf = (row) => chip(colourOf(row.state), signOf(row.state), row.state);
const seconds = (n) => {
  if (n === null || n === undefined) return '';
  return n >= 60 ? `${(n / 60).toFixed(1).replace('.0', '')}m` : `${n.toFixed(1).replace('.0', '')}s`;
};
const capital = (text) => (text ? text[0].toUpperCase() + text.slice(1) : '');
const badge = (name) => name && el('span', { class: `env ${name.toUpperCase()}` }, name.toUpperCase());

function line(row, on) {
  const tint = row.colour === 'bad' ? 'isbad' : row.changes.length ? 'ischg' : '';
  const where = el('span', { class: 'cn' }, row.type && picture(row.type), el('span', {}, row.connection ?? ''), badge(row.environment));
  const time = el('span', { class: 'tm' }, clock(new Date(row.at)));
  const given = { class: `m ${CLASSES[view]} ${view === 'steps' ? '' : tint}`, role: 'row', 'data-key': row.key, 'aria-selected': String(on), click: () => pick(row.key) };
  const number = (text) => el('span', { class: 'num' }, text);
  if (view === 'ran') {
    return el('div', given, time, stateOf(row), where, el('code', {}, row.asked), el('span', {}, row.program), el('span', { class: 'tm' }, row.id.slice(-8)), number(seconds(row.took)));
  }
  if (view === 'steps') {
    const [colour, name] = row.step === 'ended' && row.said !== 'done' ? ['bad', signOf(row.state)] : STEPS[row.step] ?? ['off', 'off'];
    return el('div', given, time, chip(colour, name, row.step), where, el('span', { class: 'tm' }, row.id.slice(-8)), el('span', {}, row.said));
  }
  return el('div', given, time, stateOf(row), where, el('code', {}, row.asked), el('span', { class: 'x' }, row.changes.join(', ')),
    number(seconds(row.took)), number(row.rows ?? ''));
}

function pick(key) {
  pin = key;
  pinned = shown.rows.find((row) => row.key === key);
  note = '';
  paint();
  detail();
}

function move(by) {
  const rows = shown?.rows ?? [];
  const at = Math.max(0, rows.findIndex((row) => row.key === pin));
  const next = rows[Math.min(rows.length - 1, Math.max(0, at + by))];
  if (!next) return;
  pick(next.key);
  $('mr').querySelector('[aria-selected=true]')?.scrollIntoView({ block: 'nearest' });
}

// One request in full

function request(full, row) {
  const there = page.state().connections.some((each) => each.name === full.connection);
  const way = (text, value) => el('button', { 'aria-pressed': String(json === value), click: () => { json = value; detail(); } }, text);
  return [
    el('div', { class: `dh ${full.colour}` },
      el('div', { class: 'who' }, full.type && picture(full.type), el('b', {}, full.connection ?? (full.by === 'page' ? 'A new connection' : 'Not known')), badge(full.environment), stateOf(full),
        el('small', {}, `${dayName(new Date(full.at))} ${clock(new Date(full.at))} · ${full.id}`)),
      el('div', { class: 'acts' }, el('span', { class: 'seg', role: 'group', 'aria-label': 'How to see it' }, way('Details', false), way('JSON', true)),
        el('button', { click: copy }, 'Copy'), there && el('button', { click: () => page.open(full.connection) }, 'Open connection'))),
    json ? raw(full, row) : parts(full),
  ];
}

function parts(full) {
  const why = reason(full);
  const refused = /^refused/.test(full.state) || full.state === 'unreadable';
  return [
    why && part('no', 'no', 'Why', '', el('span', {}, why)),
    part('ask', 'ask', 'Asked', full.by === 'page' ? 'By you, in the page' : 'By the agent',
      full.changes.length > 0 && el('div', {}, chip('warn', 'chg', `Changes something: ${full.changes.join(', ')}`)), el('pre', {}, full.asked || 'It could not be read.')),
    !refused && full.colour !== 'warn' && part('got', 'got', 'Came back', '', cameBack(full)),
    ranHere(full, refused),
    part('', 'time', 'Times', '', el('div', { class: 'steps' }, full.steps.map((step) =>
      el('span', {}, el('b', {}, capital(step.step)), ` ${clock(new Date(step.at))}${took(step, full)}`)))),
  ];
}

function reason(full) {
  if (full.state === 'unfinished') return 'It was cut while it ran. The next request, or the page when it opens, writes how it ended.';
  return full.why ? `${full.why}.` : '';
}

function cameBack(full) {
  if (full.by === 'page') return el('span', { class: 'off' }, 'What it brings is shown where it is run, and is not kept.');
  if (!full.answer) return el('span', { class: 'off' }, full.state === 'unfinished' ? 'Nothing yet.' : 'Its answer is not on the disk.');
  if (full.answer.broken) return el('span', {}, `Its answer is on the disk, and ${full.answer.broken}.`);
  const more = full.answer.text_cut && el('span', { class: 'off' }, `Only its beginning is here. All of it is in ${full.answer.file}.`);
  return full.answer.text ? [el('pre', {}, full.answer.text), more] : el('span', { class: 'off' }, 'Nothing.');
}

function ranHere(full, refused) {
  const here = (...holds) => part('pc', 'pc', 'Ran here', 'This machine', ...holds);
  if (full.state === 'running') return here(el('span', {}, 'Working on it…'));
  if (full.connection === 'Cela' && !refused) return here(el('span', {}, 'Nothing. Cela answered from its own list, without reaching any system.'));
  if (!full.ran.length) return here(el('span', {}, refused ? 'Nothing.' : 'Nothing is written of what ran, if anything did.'));
  const how = (each) => (each.exit === 0 ? 'ok' : each.exit ? `error ${each.exit}` : 'failed');
  return here(full.ran.map((each) => el('div', { class: 'cmd' }, el('code', {}, each.command),
    el('small', {}, [how(each), seconds(each.seconds)].filter(Boolean).join(', ')))));
}

function took(step, full) {
  return step.step === 'ended' && full.took !== null ? `, in ${seconds(full.took)}` : '';
}

function raw(full, row) {
  const files = [...new Set(full.lines.map((each) => each.file))];
  // In every step's view, the line chosen is marked.
  const marked = view === 'steps' ? Number(row.key.split(' ')[1]) : -1;
  return el('div', { class: 'raw' },
    files.map((file) => [el('h3', {}, file, ' ', el('small', {}, 'One line per step')), el('ol', {}, full.lines.map((each, at) =>
      each.file === file && el('li', { class: at === marked ? 'on' : '' }, el('i', {}, each.line), el('code', {}, coloured(each.text)))))]),
    full.answer
      ? [el('h3', {}, full.answer.file, ' ', el('small', {}, full.answer.broken ? capital(full.answer.broken)
        : `What the agent was given, ${full.answer.bytes} bytes${full.answer.cut ? ': its beginning' : ''}`)),
        // A text that is cut has no end, and the pattern of the colours looks for it from every quote.
        el('pre', {}, full.answer.cut ? full.answer.raw : coloured(full.answer.raw))]
      : el('p', {}, full.by === 'page' ? 'It has no answer: nobody but you asked.' : 'There is no answer on the disk.'));
}

// The text as it is, with its names and its values in their colours.
const coloured = (text) => [...text.matchAll(/("(?:\\.|[^"\\])*")(\s*:)?|[^"]+|"/g)].map(([all, quoted, colon]) => {
  if (!quoted) return all;
  return colon ? [el('span', { class: 'ky' }, quoted), colon] : el('span', { class: 'va' }, quoted);
});

async function copy() {
  if (!chosen) return;
  const text = json ? [...chosen.lines.map((each) => each.text), chosen.answer?.raw].filter(Boolean).join('\n') : chosen.asked;
  try {
    await navigator.clipboard.writeText(text);
    const cut = chosen.answer?.cut && `Copied: its lines of the activity and only the beginning of its answer. All of it is in ${chosen.answer.file}.`;
    note = !json ? 'Copied, as it was asked.' : cut || 'Copied: its lines of the activity and its answer, as they are on the disk.';
  } catch {
    note = 'The browser did not let it be copied.';
  }
  paint();
}

// The keys

function turnTo(name) {
  view = name;
  pin = null;
  load(true);
}

const after = (value, there) => there[(there.indexOf(value) + 1) % there.length];

const DOES = {
  '/': () => $('find').focus(),
  ArrowDown: () => move(1),
  ArrowUp: () => move(-1),
  s: () => only('problems'),
  b: () => only('refused'),
  x: () => only('changes'),
  t: () => choose({ type: after(filters.type, ['', ...shown.types]) }),
  e: () => choose({ connection: after(filters.connection, ['', ...shown.connections]) }),
  d: () => choose({ days: after(filters.days, DAYS.map(([value]) => value)) }),
  o: () => { oldest = oldest ? '' : '1'; load(true); },
  v: () => turnTo(after(view, VIEWS.map(([name]) => name))),
  f: () => { follow = !follow; if (follow) load(); else paint(); },
  r: () => load(),
  j: () => { json = !json; detail(); },
  y: () => copy(),
  c: () => { filters = fresh(); load(true); },
  '?': () => { keys = !keys; paint(); },
};

const act = (key) => DOES[key]();

document.addEventListener('keydown', (event) => {
  if (!$('mr') || $('mr').closest('[inert]') || !shown || event.ctrlKey || event.metaKey || event.altKey) return;
  if (event.key === 'Escape') {
    $('more').open = false;
    pin = null;
    $('find').blur();
    choose({ text: '' });
    return;
  }
  if (/^(INPUT|SELECT)$/.test(event.target.tagName)) {
    if (event.key === 'Enter') $('mr').focus();
    return;
  }
  if (!Object.hasOwn(DOES, event.key) || (view === 'charts' && !CHARTS_KEYS.includes(event.key))) return;
  event.preventDefault();
  act(event.key);
});
