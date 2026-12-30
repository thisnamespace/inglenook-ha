// The board itself, run: what's left on the screen, and when it asks.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { BOARD, browser, clock, load, whatHasFocus } from "./page.mjs";

async function screen({ board = BOARD, on = {}, wall = true } = {}) {
  clock.now = Date.parse("2027-01-12T10:00:00Z");
  const page = browser();
  const asked = [];
  let hear;
  let home = true;
  await load("board.js", "7");
  const made = document.createElement("inglenook-board");
  made.hass = {
    onTheWall: wall, room: "kitchen", areas: { kitchen: { area_id: "kitchen", name: "Kitchen" } }, states: { "camera.cot": { attributes: { friendly_name: "Baby monitor" } } },
    async callWS(ask) {
      asked.push(ask);
      if (!home) throw new Error("away");
      return ask.type === "inglenook/board" ? board : on[ask.type]?.(ask);
    },
    frame: on.frame,
    connection: { async subscribeMessage(does) { hear = does; return () => {}; } },
  };
  await page.wait(1);
  hear({ alerts: [], timers: [], done: [], camera: null, recipe: null, step: 0, keep: 0, ringing: null });
  const root = made.shadowRoot;
  return { ...page, made, root, asked, hear: (what) => hear(what), reach: (yes) => (home = yes), reads: () => asked.filter((each) => each.type === "inglenook/board").length };
}
const timer = (more) => ({ id: "t", owner: "ours", name: "pasta", left: 60, paused: false, area: "kitchen", room: "Kitchen", here: true, ...more });

test("a timer that ended while it was away isn't left at nought", async () => {
  const { root, hear, wait } = await screen();
  hear({ timers: [timer({ left: 55 })], done: [] });
  await wait(50);
  assert.ok(root.querySelector(".done.big"));
  hear({ timers: [], done: [] }); // back again, and it had gone
  await wait(1);
  assert.equal(root.querySelector(".done"), null);
});

test("nor when home never says", async () => {
  const { root, hear, wait } = await screen();
  hear({ timers: [timer({ left: 20 })], done: [] });
  await wait(30);
  assert.equal(root.querySelector(".done"), null);
});

test("and it's still said to be done if home can't be reached", async () => {
  const { root, hear, wait, made } = await screen();
  hear({ timers: [timer({ left: 20 })], done: [] });
  made.away();
  await wait(30);
  assert.match(root.querySelector(".done").textContent, /Pasta is done/);
});

test("losing home is said, on the cork and in use", async () => {
  const { root, made, reach, wait } = await screen();
  reach(false);
  made.away();
  assert.match(root.textContent, /Can’t reach home/);
  root.querySelector(".wake").press();
  assert.match(root.querySelector(".notice").textContent, /may be out of date/);
  reach(true);
  made.back();
  await wait(1);
  assert.doesNotMatch(root.textContent, /Can’t reach home/);
});

test("a tablet with the wrong date doesn't keep asking", async () => {
  const { reads, wait } = await screen({ board: { ...BOARD, days: [{ date: "2027-01-14", meals: [], events: [] }] } });
  const before = reads();
  await wait(3600);
  assert.ok(reads() - before <= 61, `${reads() - before} reads in an hour`);
});

test("smoke goes over everything, and OK makes it small", async () => {
  const { root, hear } = await screen();
  hear({ alerts: ["The smoke alarm in the Hall is going off."] });
  assert.match(root.querySelector(".alert").textContent, /smoke alarm in the Hall/);
  root.querySelector(".alert button").press();
  assert.ok(root.querySelector(".alert.small"));
  hear({ alerts: ["The smoke alarm in the Hall is going off.", "The gas alarm in the Kitchen is going off."] });
  assert.equal(root.querySelector(".alert.small"), null); // something new
  hear({ alerts: [] });
  assert.equal(root.querySelector(".alert"), null);
});

test("a camera that stops says so, and one that's closed stops asking", async () => {
  let works = true;
  let frames = 0;
  const frame = async () => { frames += 1; if (!works) throw new Error("no"); return {}; };
  const { root, hear, wait } = await screen({ on: { frame } });
  hear({ camera: "camera.cot" });
  await wait(3);
  assert.ok(frames > 3);
  assert.equal(root.querySelector(".camera .notice").style.display, "none");
  works = false;
  await wait(5);
  assert.equal(root.querySelector(".camera .notice").style.display, "");
  hear({ camera: null });
  await wait(1);
  const before = frames;
  await wait(5);
  assert.equal(frames, before);
});

test("what's over makes room for what's to come", async () => {
  const events = [["08:00", "Breakfast club", "08:45"], ["18:00", "Swimming", "19:00"]].map(([time, title, ends]) => ({ time, title, who: [], ends: `2027-01-12T${ends}:00Z` }));
  const { root } = await screen({ board: { ...BOARD, days: [{ ...BOARD.days[0], events }, BOARD.days[1]] } });
  assert.match(root.querySelector(".cork").textContent, /Swimming/);
  assert.doesNotMatch(root.querySelector(".cork").textContent, /Breakfast club/);
});

test("a screen reader can read the cork, and a dialog keeps it inside", async () => {
  const { root } = await screen();
  assert.equal(root.querySelector(".cork").getAttribute("role"), null);
  root.querySelector(".wake").press();
  root.querySelector('[data-key="timer"]').press();
  const box = root.querySelector('[role="dialog"]');
  assert.equal(box.getAttribute("aria-modal"), "true");
  assert.ok(box.parentNode.children.filter((each) => each !== box).every((each) => each.inert));
  assert.equal(whatHasFocus().getAttribute("data-key"), "timer-name");
  box.press("keydown", { key: "Escape" });
  assert.equal(root.querySelector('[role="dialog"]'), null);
});

test("saying which room it's in leaves the panel open", async () => {
  const { root, hear } = await screen({ wall: false });
  root.querySelector(".wake").press();
  press(root, "page9");
  press(root, "to This screen");
  const room = root.querySelector('[data-key="room"]');
  room.value = "kitchen";
  room.press("change");
  hear({ recipe: null, step: 0, keep: 0, timers: [], done: [], camera: null, alerts: [] });
  assert.ok(root.querySelector('[data-key="room"]'));
});

test("the clock on the wall can be read out, and its hands are right", async () => {
  const { root } = await screen();
  const [hours, minutes] = root.querySelector(".clock").textContent.split(":").map(Number);
  const turned = (hand) => Number(/rotate\(([\d.]+)deg/.exec(root.querySelector(hand).style.transform)[1]);
  assert.ok(turned(".minute") >= 6 * minutes && turned(".minute") < 6 * minutes + 6);
  assert.ok(Math.abs(turned(".hour") - 30 * (hours % 12) - minutes / 2) < 0.6);
});

test("what was on stays up when home can't be reached", async () => {
  const day = { date: "2027-01-12", meals: ["Fish pie"], events: [{ time: "16:00", title: "Swimming", who: ["Ella"], ends: "2027-01-12T17:00:00Z" }] };
  const { root, made } = await screen({ board: { ...BOARD, has_meals: true, days: [day, ...BOARD.days.slice(1)] } });
  made.away();
  const said = root.querySelector(".cork").textContent;
  assert.match(said, /Swimming/);
  assert.match(said, /Can’t reach home/);
});

test("one kitchen timer shows them all, the next to go off first", async () => {
  const { root, hear } = await screen();
  const board = root.querySelector(".board");
  hear({ timers: [timer({ id: "a", name: "rice", left: 600 }), timer({ id: "b", left: 60 })], done: [] });
  assert.equal(root.querySelectorAll(".egg").length, 1);
  assert.deepEqual(root.querySelectorAll(".egg .left").map((each) => each.textContent), ["1:00", "10:00"]);
  assert.equal(root.querySelector(".board"), board); // nothing moved to make room
  hear({ timers: ["a", "b", "c", "d"].map((id, number) => timer({ id, left: 60 * (number + 1) })), done: [] });
  assert.match(root.querySelector(".egg").textContent, /and 2 more/);
  hear({ timers: [], done: [] });
  assert.equal(root.querySelector(".egg"), null);
  assert.doesNotMatch(root.querySelector(".board").textContent, /null/);
});

test("the board says what it is, and the menu has the whole week", async () => {
  const meals = ["Fish pie", "Tacos", "Pizza", "Roast", "Pasta", "Soup", ""];
  const days = meals.map((meal, number) => ({ date: `2027-01-${28 + number > 31 ? "" : 28 + number}`, meals: meal ? [meal] : [], events: [] }))
    .map((day, number) => (number > 3 ? { ...day, date: `2027-02-0${number - 3}` } : day));
  const { root } = await screen({ board: { ...BOARD, days, has_meals: true } });
  assert.match(root.querySelector(".title").textContent, /The week ahead.*28 January to 3 February/);
  const menu = root.querySelector(".menu").textContent;
  for (const meal of meals.filter(Boolean)) assert.ok(menu.includes(meal));
  assert.match(menu, /Tonight\s+Fish pie/);
  assert.match(menu, /Not planned/);
  assert.doesNotMatch(root.querySelector(".planner").textContent, /Tacos/);
  const none = await screen({ board: { ...BOARD, days, has_meals: false } });
  assert.equal(none.root.querySelector(".menu"), null);
});

test("every picture's address has the version on it, so an update isn't hidden by an old copy", async () => {
  const { root } = await screen();
  const looks = [...root.querySelectorAll("*")].map((each) => `${each.style.backgroundImage ?? ""} ${each.style.getPropertyValue?.("--picture") ?? ""}`).join(" ");
  const page = readFileSync(new URL("../custom_components/inglenook/screen/board.js", import.meta.url), "utf8");
  const asked = page.match(/url\(\$\{this\._files\}[^`]*`/g);
  assert.equal(asked.length, 7);
  for (const each of asked) assert.match(each, /\$\{NEW\}\)`$/);
  if (looks.includes("webp")) assert.match(looks, /cork\.webp\?7/);
});

// --- what's playing ---

const song = (more) => ({ id: "media_player.k", what: "music", on: true, title: "Paper Boats", by: "The Larks", name: "Kitchen speaker", room: "Kitchen", here: true, volume: 30, does: ["pause", "play", "next", "previous", "volume", "louder", "quieter"], cover: null, others: [{ id: "media_player.l", name: "Lounge", on: false }], ...more });
const film = (more) => song({ id: "media_player.t", what: "film", title: "The Tin Robot", by: null, name: "Lounge TV", room: "Lounge", here: false, does: ["pause", "play", "back", "forward", "off"], others: [], ...more });
const keyed = (root, key) => root.querySelectorAll("[data-key]").find((each) => each.getAttribute("data-key") === key);
const press = (root, key) => keyed(root, key).press();

test("a record player is there while something's on, and gone when it isn't", async () => {
  const { root, hear } = await screen();
  assert.equal(root.querySelector(".deck"), null);
  hear({ playing: [song()] });
  assert.match(root.querySelector(".deck").textContent, /Paper Boats\s+The Larks/);
  assert.ok(root.querySelector(".label.going"));
  hear({ playing: [song({ on: false })] });
  assert.equal(root.querySelector(".label.going"), null);
  hear({ playing: [] });
  assert.equal(root.querySelector(".deck"), null);
  assert.doesNotMatch(root.querySelector(".board").textContent, /null/);
});

test("a film gets a ticket, saying which room if it isn't this one", async () => {
  const { root, hear } = await screen();
  hear({ playing: [film()] });
  assert.match(root.querySelector(".ticket").textContent, /Now showing.*The Tin Robot.*Lounge/s);
  hear({ playing: [film({ here: true, on: false })] });
  assert.match(root.querySelector(".ticket").textContent, /Paused/);
  assert.doesNotMatch(root.querySelector(".ticket").textContent, /Lounge/);
});

test("touching it opens the buttons, and not today's page as well", async () => {
  const { root, hear } = await screen();
  hear({ playing: [song()] });
  press(root, "deck");
  hear({ playing: [song(), film()] });
  assert.equal(root.querySelectorAll(".player").length, 2);
  assert.equal(root.querySelector("h1").textContent, "Playing");
});

test("the buttons ask home for just what they say", async () => {
  const { root, hear, asked } = await screen({ on: { "inglenook/board/play": () => ({}) } });
  hear({ playing: [song(), film()] });
  press(root, "deck");
  const did = () => asked.filter((each) => each.type === "inglenook/board/play").map(({ player, do: what, other, volume, room }) => [player, what, other ?? volume ?? null, room]);
  for (const key of ["next media_player.k", "previous media_player.k", "media_player.l media_player.k", "back media_player.t", "forward media_player.t", "off media_player.t"]) press(root, key);
  const slide = keyed(root, "volume media_player.k");
  slide.value = "55";
  slide.press("change");
  assert.deepEqual(did(), [
    ["media_player.k", "next", null, "kitchen"], ["media_player.k", "previous", null, "kitchen"], ["media_player.k", "add", "media_player.l", "kitchen"],
    ["media_player.t", "back", null, "kitchen"], ["media_player.t", "forward", null, "kitchen"], ["media_player.t", "off", null, "kitchen"], ["media_player.k", "volume", 55, "kitchen"],
  ]);
});

test("pause answers at once, and goes back if it didn't work", async () => {
  let works = true;
  const { root, hear, wait } = await screen({ on: { "inglenook/board/play": () => { if (!works) throw new Error("no"); return {}; } } });
  hear({ playing: [song()] });
  press(root, "deck");
  press(root, "pause media_player.k");
  assert.ok(keyed(root, "play media_player.k"));
  await wait(1);
  works = false;
  press(root, "play media_player.k");
  await wait(1);
  assert.ok(keyed(root, "play media_player.k"));
});

test("nothing is drawn again from under a finger on the volume", async () => {
  const { root, hear } = await screen();
  hear({ playing: [song()] });
  press(root, "deck");
  const slide = keyed(root, "volume media_player.k");
  slide.press("input");
  hear({ playing: [song({ volume: 12 })] });
  assert.equal(keyed(root, "volume media_player.k"), slide);
});

test("only the buttons a player has are shown", async () => {
  const { root, hear } = await screen();
  hear({ playing: [song({ does: ["pause"], others: [] })] });
  press(root, "deck");
  assert.deepEqual(root.querySelectorAll(".player button").map((each) => each.getAttribute("aria-label") ?? each.textContent), ["Pause"]);
  assert.equal(root.querySelector(".player input"), null);
});

test("the album's cover is asked for once, however often the board is drawn", async () => {
  const { root, hear, asked, wait } = await screen({ on: { "inglenook/board/cover": () => btoa("a picture") } });
  hear({ playing: [song({ cover: "one" })] });
  await wait(1);
  assert.match(root.querySelector(".label img").src, /^blob:/);
  hear({ playing: [song({ cover: "one", title: "Tall Ships" })] });
  hear({ playing: [song({ cover: "two" })] });
  await wait(1);
  assert.equal(asked.filter((each) => each.type === "inglenook/board/cover").length, 2);
});

test("a speaker's late answer doesn't undo the volume just chosen", async () => {
  const { root, hear, wait } = await screen({ on: { "inglenook/board/play": () => ({}) } });
  hear({ playing: [song({ volume: 30 })] });
  press(root, "deck");
  const slide = keyed(root, "volume media_player.k");
  slide.value = "55";
  slide.press("change");
  hear({ playing: [song({ volume: 31 })] });
  assert.equal(keyed(root, "volume media_player.k").value, 55);
  await wait(4);
  hear({ playing: [song({ volume: 20 })] }); // turned down by somebody else
  assert.equal(keyed(root, "volume media_player.k").value, 20);
});

test("touching a note opens that page, with everything on it", async () => {
  const items = Array.from({ length: 30 }, (_, number) => ({ uid: `${number}`, text: `Thing ${number}` }));
  const list = (id) => [{ id, name: id, items }];
  const day = { date: "2027-01-12", meals: ["Fish pie"], events: [] };
  const { root, made } = await screen({ board: { ...BOARD, has_meals: true, days: [day, ...BOARD.days.slice(1)], chores: list("todo.chores"), shopping: list("todo.shopping") } });
  assert.match(root.querySelector(".sticky").textContent, /and 17 more/);
  for (const [note, page] of [[".sticky", "Shopping list"], [".index", "To do"], [".menu", "Meals"], [".planner", "This week"], [".page", "Nothing on today"]]) {
    root.elementsFromPoint = () => [root.querySelector(".wake"), root.querySelector(`${note} h2`) ?? root.querySelector(note)];
    root.querySelector(".cork").press("click", { detail: 1, clientX: 5, clientY: 5 });
    assert.equal(root.querySelector("h1").textContent, page);
    if (page === "Shopping list") assert.equal(root.querySelectorAll(".tick").length, 30);
    made._rest();
  }
  root.elementsFromPoint = () => [root.querySelector(".wake")];
  root.querySelector(".cork").press("click", { detail: 1 }); // bare cork
  assert.equal(root.querySelector('[aria-current="page"]').textContent.trim(), "Home");
  made._rest();
  root.querySelector(".cork").press(); // from a keyboard
  assert.equal(root.querySelector('[aria-current="page"]').textContent.trim(), "Home");
});

test("the player lies under the menu, and moves no note", async () => {
  const { root, hear } = await screen({ board: { ...BOARD, has_meals: true } });
  hear({ playing: [song()] });
  assert.ok(root.querySelector(".hang .deck"));
  assert.equal(root.querySelector(".board .deck"), null);
});
