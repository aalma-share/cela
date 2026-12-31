// The page: the connections, what each may do, this machine and the way to the activity.

import { $, chip, clock, dayName, el, facts, fill, get, part, picture, post, sign } from './dom.js';
import * as agent from './agent.js';
import * as monitor from './monitor.js';

// What no connection of any type allows.
const NEVER = ['Hand over a password, a token or a key', 'Change who is signed in'];

// What the server last said, and where the owner is in the page.
let state = null;
let at = null;
let said = null;
let search = '';
let chosen = '';
// The connection that is being tested.
let testing = null;
// The end of the last look that was stopped.
let stopping = null;
// Whether the page's server has ended, and why it could not say how things are.
let over = false;
let trouble = null;
// The last problem of the activity that the owner was shown.
let seen = null;
// What the page showed when it was last drawn whole.
let drawn = null;
const closed = new Set();
// The commands of each type that is reached by them, once they were asked for, the lines
// of them that the owner opened, and what they look for among them.
const commands = {};
const fetched = new Set();
// What each runbook is, as its files were when they were last asked for.
const runbooks = {};
const opened = new Set();
let looked = '';
let notice = '';

const capital = (text) => (text ? text[0].toUpperCase() + text.slice(1) : '');
const typeOf = (connection) => state.types.find((type) => type.id === connection.type);
// A runbook holds nothing: it does something.
const aboutOf = (type) => (type?.approves ? 'What it does' : 'What is in it');
const found = (name) => state.connections.find((each) => each.name === name);
const lost = (connection) => typeOf(connection).environment && !connection.environment;
// The driver that a connection's type is reached with, when it is not installed here.
const lacks = (type) => state.drivers.find((each) => each.id === type.driver && !each.installed);
const toLookAt = (connection) => lost(connection) || Boolean(connection.unapproved) || Boolean(lacks(typeOf(connection))) || (connection.tested !== null && connection.tested !== 'done');

function go(view, more = {}, message = null) {
  // Who leaves a look does not want it any more. The next one waits until it has ended.
  if (at?.looks) stopping = post('stop', {}).catch(() => {});
  at = { view, ...more };
  said = message;
  search = '';
  chosen = '';
  draw();
  $('main').scrollTop = 0;
}

function draw() {
  if (at.view === 'activity') seen = state.problem?.id;
  drawMenu();
  drawBar();
  drawUpdate();
  $('version').textContent = state.version;
  $('client').textContent = state.client ?? '';
  const views = { all: list, type: list, one, form, machine, activity, agent: permissions, change: permissions };
  fill($('main'), views[at.view]());
  drawn = whatShows();
}

// The menu

function drawMenu() {
  const groups = [...new Set(state.types.map((type) => type.group))];
  const here = at.view === 'type' ? at.type : at.view === 'one' || at.view === 'form' ? at.type ?? found(at.name)?.type : null;
  const item = (current, act, ...holds) => el('button', { 'aria-current': String(current), click: act }, holds);
  fill($('nav'),
    item(at.view === 'all', () => go('all'), el('b', { class: 'wide' }, 'All connections'), el('span'),
      el('span', { class: 'n' }, state.connections.length)),
    ...groups.flatMap((group) => {
      const types = state.types.filter((type) => type.group === group && state.connections.some((x) => x.type === type.id));
      return types.length ? [el('h3', {}, group), ...types.map((type) => {
        const own = state.connections.filter((each) => each.type === type.id);
        return item(type.id === here, () => go('type', { type: type.id }), picture(type.id), el('span', {}, type.name),
          own.some(toLookAt) ? el('span', { class: 'dot', title: 'One needs attention' }) : el('span'),
          el('span', { class: 'n' }, own.length));
      })] : [];
    }),
    el('button', { class: 'add', click: () => go('form') }, 'Add connection'),
    el('hr'),
    item(at.view === 'activity', () => go('activity'), el('span', { class: 'wide' }, 'Activity'),
      monitor.unseen(state, seen) ? el('span', { class: 'dot', title: 'A request did not end well' }) : el('span'), el('span')),
    item(at.view === 'agent' || at.view === 'change', () => go('agent'), el('span', { class: 'wide' }, 'Agent'),
      agent.toLookAt(state) ? el('span', { class: 'dot', title: 'A file cannot be read' }) : el('span'), el('span')),
    item(at.view === 'machine', () => go('machine'), el('span', { class: 'wide' }, 'This machine'), el('span'), el('span')),
  );
}

// The bar at the top: what runs now

function drawBar() {
  // What is not known any more is not shown as if it were.
  if (over || trouble) {
    fill($('runs'), el('b', { class: 'bad' }, over ? 'The page has ended' : 'What Cela has cannot be read'), over ? ': if it is not open in another tab, cela page opens it again' : `: ${trouble}`);
    return;
  }
  const { running } = state;
  fill($('runs'), running ? el('b', { class: 'warn' }, running === 1 ? '1 request running' : `${running} requests running`) : 'Nothing running');
}

// Under the bar: that another version is in use, or that there is a newer one

const UPDATES = 'cela update';

function drawUpdate() {
  const { newer: { found }, in_use: used, version } = state;
  // What is being read or copied there stays, whatever else changed.
  const shows = JSON.stringify([found, used, version]);
  if (shows === notice) return;
  notice = shows;
  const copied = el('button', { click: async () => {
    try { await navigator.clipboard.writeText(UPDATES); copied.textContent = 'Copied'; } catch { copied.textContent = 'Not copied: choose it and press Ctrl+C'; }
  } }, 'Copy');
  fill($('update'), used !== version
    ? el('div', { class: 'msg', role: 'status' }, el('b', {}, `Cela ${used} is in use now. This page is of ${version}: close it, and open it again with cela page.`))
    : found && el('div', { class: 'msg', role: 'status' }, el('b', {}, `There is a newer version, Cela ${found.version}`), el('pre', {}, found.changes),
      el('div', { class: 'cmd' }, 'To install it, in a terminal: ', el('code', {}, UPDATES), copied)));
}

const activity = () => monitor.activity({ state: () => state, open: (name) => go('one', { name }) });

// What the agent may do by itself, and what a view of it needs of the page.

const read = async () => { state = await get('state'); };
const permissions = () => agent.view({ state, now: () => state, at, go, act, draw, read, message, search: () => search, find: (text) => { search = text; } });

// The list

const shown = () => state.connections.filter((each) =>
  (at.view === 'all' || each.type === at.type)
  && (!chosen || (chosen === 'look' ? toLookAt(each) : each.environment === chosen))
  && search.toLowerCase().split(/\s+/).every((word) => each.searched.includes(word)));

function list() {
  const type = state.types.find((each) => each.id === at.type);
  const own = state.connections.filter((each) => at.view === 'all' || each.type === at.type);
  const environments = state.environments.filter((name) => own.some((each) => each.environment === name));
  const look = own.filter(toLookAt).length;
  const filter = (value, text) => el('button', {
    'aria-pressed': String(chosen === value), click: () => { chosen = value; draw(); },
  }, text);
  return [
    el('div', { class: 'one' }, type && picture(type.id), el('h1', {}, type ? type.name : 'All connections', ' ', el('small', {}, own.length)),
      el('input', {
        type: 'search', id: 'search', 'aria-label': 'Find a connection', placeholder: 'Find a connection', value: search,
        input: (event) => { search = event.target.value; $('rows').replaceWith(rows()); },
      }),
      el('div', { class: 'chips' }, (environments.length > 0 || look > 0) && filter('', 'All'),
        environments.map((name) => filter(name, `${name.toUpperCase()} ${own.filter((each) => each.environment === name).length}`)),
        look > 0 && filter('look', `To look at ${look}`)),
      type && el('button', { class: 'main', click: () => add(type) }, `Add ${type.name} connection`)),
    message(), mistakes(), rows(),
  ];
}

function rows() {
  const there = shown();
  const all = at.view === 'all';
  const body = all
    ? state.types.map((type) => [type, there.filter((each) => each.type === type.id)]).filter(([, own]) => own.length).flatMap(([type, own]) => group(type, own))
    : there.map(row);
  const broken = Object.keys(state.mistakes).length > 0;
  const none = state.connections.length || broken ? 'No connection to show.' : 'There is no connection yet: add the first one.';
  return el('div', { class: `list ${all ? '' : 'tp'}`, id: 'rows' },
    el('div', { class: 'r h' }, ['Name', 'Env.', aboutOf(state.types.find((type) => type.id === at.type)), 'May change', 'State'].map((name) => el('span', {}, name))),
    body.length ? body : el('div', { class: 'r' }, el('span', { class: 'off' }, none)));
}

function group(type, own) {
  // A search shows what it finds, whatever was closed.
  const open = search || chosen || !closed.has(type.id);
  const turn = () => {
    if (!closed.delete(type.id)) closed.add(type.id);
    draw();
  };
  const changing = own.filter((each) => each.allow.length).length;
  const look = own.filter(toLookAt).length;
  const tested = own.filter((each) => each.tested === 'done').length;
  return [
    el('div', { class: `r gr ${open ? 'open' : ''}` },
      el('button', { class: 'nm', 'aria-expanded': String(Boolean(open)), click: turn }, sign('open', 'ch'), picture(type.id), el('b', {}, type.name), el('small', {}, own.length)),
      el('span'), el('span'), changing ? chip('warn', 'chg', `${changing} with exceptions`) : el('span', { class: 'off' }, type.approves ? 'Nothing yet' : 'Only reads'),
      el('span', {}, look ? chip('bad', 'bad', `${look} to look at`) : el('small', {}, `${tested} of ${own.length} tested`))),
    ...(open ? own.map(row) : []),
  ];
}

const row = (connection) => el('div', { class: 'r go' },
  el('button', { class: 'nm', click: () => go('one', { name: connection.name }) }, el('b', {}, connection.name)),
  el('span', {}, badge(connection)), el('small', {}, connection.about ?? ''), el('span', {}, changes(connection)), el('span', {}, condition(connection)));

function badge(connection) {
  if (connection.environment) return el('span', { class: `env ${connection.environment.toUpperCase()}` }, connection.environment.toUpperCase());
  return typeOf(connection).environment ? el('span', { class: 'env x' }, 'Not set') : null;
}

const changes = (connection) => (connection.allow.length
  ? chip('warn', 'chg', connection.allow.join(', '))
  : el('span', { class: 'off' }, typeOf(connection).approves ? 'Nothing yet' : 'Only reads'));

function condition(connection) {
  if (connection.paused) return chip('off', 'off', 'Paused');
  if (lost(connection)) return chip('bad', 'bad', 'No environment');
  if (lacks(typeOf(connection))) return chip('bad', 'bad', 'No driver');
  if (connection.unapproved) return chip('bad', 'bad', 'Not approved');
  if (connection.tested === null) return chip('off', 'off', 'Not tested');
  return connection.tested === 'done' ? chip('OK', 'ok', 'OK') : chip('bad', 'bad', 'Failed');
}

// What is said at the top of a view

function message(says = said) {
  return says && el('div', { class: `msg said ${says.kind ?? ''}`, role: 'status' }, el('b', {}, says.text), says.more && el('pre', {}, says.more));
}

const mistakes = () => Object.entries(state.mistakes).map(([file, why]) =>
  el('div', { class: 'msg b', role: 'status' }, el('b', {}, `The connections in ${file} cannot be used: ${why}.`),
    el('span', {}, 'Every request to them is refused until you correct the file by hand, in ', el('code', {}, `${state.folder}/config/connections`), '.')));

// What fails is said where the owner is, with what they typed still there.
async function act(does) {
  try {
    await does();
  } catch (failure) {
    said = { kind: 'b', text: failure.message };
    const old = document.querySelector('main > .said');
    if (old) old.replaceWith(message());
    else $('main').firstElementChild.after(message());
  }
}

// One connection

function one() {
  const connection = found(at.name);
  if (!connection) return [el('h1', {}, at.name), message(), mistakes(), el('p', {}, 'It is not in its file any more.')];
  const type = typeOf(connection);
  // Changed since its test began, what the test said is not of this one any more.
  const says = said?.ofATest && connection.tested === null ? { kind: 'w', text: 'It was changed after that test began, so test it again.' } : said;
  return [
    el('div', { class: 'head' },
      el('div', { class: 'who' }, picture(type.id, 'big'), el('div', {}, el('h1', {}, connection.name), el('p', {}, badge(connection), ' ', type.name))),
      el('div', { class: 'acts' },
        el('button', { class: 'main', id: 'test', disabled: connection.paused || Boolean(connection.unapproved) || testing !== null || Boolean(lacks(type)), click: () => test(connection) }, testing === connection.name ? 'Testing…' : 'Test'),
        connection.password && el('button', { click: () => signIn(connection) }, connection.password === 'token' ? 'Token…' : 'Password…'),
        el('button', { click: () => go('form', { type: type.id, name: connection.name }) }, 'Edit'),
        el('button', { click: () => duplicate(connection) }, 'Duplicate'),
        el('button', { click: () => { monitor.onlyOn(connection.name); go('activity'); } }, 'Activity'),
        el('button', { click: () => pause(connection) }, connection.paused ? 'Resume' : 'Pause'))),
    message(says), mistakes(),
    at.added && agent.offer({ state, at, go, act, draw }, type),
    lost(connection) && el('div', { class: 'msg w', role: 'status' }, el('b', {}, 'It has no environment, so it cannot be used.'), 'Every request to it is refused until you give it one in Edit.'),
    lacks(type) && missing(lacks(type)),
    type.approves && approval(connection),
    el('div', { class: 'strip' },
      el('div', {}, el('small', {}, 'State'), condition(connection)),
      el('div', {}, el('small', {}, 'Last worked'), when(connection.worked)),
      connection.why && el('div', {}, el('small', {}, 'Last test'), capital(connection.why))),
    el('div', { class: 'two' },
      el('div', {}, el('h2', {}, 'What the agent can do here'), el('div', { class: 'secs' },
        part('may', 'ok', type.approves ? 'Brings' : 'Reads', 'Always on', reads(type)),
        part('chg', 'chg', 'Exceptions', 'What it may change', connection.allow.length
          ? el('div', { class: 'chips' }, connection.allow.map((name) => el('span', {}, el('b', {}, name), `: ${type.exceptions[name]}`)))
          : el('span', {}, type.approves ? 'None: it runs nothing until you approve it.' : Object.keys(type.exceptions).length ? 'None: it cannot change anything.' : 'There is nothing to change here.')),
        part('no', 'no', 'Never', 'With any exception', el('ul', {}, [...NEVER, ...type.never].map((text) => el('li', {}, text)))))),
      el('div', {},
        el('section', { class: 'pan' }, el('h2', {}, 'Details'), facts([
          ['System', type.name],
          type.environment && ['Environment', connection.environment ? connection.environment.toUpperCase() : 'Not set'],
          [aboutOf(type), connection.about ?? 'Not said. The agent has only the name to choose by'],
          ...type.fields.map((field) => [field.label, [connection.settings[field.key]].flat().join(', ') || (field.choices[0] ?? 'Not said')]),
        ])),
        el('section', { class: 'pan file' }, el('h2', {}, `${type.id}.toml `, el('small', {}, 'How it is saved. Never a password')), el('pre', {}, coloured(connection.file))))),
  ];
}

// What a runbook is, for the owner to read it whole and approve it.
function approval(connection) {
  const { name } = connection;
  const runs = runbooks[name];
  // Asked for each time that the connection is opened or changed.
  if (at.runs !== connection.file) {
    at.runs = connection.file;
    askRunbook(name);
  }
  if (!runs) return el('p', { class: 'hint', role: 'status' }, 'Reading its files…');
  if (runs.why) return el('div', { class: 'msg b', role: 'status' }, el('b', {}, `${capital(runs.why)}.`), 'It cannot run until that is put right.');
  return [
    !runs.approved && el('div', { class: 'msg w', role: 'status' },
      el('div', { class: 'head' }, el('b', {}, connection.settings.approved ? 'It is not as you approved it, so it does not run.' : 'You have not approved it yet, so it does not run.'),
        el('button', { class: 'main', click: () => approve(connection, runs) }, 'Approve')),
      'Read what it runs first. It runs with your own permissions, and may change whatever they let it. Once approved, it runs only while each of these files is as it is now. The program that starts it is looked at too, but not what is installed with it, such as the packages of Python.'),
    el('section', { class: 'pan', id: 'runbook' }, el('h2', {}, 'What it runs ', el('small', {}, runs.approved ? 'As you approved it' : 'Not approved')),
      facts([
        ['Command', el('code', {}, runs.command)],
        ['In', el('code', {}, runs.folder)],
        ['Options', runs.options.length ? runs.options.map((option) => el('div', {}, el('code', {}, option))) : 'None'],
        ['May take', `${runs.seconds} seconds`],
      ]),
      runs.files.map((file) => el('details', { open: opened.has(`${name} ${file.name}`), toggle: (event) => (event.target.open ? opened.add(`${name} ${file.name}`) : opened.delete(`${name} ${file.name}`)) },
        el('summary', {}, el('code', {}, file.name), ' ', el('small', {}, `${file.text.trimEnd().split('\n').length} lines`)), el('pre', {}, file.text)))),
  ];
}

async function askRunbook(name) {
  try {
    runbooks[name] = await get(`runbook?name=${encodeURIComponent(name)}`);
    // Nothing tells the page that a file out of Cela changed.
    state = await get('state');
  } catch (failure) {
    runbooks[name] = { why: failure.message };
  }
  if (at.view === 'one' && at.name === name) draw();
}

const approve = (connection, { fingerprint }) => act(async () => {
  const again = async () => {
    state = await get('state');
    await askRunbook(connection.name);
  };
  try {
    await post('approve', { was: connection.name, fingerprint, mark: state.marks[connection.type] });
  } catch (failure) {
    await again();
    throw failure;
  }
  await again();
  go('one', { name: connection.name }, { text: 'Approved: it runs from the next request, while its files are as they are now. Now test it, which runs nothing of it.' });
});

// What every connection of a type reads. With commands, each line opens to its own.
function reads(type) {
  const there = commands[type.id];
  if (type.commands && !there) askCommands(type.id);
  if (!there) return el('div', { class: 'chips' }, type.reads.map((text) => el('span', { class: 'tag' }, text)));
  return [
    el('span', {}, el('b', {}, type.commands.toLocaleString('en')), ' commands. Each takes ', type.adds ? ['the options it says, the ones that change only how it answers (--query, --output, --only-show-errors) and ', type.adds, ', which is always this connection\'s own'] : `what it says after it: ${type.takes}`, '. Any other option or command is refused.'),
    el('input', {
      type: 'search', id: 'look', 'aria-label': 'Find a command', placeholder: 'Find a command', value: looked,
      input: (event) => { looked = event.target.value; $('reads').replaceWith(lines(there)); },
    }),
    lines(there),
  ];
}

async function askCommands(type) {
  if (fetched.has(type)) return;
  fetched.add(type);
  try {
    commands[type] = await get(`commands?type=${type}`);
  } catch {
    // Their titles go on showing, and the next time it is drawn they are asked for again.
    fetched.delete(type);
    return;
  }
  if (at.view === 'one') draw();
}

function lines(there) {
  const words = looked.toLowerCase().replace(/^\s*az\s/, '').split(/\s+/).filter(Boolean);
  const shows = Object.entries(there).flatMap(([title, all]) => {
    const own = Object.entries(all).filter(([name]) => words.every((word) => name.includes(word)));
    if (!own.length) return [];
    // A search shows what it finds, whatever was closed.
    const open = words.length > 0 || opened.has(title);
    const turn = () => {
      if (!opened.delete(title)) opened.add(title);
      $('reads').replaceWith(lines(there));
    };
    return [
      el('button', { class: `nm ${open ? 'open' : ''}`, 'aria-expanded': String(open), click: turn }, sign('open', 'ch'), el('span', {}, title), el('small', {}, own.length)),
      open && el('ul', {}, own.map(([name, options]) => el('li', {}, el('code', {}, name),
        options.split(' ').map((option) => [' ', el('small', {}, option.replace('--query=', 'only with --query '))])))),
    ];
  });
  return el('div', { class: 'cmds', id: 'reads' }, shows.length ? shows : el('span', { class: 'off' }, 'No command has that in its name.'));
}

// A driver that is not installed: what it is, where it comes from, and what brings it.
const missing = (driver) => el('div', { class: 'msg w', role: 'status' },
  el('div', { class: 'head' }, el('b', {}, 'Its driver is not installed, so it cannot be used.'), bringing(driver)),
  `${driver.name} ${driver.version}, made by ${driver.maker}: ${driver.size} from ${driver.from.join(', ')}, checked file by file. It goes in Cela's own folder, with nothing installed in Windows.`);

const bringing = (driver) => el('button', { class: 'main', disabled: testing !== null, click: () => bring(driver) }, testing === driver.name ? 'Installing…' : 'Install');

const bring = (driver) => act(async () => {
  testing = driver.name;
  said = null;
  draw();
  try {
    const ended = await post('install', { driver: driver.id });
    state = await get('state');
    const good = ended.outcome === 'done';
    said = { kind: good ? '' : 'b', text: good ? `${driver.name} ${driver.version} is installed.` : `${driver.name} was not installed: ${ended.why}` };
  } finally {
    testing = null;
    if (at.view !== 'form') draw();
  }
});

const signIn = (connection) => act(async () => {
  await post('sign-in', { was: connection.name });
  said = { text: `A terminal has opened: type the ${connection.password} there, once. Windows Credential Manager keeps it. Then test the connection.` };
  draw();
});

const when = (moment) => {
  if (!moment) return 'Not in the last 30 days';
  const date = new Date(moment);
  return `${dayName(date)} ${clock(date, false)}`;
};

const coloured = (text) => text.split('\n').flatMap((line, number) => {
  const [, key, value] = /^(\w+) = (.*)$/.exec(line) ?? [];
  const holds = key ? [el('span', { class: 'ky' }, key), ' = ', el('span', { class: 'va' }, value)] : [line];
  return number ? ['\n', ...holds] : holds;
});

const test = (connection) => act(async () => {
  testing = connection.name;
  said = null;
  draw();
  const isHere = () => at.view === 'one' && at.name === connection.name;
  try {
    const ended = await post('test', { was: connection.name });
    state = await get('state');
    const good = ended.outcome === 'done';
    if (isHere()) said = { ofATest: true, kind: good ? '' : 'b', text: good ? 'It works.' : `${capital(ended.why)}.`, more: ended.text };
  } catch (failure) {
    // It is said where the owner is by now, which may be another connection.
    if (!isHere()) failure.message = `The test of ${connection.name} went wrong: ${failure.message}`;
    throw failure;
  } finally {
    testing = null;
    if (at.view === 'one') draw();
  }
});

const pause = (connection) => act(async () => {
  await post('pause', { was: connection.name, paused: !connection.paused, mark: state.marks[connection.type] });
  state = await get('state');
  go('one', { name: connection.name }, { text: connection.paused ? 'Working again, from the next request.' : 'Paused: every request to it is refused. The others go on.' });
});

// Adding and changing

// A new connection. Where this machine can say what there is of its type, that comes first.
const add = (type) => (type.finds ? find(type) : go('form', { type: type.id, given: {} }));

// Where that takes looking in many places, they come first, and `within` is the one chosen.
async function find(type, within = null) {
  go('form', { type: type.id, within, looks: true });
  const here = at;
  await stopping;
  if (at !== here) return;
  try {
    here.there = await post('find', { type: type.id, ...(within && { within: within.within }) });
  } catch (failure) {
    here.there = { found: [], why: failure.message };
  }
  here.looks = false;
  if (at === here) draw();
}

// The name, or the first one like it that no connection has.
function free(name) {
  const taken = (one) => state.connections.some((each) => each.name.toLowerCase() === one);
  let one = name;
  for (let n = 2; one && taken(one); n += 1) one = `${name.slice(0, 60)}-${n}`;
  return one;
}

// A new one that begins as another. Its environment is left to choose, so that one of prod
// is not saved as dev, and what the other may change is not this one's.
const duplicate = ({ name, type, about, settings }) =>
  go('form', { type, given: { of: name, label: `It begins as ${name}`, name: free(name), about, settings } });

function choices(type) {
  const { there } = at;
  const same = (one, other) => String(one).toLowerCase() === String(other).toLowerCase();
  const has = ({ settings }) => state.connections.find((each) =>
    each.type === type.id && Object.entries(settings).every(([key, value]) => each.settings[key] === null || same(each.settings[key], value)));
  const choice = (given) => {
    if (given.within) return el('button', { click: () => find(type, given) }, el('span', {}, el('b', {}, given.label), el('small', {}, given.within)));
    const own = has(given);
    return el('button', { click: () => (own ? go('one', { name: own.name }) : go('form', { type: type.id, given: { ...given, name: free(given.name) } })) },
      el('span', {}, el('b', {}, given.label), el('small', {}, own ? `Already added, as ${own.name}` : Object.values(given.settings).join(', '))));
  };
  return [
    el('div', { class: 'who' }, picture(type.id, 'big'), el('div', {}, el('h1', {}, `New ${type.name} connection`), el('p', {}, at.within ? `In ${at.within.label}` : type.finds))),
    there?.why && el('div', { class: 'msg w', role: 'status' }, `${capital(there.why)}.`),
    there ? el('div', { class: 'kinds wide' }, there.found.map(choice)) : el('p', { class: 'hint', role: 'status' }, 'Looking for them…'),
    el('div', { class: 'acts' },
      el('button', { click: () => go('form') }, 'Cancel'),
      at.within && el('button', { click: () => find(type) }, 'Choose another'),
      there && el('button', { click: () => find(type, at.within) }, 'Look again'),
      el('button', { click: () => go('form', { type: type.id, given: {} }) }, 'Type it in')),
  ];
}

function form() {
  if (!at.type) {
    return [
      el('div', {}, el('h1', {}, 'Add a connection'), el('p', { class: 'hint' }, 'Choose the system it connects to.')),
      ...[...new Set(state.types.map((type) => type.group))].map((name) => el('section', {}, el('h2', {}, name),
        el('div', { class: 'kinds' }, state.types.filter((type) => type.group === name).map((type) =>
          el('button', { click: () => add(type) }, picture(type.id), el('span', {}, el('b', {}, type.name), el('small', {}, type.about))))))),
    ];
  }
  const type = state.types.find((each) => each.id === at.type);
  const before = at.name ? found(at.name) : null;
  if (!before && !at.given) return choices(type);
  const { name, about, settings } = before ?? at.given;
  const field = (key, label, value, example, help) => el('label', {}, label,
    el('input', { type: 'text', name: key, value: value ?? '', placeholder: example, autocomplete: 'off', spellcheck: 'false' }), help && el('small', {}, help));
  const choice = (key, label, value, options, help) => el('label', {}, label,
    el('select', { name: key }, options.map(([given, text]) => el('option', { value: given, selected: given === (value ?? '') }, text))), help && el('small', {}, help));
  // What was found leaves out what it does not need: an empty box only raises a doubt.
  const asks = type.fields.filter((each) => !each.optional || !at.given?.settings || at.given.of || at.given.settings[each.key]);
  // The file's mark as it is now: a change by hand while the form is open is not lost.
  const mark = state.marks[type.id];
  const fields = el('div', { class: 'form' },
    field('name', 'Name', name, `${type.id}-check`, 'What the agent calls it.'),
    type.environment && choice('environment', 'Environment', before?.environment, [['', 'Choose one'], ...state.environments.map((name) => [name, name.toUpperCase()])], 'Left empty, the agent cannot use it.'),
    field('about', aboutOf(type), about, type.approves ? 'Rebuilds the rows of the orders feed, by date' : 'Orders, invoices and the load log', 'The agent reads it to choose the right one.'),
    asks.map((each) => (each.choices.length
      ? choice(each.key, each.label, settings?.[each.key], each.choices.map((one, place) => [place ? one : '', one]), each.help)
      : field(each.key, each.label, [settings?.[each.key]].flat().join(', '), each.example, each.help))));
  const ticks = Object.entries(type.exceptions).map(([name, does]) =>
    el('label', { class: 'may' }, el('input', { type: 'checkbox', value: name, checked: (before?.allow ?? []).includes(name) }), el('span', {}, el('b', {}, name), `: ${does}`)));
  if (ticks.length && !type.approves) fields.append(el('fieldset', {}, el('legend', {}, 'What it may change'), ticks));
  const save = () => act(async () => {
    const given = Object.fromEntries([...fields.querySelectorAll('[name]')].map((input) => [input.name, input.value]));
    const allow = [...fields.querySelectorAll('.may input:checked')].map((input) => input.value);
    const made = await post('save', { ...given, allow, type: type.id, was: before?.name ?? null, mark });
    state = await get('state');
    const it = found(made.name);
    // The first one of its type: what reaches the same with no Cela may be blocked now.
    const added = !before && state.connections.filter((each) => each.type === type.id).length === 1;
    go('one', { name: made.name, added }, { text: `Saved in ${type.id}.toml.${it?.allow.length || type.approves ? '' : ' It only reads.'} ${it?.unapproved ? 'Now read what it runs, and approve it.' : 'Now test it.'}` });
  });
  fields.append(el('div', { class: 'acts' },
    el('button', { click: () => (before || at.given.of ? go('one', { name: before?.name ?? at.given.of }) : go('form')) }, 'Cancel'),
    el('button', { class: 'main', click: save }, 'Save')));
  fields.addEventListener('keydown', (event) => { if (event.key === 'Enter' && event.target.tagName === 'INPUT') save(); });
  return [
    el('div', { class: 'who' }, picture(type.id, 'big'), el('div', {}, el('h1', {}, before ? `Edit ${before.name}` : `New ${type.name} connection`), el('p', {}, at.given?.label && `${at.given.label}. `, 'Saved in ', el('code', {}, `${type.id}.toml`)))),
    fields,
  ];
}

// This machine

const newest = () => {
  const { looked, why, found } = state.newer;
  if (!looked) return 'Looking for a newer one';
  if (why) return `Whether there is a newer one is not known: ${why}`;
  return found ? `There is a newer one, ${found.version}` : '';
};

function machine() {
  const count = (type) => state.connections.filter((each) => each.type === type.id).length;
  return [
    el('h1', {}, 'This machine'), message(), mistakes(),
    el('div', { class: 'strip' },
      el('div', {}, el('small', {}, 'Version'), state.version, el('div', {}, el('small', {}, !trouble && state.looked && `Its files are as they were published, looked at ${clock(new Date(state.looked), false)}`)), el('div', {}, el('small', {}, newest()))),
      el('div', {}, el('small', {}, 'Whose systems'), state.client ?? 'Not said'),
      el('div', {}, el('small', {}, 'Everything is in'), el('code', {}, state.folder))),
    state.leftovers.length > 0 && el('div', { class: 'msg' }, 'An earlier version left this, which is not used any more. Delete it by hand once you are sure that you will not go back to it: ',
      ...state.leftovers.map((path) => el('div', {}, el('code', {}, path)))),
    el('div', { class: 'two' },
      el('div', {},
        el('section', { class: 'pan' }, el('h2', {}, 'Drivers ', el('small', {}, 'What reaches each type of system, each in a folder of its own')),
          facts(state.drivers.map((driver) => [
            state.types.filter((type) => type.driver === driver.id).map((type) => type.name).join(', '),
            [`${driver.name} ${driver.version}, by ${driver.maker} `, driver.installed ? chip('OK', 'ok', 'Installed') : bringing(driver),
              el('div', {}, el('small', {}, `${driver.licence}. ${driver.page}`))],
          ])))),
      el('section', { class: 'pan file' }, el('h2', {}, 'config ', el('small', {}, 'One file per type. Never a password')),
        el('pre', {}, ['app.toml', 'agents.toml', 'connections/', ...state.types.map((type) => `  ${`${type.id}.toml`.padEnd(20)}${count(type)}`), 'before/                 every change'].join('\n')))),
  ];
}

// Light or dark: the system's at first, then the one chosen, which a cookie keeps, since
// the page has another port each time it is opened.

const root = document.documentElement;
const isDark = () => (root.dataset.theme ? root.dataset.theme === 'dark' : matchMedia('(prefers-color-scheme:dark)').matches);

function drawTheme() {
  fill($('theme'), sign(isDark() ? 'sun' : 'moon'), isDark() ? 'Light' : 'Dark');
}

$('theme').addEventListener('click', () => {
  root.dataset.theme = isDark() ? 'light' : 'dark';
  document.cookie = `cela-theme=${root.dataset.theme}; max-age=31536000; path=/; samesite=strict`;
  drawTheme();
});
const kept = /(?:^|; )cela-theme=(light|dark)/.exec(document.cookie);
if (kept) [, root.dataset.theme] = kept;
matchMedia('(prefers-color-scheme:dark)').addEventListener('change', drawTheme);
drawTheme();

// The request that stays open says when something changed, and its end that the page ended.

// All that is drawn but how many run, which is in the bar. The day is in it because what
// it shows says Today.
const whatShows = () => JSON.stringify([{ ...state, running: null }, trouble, new Date().toDateString()]);

async function refresh() {
  try {
    state = await get('state');
    trouble = null;
  } catch (failure) {
    trouble = failure.message;
    // What it knew goes on showing, and the activity, which is read apart, goes on.
    if (!state) throw failure;
  }
  // It opens on what was asked, unless there is nothing to ask yet or something to mend.
  if (!at) {
    go(state.connections.length && !Object.keys(state.mistakes).length ? 'activity' : 'all');
    return;
  }
  drawUpdate();
  // A form that is being filled in, and what is being read at the top, stay as they are.
  if (at.view === 'form' || at.view === 'change') {
    drawMenu();
    drawBar();
    return;
  }
  if (at.view === 'activity') {
    seen = state.problem?.id;
    drawMenu();
    drawBar();
    await monitor.refresh();
    return;
  }
  // A request may begin or end at any moment: what is being read or copied stays.
  if (drawn === whatShows()) {
    drawBar();
    return;
  }
  const { id, selectionStart, selectionEnd } = document.activeElement ?? {};
  draw();
  const again = id && $(id);
  if (!again) return;
  again.focus({ preventScroll: true });
  if (typeof selectionStart === 'number') again.setSelectionRange(selectionStart, selectionEnd);
}

function listen() {
  const live = new EventSource('live');
  live.addEventListener('message', () => refresh().catch((failure) => {
    trouble = failure.message;
    if (state) drawBar();
    else fill($('main'), el('div', { class: 'msg b', role: 'status' }, trouble));
  }));
  live.addEventListener('error', () => {
    live.close();
    over = true;
    drawBar();
    if (state && at.view === 'machine') draw();
    $('nav').inert = true;
    $('update').inert = true;
    $('main').inert = true;
  });
}

listen();
