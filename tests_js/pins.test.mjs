// Pictures pinned from a phone, beside the ones pinned at the screen itself.
import assert from "node:assert/strict";
import { test } from "node:test";
import { BOARD, browser, clock, load } from "./page.mjs";

const GALA = { id: "aa", title: "Swimming gala", until: "2027-01-14" };
const PLAIN = { id: "bb" };
const LETTER = { id: "cc", title: "School letter", day: "2027-01-13" };
const LOOKS = { cork: null, season: { scene: "winter", party: false, title: "This week", days: {} }, framed: { scene: "winter", framed: true, party: false, title: "Our week", days: {} } };

async function screen(more = {}, { wall = true, look = "cork" } = {}) {
  clock.now = Date.parse("2027-01-12T10:00:00Z");
  const page = browser();
  const [asked, fetched] = [[], []];
  let home = true;
  let board = { ...BOARD, look: LOOKS[look], ...more };
  await load("board.js", "7");
  const made = document.createElement("inglenook-board");
  made.hass = {
    onTheWall: wall, room: "kitchen", user: {}, areas: {}, states: {},
    async callWS(ask) { asked.push(ask); if (!home) throw new Error("away"); return ask.type === "inglenook/board" ? board : null; },
    async fetchWithAuth(url) { fetched.push(url); return { ok: true, blob: async () => ({}) }; },
    connection: { async subscribeMessage() { return () => {}; } },
  };
  await page.wait(1);
  const root = made.shadowRoot;
  /** Touch whatever this finds, through the button that covers the whole board. */
  const touch = (which) => {
    const on = root.querySelector(which);
    root.elementsFromPoint = () => [root.querySelector(".wake"), on];
    root.querySelector(".cork, .scene, .framed").press("click", { detail: 1, clientX: 1, clientY: 1 });
  };
  return { ...page, made, root, asked, fetched, touch, away: () => (home = false), change: async (now) => { board = { ...board, ...now }; await page.wait(61); } };
}
const drawn = (root) => root.querySelector(".cork, .scene, .framed").textContent.replace(/\s+/g, " ");
const alts = (root) => root.querySelectorAll("figure img").map((each) => each.getAttribute("alt"));

for (const look of Object.keys(LOOKS)) {
  test(`with none up nothing about the board is different: ${look}`, async () => {
    const [one, other] = [await screen({}, { look }), await screen({ from_phones: [] }, { look })];
    assert.equal(drawn(one.root), drawn(other.root));
    assert.equal(one.root.querySelector("figure"), null);
    assert.equal(one.root.querySelector(".showing"), null);
    one.touch(".wake");
    assert.doesNotMatch(one.root.querySelector("nav").textContent, /Pinned/);
  });

  test(`one from a phone is pinned like the others, with its title under it: ${look}`, async () => {
    const { root, fetched } = await screen({ from_phones: [GALA] }, { look });
    assert.deepEqual(alts(root), ["Swimming gala"]);
    assert.equal(root.querySelector("figure p").textContent.trim(), "Swimming gala"); // and not a day, which would look like when it is
    assert.deepEqual(fetched, ["/api/inglenook/pins/aa"]);
    if (look !== "season") assert.ok(root.querySelector("figure .pin"));
  });

  test(`a touch opens it bigger, and nothing there takes it down: ${look}`, async () => {
    for (const wall of [true, false]) {
      const { root, asked, touch } = await screen({ pins: [], from_phones: [GALA] }, { look, wall });
      touch("figure img");
      const box = root.querySelector(".over");
      assert.equal(box.getAttribute("aria-label"), "Swimming gala");
      assert.equal(box.querySelector("img").getAttribute("alt"), "Swimming gala");
      assert.deepEqual(box.querySelectorAll("button").map((each) => each.textContent), ["Close"]);
      box.querySelector("button").press();
      assert.equal(root.querySelector(".over"), null);
      assert.ok(!asked.some((each) => /unpin/.test(each.type)));
    }
  });
}

test("one with no title says so to somebody who can't see it", async () => {
  const { root, touch } = await screen({ from_phones: [PLAIN] });
  assert.deepEqual(alts(root), ["A picture somebody pinned"]);
  assert.doesNotMatch(drawn(root), /undefined|somebody pinned/);
  touch("figure img");
  assert.equal(root.querySelector(".over").getAttribute("aria-label"), "A picture somebody pinned");
  assert.doesNotMatch(root.querySelector(".over").textContent, /undefined/);
});

test("both kinds take turns, and neither pushes the other out", async () => {
  const { root, wait } = await screen({ pins: [LETTER], from_phones: [GALA, PLAIN] });
  const seen = new Set();
  for (let turn = 0; turn < 3; turn += 1) {
    seen.add(alts(root)[0]);
    await wait(30);
  }
  assert.deepEqual([...seen].sort(), ["A picture somebody pinned", "Photo: School letter", "Swimming gala"]);
});

test("the framed board shows two and turns through the rest", async () => {
  const { root, wait } = await screen({ pins: [LETTER], from_phones: [GALA, PLAIN] }, { look: "framed" });
  const seen = new Set();
  for (let turn = 0; turn < 3; turn += 1) {
    assert.equal(alts(root).length, 2);
    alts(root).forEach((each) => seen.add(each));
    await wait(30);
  }
  assert.equal(seen.size, 3);
});

test("the last day it's up isn't put on the calendar", async () => {
  const { root, touch } = await screen({ pins: [LETTER], from_phones: [{ ...GALA, until: "2027-01-12" }] });
  assert.doesNotMatch(root.querySelector(".page").textContent, /gala/);
  assert.match(root.querySelector(".planner").textContent, /School letter/); // as one pinned at home still is
  touch(".page");
  assert.doesNotMatch(root.querySelector(".body").textContent, /gala/);
});

test("the Pinned page has them, and can add one only where that's allowed", async () => {
  const pinned = (root) => { root.querySelector('[data-key="page9"]').press(); root.querySelectorAll(".goes").find((each) => /Pinned/.test(each.textContent)).press(); return root.querySelector(".body"); };
  const off = await screen({ from_phones: [GALA, PLAIN] }, { wall: false });
  off.touch(".page");
  const page = pinned(off.root);
  assert.match(page.textContent, /Swimming gala\s+Up until Thu 14 Jan/);
  assert.match(page.textContent, /A picture somebody pinned/);
  assert.doesNotMatch(page.textContent, /Pin a photo|No date|undefined/);
  page.querySelector(".photo").press();
  assert.deepEqual(off.root.querySelector(".over").querySelectorAll("button").map((each) => each.textContent), ["Close"]);
  const on = await screen({ pins: [LETTER], from_phones: [GALA] }, { wall: false });
  on.touch(".page");
  const both = pinned(on.root);
  assert.match(both.textContent, /School letter.*Swimming gala.*Pin a photo/s);
  both.querySelector(".photo").press();
  assert.match(on.root.querySelector(".over").textContent, /Take it down/); // that one was pinned at home
});

test("one that comes down while it's being looked at closes", async () => {
  const { root, touch, change } = await screen({ from_phones: [GALA] });
  touch("figure img");
  assert.ok(root.querySelector(".over"));
  await change({ from_phones: undefined });
  assert.equal(root.querySelector(".over"), null);
});

test("cut off from home, a screen still takes one down after its last day", async () => {
  const { root, made, away, wait } = await screen({ from_phones: [{ ...GALA, until: "2027-01-12" }, PLAIN] });
  away();
  made.away();
  assert.ok(root.querySelector("figure"));
  clock.now = Date.parse("2027-01-13T00:00:10Z");
  await wait(61);
  for (let turn = 0; turn < 3; turn += 1) {
    assert.deepEqual(alts(root), ["A picture somebody pinned"]);
    await wait(30);
  }
});
