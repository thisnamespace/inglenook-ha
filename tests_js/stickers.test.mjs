// The sticker sheet on a grown-up's phone.
import assert from "node:assert/strict";
import { test } from "node:test";
import { BOARD, browser, load } from "./page.mjs";

const child = (more) => ({ id: "e", name: "Ella", today: 2, days: ["d0", "d1", "d2", "d3", "d4", "d5", "d6"], before: [], chores: [{ text: "Teeth", week: ["fox", null, null, null, null, null, null], picture: "toothbrush" }, { text: "Feed the cat", week: [null, null, "crown", null, null, null, null], picture: "cat-face" }], known: [{ text: "Fold socks", picture: "glowing-star" }], theme: "space", presents: [{ id: "p1", name: "Swimming", goal: 3, photo: null }], goal: 3, path: ["crown"], liked: [], framed: false, lamps: true, ...more });
const PACK = { groups: { Animals: ["fox", "owl"], Things: ["crown"] }, across: 16, themes: ["space", "meadow", "sea"], things: ["toothbrush", "cat-face", "bed", "glowing-star"], ideas: { "For little ones": [{ text: "Make bed", picture: "bed" }, { text: "Feed the cat", picture: "cat-face" }, ...["Bath time", "Big toilet", "Socks on"].map((text) => ({ text, picture: "bed" }))] } };

async function sheet({ children = [child()], owner = true, answer = {} } = {}) {
  const page = browser();
  await load("board.js", "7");
  const { StickerSheet } = await load("stickers.js", "7");
  const asked = [];
  const root = document.createElement("div");
  const el = (tag, props = {}, ...inside) => {
    const node = document.createElement(tag);
    for (const [name, value] of Object.entries(props)) if (name.startsWith("on")) node.addEventListener(name.slice(2), value); else if (name !== "style" && value !== null && value !== undefined) node.setAttribute(name, value);
    node.append(...inside.flat(Infinity).filter((each) => each !== null && each !== undefined));
    return node;
  };
  const made = new StickerSheet({ el, files: "/f", stamp: "?7", owner, using() {}, smaller: async (file) => { if (file === "nonsense") throw new Error(); return new Blob([file]); }, look: async () => new Blob(["x"]),
    async send(which) { asked.push(["photo", which]); const [present, ...rest] = made.child.presents; return child({ presents: [{ ...present, photo: "f1" }, ...rest] }); },
    changed: () => root.replaceChildren(made.view(), ...[made.dialog()].filter(Boolean)),
    async ask(what, more) { asked.push([what, more]); const said = answer[what]; if (said instanceof Error) throw said; return what === "" ? { children, ...PACK } : what === "/picture" ? btoa("png") : typeof said === "function" ? said(more) : said ?? child(); } });
  await made.read();
  made.changed();
  const keyed = (key) => root.querySelectorAll("[data-key]").find((each) => each.getAttribute("data-key") === key);
  return { ...page, made, root, keyed, press: (key) => keyed(key).press(), did: () => asked.filter(([what]) => what && what !== "/picture") };
}

test("a chore is done, and the child picks the sticker", async () => {
  const { press, keyed, did, wait, root } = await sheet({ answer: { "/give": () => child({ chores: [{ text: "Teeth", week: ["fox", null, "owl", null, null, null, null] }], path: ["crown", "owl"] }) } });
  assert.match(root.textContent, /Swimming: 1 of 3/);
  press("chore Teeth");
  assert.match(root.textContent, /Well done, Ella!/);
  assert.ok(keyed("stick").hasAttribute("disabled")); // nothing chosen yet
  press("st owl");
  assert.ok(!keyed("stick").hasAttribute("disabled"));
  press("stick");
  await wait(1);
  assert.deepEqual(did(), [["/give", { child: "e", chore: "Teeth", sticker: "owl", day: "d2" }]]);
  assert.match(root.textContent, /Swimming: 2 of 3/);
  assert.equal(root.querySelector(".pick"), null);
});

test("one can be taken back, and it says when something didn't save", async () => {
  const { press, did, wait, root } = await sheet({ answer: { "/take_back": new Error("away") } });
  press("chore Feed the cat");
  press("back");
  await wait(1);
  assert.deepEqual(did(), [["/take_back", { child: "e", chore: "Feed the cat", day: "d2" }]]);
  assert.match(root.textContent, /didn’t save/);
});

test("a present is handed over only once it's earned", async () => {
  assert.equal((await sheet()).keyed("given"), undefined);
  const { press, did, wait } = await sheet({ children: [child({ path: ["fox", "owl", "crown", "fox"] })] });
  press("given");
  await wait(1);
  assert.deepEqual(did(), [["/given", { child: "e" }]]);
});

test("a sticker can go on a day earlier in the week, and never on one to come", async () => {
  const { press, keyed, did, wait, root } = await sheet();
  for (let day = 0; day < 7; day += 1) assert.equal(keyed(`day ${day} Teeth`).hasAttribute("disabled"), day > 2);
  assert.equal(keyed("day 2 Teeth").getAttribute("aria-current"), "date");
  press("day 1 Teeth");
  assert.match(root.textContent, /“Teeth” on Tuesday/);
  assert.equal(keyed("back"), undefined); // there's nothing there to take back
  press("st owl");
  press("stick");
  await wait(1);
  press("day 0 Teeth");
  press("back");
  await wait(1);
  assert.deepEqual(did(), [["/give", { child: "e", chore: "Teeth", sticker: "owl", day: "d1" }], ["/take_back", { child: "e", chore: "Teeth", day: "d0" }]]);
});

test("an empty day says nothing about it", async () => {
  const { keyed } = await sheet();
  assert.equal(keyed("day 1 Teeth").getAttribute("aria-label"), "Teeth, Tuesday");
});

const typed = (node, value) => { node.value = value; node.press("input"); };

test("chores are swapped with a tap, never more than six", async () => {
  const { press, keyed, did, wait, root, made } = await sheet();
  press("swap");
  assert.ok(made.busy);
  assert.equal(keyed("choice Teeth").getAttribute("aria-pressed"), "true");
  press("choice Teeth"); // off
  press("choice Fold socks");
  typed(keyed("own"), "  water   plants ");
  press("add");
  typed(keyed("own"), "make BED"); // one of the ideas already
  press("add");
  press("choice Bath time");
  press("choice Big toilet");
  press("choice Teeth");
  assert.match(root.querySelector('[role="status"]').textContent, /six already/);
  assert.equal(keyed("choice Teeth").getAttribute("aria-pressed"), "false");
  assert.equal(did().length, 0); // nothing until it's saved
  press("save");
  await wait(1);
  assert.deepEqual(did(), [["/chores", { child: "e", chores: ["Feed the cat", "Fold socks", "water plants", "Make bed", "Bath time", "Big toilet"] }]]);
  assert.ok(!made.busy);
});

const AGES = { "About 2 to 4": ["Teeth", "Bath", "Toilet", "Dressed", "Breakfast", "Toys", "Socks"], "About 5 to 7": ["Bed", "Reading", "Bag", "Coat", "Table", "Lights", "Fish"] };
const byAge = (made) => { made.ideas = Object.fromEntries(Object.entries(AGES).map(([age, some]) => [age, some.map((text) => ({ text, picture: "bed" }))])); };

test("ideas are by age, one list at a time, and a chore from another stays chosen", async () => {
  const { press, keyed, made } = await sheet({ children: [child({ chores: [{ text: "Reading", week: [], picture: "bed" }] })] });
  byAge(made);
  press("swap");
  assert.equal(keyed("age About 5 to 7").getAttribute("aria-pressed"), "true"); // where most of theirs are
  assert.equal(keyed("choice Bath"), undefined);
  assert.equal(keyed("start"), undefined); // they've a chart already
  press("choice Fish");
  press("age About 2 to 4");
  assert.ok(keyed("choice Bath"));
  assert.equal(keyed("choice Coat"), undefined);
  assert.deepEqual(made.swapping.chosen, ["Reading", "Fish"]);
  assert.equal(keyed("choice Fish").getAttribute("aria-pressed"), "true");
});

test("a new chart can start with six, which are only a start", async () => {
  const { press, did, wait, made } = await sheet({ children: [child({ chores: [], known: [] })] });
  byAge(made);
  press("swap");
  press("choice Socks"); // tapped first, so it stays
  press("start");
  assert.deepEqual(made.swapping.chosen, ["Socks", "Teeth", "Bath", "Toilet", "Dressed", "Breakfast"]);
  press("age About 5 to 7");
  press("start"); // these take the place of the other age's
  assert.deepEqual(made.swapping.chosen, ["Socks", "Bed", "Reading", "Bag", "Coat", "Table"]);
  press("choice Bag");
  assert.equal(did().length, 0); // nothing until it's saved
  press("save");
  await wait(1);
  assert.deepEqual(did(), [["/chores", { child: "e", chores: ["Socks", "Bed", "Reading", "Coat", "Table"] }]]);
});

test("changing nothing after all", async () => {
  const { press, did, made } = await sheet();
  for (const each of ["swap", "presents"]) {
    press(each);
    press("not");
    assert.ok(!made.busy);
  }
  assert.equal(did().length, 0);
});

test("only a chore of their own can be forgotten", async () => {
  const { press, keyed, did, wait } = await sheet({ answer: { "/forget_chore": () => child({ known: [] }) } });
  press("swap");
  assert.equal(keyed("drop Make bed"), undefined);
  press("drop Fold socks");
  await wait(1);
  assert.deepEqual(did(), [["/forget_chore", { child: "e", chore: "Fold socks" }]]);
  assert.equal(keyed("choice Fold socks"), undefined);
});

test("presents are chosen beforehand, soonest first", async () => {
  const { press, keyed, did, wait } = await sheet();
  press("presents");
  press("more 0");
  press("another");
  typed(keyed("named 1"), "Space stickers");
  press("another"); // left blank, so it's left off
  press("sooner 1");
  press("save");
  await wait(1);
  assert.deepEqual(did(), [["/presents", { child: "e", presents: [{ name: "Space stickers", goal: 4 }, { id: "p1", name: "Swimming", goal: 4 }] }]]);
});

test("a goal stays between three and thirty", async () => {
  const { press, root } = await sheet();
  press("presents");
  press("less 0");
  assert.match(root.querySelector("output").textContent, /^3 /);
  for (let turn = 0; turn < 40; turn += 1) press("more 0");
  assert.match(root.querySelector("output").textContent, /^30 /);
});

test("a present can have a photo, once it has a name", async () => {
  const kept = [{ id: "p1", name: "Swimming", goal: 3, photo: null }, { id: "p2", name: "Space stickers", goal: 3, photo: null }];
  const { press, keyed, did, wait, root } = await sheet({ answer: { "/presents": () => child({ presents: kept }) } });
  const shoot = (number, file) => { const node = keyed(`photo ${number}`); node.files = [file]; node.press("change"); };
  press("presents");
  press("another");
  shoot(1, "a picture");
  await wait(1);
  assert.match(root.textContent, /Give it a name first/);
  typed(keyed("named 1"), "Space stickers");
  shoot(1, "nonsense");
  await wait(1);
  assert.match(root.textContent, /doesn’t look like a photo/);
  assert.equal(did().length, 0);
  shoot(1, "a picture");
  await wait(1);
  // It's saved first, so there's something to put the photo on
  assert.deepEqual(did().map(([what, more]) => [what, typeof more === "string" ? more : more.presents.length]), [["/presents", 2], ["photo", "e/p2"]]);
});

test("the frame's address is for an administrator, and a new one is asked about twice", async () => {
  assert.equal((await sheet({ owner: false })).keyed("address"), undefined);
  const { press, did, wait, root } = await sheet({ children: [child({ framed: true })], answer: { "/key": { path: "/api/inglenook/frame/abc" } } });
  press("address");
  assert.equal(did().length, 0);
  press("address");
  await wait(1);
  assert.match(root.textContent, /http:\/\/home\.test\/api\/inglenook\/frame\/abc/);
});

test("what they pick most comes first", async () => {
  const { press, root } = await sheet({ children: [child({ liked: ["owl", "fox", "crown", "bear"] })] });
  press("chore Teeth");
  assert.equal(root.querySelector('.kinds [aria-pressed="true"]').textContent, "Favourites");
});

/** The board, able to load the sticker file from beside it as it does in a browser. */
async function board({ wall = false, stickers }) {
  const page = browser();
  await load("board.js", "7", (text) => text.replace("import(`./stickers.js${NEW}`)", `import(${JSON.stringify(new URL("../custom_components/inglenook/screen/stickers.js", import.meta.url).href)})`));
  const asked = [];
  const made = document.createElement("inglenook-board");
  made.hass = { onTheWall: wall, room: "k", areas: {}, states: {}, async callWS({ type }) { asked.push(type); return type === "inglenook/board" ? BOARD : type === "inglenook/guests" ? { may: false } : stickers(); }, connection: { async subscribeMessage() { return () => {}; } } };
  const wait = async (seconds) => { await page.wait(seconds); for (let turn = 0; turn < 20; turn += 1) await new Promise(setImmediate); };
  await wait(1);
  return { made, wait, asked: () => asked.filter((type) => type.startsWith("inglenook/stickers")).length };
}

test("a wall screen never asks about stickers, and a grown-up's does", async () => {
  const stickers = () => ({ children: [child()], ...PACK });
  const wall = await board({ wall: true, stickers });
  await wall.wait(130);
  assert.equal(wall.asked(), 0);
  assert.equal(wall.made._sheet, undefined);
  const phone = await board({ stickers });
  await phone.wait(130);
  assert.equal(phone.asked(), 1);
  assert.equal(phone.made._sheet.children[0].name, "Ella");
});

test("a page opened while home was restarting finds the stickers later", async () => {
  let tries = 0;
  const { made, wait } = await board({ stickers() { tries += 1; if (tries < 2) throw new Error("not running"); return { children: [child()], ...PACK }; } });
  assert.equal(tries, 1);
  assert.equal(made._sheet, undefined);
  await wait(61);
  assert.equal(made._sheet.children[0].name, "Ella");
});

test("one a day, or one every time", async () => {
  const toilet = { text: "Big toilet", week: [null, null, "fox", null, null, null, null], many: [0, 0, 3, 0, 0, 0, 0], picture: "bed", often: true };
  const { press, keyed, did, wait, root } = await sheet({ children: [child({ chores: [toilet, ...child().chores] })] });
  assert.equal(keyed("chore Big toilet").textContent, "Again, pick another");
  assert.equal(keyed("chore Feed the cat").textContent, "Change it");
  assert.match(keyed("day 2 Big toilet").textContent, /×3/);
  assert.doesNotMatch(keyed("day 2 Feed the cat").textContent, /×/);
  assert.equal(keyed("often Big toilet").getAttribute("aria-pressed"), "true");
  press("often Teeth");
  await wait(1);
  assert.deepEqual(did(), [["/often", { child: "e", chore: "Teeth", often: true }]]);
  assert.ok(root);
});

test("the family's own stickers are on the sheet, and one that's gone is a star", async () => {
  const page = browser();
  await load("board.js", "7");
  const { StickerSheet } = await load("stickers.js", "7");
  const looked = [], gave = [];
  const child = { id: "e", name: "Ella", today: 2, days: ["d0", "d1", "d2", "d3", "d4", "d5", "d6"], before: [], chores: [{ text: "Teeth", week: ["own-boat1234", "own-gone1234", null, null, null, null, null], picture: "x" }], known: [], theme: "space", presents: [], goal: 10, path: [], liked: [], framed: false };
  const el = (tag, props = {}, ...inside) => {
    const node = document.createElement(tag);
    for (const [name, value] of Object.entries(props)) if (name.startsWith("on")) node.addEventListener(name.slice(2), value); else if (name !== "style" && value !== null && value !== undefined) node.setAttribute(name, value);
    node.append(...inside.flat(Infinity).filter((each) => each !== null && each !== undefined));
    return node;
  };
  const root = document.createElement("div");
  const made = new StickerSheet({ el, files: "/f", stamp: "?7", using() {}, look: async (which) => { looked.push(which); return new Blob(["x"]); }, changed: () => root.replaceChildren(made.view(), ...[made.dialog()].filter(Boolean)),
    async ask(what, more) { if (what === "/give") gave.push(more.sticker); return what === "" ? { children: [child], groups: { Animals: ["fox"], Space: ["glowing-star"] }, across: 16, own: [{ id: "own-boat1234", name: "Grandad's boat" }] } : what === "/picture" ? btoa("p") : child; } });
  await made.read();
  made.changed();
  const keyed = (key) => root.querySelectorAll("[data-key]").find((each) => each.getAttribute("data-key") === key);
  assert.equal(keyed("day 0 Teeth").getAttribute("aria-label"), "Teeth, Monday: Grandad's boat");
  assert.equal(keyed("day 1 Teeth").querySelector(".st").getAttribute("aria-label"), "glowing star");
  keyed("chore Teeth").press();
  keyed("kind Our own").press();
  assert.equal(keyed("st own-boat1234").getAttribute("aria-label"), "Grandad's boat");
  keyed("st own-boat1234").press();
  keyed("stick").press();
  await page.wait(1);
  assert.deepEqual(gave, ["own-boat1234"]);
  assert.deepEqual([...new Set(looked)], ["own/own-boat1234"]);
  assert.equal(looked.length, 1); // fetched once
});
