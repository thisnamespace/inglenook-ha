// The framed board, with a labelled box for everything and who's home underneath.
import assert from "node:assert/strict";
import { test } from "node:test";
import { browser, clock, load } from "./page.mjs";

const DAYS = [
  { date: "2027-01-12", meals: ["Fish pie"], events: [{ time: null, title: "Pip's 5th birthday", who: ["Family"], ends: null }, { time: "16:00", title: "Cake with Gran", who: ["Pip"], ends: "2027-01-12T17:00:00+00:00" }] },
  { date: "2027-01-13", meals: [], events: [{ time: "09:00", title: "Choir", who: [], ends: "2027-01-13T10:00:00+00:00" }] },
];
const LOOK = { scene: "winter", framed: true, party: true, title: "Pip’s birthday week", days: { "2027-01-12": { kind: "birthday", name: "Pip’s birthday" } } };
const LIST = (name, ...texts) => [{ id: `todo.${name}`, name, items: texts.map((text, uid) => ({ uid: String(uid), text })) }];

async function resting(more = {}, { wall = true, hook = null } = {}) {
  const asked = [];
  clock.now = Date.parse("2027-01-12T10:00:00Z");
  const page = browser();
  await load("board.js", "7");
  const made = document.createElement("inglenook-board");
  const board = { days: DAYS, unread: false, has_meals: true, chores: LIST("Chores", "Feed the cat"), shopping: LIST("Shopping", "Milk"), pins: null, rest_after: 120, look: LOOK, ...more };
  let home = true;
  made.hass = { onTheWall: wall, room: "k", user: {}, areas: {}, states: {}, async callWS(message) { if (!home) throw new Error("away"); if (message.type === "inglenook/board/hook") { asked.push(message); if ("on" in message) hook = message.on; return { on: hook }; } return board; }, connection: { async subscribeMessage() { return () => {}; } } };
  await page.wait(1);
  return { ...page, made, asked, root: made.shadowRoot, away: () => (home = false) };
}


const HOOKS = [{ name: "Ella", home: true, where: "Home", until: null }, { name: "Sam", home: false, where: "Book club", until: "until about 21:00" }, { name: "Gran", home: null, where: "Not sure", until: null }];
const words = (root, which) => root.querySelectorAll(which).map((each) => each.textContent.replace(/\s+/g, " ").trim());

test("a box for each thing there is, and none for what there isn't", async () => {
  const full = await resting({ soon: [{ date: "2027-01-22", title: "Science fair" }] });
  assert.equal(full.root.querySelector(".cork"), null);
  assert.deepEqual(words(full.root, ".bay > h2"), ["This week", "Shopping", "Meals", "Coming up"]);
  assert.match(full.root.querySelector(".framed").textContent, /Pip’s birthday week.*Cake with Gran.*Milk.*Fish pie.*Science fair.*don’t forget.*Feed the cat/s);
  const bare = await resting({ shopping: [], chores: [], has_meals: false });
  assert.deepEqual(words(bare.root, ".bay > h2"), ["This week"]);
  assert.equal(bare.root.querySelector(".chalk"), null);
});

test("a birthday is named once, and never with an age", async () => {
  const { root } = await resting();
  assert.ok(!root.querySelector(".framed").textContent.includes("5th"));
  assert.match(root.querySelector(".birthday").textContent, /Pip’s birthday/);
});

test("a bag on the hook means they're home, and only then", async () => {
  const { root } = await resting({ hooks: HOOKS });
  assert.deepEqual(words(root, ".peg"), ["Ella Home", "Sam Book club until about 21:00", "Gran Not sure"]);
  assert.deepEqual(root.querySelectorAll(".peg").map((each) => Boolean(each.querySelector(".bag"))), [true, false, false]);
});

test("there are no hooks when home sends none, or can't be reached", async () => {
  assert.equal((await resting()).root.querySelector(".pegs"), null);
  const { root, away, wait } = await resting({ hooks: HOOKS });
  assert.ok(root.querySelector(".pegs"));
  away();
  await wait(130);
  assert.match(root.textContent, /Can’t reach home/);
  assert.equal(root.querySelector(".pegs"), null); // where they were isn't where they are
});

test("everyone has a colour of their own, the same on their hook and their events", async () => {
  const { root } = await resting({ hooks: [{ ...HOOKS[0], name: "Sam" }, { ...HOOKS[0], name: "Pip" }, HOOKS[0]] });
  const bags = root.querySelectorAll(".bag").map((each) => each.getAttribute("src"));
  assert.deepEqual(bags, ["/inglenook_screen/framed/bag-0.webp?7", "/inglenook_screen/framed/bag-1.webp?7", "/inglenook_screen/framed/bag-2.webp?7"]);
  const event = root.querySelectorAll(".diary .one b").find((each) => each.textContent === "Pip");
  const hook = root.querySelectorAll(".peg b").find((each) => each.textContent === "Pip");
  assert.equal(event.style.color, hook.style.color);
});

test("a touch wakes it, and it goes back to resting by itself", async () => {
  const { root, wait } = await resting({ hooks: HOOKS });
  root.querySelector(".wake").press();
  assert.equal(root.querySelector(".framed"), null);
  assert.match(root.textContent, /Back to the board/);
  await wait(125);
  assert.ok(root.querySelector(".framed"));
});

test("on their own phone, each person says yes or no for themselves", async () => {
  const { root, asked, wait } = await resting({ hooks: [] }, { wall: false, hook: false });
  root.querySelector(".wake").press();
  root.querySelector('[data-key="page9"]').press();
  root.querySelectorAll(".goes").find((each) => /This screen/.test(each.textContent)).press();
  await wait(1);
  const tick = root.querySelector('[data-key="hook"]');
  assert.equal(tick.hasAttribute("checked"), false);
  tick.checked = true;
  tick.press("change");
  await wait(1);
  assert.deepEqual(asked.map(({ on }) => on), [undefined, true]);
  assert.ok(root.querySelector('[data-key="hook"]').hasAttribute("checked"));
});

test("nobody is asked if there's no hook for them, and a wall screen never asks", async () => {
  const { root, wait } = await resting({}, { wall: false });
  root.querySelector(".wake").press();
  root.querySelector('[data-key="page9"]').press();
  root.querySelectorAll(".goes").find((each) => /This screen/.test(each.textContent)).press();
  await wait(1);
  assert.equal(root.querySelector('[data-key="hook"]'), null);
  const wall = await resting({ hooks: HOOKS });
  wall.root.querySelector(".wake").press();
  wall.root.querySelector('[data-key="page9"]').press();
  assert.doesNotMatch(wall.root.querySelector(".body").textContent, /This screen/);
  assert.deepEqual(wall.asked, []);
});
