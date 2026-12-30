// A guest's page and the grown-ups' half of letting them in, run.
import assert from "node:assert/strict";
import { test } from "node:test";
import { BOARD, browser, clock, load, sockets } from "./page.mjs";

const NOW = "2027-01-12T18:00:00+00:00", END = "2027-01-13T04:00:00+00:00";
const HELLO = { type: "hello", label: "Nana", until: END, now: NOW, ask: "Sam", zone: "Europe/London", minutes: 60, emergency: { number: "999", dial: "999" },
  call: [{ name: "Jo", number: "07700 900123", dial: "07700900123", note: "Next door" }], bedtimes: [{ name: "Pip", time: "19:00", note: "" }], allergies: "Ella: PEANUTS.\n <b>Pip</b>: none" };
const LIVE = { type: "live", lights: [{ room: "Kitchen", things: [{ id: "light.lamp", name: "Lamp", on: true, level: 40 }] }], music: [],
  heating: [{ id: "climate.hall", name: "Hall", on: true, now: 17.4, to: 18, low: 16, high: 21, step: 0.5, until: null, before: null }] };
const DAY = { type: "day", date: "2027-01-12", meals: ["Fish pie"], today: [{ time: "17:00", title: "Swimming", who: ["Ella"] }] };

/** The bits of a browser this page needs that the family screen doesn't. */
async function phone({ hash = "", kept = {} } = {}) {
  clock.now = Date.parse(NOW);
  sockets.length = 0;
  const page = browser({ key: hash });
  const main = document.createElement("main"), told = document.createElement("p");
  document.body.append(main, told);
  const Node = Object.getPrototypeOf(Object.getPrototypeOf(main)) === Object.prototype ? Object.getPrototypeOf(main) : HTMLElement.prototype;
  Node.appendChild = function (each) { this.append(each); return each; };
  Node.removeChild = function (each) { each.remove(); };
  if (!("firstChild" in Node)) Object.defineProperty(Node, "firstChild", { get() { return this.children[0] ?? null; } });
  const listens = {};
  Object.assign(document, { getElementById: (id) => (id === "page" ? main : told), createTextNode: (words) => words, activeElement: null, addEventListener: (name, does) => (listens[name] = does), visibilityState: "visible" });
  Object.assign(globalThis, {
    localStorage: { getItem: (name) => kept[name] ?? null, setItem: (name, value) => (kept[name] = value), removeItem: (name) => delete kept[name] },
    history: { replaceState: (_, __, path) => { location.hash = ""; location.path = path; } },
  });
  location.pathname = "/";
  await load("../guest/guest.js", "1");
  const now = () => sockets.at(-1);
  const keyed = (key) => main.querySelectorAll("[data-key]").find((each) => each.getAttribute("data-key") === key);
  const opens = () => { now().opens(); for (const each of [{ ...HELLO, now: new Date(clock.now).toISOString() }, LIVE, DAY]) now().says(each); };
  return { ...page, main, told, kept, now, keyed, opens, listens, words: () => main.textContent, asked: () => now().sent.slice(1) };
}

test("a code in the address is used, and not left there", async () => {
  const { now, kept, words } = await phone({ hash: "K7QM4XPT" });
  assert.equal(location.hash, "");
  now().opens();
  assert.deepEqual(now().sent, [{ code: "K7QM4XPT" }]);
  now().says({ type: "ticket", ticket: "t" });
  now().says({ type: "waiting", number: "0482", again: false });
  assert.match(words(), /Waiting for a grown.up[^]*04 82/);
  assert.deepEqual(kept, { "guest-ticket": "t" });
});

test("it comes back with its ticket, then with its key", async () => {
  const { now, kept, wait } = await phone({ kept: { "guest-ticket": "t" } });
  now().opens();
  assert.deepEqual(now().sent, [{ ticket: "t" }]);
  now().says({ type: "yes", key: "k" });
  now().drops(1000);
  assert.deepEqual(kept, { "guest-key": "k" });
  await wait(2);
  now().opens();
  assert.deepEqual(now().sent, [{ key: "k" }]);
});

test("with nothing, it asks for a code", async () => {
  const { words, now, main } = await phone();
  assert.match(words(), /Type the code/);
  assert.equal(now(), undefined);
  main.querySelector("input").value = "k7qm 4xpt";
  main.querySelector("form").press("submit", { preventDefault() {} });
  now().opens();
  assert.deepEqual(now().sent, [{ code: "k7qm 4xpt" }]);
  now().drops(4011);
  assert.match(words(), /That code didn’t work/);
});

test("what's on it, with the emergency number first and the allergies as typed", async () => {
  const { opens, words, main } = await phone({ kept: { "guest-key": "k" } });
  opens();
  assert.match(words(), /Hello, Nana[^]*until 04:00 on Wednesday 13 January/);
  assert.deepEqual(main.querySelectorAll("a").map((each) => each.getAttribute("href")), ["tel:999", "tel:07700900123"]);
  assert.equal(main.querySelector(".care").textContent, HELLO.allergies);
  assert.equal(main.querySelector("b").textContent, "999"); // the words in the allergies weren't taken for markup
  assert.doesNotMatch(words(), /Music|Wi-Fi/);
  assert.match(words(), /To change when the heating comes on, ask Sam/);
});

test("a light is asked for, and put right if it didn't work", async () => {
  const { opens, keyed, asked, now, told } = await phone({ kept: { "guest-key": "k" } });
  opens();
  keyed("light.lamp").press();
  assert.deepEqual(asked(), [{ do: "light", id: "light.lamp", on: false, n: 1 }]);
  assert.equal(keyed("light.lamp").getAttribute("aria-checked"), "false");
  now().says({ type: "done", n: 1, done: false });
  now().says(LIVE);
  assert.match(told.textContent, /didn’t work/);
});

test("several presses of the heating are sent once, and never past the limit", async () => {
  const { opens, keyed, asked, wait } = await phone({ kept: { "guest-key": "k" } });
  opens();
  for (let n = 0; n < 9; n += 1) keyed("climate.hallmore").press();
  assert.ok(keyed("climate.hallmore").hasAttribute("disabled"));
  assert.equal(asked().length, 0);
  await wait(1.5);
  assert.deepEqual(asked(), [{ do: "heat", id: "climate.hall", to: 21, n: 1 }]);
});

for (const [why, code] of [["ended or was taken back", 4001], ["isn't known any more", 4003]])
  test(`when it ${why}, everything goes and it says so kindly`, async () => {
    const { opens, now, words, kept, wait } = await phone({ kept: { "guest-key": "k" } });
    opens();
    now().drops(code);
    assert.match(words(), /Thanks for coming[^]*ask Sam/);
    assert.doesNotMatch(words(), /PEANUTS|07700|Swimming/);
    assert.deepEqual(kept, {});
    await wait(120);
    assert.equal(sockets.length, 1);
  });

test("it ends by the home's clock, even with nothing said", async () => {
  const { opens, words, wait } = await phone({ kept: { "guest-key": "k" } });
  opens();
  clock.now = Date.parse(END) - 1000;
  await wait(8);
  assert.match(words(), /Thanks for coming/);
});

/** Time goes by with the home gone, and every try fails as a real one would. */
async function away(it, seconds) {
  if (it.now().open) it.now().drops();
  let tried = sockets.length;
  for (let gone = 0; gone < seconds; gone += 1) {
    await it.wait(1);
    if (sockets.length > tried) { tried = sockets.length; it.now().drops(1006); }
  }
}

test("with the home gone, what matters stays until the visit ends, and the rest goes", async () => {
  const it = await phone({ kept: { "guest-key": "k" } });
  it.opens();
  await away(it, 5);
  assert.match(it.words(), /Can’t reach the home, so this may be out of date[^]*Swimming/);
  assert.ok(it.keyed("light.lamp").hasAttribute("disabled"));
  await away(it, 20 * 60);
  assert.match(it.words(), /may be out of date[^]*PEANUTS[^]*999[^]*07700 900123[^]*Pip/);
  assert.doesNotMatch(it.words(), /Swimming|Fish pie|Lamp|Hall/);
  const tries = sockets.length;
  assert.ok(tries > 20); // it did go on trying
  while (sockets.length === tries) await it.wait(1);
  it.opens();
  assert.match(it.words(), /Hello, Nana[^]*Swimming/);
  assert.doesNotMatch(it.words(), /out of date/);
  // And gone again, to the end
  it.now().drops();
  clock.now = Date.parse(END) - 5000;
  await away(it, 20);
  assert.match(it.words(), /Thanks for coming/);
  assert.doesNotMatch(it.words(), /PEANUTS|07700|Pip/);
  assert.equal(it.main.querySelector("a").getAttribute("href"), "tel:999");
  await away(it, 600);
  assert.equal(it.main.querySelector("a").getAttribute("href"), "tel:999");
});

const matters = /PEANUTS[^]*07700 900123[^]*Pip/;

test("a day away from home at most, however long the visit", async () => {
  const it = await phone({ kept: { "guest-key": "k" } });
  it.now().opens();
  for (const each of [{ ...HELLO, until: "2027-01-19T04:00:00+00:00" }, LIVE, DAY]) it.now().says(each);
  await away(it, 20);
  clock.now += 23 * 3600_000;
  await away(it, 20);
  assert.match(it.words(), matters);
  clock.now += 3600_000;
  await away(it, 20);
  assert.doesNotMatch(it.words(), /PEANUTS|07700|Pip/);
  assert.match(it.words(), /Can’t reach the house/);
  assert.equal(it.main.querySelector("a").getAttribute("href"), "tel:999");
  const tries = sockets.length;
  await away(it, 40);
  assert.ok(sockets.length > tries); // still trying
});

test("a phone the router has moved keeps what matters while it waits", async () => {
  const it = await phone({ kept: { "guest-key": "k" } });
  it.opens();
  it.now().drops();
  await it.wait(2);
  it.now().opens();
  it.now().says({ type: "ticket", ticket: "t" });
  it.now().says({ type: "waiting", number: "1234", again: true });
  assert.match(it.words(), /needs to say yes again[^]*12 34/);
  assert.match(it.words(), matters);
  assert.ok(it.keyed("light.lamp").hasAttribute("disabled"));
  await it.wait(10 * 60);
  it.now().drops(4011); // nobody answered
  assert.match(it.words(), /nobody has said yes[^]*Sam/);
  assert.match(it.words(), matters);
  assert.equal(it.main.querySelector("input[type=text]"), null); // not a box for a code
  assert.deepEqual(it.kept, { "guest-key": "k" });
  const before = sockets.length;
  it.keyed("again").press();
  assert.equal(sockets.length, before + 1);
  it.now().opens();
  assert.deepEqual(it.now().sent, [{ key: "k" }]);
  it.now().drops(4010); // or they said no
  assert.match(it.words(), matters);
  clock.now = Date.parse(END);
  await it.wait(6);
  assert.match(it.words(), /Thanks for coming/);
});

test("and offers to try again if the page was loaded afresh", async () => {
  const { now, words, main } = await phone({ kept: { "guest-key": "k" } });
  now().opens();
  now().says({ type: "ticket", ticket: "t" });
  now().says({ type: "waiting", number: "1234", again: true });
  now().drops(4011);
  assert.match(words(), /needs a yes[^]*Try again/);
  assert.equal(main.querySelector("form"), null);
});

test("a new code typed wrong by somebody whose last visit is over", async () => {
  const { now, words, main, kept } = await phone({ hash: "BADCODE2", kept: { "guest-key": "old" } });
  now().opens();
  now().drops(4011);
  now().opens();
  now().drops(4003);
  assert.match(words(), /That code didn’t work/);
  assert.ok(main.querySelector("form"));
  assert.deepEqual(kept, {});
});

test("the emergency number outlasts everything", async () => {
  for (const code of [4001, 4003, 4010, 4013, 4008]) {
    const it = await phone({ kept: { "guest-key": "k" } });
    it.opens();
    it.now().drops(code);
    if (code === 4010) assert.match(it.words(), matters); // it only needs another yes
    else assert.doesNotMatch(it.words(), /PEANUTS|07700/);
    assert.equal(it.main.querySelector("a").getAttribute("href"), "tel:999", String(code));
  }
});

test("no number, and nothing written about allergies, are both said", async () => {
  const { now, words, main } = await phone({ kept: { "guest-key": "k" } });
  now().opens();
  for (const each of [{ ...HELLO, emergency: null, call: undefined, allergies: "" }, LIVE, DAY]) now().says(each);
  assert.match(words(), /Allergies[^]*Nothing has been written here. Ask Sam/);
  assert.match(words(), /No emergency number has been set. Ask Sam/);
  assert.equal(main.querySelectorAll("a").length, 0);
});

test("a friend isn't told about a number they don't have", async () => {
  const { now, words } = await phone({ kept: { "guest-key": "k" } });
  now().opens();
  for (const each of [{ ...HELLO, emergency: undefined, call: undefined, allergies: undefined, bedtimes: undefined, wifi: { name: "Guests", password: "" } }, LIVE, { type: "day", date: DAY.date }]) now().says(each);
  assert.doesNotMatch(words(), /Who to call|Allergies/);
  assert.match(words(), /Guests/);
});

test("an old code pointed at again by somebody who's in", async () => {
  const { now, opens, words, kept } = await phone({ hash: "K7QM4XPT", kept: { "guest-key": "k" } });
  now().opens();
  now().drops(4011);
  opens();
  assert.deepEqual(now().sent, [{ key: "k" }]);
  assert.match(words(), /Hello, Nana/);
  assert.deepEqual(kept, { "guest-key": "k" });
});

test("an address that's been mangled", async () => {
  const { now } = await phone({ hash: "%", kept: { "guest-key": "k" } });
  now().opens();
  assert.deepEqual(now().sent, [{ key: "k" }]);
});

test("the volume stops where home says it does", async () => {
  const { now, main, opens } = await phone({ kept: { "guest-key": "k" } });
  opens();
  now().says({ ...LIVE, music: [{ room: "Kitchen", things: [{ id: "media_player.k", name: "Speaker", playing: true, title: "Paper Boats", by: null, level: 90, most: 70, does: ["pause", "volume"] }] }] });
  assert.equal(main.querySelectorAll("input").at(-1).getAttribute("max"), "70");
});

test("a no is said, and a phone that has moved can try again", async () => {
  const { now, words, kept, main } = await phone({ kept: { "guest-key": "k" } });
  now().opens();
  now().says({ type: "ticket", ticket: "t" });
  now().says({ type: "waiting", number: "1234", again: true });
  assert.match(words(), /new place on the network/);
  now().drops(4010);
  assert.match(words(), /needs a yes/);
  assert.deepEqual(kept, { "guest-key": "k" });
  main.querySelector("button").press();
  assert.equal(sockets.length, 2);
});

// --- the grown-ups' half ------------------------------------------------------

async function desk({ now = {}, answer = {} } = {}) {
  clock.now = Date.parse(NOW);
  const page = browser();
  const { GuestDesk } = await load("guests.js", "7");
  const asked = [], root = document.createElement("div");
  const el = (tag, props = {}, ...inside) => {
    const node = document.createElement(tag);
    for (const [name, value] of Object.entries(props)) if (name.startsWith("on")) node.addEventListener(name.slice(2), value); else if (name !== "style" && value !== null && value !== undefined) node.setAttribute(name, value);
    node.append(...inside.flat(Infinity).filter((each) => each !== null && each !== undefined));
    return node;
  };
  const all = { may: true, open: true, guests: [], waiting: [], today: "2027-01-12", most_days: 31, ...now };
  let hear;
  const made = new GuestDesk({ el, using() {}, listen: async (does) => { hear = does; return () => {}; }, changed: () => root.replaceChildren(made.view(), ...[made.dialog()].filter(Boolean)),
    async ask(what, more) { asked.push([what, more]); const said = answer[what]; if (said instanceof Error) throw said; return typeof said === "function" ? said(more, hear) : said ?? all; } });
  await made.read();
  made.changed();
  const keyed = (key) => root.querySelectorAll("[data-key]").find((each) => each.getAttribute("data-key") === key);
  return { ...page, made, root, keyed, press: (key) => keyed(key).press(), hear: (more) => hear({ ...all, ...more }), did: () => asked.filter(([what]) => what) };
}
const CODE = { code: "K7QM-4XPT", id: "c", address: "http://home.test:8140/", until: END, seconds: 600, squares: ["101", "010", "111"] };
const KNOCK = { id: "w", label: "Nana", kind: "babysitter", number: "0482", until: END, again: false };

async function withACode(more = {}) {
  const it = await desk({ ...more, answer: { "/make": CODE, ...more.answer } });
  it.press("letin");
  it.keyed("label").value = "Nana";
  it.keyed("label").press("input");
  it.press("make");
  await it.wait(0.5);
  return it;
}

test("a guest is let in once the numbers match", async () => {
  const { root, hear, press, did, wait, made } = await withACode({ answer: { "/answer": (_, tell) => { tell({ may: true, guests: [], waiting: [] }); return { may: true, guests: [], waiting: [] }; } } });
  assert.deepEqual(did(), [["/make", { label: "Nana", kind: "babysitter", until: "tonight" }]]);
  assert.match(root.textContent, /K7QM-4XPT/);
  assert.equal(root.querySelector("path").getAttribute("d").match(/M/g).length, 6);
  hear({ waiting: [KNOCK] });
  assert.match(root.querySelector(".letting").textContent, /Does Nana’s phone say this\?[^]*04 82/);
  press("yes w");
  await wait(0.5);
  assert.deepEqual(did().at(-1), ["/answer", { request: "w", yes: true }]);
  assert.match(root.textContent, /Nana is in/);
  press("ok");
  assert.equal(made.busy, false);
});

test("a code that isn't used is taken back", async () => {
  const { press, did } = await withACode();
  press("cancel");
  assert.deepEqual(did().at(-1), ["/forget", { code: "c" }]);
  const { wait, root, made } = await withACode();
  await wait(601);
  assert.match(root.textContent, /has run out/);
  assert.equal(made.busy, false);
});

test("ending somebody's visit is asked twice, and trouble is said", async () => {
  const { press, did, wait, root } = await desk({ now: { guests: [{ id: "g", label: "Nana", kind: "babysitter", until: END, seen: NOW, open: false }] }, answer: { "/remove": new Error("away") } });
  assert.match(root.textContent, /last open/);
  press("off g");
  assert.deepEqual(did(), []);
  press("off g");
  await wait(0.5);
  assert.deepEqual(did(), [["/remove", { guest: "g" }]]);
  assert.match(root.textContent, /away/);
});

test("the board has the page for a grown-up who may, and a wall never asks", async () => {
  const board = async (wall, may) => {
    const page = browser(), asked = [];
    const at = (file) => JSON.stringify(new URL(`../custom_components/inglenook/screen/${file}`, import.meta.url).href);
    await load("board.js", "7", (text) => text.replace("import(`./guests.js${NEW}`)", `import(${at("guests.js")})`));
    const made = document.createElement("inglenook-board");
    made.hass = { onTheWall: wall, room: "k", areas: {}, states: {}, async callWS({ type }) { asked.push(type); return type === "inglenook/board" ? BOARD : type === "inglenook/guests" ? { may, guests: [], waiting: [] } : { children: [] }; }, connection: { async subscribeMessage() { return () => {}; } } };
    for (let n = 0; n < 3; n += 1) { await page.wait(1); for (let turn = 0; turn < 20; turn += 1) await new Promise(setImmediate); }
    return { desk: made._desk, asked: asked.filter((type) => type.startsWith("inglenook/guests")).length };
  };
  assert.equal((await board(true, true)).asked, 0);
  assert.equal((await board(false, false)).desk, undefined);
  assert.equal((await board(false, true)).desk.may, true);
});

test("each child's bedtime, what they like, and when they eat, as typed", async () => {
  const { now, words, main, wait } = await phone({ kept: { "guest-key": "k" } });
  const more = { children: [{ name: "Pip", routine: "Bath.\n<b>Two</b> stories.", likes: "Trains", dislikes: "" }, { name: "Ella", routine: "", likes: "", dislikes: "The dark" }], food: [{ time: "15:00", what: "Snack", note: "Cut grapes lengthways" }] };
  now().opens();
  for (const each of [{ ...HELLO, ...more }, LIVE, DAY]) now().says(each);
  assert.match(words(), /Meals and snacks[^]*15:00[^]*Snack[^]*Cut grapes lengthways[^]*Bedtimes[^]*About Pip[^]*At bedtime[^]*<b>Two<\/b> stories[^]*Likes[^]*Trains[^]*About Ella[^]*Doesn’t like[^]*The dark/);
  assert.equal((words().match(/Doesn’t like/g) || []).length, 1); // nothing is said about what nobody typed
  assert.equal(main.querySelectorAll("b").length, 1);
  // Still there for an evening with the power off
  await away({ now, wait }, 15 * 60);
  assert.match(words(), /Leave|stories/);
  now().drops(4001);
});

test("ticked, and nothing typed yet, says nothing at all", async () => {
  const { now, words } = await phone({ kept: { "guest-key": "k" } });
  now().opens();
  for (const each of [{ ...HELLO, children: [], food: [] }, LIVE, DAY]) now().says(each);
  assert.doesNotMatch(words(), /About|snacks/);
});
