// The family screen with no sign-in to Home Assistant. It gives board.js the little it
// needs of Home Assistant's own page. What it may do is decided by links.py, not here.
import "./board.js";

const key = location.hash.slice(1);
const waiting = new Map(); // what has been asked and not answered
const listening = new Map(); // kept, and asked for again if the connection drops
let socket = null;
let next = 1;
let ready = null;
let tellReady = null;
let pause = 1_000;
let board = null;
const cameras = {}; // the one being shown, with what it takes to show it

function waitForIt() {
  ready = new Promise((resolve) => (tellReady = resolve));
}

function told(title, words) {
  board?.remove();
  board = null;
  const box = document.createElement("div");
  box.className = "told";
  const heading = document.createElement("h1");
  const text = document.createElement("p");
  heading.textContent = title;
  text.textContent = words;
  box.append(heading, text);
  document.querySelector(".told")?.remove();
  document.body.append(box);
}

function connect() {
  socket = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/api/inglenook/screen`);
  socket.onopen = () => socket.send(JSON.stringify({ key }));
  socket.onmessage = ({ data }) => heard(JSON.parse(data));
  socket.onclose = ({ code }) => {
    for (const { reject } of waiting.values()) reject(new Error("The connection dropped"));
    waiting.clear();
    if (tellReady === null) waitForIt();
    if (code === 4003) return told("This screen’s link doesn’t work", "It may have been taken back. Sign in to Home Assistant, open Family screen, and choose “This screen” to make a new one.");
    setTimeout(connect, pause);
    pause = Math.min(pause * 2, 30_000);
  };
}

function heard(message) {
  if (message.type === "ready") {
    pause = 1_000;
    tellReady?.();
    tellReady = null;
    for (const [id, { ask }] of listening) socket.send(JSON.stringify({ ...ask, id }));
    if (!board) show(message.room);
    return;
  }
  if (message.type === "event") {
    const { camera, camera_state: state } = message.event;
    if (camera && state) cameras[camera] = { attributes: state };
    listening.get(message.id)?.hear(message.event);
    return;
  }
  const asked = waiting.get(message.id);
  if (!asked) return;
  waiting.delete(message.id);
  if (message.success) asked.resolve(message.result);
  else asked.reject(new Error(message.error.message));
}

async function callWS(ask) {
  await ready;
  return new Promise((resolve, reject) => {
    const id = next++;
    waiting.set(id, { resolve, reject });
    socket.send(JSON.stringify({ ...ask, id }));
  });
}

function show(room) {
  document.querySelector(".told")?.remove();
  board = document.createElement("inglenook-board");
  board.hass = {
    onTheWall: true,
    room,
    states: cameras,
    callWS,
    async fetchWithAuth(url) {
      const photo = await callWS({ type: "inglenook/board/photo", pin: decodeURIComponent(url.split("/").pop()) });
      if (!photo) return new Response(null, { status: 404 });
      return new Response(Uint8Array.from(atob(photo), (letter) => letter.charCodeAt(0)), { headers: { "Content-Type": "image/jpeg" } });
    },
    connection: {
      async subscribeMessage(hear, ask) {
        await ready;
        const id = next++;
        listening.set(id, { hear, ask });
        socket.send(JSON.stringify({ ...ask, id }));
        return () => {
          listening.delete(id);
          if (socket.readyState === WebSocket.OPEN) socket.send(JSON.stringify({ id: next++, type: "stop", subscription: id }));
        };
      },
    },
  };
  document.body.append(board);
}

waitForIt();
if (key) connect();
else told("This screen has no link", "Sign in to Home Assistant, open Family screen, and choose “This screen”.");
