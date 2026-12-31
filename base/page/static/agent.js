// What the agent may do by itself in each repository: what its files say, against the
// connections there are, and each change of them, which is seen before it is saved.

import { $, chip, el, get, picture, post } from './dom.js';

const LISTS = [['deny', 'Blocked'], ['ask', 'Asks you'], ['allow', 'Runs without asking']];
const FROM = { repository: 'This repository', local: 'Its local file, only on this machine', yours: 'Yours, in every repository' };
// Which list is shown, whichever the repository.
let list = 'deny';

const and = (words) => words.flatMap((word, place) => (place ? [place === words.length - 1 ? ' and ' : ', ', word] : [word]));
const codes = (words) => and(words.map((word) => el('code', {}, word)));
// All of them would fill the row: the change shows each one before it is saved.
const missing = (rules) => (rules.length > 2 ? [el('code', {}, rules[0]), ` and ${rules.length - 1} more`] : codes(rules));
const typeOf = (state, id) => state.types.find((type) => type.id === id);
const count = (state, id) => state.connections.filter((each) => each.type === id).length;
// As a rule is written, with what may follow said by dots.
const like = (text) => text.replaceAll(' *', ' …').replaceAll('* ', '… ');
const isOpen = (set) => set.types.length > 0 && (set.state === 'open' || set.state === 'part');

// What is not blocked may be what the owner wants. A file with a mistake never is.
export const toLookAt = ({ agent }) => Boolean(agent.why) || agent.repositories.some((each) => each.whys.length);

export function view(page) {
  const { at, state } = page;
  if (at.shows) return change(page);
  if (at.view === 'change') return at.repository ? asking(page) : naming(page);
  const { repositories, why } = state.agent;
  const one = repositories.find((each) => each.folder === at.folder) ?? repositories[0];
  return [
    el('div', {}, el('h1', {}, 'Agent'), el('small', {}, 'What the agent may do by itself in each repository, as its ', el('code', {}, '.claude/settings.json'), ' says')),
    page.message(),
    why && el('div', { class: 'msg b', role: 'status' }, el('p', {}, `${why}. Correct it by hand, in `, el('code', {}, `${state.folder}/config`), '.')),
    !why && el('div', { class: 'tools' },
      repositories.length > 0 && el('div', { class: 'seg' }, repositories.map((each) => el('button', { 'aria-pressed': String(each === one), title: each.folder, click: () => page.go('agent', { folder: each.folder }) }, each.name))),
      el('button', { class: one ? '' : 'main', click: () => page.go('change') }, 'Add a repository'),
      one && el('small', {}, el('code', {}, one.file)),
      one && el('button', { click: () => (at.whole === undefined ? see(page, one) : page.go('agent', { folder: one.folder })) }, at.whole === undefined ? 'See the file' : 'Close the file')),
    !why && !one && el('p', { class: 'hint' }, 'Add only the folder where you open the agent. Here you will see what it may do there without asking, what it asks and what is blocked, and whether it can reach your systems without Cela. Nothing changes in the repository until you save a change.'),
    one && (at.whole === undefined ? repository(page, one) : el('section', { class: 'pan file' },
      el('h2', {}, 'settings.json ', el('small', {}, 'The whole file, as it is on the disk. Here it is only read')), el('pre', {}, at.whole))),
  ];
}

// Only when it is asked for: a value in it may be a secret.
const see = (page, one) => page.act(async () => {
  const { text } = await get(`settings?${new URLSearchParams({ folder: one.folder })}`);
  page.go('agent', { folder: one.folder, whole: text });
});

function repository(page, one) {
  const has = (name) => one.rules[name].length;
  const also = [
    one.folders && `${one.folders} extra ${one.folders === 1 ? 'folder' : 'folders'}`,
    one.variables.length && `${one.variables.length === 1 ? 'the variable' : 'the variables'} ${one.variables.join(', ')}`,
    one.hooks.length && `hooks on ${one.hooks.join(', ')}`,
    ...one.modes.map(({ mode, of }) => `the mode ${mode} (${FROM[of].toLowerCase()})`),
  ].filter(Boolean);
  return [
    one.whys.map((why) => el('div', { class: 'msg b', role: 'status' }, el('b', {}, `${why}.`), 'So what it blocks is not known, and is not counted here. Put it right by hand.')),
    el('section', { class: 'pan' }, el('h2', {}, 'The programs that go round Cela ', el('small', {}, 'Those that reach the types of system that you have connections of')),
      el('div', { class: 'ag h' }, ['Programs', 'Reach the same as your connections of', 'In this repository', ''].map((name) => el('span', {}, name))),
      one.sets.map((set) => programs(page, one, set))),
    el('section', { class: 'pan' }, el('h2', {}, 'Everything it says ', el('small', {}, 'What is blocked wins over the other two')),
      el('div', { class: 'tools' },
        el('div', { class: 'tabs' }, LISTS.map(([name, title]) => el('button', { 'aria-pressed': String(list === name), click: () => { list = name; page.draw(); } }, `${title} ${has(name)}`))),
        el('input', { type: 'search', id: 'rule', 'aria-label': 'Find a rule', placeholder: 'Find a rule', value: page.search(), input: (event) => { page.find(event.target.value); $('rules').replaceWith(rules(page, one)); } }),
        one.changes && el('button', { click: () => page.go('change', { repository: one, list }) }, 'Add')),
      rules(page, one)),
    also.length > 0 && el('div', { class: 'strip' }, el('div', {}, el('small', {}, 'Also set, and not changed from here'), also.join(', '))),
    el('small', {}, 'Read here: this repository’s file, its local one and yours, which Claude Code and the Claude agent of VS Code go by. A block stops a program called by its name, which is how the agent usually calls it. It does not stop one called by its whole path, from a script or, in Git Bash, in capitals. If another setting of a file has a value that is wrong, Claude Code passes over the whole file, and says so when it opens. A login that can only read is the real protection.'),
    el('div', {}, el('button', { class: 'link', click: () => page.act(async () => {
      await post('repository', { folder: one.folder, forget: true });
      await page.read();
      page.go('agent', {}, { text: `${one.name} is not shown here any more. Nothing changed in it.` });
    }) }, `Stop showing ${one.name}`)),
  ];
}

function programs(page, one, set) {
  const { state } = page;
  const states = {
    blocked: () => chip('OK', 'ok', 'Blocked'),
    open: () => chip('warn', 'bad', 'Not blocked'),
    part: () => [chip('warn', 'bad', 'Only in part'), el('small', { class: 'why' }, 'Missing: ', missing(set.missing))],
    unknown: () => chip('off', 'off', 'Not known'),
  };
  const block = set.state !== 'blocked';
  return el('div', { class: `ag ${isOpen(set) ? 'look' : ''}` },
    el('span', {}, codes(set.names)),
    el('span', { class: 'chips' }, set.types.length ? set.types.map((id) => el('span', { class: 'of' }, picture(id), typeOf(state, id).name, ' ', el('small', {}, count(state, id)))) : 'What is only yours in Cela'),
    el('span', {}, states[set.state]()),
    one.changes && block ? el('button', { class: isOpen(set) ? 'main' : '', click: () => ask(page, one, { list: 'deny', programs: set.programs }, set) }, 'Block')
      : one.changes && set.rules.length ? el('button', { click: () => ask(page, one, { list: 'deny', rules: set.rules }) }, 'Remove') : el('span'));
}

function rules(page, one) {
  const words = page.search().toLowerCase().split(/\s+/);
  const there = one.rules[list].filter((row) => words.every((word) => row.text.toLowerCase().includes(word)));
  const row = (each) => el('div', { class: 'ag rule' },
    el('code', {}, each.in.length ? like(each.text) : each.text), el('small', {}, each.in.join(', ')), el('small', {}, FROM[each.of]),
    one.changes && each.rules.length ? el('button', { click: () => ask(page, one, { list, rules: each.rules }) }, 'Remove') : el('span'));
  const commands = there.filter((each) => each.in.length);
  const others = there.filter((each) => !each.in.length);
  const head = (...names) => el('div', { class: 'ag rule h' }, names.map((name) => el('span', {}, name)));
  return el('div', { id: 'rules' },
    commands.length > 0 && [head('Commands like', 'In', 'Written in', ''), commands.map(row)],
    others.length > 0 && [head('Files and other tools', '', 'Written in', ''), others.map(row)],
    there.length === 0 && el('div', { class: 'ag rule' }, el('span', { class: 'off' }, 'Nothing.')));
}

// Asks what a change would be, and shows it before it is saved.
const ask = (page, one, wants, set = null) => page.act(async () => {
  const wanted = { repository: one.folder, ...wants };
  const shows = await post('permissions', wanted);
  page.go('change', { repository: one, wanted, shows, set });
});

function change(page) {
  const { state, at: { repository: one, wanted, shows, set } } = page;
  const title = LISTS.find(([name]) => name === wanted.list)[1];
  const adds = shows.added.length > 0;
  const line = (rule, sign = ' ', last = false) => `${sign}     ${JSON.stringify(rule)}${last ? '' : ','}\n`;
  const save = () => page.act(async () => {
    await post('permissions', { ...wanted, mark: shows.mark, save: true });
    await page.read();
    page.go('agent', { folder: one.folder }, { text: `Saved in ${one.name}. A session of the agent that is open goes by it at once. The commit is yours.` });
  });
  return [
    el('div', {}, el('h1', {}, set ? ['Block ', and(set.names)] : `${adds ? 'Add to' : 'Remove from'} “${title}”`), el('p', {}, 'In ', el('code', {}, shows.file), '. Nothing is saved yet.')),
    page.message(),
    set && el('div', { class: 'msg' }, el('p', {}, 'The agent will not run ', codes(set.names), ' by itself, in PowerShell nor in Git Bash.', set.types.length > 0 && [' It goes on reaching your connections of ', and(set.types.map((id) => typeOf(state, id).name)), ' with ', el('code', {}, 'cela ask'), '.'])),
    set?.types.length > 0 && el('div', { class: 'msg w' }, el('p', {}, 'This is for all that they reach, also what has no connection in Cela yet. Your own terminal does not change.')),
    !adds && wanted.list !== 'allow' && el('div', { class: 'msg w' }, el('p', {}, wanted.list === 'deny' ? 'The agent will no longer be stopped by this.' : 'The agent will no longer ask you because of this.', ' Whether it asks you then depends on its other rules, on its mode and on what it is: it reads the files of the repository without asking.')),
    shows.allows.length > 0 && el('div', { class: 'msg w' }, el('p', {}, 'These are all the rules by which something runs without asking you here. Look whether one of them covers what you take out:'), shows.allows.map((rule) => el('div', {}, el('code', {}, rule.text), ' ', el('small', {}, FROM[rule.of])))),
    !adds && wanted.list !== 'allow' && one.whys.map((why) => el('div', { class: 'msg b' }, el('p', {}, `${why}. What it lets run is not known.`))),
    adds && wanted.list === 'allow' && el('div', { class: 'msg w' }, el('p', {}, 'The agent will run whatever begins like this without asking you, whatever follows it.')),
    el('section', { class: 'pan file' }, el('h2', {}, `permissions.${wanted.list} `, el('small', {}, `${shows.added.length || shows.removed.length} ${shows.added.length + shows.removed.length === 1 ? 'rule' : 'rules'} ${adds ? 'more, none less' : 'less, none more'}. The rest of the file stays as it is`)),
      el('pre', {}, el('span', { class: 'cm' }, shows.before.map((rule) => line(rule))),
        el('span', { class: 'in' }, shows.added.map((rule, place) => line(rule, '+', place === shows.added.length - 1))),
        el('span', { class: 'out' }, shows.removed.map((rule) => line(rule, '−'))))),
    el('div', { class: 'tools' },
      el('button', { click: () => page.go('agent', { folder: one.folder }) }, 'Cancel'), el('button', { class: 'main', click: save }, 'Save'),
      el('small', {}, 'The commit is yours. The file goes with the repository, to every machine that has a copy of it.')),
  ];
}

// A box to write in, with what is done with it.
function box(page, title, note, holds, name, done) {
  const fields = el('div', { class: 'form' }, holds,
    el('div', { class: 'acts' }, el('button', { click: () => page.go('agent', { folder: page.at.repository?.folder }) }, 'Cancel'), el('button', { class: 'main', click: () => done(fields) }, name)));
  fields.addEventListener('keydown', (event) => { if (event.key === 'Enter' && event.target.tagName === 'INPUT') done(fields); });
  return [el('div', {}, el('h1', {}, title), el('p', {}, note)), page.message(), fields];
}

const naming = (page) => box(page, 'Add a repository', 'Cela only reads it, until you save a change.',
  el('label', {}, 'Folder', el('input', { type: 'text', name: 'folder', placeholder: 'C:\\repos\\etl', autocomplete: 'off', spellcheck: 'false' }), el('small', {}, 'Its whole path. Add only the folder where you open the agent: what its file says counts for all that it does from there, also in other folders.')),
  'Add', (fields) => page.act(async () => {
    const { value } = fields.querySelector('[name=folder]');
    await post('repository', { folder: value });
    await page.read();
    page.go('agent', { folder: page.now().agent.repositories.at(-1)?.folder });
  }));

const asking = (page) => box(page, 'Add a command', ['In ', el('code', {}, page.at.repository.file), '. You will see the change before it is saved.'], [
  el('label', {}, 'Command', el('input', { type: 'text', name: 'command', placeholder: 'git push', autocomplete: 'off', spellcheck: 'false' }), el('small', {}, 'What it begins with. It is for whatever follows, in PowerShell and in Git Bash.')),
  el('label', {}, 'What the agent does', el('select', { name: 'list' }, LISTS.map(([name, title]) => el('option', { value: name, selected: name === page.at.list }, title)))),
], 'See the change', (fields) => {
  const value = (name) => fields.querySelector(`[name=${name}]`).value;
  return ask(page, page.at.repository, { list: value('list'), command: value('command') });
});

// After the first connection of a type: what reaches the same with no Cela, to block it.
export function offer(page, type) {
  const open = page.state.agent.repositories.filter((each) => each.changes).flatMap((one) =>
    one.sets.filter((set) => set.types.includes(type.id) && set.state !== 'blocked').map((set) => ({ one, set })));
  if (!open.length) return null;
  return el('div', { class: 'msg w', role: 'status' },
    el('p', {}, `This is your first connection of ${type.name}. In `, and(open.map(({ one }) => el('b', {}, one.name))), ' the agent may still use ', codes(open[0].set.names), ' without Cela.'),
    el('div', { class: 'tools' },
      open.map(({ one, set }) => el('button', { class: 'main', click: () => ask(page, one, { list: 'deny', programs: set.programs }, set) }, `Block in ${one.name}`)),
      el('button', { class: 'link', click: () => { page.at.added = false; page.draw(); } }, 'Not now')));
}
