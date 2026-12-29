// The board when it rests under a picture that goes with the week.
import assert from "node:assert/strict";
import { test } from "node:test";
import { browser, clock, load } from "./page.mjs";

const DAYS = [
  { date: "2027-01-12", meals: ["Fish pie"], events: [{ time: null, title: "Pip's 5th birthday", who: ["Family"], ends: null }, { time: "16:00", title: "Cake with Gran", who: ["Pip"], ends: "2027-01-12T17:00:00+00:00" }] },
  { date: "2027-01-13", meals: [], events: [{ time: "09:00", title: "Choir", who: [], ends: "2027-01-13T10:00:00+00:00" }] },
];
const LOOK = { scene: "winter", party: true, title: "Pip’s birthday week", days: { "2027-01-12": { kind: "birthday", name: "Pip’s birthday" } } };
const LIST = (name, ...texts) => [{ id: `todo.${name}`, name, items: texts.map((text, uid) => ({ uid: String(uid), text })) }];

async function resting(more = {}) {
  clock.now = Date.parse("2027-01-12T10:00:00Z");
  const page = browser();
  await load("board.js", "7");
  const made = document.createElement("inglenook-board");
  const board = { days: DAYS, unread: false, has_meals: true, chores: LIST("Chores", "Feed the cat"), shopping: LIST("Shopping", "Milk"), pins: null, rest_after: 120, look: LOOK, ...more };
  let home = true;
  made.hass = { onTheWall: true, room: "k", areas: {}, states: {}, async callWS() { if (!home) throw new Error("away"); return board; }, connection: { async subscribeMessage() { return () => {}; } } };
  await page.wait(1);
  return { ...page, made, root: made.shadowRoot, away: () => (home = false) };
}

test("the week's own picture, title and marked day", async () => {
  const { root } = await resting();
  assert.equal(root.querySelector(".cork"), null);
  assert.equal(root.querySelector("h1").textContent, "Pip’s birthday week");
  assert.ok(root.querySelector(".party"));
  assert.match(root.querySelector(".birthday").textContent, /Pip’s birthday/);
  assert.match(root.querySelector(".scene").textContent, /Cake with Gran.*Fish pie.*Choir.*Not planned.*Feed the cat.*Milk/s);
});

test("a birthday is named once, and never with an age", async () => {
  const { root } = await resting();
  assert.ok(!root.querySelector(".scene").textContent.includes("5th"));
});

test("a plain week has no party, and no dinners if there's no plan", async () => {
  const { root } = await resting({ look: { ...LOOK, party: false, title: "This week", days: {} }, has_meals: false });
  assert.equal(root.querySelector(".party"), null);
  assert.equal(root.querySelector(".dinner"), null);
});

test("a touch wakes it, and it goes back to resting by itself", async () => {
  const { root, wait } = await resting();
  root.querySelector(".wake").press();
  assert.equal(root.querySelector(".scene"), null);
  assert.match(root.textContent, /Back to the picture/);
  await wait(125);
  assert.ok(root.querySelector(".scene"));
});

test("it says so when home can't be reached", async () => {
  const { root, wait, away } = await resting();
  away();
  await wait(130);
  assert.match(root.querySelector(".scene").textContent, /Can’t reach home/);
});

test("without a look it's the corkboard, as before", async () => {
  const { root } = await resting({ look: null });
  assert.ok(root.querySelector(".cork") && !root.querySelector(".scene"));
});

test("each day's weather, and nothing where it isn't known", async () => {
  const days = [{ ...DAYS[0], sky: { picture: "rain", high: 7 } }, DAYS[1]];
  for (const look of [LOOK, null]) {
    const { root } = await resting({ look, days });
    const skies = root.querySelectorAll(".sky");
    assert.deepEqual(skies.map((each) => each.getAttribute("aria-label")), ["Rain, 7 degrees"]);
    assert.match(skies[0].querySelector("img").getAttribute("src"), /weather\/rain\.webp\?7$/);
  }
});
