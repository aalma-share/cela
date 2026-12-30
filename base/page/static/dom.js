// Builds what the page shows. Text is only ever given as text: nothing here, nor in the
// other files, turns a text into HTML, and the browser is told to refuse it.

const SVG = 'http://www.w3.org/2000/svg';

// The signs: the same thing always has the same one.
const SIGNS = {
  ask: 'M2.5 8h10.5M9 4l4 4-4 4',
  got: 'M13.5 8H3M7 4 3 8l4 4',
  ok: 'm3 8.5 3.3 3.3L13 5',
  no: 'M8 2a6 6 0 1 1 0 12A6 6 0 0 1 8 2zM3.8 3.8l8.4 8.4',
  chg: 'm3 13 .7-3L11 2.7l2.3 2.3L6 12.3z',
  pc: 'm3 4 4 4-4 4M8.5 12.5H13',
  time: 'M8 2a6 6 0 1 1 0 12A6 6 0 0 1 8 2zM8 5v3.3l2 1.2',
  bad: 'M8 3v6.5M8 12.8v.1',
  off: 'M5 8h6',
  open: 'm6 3.5 4.5 4.5L6 12.5',
  sun: 'M8 5a3 3 0 1 1 0 6 3 3 0 0 1 0-6zM8 1.5v1M8 13.5v1M1.5 8h1M13.5 8h1M3.4 3.4l.7.7M11.9 11.9l.7.7M12.6 3.4l-.7.7M4.1 11.9l-.7.7',
  moon: 'M13 9.5A5.5 5.5 0 0 1 6.5 3 5.5 5.5 0 1 0 13 9.5z',
};

// Makes an element. `given` has its class, its attributes and, by their event's name, the
// functions it calls; what follows is what it holds, and any text stays text.
export function el(tag, given = {}, ...holds) {
  const made = document.createElement(tag);
  for (const [name, value] of Object.entries(given)) {
    if (typeof value === 'function') made.addEventListener(name, value);
    else if (value === true) made.setAttribute(name, '');
    else if (value !== false && value !== null && value !== undefined) made.setAttribute(name, value);
  }
  made.append(...there(holds));
  return made;
}

const there = (holds) => holds.flat(Infinity).filter((each) => each !== null && each !== undefined && each !== false);

// Puts these in an element, in place of all it had.
export const fill = (element, ...holds) => element.replaceChildren(...there(holds));

export const $ = (id) => document.getElementById(id);

export function sign(name, more = '') {
  const svg = document.createElementNS(SVG, 'svg');
  svg.setAttribute('class', `g ${more}`);
  svg.setAttribute('viewBox', '0 0 16 16');
  svg.setAttribute('aria-hidden', 'true');
  const path = document.createElementNS(SVG, 'path');
  path.setAttribute('d', SIGNS[name]);
  svg.append(path);
  return svg;
}

// A state, always the same: a sign, a word and a colour.
export const chip = (colour, name, word) => el('span', { class: `st ${colour}` }, sign(name), word);

export const picture = (type, more = '') =>
  el('span', { class: `ic ${more}`, 'aria-hidden': 'true' }, el('img', { src: `icons/${type}.svg`, alt: '' }));

// One part of a detail: its name and its colour on the left, what it says on the right.
export const part = (colour, name, title, note, ...holds) =>
  el('section', { class: `sec ${colour}` },
    el('div', { class: 'lb' }, sign(name), el('div', {}, el('h3', {}, title), note && el('small', {}, note))),
    el('div', { class: 'bd' }, holds));

export const facts = (pairs) =>
  el('dl', {}, pairs.filter(Boolean).map(([name, value]) => [el('dt', {}, name), el('dd', {}, value)]));

// Asks the page's own server. What fails is said by its message.
export async function get(route) {
  return answered(await fetch(route));
}

export async function post(route, given) {
  return answered(await fetch(route, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(given),
  }));
}

async function answered(response) {
  const value = await response.json();
  if (!response.ok) throw new Error(value.error);
  return value;
}

const two = (n) => String(n).padStart(2, '0');
export const clock = (moment, seconds = true) =>
  `${two(moment.getHours())}:${two(moment.getMinutes())}${seconds ? `:${two(moment.getSeconds())}` : ''}`;

// How long something took, in few letters.
export const seconds = (n) => {
  if (n === null || n === undefined) return '';
  return n >= 60 ? `${(n / 60).toFixed(1).replace('.0', '')}m` : `${n.toFixed(1).replace('.0', '')}s`;
};

export function dayName(moment) {
  const start = (when) => new Date(when).setHours(0, 0, 0, 0);
  const yesterday = new Date();
  yesterday.setDate(yesterday.getDate() - 1);
  if (start(moment) === start(new Date())) return 'Today';
  if (start(moment) === start(yesterday)) return 'Yesterday';
  return moment.toLocaleDateString('en', { weekday: 'long', month: 'short', day: 'numeric' });
}
