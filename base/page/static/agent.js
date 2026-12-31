// What the agent can do without Cela, in each folder where it is opened: the commands
// that Cela replaces, the rules of its file, and each change of them, which is seen
// before it is saved.

import { $, chip, el, get, picture, post } from './dom.js';

// Of each list: its name in the file, its title, what it means, and how its rows begin.
const LISTS = [
  ['deny', 'Blocked', 'The agent cannot do any of this, even if another rule allows it.', 'The agent cannot'],
  ['ask', 'Asks you first', 'The agent does this only after you say yes.', 'The agent asks you before it can'],
  ['allow', 'Allowed without asking', 'The agent does this without asking you, unless another rule blocks it or asks you first.', 'The agent can'],
];
// The rules of the two files that Cela only reads.
const FROM = { local: 'Local rule', yours: 'Personal rule' };
// Which list is shown, whichever the folder.
let list = 'deny';

const code = (word) => el('code', {}, word);
const and = (words) => words.flatMap((word, place) => (place ? [place === words.length - 1 ? ' and ' : ', ', word] : [word]));
const codes = (words) => and(words.map(code));
const plural = (number, one, more) => `${number} ${number === 1 ? one : more}`;
const typeOf = (state, id) => state.types.find((type) => type.id === id);
const count = (state, id) => state.connections.filter((each) => each.type === id).length;
const isOpen = (set) => set.state === 'open' || set.state === 'part';

// What is not blocked may be what the owner wants. A file with a mistake never is.
export const toLookAt = ({ agent }) => Boolean(agent.why) || agent.repositories.some((each) => each.whys.length);

export function view(page) {
  const { at, state } = page;
  if (at.shows) return change(page);
  if (at.view === 'change') return at.repository ? asking(page) : naming(page);
  const { repositories, why } = state.agent;
  const one = repositories.find((each) => each.folder === at.folder) ?? repositories[0];
  return [
    el('div', {}, el('h1', {}, 'Agent'), el('small', {}, 'What the agent can do without Cela, in each folder where you open it. For Claude Code, and Claude in VS Code')),
    page.message(),
    why && el('div', { class: 'msg b', role: 'status' }, el('p', {}, `${why}. Correct it by hand, in `, code(`${state.folder}/config`), '.')),
    !why && el('div', { class: 'tools' },
      repositories.length > 0 && el('div', { class: 'seg' }, repositories.map((each) => el('button', { 'aria-pressed': String(each === one), title: each.folder, click: () => page.go('agent', { folder: each.folder }) }, each.name))),
      el('button', { class: one ? '' : 'main', click: () => page.go('change') }, 'Add a folder')),
    !why && !one && el('p', { class: 'hint' }, 'Add the folder where you open the agent. Cela will show which commands the agent can still use there to reach your systems without Cela, and you can block them.'),
    one && folder(page, one),
  ];
}

function folder(page, one) {
  const { state } = page;
  const own = one.sets.find((set) => !set.types.length);
  const sets = one.sets.filter((set) => set.types.length);
  const open = sets.filter(isOpen);
  const all = { names: open.flatMap((set) => set.names), types: open.flatMap((set) => set.types) };
  const typed = state.types.flatMap((type) => sets.filter((set) => set.types.includes(type.id)).map((set) => ({ type, set })));
  const head = (...names) => el('div', { class: 'ag h' }, names.map((name) => el('span', {}, name)));
  return [
    one.whys.map((why) => el('div', { class: 'msg b', role: 'status' }, el('b', {}, `${why}.`), 'Cela does not know what this file blocks or allows. Correct it by hand.')),
    el('section', { class: 'pan' },
      el('h2', {}, 'Commands that Cela replaces', el('small', {},
        one.changes && open.length > 1 ? el('button', { class: 'main', click: () => ask(page, one, { list: 'deny', programs: open.flatMap((set) => set.programs) }, all) }, 'Block all')
          : sets.length > 0 && sets.every((set) => set.state === 'blocked') && chip('OK', 'ok', 'All blocked'))),
      typed.length > 0
        ? [el('p', { class: 'say' }, 'The agent now reaches these systems through Cela, so it does not need these commands any more. If a command is not blocked, the agent can still run it in its terminal. What the agent does there is not controlled by Cela and is not in Activity.'),
          head('Your connections', 'Command that Cela replaces', 'Can the agent still run it?', ''),
          typed.map(({ type, set }) => commands(page, one, set, [picture(type.id), el('span', {}, el('b', {}, type.name), el('small', {}, plural(count(state, type.id), 'connection', 'connections')))], shared(state, type, set)))]
        : el('p', { class: 'say' }, 'You have no connection that replaces a command yet.')),
    el('section', { class: 'pan' }, el('h2', {}, 'Cela commands that only you should run'),
      el('p', { class: 'say' }, 'They open this page, save passwords or change the version of Cela. The agent only needs ', codes(['cela list', 'cela ask']), '.'),
      head('', 'Command', 'Can the agent run it?', ''),
      commands(page, one, own, [el('span', { class: 'ic', 'aria-hidden': 'true' }, 'C'), el('b', {}, 'Cela')])),
    settings(page, one),
    el('div', { class: 'note' }, el('b', {}, 'What a block does not stop'),
      el('p', {}, 'The agent can still run a blocked program if it uses its full path, such as ', code('C:\\Windows\\System32\\OpenSSH\\ssh.exe'), ', or if a script runs it. In Git Bash it can also write the name in capitals or, for a rule that you added yourself, with its ending, such as ', code('git.exe'), '. A rule about files may not stop a script that opens them. For full protection, give each connection a user that can only read.'),
      el('p', {}, 'If another setting in the file has a wrong value, Claude Code may ignore the whole file, with its blocks. It says so when it opens. Cela does not check those settings.')),
    el('div', {}, el('button', { class: 'link', click: () => page.act(async () => {
      await post('repository', { folder: one.folder, forget: true });
      await page.read();
      page.go('agent', {}, { text: `Cela does not show ${one.name} any more. Its file did not change.` });
    }) }, 'Stop showing this folder'), ' ', el('small', {}, 'Its file does not change.')),
  ];
}

// Which other connections the same commands are of.
function shared(state, type, set) {
  const others = set.types.filter((id) => id !== type.id).map((id) => typeOf(state, id).name);
  return others.length > 0 && el('small', {}, and(others), others.length > 1 ? ' use ' : ' uses ', set.names.length > 1 ? 'them' : 'it', ` too, so one block covers ${others.length > 1 ? 'all' : 'both'}`);
}

function commands(page, one, set, whose, more = false) {
  const states = {
    blocked: () => [chip('OK', 'ok', 'No, blocked'), !set.rules.length && el('small', {}, 'By a wider rule, or by one in another file. Look for it in the list below')],
    open: () => chip('bad', 'bad', 'Yes'),
    part: () => [chip('warn', 'bad', 'Partly'), el('small', {}, left(set))],
    unknown: () => [chip('off', 'off', 'Not known'), el('small', {}, 'A file cannot be read')],
  };
  const block = set.state !== 'blocked';
  return el('div', { class: `ag ${isOpen(set) ? 'look' : ''}` },
    el('span', { class: 'whose' }, whose),
    el('span', {}, codes(set.names), more),
    el('span', {}, states[set.state]()),
    one.changes && block ? el('button', { class: 'main', click: () => ask(page, one, { list: 'deny', programs: set.programs }, set) }, 'Block')
      : one.changes && set.rules.length ? el('button', { click: () => ask(page, one, { list: 'deny', rules: set.rules }, set) }, 'Unblock') : el('span'));
}

// What is still open of some commands, in words: a program has another name with its
// ending, such as `az.cmd`, which only Git Bash takes for another one.
function left(set) {
  const open = new Map();
  for (const rule of set.missing) {
    const [, shell, text] = /^(\w+)\((.*) \*\)$/.exec(rule);
    open.set(text, [...(open.get(text) ?? []), shell === 'Bash' ? 'Git Bash' : shell]);
  }
  const files = [...new Set([...open.keys()].map((text) => text.split(' ')[0]))];
  if (files.every((name) => name.includes('.'))) {
    if (files.length === 1 && set.names.length === 1) return [code(set.names[0]), ' is blocked, but its other name ', code(files[0]), ' is not'];
    return [files.length === 1 ? 'The other name ' : 'The other names ', codes(files), files.length === 1 ? ' is not blocked' : ' are not blocked'];
  }
  const words = [...open].map(([text, shells]) => el('span', {}, code(text), shells.length === 1 && !text.split(' ')[0].includes('.') && ` in ${shells[0]}`));
  return ['Not blocked yet: ', and(words.length > 3 ? [...words.slice(0, 2), `${words.length - 2} more`] : words)];
}

// The whole file of the permissions, each rule in words or as it is on the disk.
function settings(page, one) {
  const { at } = page;
  const [, , means, begins] = LISTS.find(([name]) => name === list);
  const whole = at.whole !== undefined;
  const shows = (text) => { at.whole = text; page.draw(); };
  const modes = Object.fromEntries(one.modes.map(({ mode, of }) => [of, mode]));
  const also = [
    one.folders > 0 && [plural(one.folders, 'extra folder', 'extra folders'), ' where the agent can work'],
    one.variables.length > 0 && [one.variables.length === 1 ? 'the variable ' : 'the variables ', codes(one.variables)],
    one.hooks.length > 0 && ['hooks on ', codes(one.hooks)],
    modes.repository && ['the mode ', code(modes.repository)],
  ].filter(Boolean).map((each) => el('span', {}, each));
  // A file that Cela only reads: where it is, if a rule here or the mode comes from it.
  const other = (of, whose, where) => [
    LISTS.some(([name]) => one.rules[name].some((row) => row.of === of)) && el('p', { class: 'say' }, `A ${whose} rule is not in this file. It is in `, code(one.others[of]), `, ${where}. Cela shows it but does not change it.`),
    modes[of] && el('p', { class: 'say' }, 'The mode ', code(modes[of]), ' is set in ', code(one.others[of]), `, ${where}.`)];
  return el('section', { class: 'pan' },
    el('h2', {}, el('span', {}, 'All the rules in ', code('settings.json')), one.there && el('span', { class: 'seg' },
      el('button', { 'aria-pressed': String(!whole), click: () => shows(undefined) }, 'List'),
      // Only when it is asked for: a value in it may be a secret.
      el('button', { 'aria-pressed': String(whole), click: () => page.act(async () => shows((await get(`settings?${new URLSearchParams({ folder: one.folder })}`)).text)) }, 'Original file'))),
    el('p', { class: 'say' }, one.changes ? 'The agent follows the rules in this file: ' : 'Cela cannot read the rules in this file: ', code(one.file), '. ',
      one.changes && (one.there ? 'When you block a command above, the rule is saved here.' : 'It does not exist yet. Cela creates it when you save the first rule.')),
    whole ? el('pre', { class: 'whole' }, at.whole) : [
      el('div', { class: 'tools' },
        el('div', { class: 'tabs' }, LISTS.map(([name, title]) => el('button', { 'aria-pressed': String(list === name), click: () => { list = name; page.draw(); } }, `${title} ${one.rules[name].length}`))),
        el('input', { type: 'search', id: 'rule', 'aria-label': 'Find a rule', placeholder: 'Find a rule', value: page.search(), input: (event) => { page.find(event.target.value); $('rules').replaceWith(rules(page, one)); } }),
        one.changes && el('button', { click: () => page.go('change', { repository: one, list }) }, 'Add a rule')),
      el('p', { class: 'say' }, means),
      el('div', { class: 'ag rule h' }, el('span', {}, begins), el('span', {}, 'As written in the file, in its list ', code(list)), el('span')),
      rules(page, one)],
    other('yours', 'personal', 'which applies in every folder'),
    other('local', 'local', 'which is only for you in this folder'),
    also.length > 0 && el('p', { class: 'say' }, 'This file also has ', and(also), '. To change them, edit the file.'));
}

function rules(page, one) {
  const words = page.search().toLowerCase().split(/\s+/);
  const name = list;
  const there = one.rules[name].filter((row) => words.every((word) => [row.text, ...row.written].join(' ').toLowerCase().includes(word)));
  return el('div', { id: 'rules' }, there.map((row) => el('div', { class: 'ag rule' },
    el('span', {}, says(row, name)), el('span', { class: 'as' }, row.written.map(code)),
    row.of !== 'repository' ? el('small', {}, FROM[row.of])
      : one.changes ? el('button', { click: () => ask(page, one, { list: name, rules: row.rules }, { does: () => says(row, name) }) }, name === 'deny' ? 'Unblock' : 'Remove') : el('span'))),
  there.length === 0 && el('div', { class: 'ag rule' }, el('small', {}, one.rules[list].length ? 'No rule has that.' : one.changes ? 'No rule yet.' : 'Not known.')));
}

// What a rule is of, in words, only for the forms whose meaning is sure: words that say
// more or less than the rule would be worse than none.
function says(row, name) {
  if (row.text.endsWith('…')) return 'A long rule: only its beginning is shown';
  const unsure = 'See the rule as it is written';
  if (row.in.length) {
    const shell = row.in.length === 1 && ` in ${row.in[0]}`;
    const begins = row.text.endsWith(' *') ? row.text.slice(0, -2) : null;
    if (row.text === '*') return ['Run any command', shell];
    // Such as `run_in_background:true`: it is of how a command is run, and not of its text.
    if (/^\w+:/.test(row.text)) return unsure;
    if (begins && !begins.includes('*')) return ['Run commands that start with ', code(begins), shell];
    return [row.text.includes('*') ? 'Run commands like ' : 'Run exactly ', code(row.text.replaceAll('*', '…')), shell];
  }
  const [, tool, of] = /^([\w-]+)(?:\((.*)\))?$/.exec(row.text) ?? [];
  if (!tool) return unsure;
  if ((of === undefined || of === '*') && (tool === 'Bash' || tool === 'PowerShell')) return [`Run any command in ${tool === 'Bash' ? 'Git Bash' : tool}`];
  if (of !== undefined && of !== '*' && ['Write', 'NotebookEdit', 'Glob', 'Grep'].includes(tool)) return ['Nothing: Claude Code does not follow a rule of files with ', code(tool), ', only with ', codes(['Read', 'Edit'])];
  // An exception to other rules, so what it does is the opposite.
  if (of?.startsWith('!')) return unsure;
  const does = { Read: 'Read', Edit: 'Change' }[tool];
  if (!does) return ['Use the tool ', code(row.text)];
  return of === undefined ? [`${does} any file`] : files(row, name === 'deny' && tool === 'Read' ? 'Read or change' : does, of);
}

// The files of a rule. What goes with no `~` nor `/` before it is at any depth in some
// lists and not in others, and one `/` is from the folder of the file that says it.
function files(row, does, of) {
  const written = [`${does} the files `, code(of)];
  const found = /^(?:(.*)\/)?\*\*(?:\/([^/]+))?$/.exec(of);
  if (!found) return written;
  const [, folder, name] = found;
  const what = name ? [`${does} any file or folder named `, code(name)] : [`${does} anything`];
  if (folder === undefined) return [what, name ? ', in this folder or in one inside it' : ' inside this folder'];
  if (folder.includes('*')) return written;
  if (folder.startsWith('~')) return [what, ' inside ', code(folder)];
  if (/^\/\/./.test(folder)) return [what, ' inside ', code(folder.slice(1))];
  return /^\/[^/]/.test(folder) && row.of !== 'yours' ? [what, ' inside ', code(folder.slice(1)), ', in this folder'] : written;
}

// Asks what a change would be, and shows it before it is saved.
const ask = (page, one, wants, of = {}) => page.act(async () => {
  const wanted = { repository: one.folder, ...wants };
  const shows = await post('permissions', wanted);
  page.go('change', { repository: one, wanted, shows, of });
});

// The title of a change and what it means, by its list and by what it is of.
function meaning({ state, at: { repository: one, wanted, of } }) {
  // Made again in each place: an element is only in one.
  const it = () => (wanted.command ? code(wanted.command.trim()) : of.names ? codes(of.names) : 'a rule');
  const many = of.names?.length > 1;
  const does = () => (of.does ? of.does() : ['Run ', codes(of.names)]);
  // Words that are not sure come as plain text.
  const again = (text) => (typeof does() === 'string' ? el('p', {}, 'This rule will be removed. Cela does not describe what it does: see it below as it is written.') : [el('p', {}, text), el('p', {}, does())]);
  if (wanted.rules) {
    return {
      deny: [['Unblock ', it(), ' in ', one.name], again('The agent will be able to do this again, unless another rule blocks it:')],
      ask: [['Stop asking me in ', one.name], again('The agent will not ask you before it does this any more, unless another rule says so:')],
      allow: [['Stop allowing in ', one.name], again('The agent will not do this without asking you any more, unless another rule or the mode of the agent allows it:')],
    }[wanted.list];
  }
  if (wanted.programs) {
    const types = (of.types ?? []).map((id) => typeOf(state, id).name);
    return [['Block ', it(), ' in ', one.name], [
      el('p', {}, 'The agent will not be able to run ', it(), ' in its terminal. ', types.length ? ['It can still use your ', and(types), ' connections through Cela.'] : ['It can still use ', codes(['cela list', 'cela ask']), '.'], ` You can still use ${many ? 'them' : 'it'} in your own terminal.`),
      types.length > 0 && el('p', {}, `Cela only does what each connection allows. Anything else that the agent did with ${many ? 'these commands' : 'this command'} will stop working.`)]];
  }
  return {
    deny: [['Block ', it(), ' in ', one.name], el('p', {}, 'The agent will not be able to run commands that start with ', it(), '.')],
    ask: [['Ask me before ', it(), ' in ', one.name], el('p', {}, 'The agent will ask you before it runs a command that starts with ', it(), ', unless another rule blocks it.')],
    allow: [['Allow ', it(), ' in ', one.name, ' without asking'], el('p', {}, 'The agent will run any command that starts with ', it(), ' without asking you, whatever comes after it, unless another rule blocks it or asks you first.')],
  }[wanted.list];
}

function change(page) {
  const { at: { repository: one, wanted, shows, of } } = page;
  const adds = shows.added.length > 0;
  const loosens = !adds && wanted.list !== 'allow';
  const [title, means] = meaning(page);
  const line = (rule, sign = ' ', last = false) => `${sign}     ${JSON.stringify(rule)}${last ? '' : ','}\n`;
  const save = () => page.act(async () => {
    await post('permissions', { ...wanted, mark: shows.mark, save: true });
    await page.read();
    page.go('agent', { folder: one.folder }, { text: `Saved in ${one.name}. The agent follows it from its next command, even if it is already open.` });
  });
  return [
    el('div', {}, el('h1', {}, title), el('p', {}, 'Nothing is saved until you press Save.')),
    page.message(),
    el('div', { class: `msg ${adds && wanted.list !== 'allow' ? '' : 'w'}` }, means),
    loosens && el('div', { class: 'msg' }, el('p', {}, el('b', {}, 'Will the agent ask you before it does this? '),
      shows.allows.length ? 'Not if one of these rules includes it. They are all the rules that allow something without asking:' : 'No rule allows anything without asking here, so it depends on the mode of the agent.'),
    el('div', {}, shows.allows.map((rule) => el('div', {}, code(rule.text), ' ', el('small', {}, FROM[rule.of] ?? '')))),
    shows.allows.length > 0 && el('p', {}, 'If none of them includes it, it depends on the mode of the agent.')),
    shows.removed.some((rule) => /^Read\b/.test(rule)) && el('div', { class: 'msg w' }, el('p', {}, 'Without a rule that blocks it or asks you first, the agent reads any file inside this folder without asking you.')),
    loosens && one.whys.map((why) => el('div', { class: 'msg b' }, el('p', {}, `${why}. Cela does not know what that file allows.`))),
    el('section', { class: 'pan file' }, el('h2', {}, adds ? 'Lines that will be added to settings.json' : 'Lines that will be removed from settings.json', el('small', {}, `In the list "${wanted.list}" (${LISTS.find(([name]) => name === wanted.list)[1]}). The rest of the file does not change`)),
      el('pre', {}, el('span', { class: 'cm' }, shows.before.map((rule) => line(rule))),
        el('span', { class: 'in' }, shows.added.map((rule, place) => line(rule, '+', place === shows.added.length - 1))),
        el('span', { class: 'out' }, shows.removed.map((rule) => line(rule, '−'))))),
    [...shows.added, ...shows.removed].some((rule) => /^Bash\(\S+\.(exe|cmd) /.test(rule)) && el('small', {}, 'A name that ends in .exe or .cmd is the same program. Git Bash needs a separate rule for it; PowerShell does not.'),
    el('div', { class: 'tools' },
      el('button', { click: () => page.go('agent', { folder: one.folder }) }, 'Cancel'), el('button', { class: 'main', click: save }, 'Save'),
      el('small', {}, 'If other people use this repository, they also get this change after you commit and push it.')),
  ];
}

// A box to write in, with what is done with it.
function box(page, title, note, holds, name, done) {
  const fields = el('div', { class: 'form' }, holds,
    el('div', { class: 'acts' }, el('button', { click: () => page.go('agent', { folder: page.at.repository?.folder }) }, 'Cancel'), el('button', { class: 'main', click: () => done(fields) }, name)));
  fields.addEventListener('keydown', (event) => { if (event.key === 'Enter' && event.target.tagName === 'INPUT') done(fields); });
  return [el('div', {}, el('h1', {}, title), el('p', {}, note)), page.message(), fields];
}

const naming = (page) => box(page, 'Add a folder', 'Cela will show what the agent can do there. Adding it changes nothing in the folder.',
  el('label', {}, 'Folder', el('input', { type: 'text', name: 'folder', placeholder: 'C:\\repos\\etl', autocomplete: 'off', spellcheck: 'false' }), el('small', {}, 'The full path. Add only the folder where you open the agent. Its rules also apply when the agent works in other folders from there.')),
  'Add', (fields) => page.act(async () => {
    const { value } = fields.querySelector('[name=folder]');
    await post('repository', { folder: value });
    await page.read();
    page.go('agent', { folder: page.now().agent.repositories.at(-1)?.folder });
  }));

const asking = (page) => box(page, `Add a rule in ${page.at.repository.name}`, 'You will see the change before it is saved.', [
  el('label', {}, 'Command', el('input', { type: 'text', name: 'command', placeholder: 'git push', autocomplete: 'off', spellcheck: 'false' }), el('small', {}, 'The first words of the command. For example, ', code('git push'), ' also includes ', code('git push origin main'), '.')),
  el('label', {}, 'When the agent wants to run it', el('select', { name: 'list' }, [['deny', 'Block it'], ['ask', 'Ask me first'], ['allow', 'Allow it without asking me']].map(([name, title]) => el('option', { value: name, selected: name === page.at.list }, title)))),
], 'Next', (fields) => {
  const value = (name) => fields.querySelector(`[name=${name}]`).value;
  return ask(page, page.at.repository, { list: value('list'), command: value('command') });
});

// After the first connection of a type: the commands that it replaces, to block them.
export function offer(page, type) {
  const open = page.state.agent.repositories.filter((each) => each.changes).flatMap((one) =>
    one.sets.filter((set) => set.types.includes(type.id) && set.state !== 'blocked').map((set) => ({ one, set })));
  if (!open.length) return null;
  const { names } = open[0].set;
  const them = names.length > 1 ? ['these commands', 'them'] : ['this command', 'it'];
  return el('div', { class: 'msg w', role: 'status' },
    el('p', {}, el('b', {}, 'Block ', codes(names), ' for the agent?'), ` This is your first ${type.name} connection. The agent can now use Cela for that, so it does not need ${them[0]} any more. It may still be able to run ${them[1]} in `, and(open.map(({ one }) => el('b', {}, one.name))), '.'),
    el('div', { class: 'tools' },
      open.map(({ one, set }) => el('button', { class: 'main', click: () => ask(page, one, { list: 'deny', programs: set.programs }, set) }, `Block in ${one.name}`)),
      el('button', { class: 'link', click: () => { page.at.added = false; page.draw(); } }, 'Not now')));
}
