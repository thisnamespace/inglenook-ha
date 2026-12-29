// The sticker sheet on a grown-up's phone.
import assert from "node:assert/strict";
import { test } from "node:test";
import { BOARD, browser, load } from "./page.mjs";

const child = (more) => ({ id: "e", name: "Ella", chores: [{ text: "Teeth", sticker: null }, { text: "Feed the cat", sticker: "crown" }], theme: "space", reward: "Swimming", goal: 3, path: ["crown"], liked: [], framed: false, lamps: true, ...more });
const PACK = { groups: { Animals: ["fox", "owl"], Things: ["crown"] }, across: 16, themes: ["space", "meadow", "sea"] };

async function sheet({ children = [child()], owner = true, answer = {} } = {}) {
  const page = browser();
  await load("board.js", "7");
  const { StickerSheet } = await load("stickers.js", "7");
  const asked = [];
  const root = document.createElement("div");
  const el = (tag, props = {}, ...inside) => {
    const node = document.createElement(tag);
    for (const [name, value] of Object.entries(props)) if (name === "onclick") node.addEventListener("click", value); else if (name !== "style" && value !== null && value !== undefined) node.setAttribute(name, value);
    node.append(...inside.flat(Infinity).filter((each) => each !== null && each !== undefined));
    return node;
  };
  const made = new StickerSheet({ el, files: "/f", stamp: "?7", owner, using() {}, changed: () => root.replaceChildren(made.view(), ...[made.dialog()].filter(Boolean)),
    async ask(what, more) { asked.push([what, more]); const said = answer[what]; if (said instanceof Error) throw said; return what === "" ? { children, ...PACK } : what === "/picture" ? btoa("png") : typeof said === "function" ? said(more) : said ?? child(); } });
  await made.read();
  made.changed();
  const keyed = (key) => root.querySelectorAll("[data-key]").find((each) => each.getAttribute("data-key") === key);
  return { ...page, made, root, keyed, press: (key) => keyed(key).press(), did: () => asked.filter(([what]) => what && what !== "/picture") };
}

test("a chore is done, and the child picks the sticker", async () => {
  const { press, keyed, did, wait, root } = await sheet({ answer: { "/give": () => child({ chores: [{ text: "Teeth", sticker: "owl" }], path: ["crown", "owl"] }) } });
  assert.match(root.textContent, /Swimming: 1 of 3/);
  press("chore Teeth");
  assert.match(root.textContent, /Well done, Ella!/);
  assert.ok(keyed("stick").hasAttribute("disabled")); // nothing chosen yet
  press("st owl");
  assert.ok(!keyed("stick").hasAttribute("disabled"));
  press("stick");
  await wait(1);
  assert.deepEqual(did(), [["/give", { child: "e", chore: "Teeth", sticker: "owl" }]]);
  assert.match(root.textContent, /Swimming: 2 of 3/);
  assert.equal(root.querySelector(".pick"), null);
});

test("one can be taken back, and it says when something didn't save", async () => {
  const { press, did, wait, root } = await sheet({ answer: { "/take_back": new Error("away") } });
  press("back Feed the cat");
  await wait(1);
  assert.deepEqual(did(), [["/take_back", { child: "e", chore: "Feed the cat" }]]);
  assert.match(root.textContent, /didn’t save/);
});

test("starting again is only there once the reward is earned", async () => {
  assert.equal((await sheet()).keyed("again"), undefined);
  const { press, did, wait } = await sheet({ children: [child({ path: ["fox", "owl", "crown", "fox"] })] });
  press("again");
  await wait(1);
  assert.deepEqual(did(), [["/start_again", { child: "e" }]]);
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
  made.hass = { onTheWall: wall, room: "k", areas: {}, states: {}, async callWS({ type }) { asked.push(type); return type === "inglenook/board" ? BOARD : stickers(); }, connection: { async subscribeMessage() { return () => {}; } } };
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
