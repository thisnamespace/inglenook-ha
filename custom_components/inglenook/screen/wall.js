// The family screen with no sign-in to Home Assistant. It gives board.js the little it
// needs of Home Assistant's own page. What it may do is decided by links.py, not here.
const age = new URL(import.meta.url).search; // the same for both files, so a browser can't mix old and new
await import(`./board.js${age}`);

const CLOSED = 4001;
const NOT_KNOWN = 4003;
const FULL = 4008;
const TOO_LONG_MS = 12_000;

const key = location.hash.slice(1);
const waiting = new Map(); // what has been asked and not answered
const listening = new Map(); // kept, and asked for again if the connection drops
let socket = null;
let ready = false;
let next = 1;
let pause = 1_000;
let board = null;
const cameras = {}; // the name of the one being shown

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
    ready = false;
    for (const { reject } of waiting.values()) reject(new Error("The connection dropped"));
    waiting.clear();
    if (code === NOT_KNOWN) return told("This screen\u2019s link doesn\u2019t work", "It may have been taken back, or its room may have gone. Sign in to Home Assistant, open Family screen, choose Family, and then \u201cThis screen\u201d to make a new one.");
    if (code === FULL) {
      told("This link is open on too many screens", "Close it on one of them, or make another link for this one. It will try again in a minute.");
      pause = 60_000;
    } else if (board) board.away?.(); // what's there stays up, and says it may be out of date
    else told("Can\u2019t reach home", "Home Assistant may be starting, or this isn\u2019t the home\u2019s own network. It keeps trying.");
    setTimeout(connect, code === CLOSED ? 1_000 : pause);
    pause = Math.min(pause * 2, 30_000);
  };
}

/** Once for each new version, or a browser that won't let go of an old file would never stop. */
function isOld(now) {
  if (!now || age === `?${now}`) return false;
  try {
    if (sessionStorage.getItem("inglenook-age") === String(now)) return false;
    sessionStorage.setItem("inglenook-age", String(now));
  } catch {
    return false;
  }
  return true;
}

function heard(message) {
  if (message.type === "ready") {
    if (isOld(message.age)) return location.reload();
    pause = 1_000;
    ready = true;
    next = Math.max(next, ...[...listening.keys()].map((id) => id + 1));
    for (const [id, { ask }] of listening) socket.send(JSON.stringify({ ...ask, id }));
    if (board) board.back?.();
    else show(message.room);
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

/** Now or not at all. Anything kept for later would be done hours after somebody asked. */
function callWS(ask) {
  if (!ready) return Promise.reject(new Error("Can\u2019t reach home just now"));
  return new Promise((resolve, reject) => {
    const id = next++;
    const late = setTimeout(() => {
      waiting.delete(id);
      reject(new Error("No answer"));
    }, TOO_LONG_MS);
    const done = (then) => (what) => {
      clearTimeout(late);
      then(what);
    };
    waiting.set(id, { resolve: done(resolve), reject: done(reject) });
    socket.send(JSON.stringify({ ...ask, id }));
  });
}

const bytes = (words) => Uint8Array.from(atob(words), (letter) => letter.charCodeAt(0));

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
      return new Response(bytes(photo), { headers: { "Content-Type": "image/jpeg" } });
    },
    /** One picture from the camera that's up in this room. */
    async frame() {
      const picture = await callWS({ type: "inglenook/board/frame" });
      if (!picture) throw new Error("No picture");
      return new Blob([bytes(picture)], { type: "image/jpeg" });
    },
    connection: {
      async subscribeMessage(hear, ask) {
        const id = next++;
        listening.set(id, { hear, ask });
        if (ready) socket.send(JSON.stringify({ ...ask, id }));
        return () => {
          listening.delete(id);
          if (ready) socket.send(JSON.stringify({ id: next++, type: "stop", subscription: id }));
        };
      },
    },
  };
  document.body.append(board);
}

if (key) connect();
else told("This screen has no link", "Sign in to Home Assistant, open Family screen, choose Family, and then \u201cThis screen\u201d.");
