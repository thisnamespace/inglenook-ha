// The page on the wall, run. What it says when it can't reach home, and what it asks for when it can.
import assert from "node:assert/strict";
import { test } from "node:test";
import { browser, load, sockets } from "./page.mjs";

async function wall(options) {
  sockets.length = 0;
  const page = browser(options);
  const heard = [];
  class Board extends HTMLElement {
    away() { heard.push("away"); }
    back() { heard.push("back"); }
  }
  page.define("inglenook-board", Board);
  await load("wall.js", "7", (text) => text.replace("await import(`./board.js${age}`);", ""));
  return { ...page, heard, board: () => page.body.querySelector("inglenook-board"), words: () => page.body.textContent };
}

async function connected(age = 7) {
  const page = await wall();
  sockets[0].opens();
  sockets[0].says({ type: "ready", room: "kitchen", age });
  return page;
}

test("it says who it is and shows the board", async () => {
  const { board } = await connected();
  assert.deepEqual(sockets[0].sent, [{ key: "a-key" }]);
  assert.equal(board().hass.room, "kitchen");
});

test("a home that can't be reached is said, and tried again", async () => {
  const { words, wait } = await wall();
  sockets[0].drops();
  assert.match(words(), /Can’t reach home/);
  await wait(2);
  assert.equal(sockets.length, 2);
});

test("while it's away nothing is kept for later", async () => {
  const { board, heard, wait } = await connected();
  sockets[0].drops();
  assert.deepEqual(heard, ["away"]);
  for (let n = 0; n < 60; n += 1) await assert.rejects(board().hass.callWS({ type: "inglenook/board" }));
  await wait(2);
  sockets[1].opens();
  sockets[1].says({ type: "ready", room: "kitchen", age: 7 });
  assert.deepEqual(sockets[1].sent, [{ key: "a-key" }]); // and not sixty questions at once
  assert.deepEqual(heard, ["away", "back"]);
});

test("it asks to hear again, with an id lower than anything it asks next", async () => {
  const { board, wait } = await connected();
  await board().hass.connection.subscribeMessage(() => {}, { type: "inglenook/board/listen" });
  sockets[0].drops();
  await wait(2);
  sockets[1].opens();
  sockets[1].says({ type: "ready", room: "kitchen", age: 7 });
  board().hass.callWS({ type: "inglenook/board" }).catch(() => {});
  const ids = sockets[1].sent.slice(1).map((each) => each.id);
  assert.equal(ids.length, 2);
  assert.ok(ids[0] < ids[1]);
  assert.equal(sockets[1].sent[1].type, "inglenook/board/listen");
});

test("a question with no answer gives up", async () => {
  const { board, wait } = await connected();
  const asked = assert.rejects(board().hass.callWS({ type: "inglenook/board" }), /No answer/);
  await wait(13);
  await asked;
});

test("a link that was taken back says so and stops", async () => {
  const { words, wait } = await wall();
  sockets[0].drops(4003);
  assert.match(words(), /link doesn’t work/);
  await wait(120);
  assert.equal(sockets.length, 1);
});

test("a link on too many screens isn't called a broken one", async () => {
  const { words, wait } = await wall();
  sockets[0].drops(4008);
  assert.match(words(), /too many screens/);
  await wait(30);
  assert.equal(sockets.length, 1);
  await wait(35);
  assert.equal(sockets.length, 2);
});

test("after an update it loads again, once", async () => {
  await connected(8);
  assert.equal(location.reloads, 1);
  sockets[0].says({ type: "ready", room: "kitchen", age: 8 });
  assert.equal(location.reloads, 1);
});

test("with no key it says what to do", async () => {
  const { words } = await wall({ key: "" });
  assert.match(words(), /no link/);
  assert.equal(sockets.length, 0);
});
