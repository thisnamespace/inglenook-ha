// Just enough of a browser to run the family screen's own two files. Only the tests use it.
import { readFileSync } from "node:fs";

const FOLDER = new URL("../custom_components/inglenook/screen/", import.meta.url);
export const clock = { now: Date.parse("2027-01-12T10:00:00Z") };
export const sockets = [];
export const jobs = [];

class Node {
  constructor(tag = "") {
    Object.assign(this, { tag, children: [], parentNode: null, attributes: {}, style: {}, handlers: {}, inert: false });
    this.classList = {
      add: (name) => this.setAttribute("class", [...new Set([...this.classes, name])].join(" ")),
      remove: (name) => this.setAttribute("class", this.classes.filter((each) => each !== name).join(" ")),
      toggle: (name, on) => this.classList[on ? "add" : "remove"](name),
    };
  }
  get classes() { return (this.attributes.class ?? "").split(" ").filter(Boolean); }
  set className(name) { this.attributes.class = name; }
  setAttribute(name, value) { this.attributes[name] = String(value); }
  getAttribute(name) { return this.attributes[name] ?? null; }
  removeAttribute(name) { delete this.attributes[name]; }
  hasAttribute(name) { return name in this.attributes; }
  addEventListener(name, does) { (this.handlers[name] ??= []).push(does); }
  removeEventListener(name, does) { this.handlers[name] = (this.handlers[name] ?? []).filter((each) => each !== does); }
  attachShadow() { return (this.shadowRoot = new Node("shadow")); }
  append(...more) { for (const each of more) { const node = each instanceof Node ? each : Object.assign(new Node("#text"), { words: String(each) }); node.remove(); node.parentNode = this; this.children.push(node); } }
  insertBefore(node) { this.append(node); }
  replaceChildren(...more) { for (const each of [...this.children]) each.remove(); this.append(...more); }
  replaceWith(other) { const all = this.parentNode.children; all[all.indexOf(this)] = other; other.parentNode = this.parentNode; this.parentNode = null; }
  remove() { if (this.parentNode) this.parentNode.children = this.parentNode.children.filter((each) => each !== this); this.parentNode = null; }
  focus() { focused = this; }
  scrollIntoView() {}
  get textContent() { return this.words ?? this.children.map((each) => each.textContent).join(" "); }
  set textContent(words) { this.children = []; this.append(words); }
  *all() { for (const each of this.children) { yield each; yield* each.all(); } }
  is(wanted) {
    return wanted.split(",").some((one) => {
      const [each, ...outside] = one.trim().split(" ").reverse();
      for (let around = this.parentNode; outside.length; around = around.parentNode) {
        if (!around?.is) return false;
        if (around.is(outside[0])) outside.shift();
      }
      const parts = each.trim().replace(/:not\(([^)]*)\)/g, (_, no) => (this.is(no) ? "NEVER" : ""));
      const [, tag, rest] = /^([a-z0-9-]*)(.*)$/.exec(parts);
      if (tag && tag !== this.tag) return false;
      return [...rest.matchAll(/\.([\w-]+)|\[([\w-]+)(?:="?([^"\]]*)"?)?\]|(NEVER)/g)].every(([, name, key, value, never]) =>
        never ? false : name ? this.classes.includes(name) : value === undefined ? this.hasAttribute(key) : this.attributes[key] === value);
    });
  }
  querySelectorAll(wanted) {
    if (wanted.includes(">")) {
      const [outer, inner] = wanted.split(">").map((each) => each.trim());
      return this.querySelectorAll(outer).flatMap((each) => each.children.filter((child) => child.is(inner)));
    }
    return [...this.all()].filter((each) => each.is(wanted));
  }
  querySelector(wanted) { return this.querySelectorAll(wanted)[0] ?? null; }
  closest(wanted) { return this.is(wanted) ? this : this.parentNode?.closest?.(wanted) ?? null; }
  press(name = "click", more = {}) {
    let stopped = false;
    const event = { target: this, stopPropagation: () => (stopped = true), ...more };
    for (let node = this, up; node && !stopped; node = up) {
      up = node.parentNode; // where it was, even if this draws everything again
      for (const does of node.handlers?.[name] ?? []) does(event);
    }
  }
}
let focused = null;
export const whatHasFocus = () => focused;

class Socket {
  static OPEN = 1;
  constructor(address) { Object.assign(this, { address, sent: [], open: false }); sockets.push(this); }
  send(words) { this.sent.push(JSON.parse(words)); }
  opens() { this.open = true; this.onopen(); }
  says(message) { this.onmessage({ data: JSON.stringify(message) }); }
  drops(code = 1006) { this.open = false; this.onclose({ code }); }
  close() {}
}

export function browser({ key = "a-key" } = {}) {
  const kept = {};
  const known = new Map();
  const body = new Node("body");
  const document = Object.assign(new Node("document"), {
    body, fonts: Object.assign(new Set(), {}), visibilityState: "visible",
    createElement: (tag) => (known.has(tag) ? Object.assign(new (known.get(tag))(), { tag }) : new Node(tag)), createElementNS: (_, tag) => new Node(tag),
    querySelector: (wanted) => body.querySelector(wanted),
  });
  const every = [];
  Object.assign(globalThis, {
    document, HTMLElement: Node, WebSocket: Socket, FontFace: class { constructor(family) { this.family = family; } load() { return Promise.resolve(); } },
    location: { hash: key ? `#${key}` : "", origin: "http://home.test", protocol: "http:", host: "home.test", reloads: 0, reload() { this.reloads += 1; }, assign() {} },
    sessionStorage: { getItem: (name) => kept[name] ?? null, setItem: (name, value) => (kept[name] = value) }, localStorage: { getItem: () => null, setItem() {}, removeItem() {} },
    customElements: { get: (name) => known.get(name), define: (name, made) => known.set(name, made) }, CSS: { escape: (text) => text }, window: globalThis, addEventListener() {}, removeEventListener() {},
    setInterval: (does, ms) => every.push({ does, ms, due: clock.now + ms }), clearInterval: (id) => { if (every[id - 1]) every[id - 1].does = null; },
    setTimeout: (does, ms = 0) => every.push({ does, due: clock.now + ms }), clearTimeout: (id) => { if (every[id - 1]) every[id - 1].does = null; },
  });
  Date.now = () => clock.now;
  URL.createObjectURL = () => `blob:${(jobs.push("picture"), jobs.length)}`;
  URL.revokeObjectURL = () => {};
  /** Let time go by, a second at a time. */
  const wait = async (seconds) => {
    for (const end = clock.now + seconds * 1000; clock.now < end; ) {
      clock.now += 250;
      for (const job of every) {
        if (!job.does || job.due > clock.now) continue;
        const { does } = job;
        if (job.ms) job.due += job.ms;
        else job.does = null;
        does();
      }
      for (let turn = 0; turn < 8; turn += 1) await Promise.resolve();
    }
  };
  return { body, document, wait, define: (name, made) => known.set(name, made) };
}

/** The file as it is, as a module that can be loaded afresh for each test. */
export async function load(file, age, swap = (text) => text) {
  const text = swap(readFileSync(new URL(file, FOLDER), "utf8")).replaceAll("import.meta.url", JSON.stringify(`http://home.test/${file}?${age}`));
  return import(`data:text/javascript,${encodeURIComponent(`${text}\n// ${Math.random()}`)}`);
}

export const BOARD = {
  days: ["2027-01-12", "2027-01-13"].map((date) => ({ date, meals: [], events: [] })), everyone: ["Ella", "Pip", "Sam"], unread: false, has_meals: false, chores: [], shopping: [], pins: null, rest_after: 120,
};
