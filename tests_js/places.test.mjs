// The places along the bottom of the family's screen, and everything that's inside Family.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { BOARD, browser, clock, load } from "./page.mjs";

const at = (time, title, who, ends) => ({ time, title, who, ends: ends ? `2027-01-12T${ends}:00Z` : null });
const list = (id, ...words) => ({ id, name: id, items: words.map((text, number) => ({ uid: `${number}`, text })) });
const [FIRST, SECOND] = BOARD.days;
const FULL = {
  ...BOARD, has_meals: true, everyone: ["Sam", "Ella"],
  days: [{ ...FIRST, meals: ["Fish pie"], events: [at("08:00", "Early club", ["Ella"], "09:00"), at("16:00", "Swimming", ["Ella"], "17:00"), at("19:30", "Choir", ["Sam"], "21:00")] },
    { ...SECOND, meals: ["Soup"], events: [at("09:00", "Dentist", ["Sam"])] }, { date: "2027-01-14", meals: [], events: [] }],
  chores: [list("Jobs", "Feed the cat", "Lay the table"), list("Bins", "Green bin", "Food bin")], shopping: [list("Food", "Milk", "Bread")],
};

async function screen({ board = FULL, wall = false, admin = false, now = "2027-01-12T10:00:00", gone = [], rest = false } = {}) {
  clock.now = Date.parse(now);
  const page = browser();
  let hear;
  await load("board.js", "7");
  const made = document.createElement("inglenook-board");
  made.hass = {
    onTheWall: wall, room: "kitchen", areas: {}, states: {}, user: { is_admin: admin },
    async callWS(ask) { if (ask.type === "inglenook/board") return board; if (ask.type === "inglenook/board/tick") return {}; throw new Error("none"); },
    async fetchWithAuth() { return { ok: true, blob: async () => ({}) }; },
    connection: { async subscribeMessage(does) { hear = does; return () => {}; } },
  };
  await page.wait(1);
  hear({ alerts: [], timers: [], done: [], camera: null, recipe: null, step: 0, keep: 0, ringing: null });
  window.location = { assign: (to) => gone.push(to) };
  const root = made.shadowRoot;
  if (!rest) root.querySelector(".wake").press();
  const keyed = (key) => root.querySelectorAll("[data-key]").find((each) => each.getAttribute("data-key") === key);
  return { ...page, made, root, gone, hear: (what) => hear(what), keyed, press: (key) => keyed(key).press(), title: () => root.querySelector("h1").textContent, body: () => root.querySelector(".body").textContent };
}
const places = (root) => root.querySelectorAll("nav button").map((each) => each.textContent.trim());

test("there are three places, and settings only for an administrator who's signed in", async () => {
  assert.deepEqual(places((await screen()).root), ["Home", "Calendar", "Family"]);
  assert.deepEqual(places((await screen({ wall: true, admin: true })).root), ["Home", "Calendar", "Family"]);
  const { root, press, gone } = await screen({ admin: true });
  assert.deepEqual(places(root), ["Home", "Calendar", "Family", "Settings"]);
  press("settings");
  assert.deepEqual(gone, ["/config/integrations/integration/inglenook"]);
});

test("Home says what's next, and not what's over", async () => {
  const { title, body, root } = await screen();
  assert.equal(title(), "Swimming at 16:00");
  assert.match(root.querySelector(".ahead").textContent, /For Ella/);
  assert.doesNotMatch(body(), /Early club/);
  assert.match(body(), /Fish pie/);
});

test("in the evening it's tomorrow's first thing, and tomorrow comes before the jobs", async () => {
  const day = await screen();
  assert.ok(day.body().indexOf("To do") < day.body().indexOf("Tomorrow"));
  const night = await screen({ now: "2027-01-12T21:30:00" });
  assert.equal(night.title(), "Dentist at 09:00 tomorrow");
  assert.ok(night.body().indexOf("Tomorrow") < night.body().indexOf("To do"));
});

test("Home never says there's nothing on when it couldn't look", async () => {
  const nothing = { ...FULL, days: FULL.days.map((day) => ({ ...day, events: [] })) };
  assert.equal((await screen({ board: nothing })).title(), "Nothing on today");
  const { title, body } = await screen({ board: { ...nothing, unread: true } });
  assert.equal(title(), "Your day");
  assert.match(body(), /couldn’t be read/);
});

test("Home shows the first three jobs, whichever list they're on, and says how many more", async () => {
  const { root, press, title } = await screen();
  assert.deepEqual(root.querySelectorAll(".tick").map((each) => each.textContent.trim()), ["Feed the cat", "Lay the table", "Green bin"]);
  assert.match(root.querySelector(".others").textContent, /^1 more/);
  press("more");
  assert.equal(title(), "To do");
  assert.equal(root.querySelectorAll(".tick").length, 4);
});

test("a page inside Family has one way back, and Family stays lit", async () => {
  const { root, press, title, keyed } = await screen();
  press("page9");
  assert.match(keyed("to To do").textContent, /4/);
  assert.match(keyed("to Meals").textContent, /Fish pie/);
  press("to Shopping list");
  assert.equal(title(), "Shopping list");
  assert.equal(root.querySelector('nav [aria-current="page"]').textContent.trim(), "Family");
  assert.equal(keyed("done"), undefined);
  press("family");
  assert.equal(title(), "Family");
});

test("ticking something off takes it from the count", async () => {
  const { press, keyed } = await screen();
  press("Jobs 0");
  press("page9");
  assert.match(keyed("to To do").textContent, /3/);
});

test("the calendar is the week or a day, for everyone or one person", async () => {
  const { press, body, title } = await screen();
  press("page1");
  assert.equal(title(), "This week");
  assert.match(body(), /Swimming.*Choir.*Dentist.*Nothing on Thursday/s);
  press("whose Ella");
  assert.match(body(), /Swimming/);
  assert.doesNotMatch(body(), /Choir|Dentist/);
  press("whose ");
  press("day");
  press("day1");
  assert.equal(title(), "Tomorrow");
  assert.match(body(), /Dentist/);
  assert.doesNotMatch(body(), /Swimming/);
  press("page0");
  press("page1");
  assert.equal(title(), "This week"); // as it was to begin with, for whoever comes next
});

test("somebody's own page has only theirs", async () => {
  const { press, title, body } = await screen();
  press("page9");
  press("person Sam");
  assert.equal(title(), "Sam");
  assert.match(body(), /Choir.*Dentist/s);
  assert.doesNotMatch(body(), /Swimming|Stars and stickers/);
});

test("a calendar that isn't a person has no face", async () => {
  const bins = { ...FULL, days: [{ ...FIRST, events: [at("18:00", "Bins out", ["Council"], "19:00")] }, SECOND] };
  const { root, press } = await screen({ board: bins });
  assert.equal(root.querySelectorAll(".disc").length, 0);
  press("page9");
  assert.deepEqual(root.querySelectorAll(".people button").map((each) => each.getAttribute("data-key")), ["person Sam", "person Ella"]);
});

test("a page asked for by its old name still opens, and one that isn't for asking doesn't", async () => {
  const { hear, title } = await screen();
  for (const [asked, shown] of [["week", "This week"], ["meals", "Meals"], ["chores", "To do"], ["shopping", "Shopping list"], ["today", "Swimming at 16:00"], ["person", "Swimming at 16:00"]]) {
    hear({ page: asked });
    assert.equal(title(), shown);
  }
});

test("a wall screen's Family has nothing that belongs to somebody signed in", async () => {
  const { press, body } = await screen({ wall: true });
  press("page9");
  assert.doesNotMatch(body(), /This screen|Guests|Stars and stickers/);
});

// The screen's looks and its own pages share one style sheet. A page's style that also fits something
// on a resting screen changes that too, which once pushed Thursday's dinner off the wall
test("no style for the pages in use reaches a resting screen", async () => {
  const styles = readFileSync(new URL("../custom_components/inglenook/screen/board.js", import.meta.url), "utf8");
  const [, section] = /\/\* In use: the app's look \*\/([\s\S]*?)\n\/\* The last ten seconds/.exec(styles);
  const names = new Set([...section.replace(/\/\*[\s\S]*?\*\//g, "").matchAll(/(?:^|[},]|\n)\s*\.([\w-]+)(?=[\s{,:.[>])/g)].map(([, name]) => name));
  for (const name of ["ahead", "others", "free", "which", "goes"]) assert.ok(names.has(name), name);
  const busy = { ...FULL, days: [FIRST, SECOND, ...FULL.days.slice(2)].map((day, number) => ({ ...day, meals: number ? [] : ["Fish pie"], events: Array.from({ length: 9 }, (_, each) => at("16:00", `Club ${each}`, ["Ella"])) })), chores: [list("Jobs", ...Array.from({ length: 20 }, (_, each) => `Job ${each}`))], soon: [{ date: "2027-01-22", title: "Science fair" }] };
  for (const look of [undefined, { scene: "winter", framed: true, party: true, title: "This week", days: {} }, { scene: "winter", party: true, title: "This week", days: {} }]) {
    const { made, hear, wait } = await screen({ board: { ...busy, look, everyone: ["Ella"], pins: [], from_phones: [{ id: "aa", title: "Swimming gala" }] }, rest: true });
    const resting = [];
    const see = () => resting.push(...[...made.shadowRoot.all()].flatMap((each) => each.classes ?? []));
    see();
    const timer = (id, left) => ({ id, owner: "ours", name: "pasta", left, paused: false, area: "kitchen", room: "Kitchen", here: true });
    const playing = (what) => ({ id: "media_player.k", what, on: true, title: "Paper Boats", by: "The Larks", name: "Speaker", room: "Kitchen", here: true, volume: 30, does: ["pause"], cover: null, others: [] });
    for (const what of ["music", "film"]) {
      hear({ alerts: [], timers: ["a", "b", "c", "d"].map((id, number) => timer(id, 600 + number)), done: [], playing: [playing(what)] });
      await wait(1);
      see();
    }
    if (!look) assert.ok(resting.includes("egg") && resting.includes("deck") && resting.includes("ticket"));
    assert.ok(resting.length > 10);
    assert.deepEqual([...new Set(resting)].filter((name) => names.has(name)), []);
  }
});
