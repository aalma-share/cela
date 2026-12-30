// The charts of the activity: what was asked, how it ended, why not and how long it took.
// Each is made of plain elements. The browser takes no style written in an attribute, so
// what a bar measures is given to it once it is made.

import { el, picture } from './dom.js';

const ENDINGS = [['done', 'Done'], ['refused', 'Refused'], ['failed', 'Failed']];
const EACH = { hour: 'hour', day: 'day', week: 'week', month: 'month' };
// How many names go under the columns, at the most.
const NAMES = 8;
// Whether the owner opened the numbers: they stay so when a request comes.
let opened = false;

const sized = (made, name, value) => {
  made.style[name] = value;
  return made;
};
const share = (n, all) => (all ? (100 * n) / all : 0);
const percent = (n, all) => {
  const of = share(n, all);
  // One of a thousand is not none.
  return n && of < 1 ? '<1%' : `${Math.round(of)}%`;
};
const seconds = (n) => {
  if (n === null) return '–';
  if (n >= 120) return `${(n / 60).toFixed(1).replace('.0', '')} min`;
  return `${n.toFixed(n < 10 ? 1 : 0).replace('.0', '')} s`;
};
const count = (n) => n.toLocaleString('en');
const card = (title, note, ...holds) => el('section', { class: 'card' }, el('h2', {}, title), note && el('small', {}, note), holds);
const legend = () => el('div', { class: 'legend' }, ENDINGS.map(([name, text]) => el('span', {}, el('i', { class: name }), text)));

// Draws them all. `how` names a type, and shows the list of what a bar counts.
export function charts(given, how) {
  if (!given.total) return el('p', { class: 'off' }, 'The agent asked nothing in these days, or the filters keep none of it.');
  return [
    figures(given, how.days),
    card(`Requests per ${EACH[given.each]}`, '', legend(), columns(given)),
    el('div', { class: 'pair' },
      reasons('Why it was refused', 'What Cela did not let through', given.reasons.refused, how),
      reasons('Why it failed', 'It was let through and did not end well', given.reasons.failed, how)),
    el('div', { class: 'pair' },
      bars('By type of connection', given.by_type, (bar) => [bar.name === 'none' ? null : bar.name, how.nameOf(bar.name)], (bar) => how.only({ type: bar.name })),
      bars('By connection', given.by_connection, (bar) => [bar.type, bar.name ?? how.nameOf('none')], (bar) => how.only(bar.name ? { connection: bar.name } : { type: 'none' }))),
    times(given.by_connection.filter((bar) => bar.slowest !== null), how),
  ];
}

// The figures at the top, each against the same days of before

function figures({ now, before }, days) {
  const then = days === '1' ? 'yesterday by this time' : `in the ${days} days before`;
  const figure = (name, value, was) => el('div', {}, el('small', {}, name), el('b', {}, value), el('small', {}, before ? `${was} ${then}` : 'Nothing before to compare'));
  return el('div', { class: 'figures' },
    figure('Requests', count(now.all), before && count(before.all)),
    ...['refused', 'failed'].map((name) => figure(name === 'refused' ? 'Refused' : 'Failed', percent(now[name], now.all), before && percent(before[name], before.all))),
    figure('Typical time', seconds(now.typical), before && seconds(before.typical)));
}

// The columns

const month = (at) => at.toLocaleDateString('en', { month: 'short' });
// A day with no hour would be taken for one of another time zone.
const moment = (at) => new Date(at.includes('T') ? at : `${at}T00:00`);
const short = (each, at) => ({
  hour: `${at.getHours()}:00`, day: `${month(at)} ${at.getDate()}`, week: `${month(at)} ${at.getDate()}`, month: `${month(at)} ${at.getFullYear()}`,
}[each]);
const long = (each, at) => ({
  hour: `From ${at.getHours()}:00 to ${at.getHours() + 1}:00`, week: `Week of ${short('day', at)}`, month: short('month', at),
  day: at.toLocaleDateString('en', { weekday: 'long', month: 'short', day: 'numeric' }),
}[each]);

// The next round number, which halves into another one.
function top(most) {
  const size = 10 ** Math.floor(Math.log10(most));
  return Math.max(2, [1, 2, 4, 6, 8, 10].map((n) => n * size).find((n) => n >= most));
}

function columns({ each, columns: there }) {
  const all = (column) => ENDINGS.reduce((sum, [name]) => sum + (column[name] ?? 0), 0);
  const high = top(Math.max(...there.map(all)));
  const step = Math.ceil(there.length / NAMES);
  const said = (column) => ENDINGS.map(([name, text]) => [name, text, column[name] ?? 0]);
  return [
    el('div', { class: 'plot', role: 'img', 'aria-label': `Requests per ${EACH[each]}, by how they ended. The table below has the numbers.` },
      el('div', { class: 'scale' }, [high, high / 2, 0].map((n) => el('span', {}, count(n)))),
      el('div', { class: 'cols' }, there.map((column, at) => el('div', { class: `col ${at >= there.length / 2 ? 'late' : ''}` },
        el('div', { class: 'stack' }, [...said(column)].reverse().map(([name, , n]) => n > 0 && sized(el('i', { class: name }), 'height', `${share(n, high)}%`))),
        el('span', { class: 'at' }, at % step === 0 && short(each, moment(column.at))),
        el('div', { class: 'tip' }, el('small', {}, long(each, moment(column.at))), el('b', {}, `${count(all(column))} ${all(column) === 1 ? 'request' : 'requests'}`),
          said(column).map(([name, text, n]) => n > 0 && el('span', {}, el('i', { class: name }), el('b', {}, count(n)), ` ${text.toLowerCase()}, ${percent(n, all(column))}`))))))),
    el('details', { open: opened, toggle: (event) => { opened = event.target.open; } }, el('summary', {}, 'The numbers'), el('div', { class: 'res' }, el('table', {},
      el('tr', {}, [EACH[each][0].toUpperCase() + EACH[each].slice(1), 'Requests', ...ENDINGS.map(([, text]) => text)].map((text) => el('th', {}, text))),
      [...there].reverse().map((column) => el('tr', {}, el('td', {}, long(each, moment(column.at))), el('td', {}, count(all(column))), said(column).map(([, , n]) => el('td', {}, count(n)))))))),
  ];
}

// The rows: a name, its bar and its numbers

const row = (kind, act, name, bar, ...numbers) =>
  el(act ? 'button' : 'div', { class: `br ${kind}`, title: act ? 'Show these requests' : null, click: act }, name, el('span', { class: 'track' }, bar), numbers.map((n) => el('span', { class: 'num' }, n)));
const head = (kind, ...names) => el('div', { class: `br h ${kind}` }, names.map((name) => el('span', {}, name)));
const named = (type, name) => el('span', { class: 'cn' }, type && picture(type), el('span', {}, name));

function bars(title, there, nameOf, act) {
  const most = there[0].all;
  return card(title, '', legend(), el('div', { class: 'bars' }, head('ends', '', '', 'Requests', 'Refused', 'Failed'),
    there.map((bar) => row('ends', () => act(bar), named(...nameOf(bar)),
      ENDINGS.map(([name]) => bar[name] > 0 && sized(el('i', { class: name }), 'width', `${share(bar[name], most)}%`)),
      count(bar.all), bar.refused ? percent(bar.refused, bar.all) : '–', bar.failed ? percent(bar.failed, bar.all) : '–'))));
}

function reasons(title, note, { top: there, others }, how) {
  const ending = title.endsWith('refused') ? 'refused' : 'failed';
  const most = Math.max(others, ...there.map((each) => each.all));
  const bar = (n) => sized(el('i', { class: ending }), 'width', `${share(n, most)}%`);
  // A reason begins with how it ended, which the title says already.
  const why = (text) => el('span', { class: 'why' }, text);
  return card(title, note, there.length ? el('div', { class: 'bars' },
    there.map((each) => row('whys', () => how.only({ reason: each.name }), why(each.name.slice(ending.length + 2)), bar(each.all), count(each.all))),
    others > 0 && row('whys', null, why('Any other reason'), bar(others), count(others))) : el('p', { class: 'off' }, 'None in these days.'));
}

function times(there, how) {
  if (!there.length) return null;
  const most = Math.max(...there.map((bar) => bar.slowest));
  const part = (name, n) => sized(el('i', { class: name }), 'width', `${share(n, most)}%`);
  const slow = [...there].sort((a, b) => b.typical - a.typical);
  return card('Time taken by each connection', 'Half of its requests take the typical time or less. Those that were refused ran nothing, so they do not count.',
    el('div', { class: 'legend' }, el('span', {}, el('i', { class: 'typical' }), 'Typical'), el('span', {}, el('i', { class: 'slowest' }), 'Slowest')),
    el('div', { class: 'bars' }, head('took', '', '', 'Typical', 'Slowest'),
      slow.map((bar) => row('took', bar.name && (() => how.only({ connection: bar.name })), named(bar.type, bar.name ?? how.nameOf('none')),
        [part('slowest', bar.slowest), part('typical', bar.typical)], seconds(bar.typical), seconds(bar.slowest)))));
}
