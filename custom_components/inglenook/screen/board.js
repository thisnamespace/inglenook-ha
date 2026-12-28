/* The family's screen. A corkboard while it's resting, and Inglenook's own plain look
 * once someone touches it.
 *
 * Everything on it is drawn as text, never as markup, because a calendar invitation or a
 * list item can be written by a stranger. Nothing is loaded from the internet.
 */
const PAGES = ["Today", "Week", "Meals", "Chores", "Shopping", "Pinned"];
const LONGEST_SIDE = 1800;
const TURN_MS = 30_000;
const MINUTES = [1, 3, 5, 10, 15, 20, 30, 45, 60];
const LAST_SECONDS = 10;
const RING_MS = 2 * 60_000;
const DONE_MS = 5 * 60_000;
const GONE_MS = 5_000; // past nought, with no word from home
const PINS = ["#C8322B", "#2A6FB0", "#E0A400", "#3E8E41", "#7A3FA0"];
const TILTS = [-0.9, 0.7, -0.6, 1, -0.8, 0.6];
const SVG = "http://www.w3.org/2000/svg";

const CSS = `
:host { position: fixed; inset: 0; z-index: 10; display: block; overflow: hidden; }
* { box-sizing: border-box; }
h1, h2, p, ul { margin: 0; padding: 0; }
ul { list-style: none; }
button { font: inherit; color: inherit; cursor: pointer; }

/* Resting: sizes follow the screen, so it reads the same on a tablet or a TV */
.cork { position: absolute; inset: 0; overflow: hidden; display: grid; gap: 1.5em 1.5em; padding: 1.3em 1.8em 1.5em;
  font-size: min(1.72vw, 2.55vh); line-height: 1.22; color: #26282B; background: #C89B67 center / cover;
  font-family: "Inglenook Hand", "Comic Sans MS", cursive; cursor: pointer; border: 0; width: 100%; text-align: left;
  grid-template-columns: minmax(0, 1.25fr) minmax(0, 1fr) minmax(0, .85fr); grid-template-rows: auto minmax(0, 1fr) auto; }
.marker { font-family: "Inglenook Marker", "Inglenook Hand", cursive; font-weight: 400; }
.card { position: relative; background: #FFFFFF; padding: 1.05em 1.1em .9em; box-shadow: 0 .3em .6em rgba(60, 30, 5, .42); min-width: 0; align-self: start; max-height: 100%; }
.card > .clip { overflow: hidden; }
.yellow { background: #FBE58A; }
.pin { position: absolute; top: -.6em; left: 50%; width: 1.4em; height: 1.6em; margin-left: -.7em; }
.head { grid-column: 1 / -1; display: flex; align-items: center; justify-content: space-between; }
.head .card { padding: .4em 1.5em .5em; }
.head h1 { font-size: 2em; line-height: 1.2; }
.head .clock { font-size: 2.1em; line-height: 1.2; font-variant-numeric: tabular-nums; }
.head .pin { left: 1em; }
.cork h2 { font-size: 1.3em; line-height: 1.25; margin-bottom: .2em; }
.cork li { display: flex; gap: .55em; padding: .22em 0; border-bottom: 2px solid #CBDCEB; font-size: 1.28em; }
.yellow li { border-color: #E3C95A; }
.cork li:last-child { border-bottom: 0; }
.time { flex: none; min-width: 2.9em; color: #55555A; font-variant-numeric: tabular-nums; }
.cork .who { color: #1D5C94; }
.column { display: flex; flex-direction: column; gap: 1.5em; min-width: 0; min-height: 0; }
.column .card { align-self: stretch; }
.side .card { flex: 0 1 auto; }
.cork.showing { grid-template-columns: minmax(0, 1fr) minmax(0, 1.05fr) minmax(0, .9fr); }
.showing li { font-size: 1.16em; }
/* The photo gets all the room there is, and its paper fits round it */
.flyers { container-type: size; min-width: 0; min-height: 0; display: flex; justify-content: center; align-items: flex-start; }
.flyer { position: relative; margin: 0; padding: .55em .55em .4em; background: #FFFFFF; box-shadow: 0 .3em .6em rgba(60, 30, 5, .42); }
.flyer img { display: block; margin: 0 auto; max-width: 100%; max-height: 60vh; max-width: calc(100cqw - 1.4em); max-height: calc(100cqh - 4.4em); }
.flyer p { margin-top: .3em; text-align: center; font-size: 1.25em; line-height: 1.2; }
.soon { grid-column: 1 / -1; display: grid; grid-template-columns: repeat(6, minmax(0, 1fr)); gap: 1em; }
.soon .card { padding: .75em .8em .6em; height: 9.4em; overflow: visible; }
.soon .clip { max-height: 100%; }
.soon h2 { font-size: 1.12em; font-weight: 400; font-family: inherit; border-bottom: 2px solid #D77A74; margin-bottom: .25em; }
.soon p { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.soon .roomy p { white-space: normal; }
.box { flex: none; width: .95em; height: .95em; margin-top: .16em; border: 2px solid currentColor; }
.quiet { color: #55555A; }

/* In use: the app's look */
.app { --page: #F2F2F7; --card: #FFFFFF; --sunk: #E9E9EE; --ink: #000000; --muted: #55555A; --line: #C6C6C8; --tile: #0E5A61; --on-tile: #FFFFFF; --tint: #0B4D53; --ember: #9A3410;
  position: absolute; inset: 0; display: flex; flex-direction: column; background: var(--page); color: var(--ink);
  font: 400 17px/22px system-ui, -apple-system, "SF Pro Text", Roboto, "Segoe UI", sans-serif; touch-action: pan-y; }
@media (prefers-color-scheme: dark) {
  .app { --page: #000000; --card: #1C1C1E; --sunk: #2C2C2E; --ink: #FFFFFF; --muted: #AEAEB2; --line: #38383A; --tile: #62C4C4; --on-tile: #06282B; --tint: #7FD3D2; --ember: #FFA27C; }
}
.top { display: flex; align-items: flex-end; justify-content: space-between; gap: 16px; padding: 24px 32px 12px; }
.top h1 { font-size: 34px; line-height: 41px; font-weight: 700; letter-spacing: -.4px; }
.top p { color: var(--muted); }
.plain { min-height: 44px; padding: 0 16px; border: 0; border-radius: 12px; background: var(--sunk); color: var(--tint); font-weight: 600; }
.body { flex: 1; min-height: 0; overflow-y: auto; padding: 8px 32px 24px; }
.cols { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(340px, 100%), 1fr)); gap: 24px; align-items: start; }
.group h2 { margin: 0 16px 8px; font-size: 15px; line-height: 20px; font-weight: 600; color: var(--muted); }
.group ul, .group .empty { background: var(--card); border-radius: 16px; overflow: hidden; }
.group .empty { padding: 15px 16px; color: var(--muted); }
.group li { display: flex; align-items: center; gap: 14px; min-height: 52px; padding: 8px 16px; font-size: 20px; line-height: 25px; }
.group li.tap { padding: 0; }
.group li + li { border-top: 1px solid var(--line); }
.app .time { min-width: 54px; font-size: 17px; color: var(--muted); }
.app .who { display: block; font-size: 15px; line-height: 20px; color: var(--muted); }
.tick { display: flex; align-items: center; gap: 14px; width: 100%; min-height: 56px; padding: 8px 16px; border: 0; background: transparent; text-align: left; }
.tick .ring { flex: none; width: 26px; height: 26px; border: 2px solid #77777C; border-radius: 50%; }
.tick[aria-pressed="true"] { color: var(--muted); text-decoration: line-through; }
.tick[aria-pressed="true"] .ring { border-color: var(--tile); background: var(--tile); box-shadow: inset 0 0 0 5px var(--card); }
.notice { margin: 0 0 16px; padding: 12px 16px; border-radius: 16px; background: var(--card); color: var(--ember); }
nav { display: grid; grid-auto-flow: column; grid-auto-columns: minmax(0, 1fr); gap: 8px; padding: 10px 24px 14px; border-top: 1px solid var(--line); background: var(--card); }
nav button { min-height: 52px; border: 0; border-radius: 12px; background: transparent; color: var(--ink); font-weight: 600; }
nav button[aria-current="page"] { background: var(--tile); color: var(--on-tile); }
.photo { display: block; width: 100%; padding: 0; border: 0; border-radius: 16px; overflow: hidden; background: var(--card); color: var(--ink); text-align: left; }
.photo img { display: block; width: 100%; height: 240px; object-fit: cover; object-position: 50% 0; background: var(--sunk); }
.photo span { display: block; padding: 10px 16px 0; font-size: 20px; line-height: 25px; }
.photo span + span { padding: 0 16px 12px; font-size: 15px; line-height: 20px; color: var(--muted); }
.strong { min-height: 44px; padding: 0 20px; border: 0; border-radius: 12px; background: var(--tile); color: var(--on-tile); font-weight: 600; }
.strong:disabled { opacity: .5; }
.over { position: absolute; inset: 0; z-index: 2; display: flex; flex-direction: column; gap: 16px; padding: 24px 32px; background: var(--page); overflow-y: auto; }
.over > img { flex: 1 1 200px; min-height: 160px; max-width: 100%; object-fit: contain; }
.over .buttons { display: flex; flex-wrap: wrap; justify-content: center; gap: 12px; }
.camera { z-index: 3; }
.camera .over { background: #000000; }
.camera strong { color: #FFFFFF; }
.form { width: min(560px, 100%); margin: 0 auto; display: flex; flex-direction: column; gap: 16px; }
.form label { display: flex; flex-direction: column; gap: 6px; font-weight: 600; }
.form input, .form select { font: inherit; font-weight: 400; min-height: 48px; width: 100%; padding: 8px 14px; border: 1px solid #77777C; border-radius: 12px; background: var(--card); color: var(--ink); }
.form img { max-height: 260px; object-fit: contain; }
.form p { color: var(--muted); font-size: 15px; line-height: 20px; }
.head { gap: 1em; }
.head .timers { flex: 1; min-width: 0; display: flex; justify-content: center; gap: 1em; }
.head .timers .card { padding: .5em 1.1em .45em; text-align: center; align-self: center; }
.head .timers .card p { font-size: 1.1em; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; max-width: 11em; }
.left { font-variant-numeric: tabular-nums; }
.head .left { display: block; font-size: 1.9em; line-height: 1.1; }
.app .timers { display: flex; flex-wrap: wrap; gap: 12px; padding: 0 32px 8px; }
.app .timers:empty { display: none; }
.running { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 12px; padding: 10px 12px 10px 18px; border-radius: 16px; background: var(--card); }
.running .left { font-size: 30px; line-height: 36px; font-weight: 700; min-width: 92px; }
.running .name { min-width: 84px; font-weight: 600; }
.running .name span { display: block; font-size: 15px; line-height: 20px; font-weight: 400; color: var(--muted); }
.minutes { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px; }
.minutes button { min-height: 60px; font-size: 20px; }
.done { position: absolute; left: 50%; bottom: 32px; z-index: 4; transform: translateX(-50%); width: min(620px, calc(100% - 32px)); top: auto; right: auto; display: flex; flex-direction: row; align-items: center; justify-content: space-between; gap: 16px;
  padding: 20px 24px; border-radius: 20px; background: var(--tile); color: var(--on-tile); box-shadow: 0 10px 40px rgba(0, 0, 0, .4); }
.done strong { font-size: 30px; line-height: 36px; overflow-wrap: anywhere; min-width: 0; }
.done .plain { flex: none; min-height: 56px; padding: 0 24px; font-size: 20px; }
.done .count { font-size: 44px; line-height: 48px; font-weight: 700; min-width: 56px; text-align: center; font-variant-numeric: tabular-nums; }
.done .buttons { display: flex; flex-wrap: wrap; justify-content: center; gap: 12px; }
.camera ~ .done { top: 24px; bottom: auto; } /* clear of its Close button */
/* The last ten seconds, and the end, take over the screen */
.done.big { inset: 0; width: auto; transform: none; flex-direction: column; justify-content: center; gap: 28px; padding: 32px; border-radius: 0; text-align: center; }
.done.big strong { font-size: min(9vw, 72px); line-height: 1.15; }
.done.big .count { font-size: min(52vw, 48vh); line-height: 1; }
@media (prefers-reduced-motion: no-preference) {
  .done.big .count { animation: beat 1s ease-out infinite; }
  @keyframes beat { from { transform: scale(1.12); } 40% { transform: scale(1); } }
}
.ending .left { color: #B3261E; }
@media (prefers-color-scheme: dark) { .running.ending .left { color: #FF8A80; } }
.recipe { flex: 1; min-height: 0; overflow-y: auto; display: grid; grid-template-columns: minmax(260px, 1fr) minmax(0, 1.7fr); gap: 24px; align-items: start; padding: 8px 32px 24px; }
.recipe li { font-size: 21px; line-height: 28px; }
.recipe .step { align-items: flex-start; padding: 14px 16px; font-size: 21px; line-height: 29px; }
.recipe .step b { flex: none; min-width: 28px; color: var(--muted); font-variant-numeric: tabular-nums; }
.recipe .step[aria-current="step"] { background: var(--tile); color: var(--on-tile); font-size: 26px; line-height: 35px; }
.recipe .step[aria-current="step"] b { color: inherit; }
.recipe .notice { grid-column: 1 / -1; margin: 0; }
.foot { display: flex; justify-content: center; flex-wrap: wrap; gap: 12px; padding: 12px 24px 16px; border-top: 1px solid var(--line); background: var(--card); }
.foot button { min-height: 56px; min-width: 150px; font-size: 20px; }
button:focus-visible, input:focus-visible, select:focus-visible { outline: 3px solid var(--tint, #0E5A61); outline-offset: 2px; }
.done button:focus-visible, .alert button:focus-visible { outline-color: #FFFFFF; }
/* All over the corkboard, and under nothing, so a touch anywhere wakes it */
.wake { position: absolute; inset: 0; border: 0; padding: 0; background: transparent; }
.wake:focus-visible { outline-offset: -8px; }
.alert { position: absolute; inset: 0; z-index: 5; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 28px; padding: 32px; text-align: center; background: #A31515; color: #FFFFFF; }
.alert p { font: 700 min(6vw, 54px)/1.2 system-ui, sans-serif; margin: 0; max-width: 22em; }
/* Once seen, a strip along the top, and everything else moves down to make room */
.alert.small { inset: 0 0 auto 0; height: 56px; box-sizing: border-box; padding: 0 24px; gap: 0; overflow: hidden; }
.alert.small p { font-size: 20px; line-height: 26px; max-width: 100%; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
:host([warned]) > .cork, :host([warned]) > .app { top: 56px; }
.alert .plain { font-family: system-ui, sans-serif; background: #FFFFFF; color: #7A0F0F; min-height: 56px; padding: 0 28px; font-size: 20px; }
@media (max-aspect-ratio: 1/1) {
  .cork { font-size: min(2.7vw, 1.75vh); grid-template-columns: repeat(2, minmax(0, 1fr)); grid-template-rows: auto auto minmax(0, 1fr) auto; }
  .cork.showing { font-size: min(2.3vw, 1.42vh); grid-template-columns: repeat(2, minmax(0, 1fr)); grid-template-rows: auto auto minmax(0, 1fr) auto; }
  .flyers { grid-column: 1 / -1; order: 1; }
  .showing .soon { order: 2; }
  .showing .soon .card { height: 8.6em; }
  .cork:not(.showing) .side { grid-column: 1 / -1; flex-direction: row; }
  .cork:not(.showing) .side .card { align-self: flex-start; }
  .soon { grid-template-columns: repeat(3, minmax(0, 1fr)); }
  .recipe { grid-template-columns: minmax(0, 1fr); }
}
@media (max-width: 600px) {
  .top { flex-direction: column; align-items: flex-start; padding: 16px 16px 8px; }
  .body, .over, .recipe, .app .timers { padding-left: 16px; padding-right: 16px; }
  .top > div:last-child { flex-wrap: wrap; }
  .foot button { min-width: 0; flex: 1; }
  nav { gap: 2px; padding: 8px 6px 10px; }
  nav button { padding: 0; font-size: 13px; line-height: 18px; }
}
`;

/** An element. Children are other elements or words, and words are only ever text. */
function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(props)) {
    if (name === "onclick") node.addEventListener("click", value);
    else if (name.startsWith("on")) node.addEventListener(name.slice(2), value);
    else if (name === "style") Object.assign(node.style, value);
    else if (value !== undefined && value !== null) node.setAttribute(name, value);
  }
  node.append(...children.flat(Infinity).filter((child) => child !== null && child !== undefined));
  return node;
}

function pin(number) {
  const svg = document.createElementNS(SVG, "svg");
  svg.setAttribute("viewBox", "0 0 36 42");
  svg.setAttribute("class", "pin");
  svg.setAttribute("aria-hidden", "true");
  const shapes = [
    ["ellipse", { cx: 22, cy: 34, rx: 10, ry: 5, fill: "rgba(50,25,5,.38)" }],
    ["circle", { cx: 17, cy: 16, r: 13, fill: PINS[number % PINS.length] }],
    ["circle", { cx: 13, cy: 10, r: 4, fill: "rgba(255,255,255,.7)" }],
  ];
  for (const [name, sizes] of shapes) {
    const shape = document.createElementNS(SVG, name);
    for (const [key, value] of Object.entries(sizes)) shape.setAttribute(key, value);
    svg.append(shape);
  }
  return svg;
}

const dayOf = (iso) => new Date(`${iso}T12:00:00`);
const said = (date, how) => date.toLocaleDateString("en-GB", how);

class InglenookBoard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._page = null; // null is the corkboard
    this._done = new Map(); // ticked here, and kept in view until it rests
    this._timers = [];
    this._photos = new Map(); // each pinned photo, once it has been fetched
    this._form = null; // a photo being pinned
    this._looking = null; // a photo being looked at
    this._counting = []; // every timer running at home, from Home Assistant
    this._mine = new Set(); // the ones started here, which this screen rings for
    this._recipe = null; // what's being cooked in this room
    this._had = new Set(); // ingredients ticked, on this screen only
    this._alerts = []; // detectors going off now
    this._woke = () => document.visibilityState === "visible" && this._stayAwake();
  }

  set panel(panel) {
    this._files = panel.config.files;
  }

  set hass(hass) {
    const first = !this._hass;
    const before = this._hass;
    this._hass = hass;
    if (first) this._start();
    else if (this._lists().some((id) => before.states[id] !== hass.states[id])) this._soon();
  }

  connectedCallback() {
    if (this._hass && !this._timers.length) this._start();
  }

  disconnectedCallback() {
    this._timers.forEach(clearInterval);
    this._timers = [];
    clearTimeout(this._restTimer);
    clearTimeout(this._soonTimer);
    this._stopRinging();
    this._show(null);
    document.removeEventListener("visibilitychange", this._woke);
    this._stopListening?.then((stop) => stop()).catch(() => {});
    this._stopListening = null;
    this._awake?.release?.().catch(() => {});
  }

  _start() {
    if (!this._files) this._files = "/inglenook_screen";
    for (const [name, file] of [["Inglenook Hand", "patrick-hand"], ["Inglenook Marker", "permanent-marker"]]) {
      if (![...document.fonts].some((font) => font.family.includes(name))) {
        const font = new FontFace(name, `url(${this._files}/fonts/${file}.woff2)`);
        document.fonts.add(font);
        font.load().catch(() => {});
      }
    }
    this._read();
    this._listen();
    this._timers = [setInterval(() => this._read(), 60_000), setInterval(() => this._clock(), 5_000), setInterval(() => this._count(), 250)];
    this._stayAwake();
    // A browser lets go of this whenever the page is hidden, and never takes it up again
    document.addEventListener("visibilitychange", this._woke);
  }

  /** The connection has gone. What's up stays up, and says so. */
  away() {
    if (this._lost) return;
    this._lost = true;
    if (!this._form) this._draw();
  }

  back() {
    this._read();
  }

  /** Which room this screen is in is kept in this browser only. */
  get _room() {
    if (this._hass?.onTheWall) return this._hass.room;
    try {
      return localStorage.getItem("inglenook-room") || null;
    } catch {
      return null;
    }
  }

  _listen() {
    this._stopListening?.then((stop) => stop()).catch(() => {});
    this._stopListening = this._hass.connection.subscribeMessage((what) => this._heard(what), { type: "inglenook/board/listen", room: this._room });
    this._stopListening.catch(() => {});
  }

  _heard(what) {
    if ("changed" in what) this._soon();
    if ("camera" in what) this._show(what.camera);
    if ("alerts" in what) this._alerting(what.alerts);
    if ("timers" in what) this._timing(what);
    if ("recipe" in what) this._cook(what);
    if ("ringing" in what) this._ringingNow(what.ringing);
    if (!what.page || this._form) return; // nobody loses what they were typing
    if (what.page === "rest") this._rest();
    else if (what.page === "timers") this._setTimer();
    else {
      const page = PAGES.findIndex((name) => name.toLowerCase() === what.page);
      this._open(page > 0 && (this._board?.pins || PAGES[page] !== "Pinned") ? page : 0);
    }
  }

  _show(camera) {
    if (!camera && !this._camera) return;
    this._camera?.remove();
    this._camera = null;
    this._watching = null;
    if (camera) for (const each of [this._alarm, this._called]) each?.classList.remove("big");
    if (!camera) return this._draw();
    const state = this._hass.states[camera];
    const name = state?.attributes.friendly_name ?? "Camera";
    const trouble = el("p", { class: "notice", role: "alert", style: { display: "none" } }, "The picture isn’t coming through. Please go and check yourself.");
    const fail = () => (trouble.style.display = "");
    const image = el("img", { alt: name, onerror: fail });
    if (this._hass.frame) this._frames(image, trouble);
    else if (state) image.src = `/api/camera_proxy_stream/${camera}?token=${state.attributes.access_token}`;
    else fail();
    const close = () => {
      this._show(null);
      this._hass.callWS({ type: "inglenook/board/hide_camera", room: this._room }).catch(() => {});
    };
    this._camera = el("div", { class: "app camera", role: "dialog", "aria-label": name }, el("div", { class: "over" }, trouble, image,
      el("div", { class: "buttons" }, el("strong", { style: { alignSelf: "center" } }, name), el("button", { type: "button", class: "strong", onclick: close }, "Close"))));
    this.shadowRoot.insertBefore(this._camera, this._last ?? this._alarm ?? this._called ?? null);
  }

  /** On a wall, one picture at a time over the screen's own link. */
  async _frames(image, trouble) {
    const watching = (this._watching = {});
    let failed = 0;
    let shown = null;
    while (this._watching === watching) {
      const asked = Date.now();
      try {
        const picture = URL.createObjectURL(await this._hass.frame());
        if (shown) URL.revokeObjectURL(shown);
        image.src = shown = picture;
        failed = 0;
      } catch {
        failed += 1;
      }
      // A still picture that looks live is worse than none
      trouble.style.display = failed > 2 ? "" : "none";
      image.style.opacity = failed > 2 ? ".25" : "";
      await new Promise((done) => setTimeout(done, failed ? 1_000 : Math.max(50, 400 - (Date.now() - asked))));
    }
    if (shown) URL.revokeObjectURL(shown);
  }

  // --- smoke, gas and the like ----------------------------------------------

  /** Over everything, on every screen. "OK" makes it small, and it goes when the detector stops. */
  _alerting(alerts) {
    const more = alerts.some((each) => !this._alerts.includes(each));
    this._alerts = alerts;
    if (more) this._seen = false;
    this._siren?.remove();
    this._siren = alerts.length
      ? el("div", { class: `alert${this._seen ? " small" : ""}`, role: "alert" }, this._seen ? el("p", {}, alerts.map((each) => `${each.split(". ")[0].replace(/\.$/, "")}.`).join(" ")) : alerts.map((each) => el("p", {}, each)),
        this._seen ? null : el("button", { type: "button", class: "plain", "data-key": "seen", onclick: () => { this._seen = true; this._alerting(this._alerts); } }, "OK"))
      : null;
    if (this._siren) this.shadowRoot.append(this._siren);
    if (this._siren && this._seen) this.setAttribute("warned", "");
    else this.removeAttribute("warned");
  }

  // --- timers ---------------------------------------------------------------

  /** Home Assistant says when one starts, changes or ends. The counting down is done here. */
  _timing({ timers, done }) {
    this._counting = timers.map((timer) => ({ ...timer, due: Date.now() + timer.left * 1000 }));
    for (const old of this.shadowRoot.querySelectorAll(".timers")) old.replaceWith(this._running(old.hasAttribute("data-cork")));
    this._count();
    const finished = (done ?? []).filter((timer) => this._isHere(timer));
    if (finished.length) this._finished(finished);
  }

  _count() {
    // Home says when one ends. If it couldn't, a nought shouldn't stay up for ever
    const gone = this._counting.filter((timer) => !timer.paused && Date.now() - timer.due > GONE_MS);
    if (gone.length) {
      this._counting = this._counting.filter((timer) => !gone.includes(timer));
      const here = gone.filter((timer) => this._isHere(timer));
      if (this._lost && here.length) this._finished(here); // it has still finished, whoever can say so
      for (const old of this.shadowRoot.querySelectorAll(".timers")) old.replaceWith(this._running(old.hasAttribute("data-cork")));
    }
    for (const place of this.shadowRoot.querySelectorAll(".left")) {
      const timer = this._counting.find((each) => each.id === place.getAttribute("data-id"));
      if (!timer) continue;
      const left = secondsLeft(timer);
      const words = countdown(left);
      if (place.textContent !== words) place.textContent = words;
      place.closest(".running, .card")?.classList.toggle("ending", !timer.paused && left <= LAST_SECONDS);
    }
    this._lastSeconds();
  }

  /** Is it this room's to show? One started here always is. */
  _isHere(timer) {
    return this._mine.has(timer.id) || timer.here;
  }

  /** The last ten seconds of a timer, large enough to see across the room. */
  _lastSeconds() {
    const timer = this._counting.find((each) => !each.paused && secondsLeft(each) <= LAST_SECONDS && this._isHere(each));
    if (!timer || this._alarm) {
      this._last?.remove();
      this._last = null;
      return;
    }
    if (this._last?.getAttribute("data-id") !== timer.id) {
      this._last?.remove();
      this._last = el("div", { class: "app done", role: "timer", "data-id": timer.id, "aria-label": this._timerName(timer) },
        el("strong", {}, this._timerName(timer)), el("span", { class: "count" }),
        el("div", { class: "buttons" },
          el("button", { type: "button", class: "plain", onclick: () => this._changeTimer(timer, "add") }, "Add a minute"),
          el("button", { type: "button", class: "plain", onclick: () => this._changeTimer(timer, "cancel") }, "Cancel")));
      this.shadowRoot.append(this._last);
    }
    this._last.classList.toggle("big", this._canTakeOver());
    this._last.querySelector(".count").textContent = String(Math.max(0, Math.ceil(secondsLeft(timer))));
  }

  /** Not over the baby monitor, or over what someone is typing. */
  _canTakeOver() {
    return !this._camera && !this._form && !this._setting;
  }

  _running(cork) {
    if (cork) {
      return el("div", { class: "timers", "data-cork": "" }, this._counting.slice(0, 3).map((timer, number) => this._card(number + 3, "yellow",
        el("span", { class: "left marker", "data-id": timer.id }), el("p", {}, this._timerName(timer) + (timer.paused ? ", paused" : "")))));
    }
    const press = (timer, what) => () => this._changeTimer(timer, what);
    return el("div", { class: "timers" }, this._counting.map((timer) => {
      const name = this._timerName(timer);
      return el("section", { class: "running", "aria-label": name },
        el("span", { class: "left", role: "timer", "data-id": timer.id }),
        el("div", { class: "name" }, name, el("span", {}, timer.paused ? "Paused" : timer.name ? timer.room : "")),
        el("button", { type: "button", class: "plain", "data-key": `p${timer.id}`, onclick: press(timer, timer.paused ? "go" : "pause") }, timer.paused ? "Carry on" : "Pause"),
        el("button", { type: "button", class: "plain", "data-key": `a${timer.id}`, onclick: press(timer, "add") }, "Add a minute"),
        el("button", { type: "button", class: "plain", "data-key": `c${timer.id}`, onclick: press(timer, "cancel") }, "Cancel"));
    }));
  }

  _timerName(timer) {
    return timer.name ? timer.name[0].toUpperCase() + timer.name.slice(1) : timer.room ? `${timer.room} timer` : "Timer";
  }

  async _changeTimer(timer, what) {
    try {
      await this._hass.callWS({ type: "inglenook/board/timer", do: what, timer: timer.id, owner: timer.owner });
    } catch {
      if (this._lost) this._say("That didn\u2019t work. Can\u2019t reach home just now.");
      // Or it had just finished, and the screen is about to hear so
    }
  }

  _say(words) {
    this._trouble = words;
    this._draw();
    this._trouble = null;
  }

  async _startTimer(minutes) {
    if (!(minutes > 0)) return;
    // A browser lets a page make a sound only after a touch, and this is one
    this._sound ??= window.AudioContext ? new AudioContext() : null;
    this._sound?.resume().catch(() => {});
    const setting = this._setting;
    try {
      const { timer } = await this._hass.callWS({ type: "inglenook/board/timer", do: "start", seconds: Math.round(minutes * 60), name: setting.name, room: this._room });
      this._mine.add(timer);
      this._setting = null;
    } catch {
      setting.trouble = "That timer didn’t start. Please try again.";
    }
    this._draw();
  }

  _setTimer() {
    this._setting = { name: "", minutes: "" };
    this._settings = false;
    this._looking = null;
    if (this._page === null) this._page = 0;
    this._draw();
    this._inUse();
  }

  _timerForm() {
    const setting = this._setting;
    return el("div", { class: "over", role: "dialog", "aria-label": "Timers" }, el("div", { class: "form" },
      el("h1", { style: { fontSize: "28px", lineHeight: "34px" } }, "Timers"),
      setting.trouble ? el("p", { class: "notice", role: "alert", style: { margin: "0" } }, setting.trouble) : null,
      this._running(false),
      el("label", {}, "What is it for? You can leave this out", withValue(el("input", { type: "text", maxlength: "40", placeholder: "Pasta", "data-key": "timer-name", oninput: (event) => (setting.name = event.target.value) }), setting.name)),
      el("div", { class: "minutes" }, MINUTES.map((minutes) => el("button", { type: "button", class: "plain", "data-key": `m${minutes}`, onclick: () => this._startTimer(minutes) }, minutes === 60 ? "1 hour" : `${minutes} min`))),
      el("label", {}, "Or how many minutes?", withValue(el("input", { type: "number", min: "1", max: "1440", inputmode: "numeric", "data-key": "timer-minutes", oninput: (event) => (setting.minutes = event.target.value) }), setting.minutes)),
      el("div", { class: "buttons" },
        el("button", { type: "button", class: "plain", "data-key": "cancel", onclick: () => { this._setting = null; this._draw(); } }, "Close"),
        el("button", { type: "button", class: "strong", "data-key": "start", onclick: () => this._startTimer(Math.min(1440, Number(setting.minutes))) }, "Start"))));
  }

  _finished(timers) {
    this._stopRinging();
    this._last?.remove();
    this._last = null;
    const names = timers.map((timer) => this._timerName(timer)).join(" and ");
    const stop = () => this._stopRinging();
    this._alarm = el("div", { class: `app done${this._canTakeOver() ? " big" : ""}`, role: "alert" }, el("strong", {}, timers.length > 1 ? `${names} are done` : `${names} is done`), el("button", { type: "button", class: "plain", onclick: stop }, "OK"));
    this.shadowRoot.append(this._alarm);
    this._alarmTimer = setTimeout(stop, DONE_MS);
    // A speaker rings for its own timers. This rings only for one started here
    if (!timers.some((timer) => this._mine.delete(timer.id)) || !this._sound) return;
    const until = Date.now() + RING_MS;
    const ring = () => {
      if (Date.now() > until) return clearInterval(this._ringing);
      for (const [note, wait] of [[784, 0], [988, 0.22]]) {
        const tone = this._sound.createOscillator();
        const volume = this._sound.createGain();
        const start = this._sound.currentTime + wait;
        tone.frequency.value = note;
        volume.gain.setValueAtTime(0.0001, start);
        volume.gain.exponentialRampToValueAtTime(0.35, start + 0.02);
        volume.gain.exponentialRampToValueAtTime(0.0001, start + 0.6);
        tone.connect(volume).connect(this._sound.destination);
        tone.start(start);
        tone.stop(start + 0.65);
      }
    };
    ring();
    this._ringing = setInterval(ring, 1800);
  }

  /** An alarm or reminder going off on this room's speaker. The speaker makes the sound. */
  _ringingNow(now) {
    this._called?.remove();
    this._called = null;
    if (!now) return;
    const say = (what) => {
      this._ringingNow(null);
      this._hass.callWS({ type: "inglenook/board/ring", room: this._room, do: what }).catch(() => {});
    };
    this._called = el("div", { class: `app done${this._canTakeOver() ? " big" : ""}`, role: "alert" }, el("strong", {}, now.words),
      el("div", { class: "buttons" }, el("button", { type: "button", class: "strong", onclick: () => say("snooze") }, "Snooze"), el("button", { type: "button", class: "plain", onclick: () => say("stop") }, now.kind === "alarm" ? "Stop" : "Done")));
    this.shadowRoot.append(this._called);
  }

  _stopRinging() {
    clearInterval(this._ringing);
    clearTimeout(this._alarmTimer);
    this._alarm?.remove();
    this._alarm = null;
  }

  // --- a recipe -------------------------------------------------------------

  _cook({ recipe, step, keep }) {
    clearTimeout(this._cookTimer);
    if (recipe?.title !== this._recipe?.title) this._had.clear();
    this._recipe = recipe;
    this._step = step;
    this._cooking = Boolean(recipe);
    if (recipe) this._cookTimer = setTimeout(() => this._cook({ recipe: null }), keep * 1000);
    else this._inUse();
    if (this._form) return; // nobody loses what they were typing
    this._setting = null;
    this._settings = false;
    this._draw();
    this.shadowRoot.querySelector('[aria-current="step"]')?.scrollIntoView({ block: "nearest" });
  }

  _goTo(step) {
    this._hass.callWS({ type: "inglenook/board/step", room: this._room, step }).catch(() => {});
  }

  _recipeView() {
    const { title, serves, time, ingredients, steps, sites } = this._recipe;
    const here = this._step;
    const tick = (number) => () => {
      if (!this._had.delete(number)) this._had.add(number);
      this._draw();
    };
    return el("div", { class: "app" },
      el("header", { class: "top" },
        el("div", {}, el("h1", {}, title), el("p", {}, [serves && `Serves ${serves}`, time, sites.length && `From ${sites.join(" and ")}`].filter(Boolean).join(", "))),
        el("div", { style: { display: "flex", gap: "12px" } },
          el("button", { type: "button", class: "plain", "data-key": "timer", onclick: () => this._setTimer() }, "Timer"),
          el("button", { type: "button", class: "plain", "data-key": "else", onclick: () => { this._cooking = false; this._open(0); } }, "Look at something else"),
          el("button", { type: "button", class: "plain", "data-key": "away", onclick: () => this._goTo(null) }, "Put it away"))),
      this._running(false),
      el("main", { class: "recipe body" },
        el("p", { class: "notice" }, "Written by an AI, and it can’t check for allergies. Look through the ingredients, and check meat, fish and eggs are cooked."),
        el("section", { class: "group" }, el("h2", {}, "Ingredients"), el("ul", {}, ingredients.map((item, number) => el("li", { class: "tap" },
          el("button", { type: "button", class: "tick", "aria-pressed": String(this._had.has(number)), "data-key": `i${number}`, onclick: tick(number) }, el("span", { class: "ring", "aria-hidden": "true" }), el("span", {}, item)))))),
        el("section", { class: "group" }, el("h2", {}, "Steps"), el("ul", {}, steps.map((step, number) => el("li", { class: "tap" },
          el("button", { type: "button", class: "tick step", "aria-current": number === here ? "step" : null, "data-key": `s${number}`, onclick: () => this._goTo(number) }, el("b", {}, String(number + 1)), el("span", {}, step))))))),
      el("footer", { class: "foot" },
        el("button", { type: "button", class: "plain", "data-key": "back", disabled: here === 0 ? "" : null, onclick: () => this._goTo(here - 1) }, "Back a step"),
        el("button", { type: "button", class: "strong", "data-key": "next", disabled: here >= steps.length - 1 ? "" : null, onclick: () => this._goTo(here + 1) }, "Next step")));
  }

  /** Browsers allow this only on a secure address. A tablet's own setting does the rest. */
  _stayAwake() {
    if (this._awake && !this._awake.released) return;
    navigator.wakeLock?.request("screen").then((lock) => (this._awake = lock)).catch(() => {});
  }

  _lists() {
    return [...(this._board?.chores ?? []), ...(this._board?.shopping ?? [])].map((list) => list.id);
  }

  _soon() {
    clearTimeout(this._soonTimer);
    this._soonTimer = setTimeout(() => this._read(), 400);
  }

  async _read() {
    try {
      const board = await this._hass.callWS({ type: "inglenook/board" });
      const changed = JSON.stringify(board) !== JSON.stringify(this._board) || this._lost;
      this._board = board;
      this._lost = false;
      this._tidyPhotos();
      if (changed && !this._form) this._draw(); // nobody loses what they were typing
    } catch {
      const was = this._lost;
      this._lost = true;
      if (!was && !this._form) this._draw();
    }
  }

  // --- moving about ---------------------------------------------------------

  _open(page) {
    this._page = page;
    this._looking = null;
    this._settings = false;
    this._setting = null;
    this._cooking = false;
    this._draw();
    this._inUse();
  }

  /** Back to the corkboard. Left alone while something is cooking, it's back to that. */
  _rest(leftAlone = false) {
    clearTimeout(this._restTimer);
    this._setting = null;
    this._cooking = leftAlone && Boolean(this._recipe);
    this._page = null;
    this._form = null;
    this._looking = null;
    this._settings = false;
    this._done.clear();
    this._draw();
    this._read();
  }

  _inUse() {
    clearTimeout(this._restTimer);
    this._restTimer = setTimeout(() => this._rest(true), (this._form ? 600 : this._board?.rest_after ?? 120) * 1000);
  }

  _leave() {
    window.location.assign("/");
  }

  async _tick(list, item, done) {
    this._done.set(`${list.id} ${item.uid}`, { list: list.id, item, done });
    this._draw();
    try {
      await this._hass.callWS({ type: "inglenook/board/tick", list: list.id, uid: item.uid, done });
    } catch {
      this._done.delete(`${list.id} ${item.uid}`);
      this._trouble = "That didn’t save. Please try again.";
      this._draw();
      this._trouble = null;
    }
  }

  // --- pinned photos --------------------------------------------------------

  /** A picture, filled in once it has been fetched as the person signed in. */
  _photo(pinned) {
    const image = el("img", { alt: `Photo: ${pinned.title}` });
    if (!this._photos.has(pinned.id)) {
      const wanted = this._hass.fetchWithAuth(`/api/inglenook/pins/${encodeURIComponent(pinned.id)}`)
        .then((reply) => (reply.ok ? reply.blob() : Promise.reject(new Error("gone"))))
        .then((blob) => URL.createObjectURL(blob));
      wanted.catch(() => this._photos.delete(pinned.id));
      this._photos.set(pinned.id, wanted);
    }
    this._photos.get(pinned.id).then((url) => (image.src = url)).catch(() => {});
    return image;
  }

  _tidyPhotos() {
    const up = new Set((this._board.pins ?? []).map((pinned) => pinned.id));
    for (const [id, photo] of this._photos) {
      if (up.has(id)) continue;
      this._photos.delete(id);
      photo.then((url) => URL.revokeObjectURL(url)).catch(() => {});
      if (this._looking?.id === id) this._looking = null;
    }
  }

  _when(pinned) {
    if (!pinned.day) return "";
    const days = Math.round((dayOf(pinned.day) - dayOf(this._board.days[0].date)) / 86_400_000);
    return days === 0 ? "Today" : days === 1 ? "Tomorrow" : said(dayOf(pinned.day), { weekday: "short", day: "numeric", month: "short" });
  }

  async _choose(file) {
    if (!file) return;
    this._form.trouble = null;
    try {
      this._form.photo = await smaller(file);
    } catch {
      this._form.photo = null;
      this._form.trouble = "That doesn’t look like a photo.";
    }
    if (this._form.preview) URL.revokeObjectURL(this._form.preview);
    this._form.preview = this._form.photo && URL.createObjectURL(this._form.photo);
    this._draw();
  }

  async _pinIt() {
    const { photo, title, day } = this._form;
    this._form.busy = true;
    this._draw();
    const body = new FormData();
    if (photo) body.append("photo", photo, "photo.jpg");
    body.append("title", title);
    if (day) body.append("day", day);
    try {
      const reply = await this._hass.fetchWithAuth("/api/inglenook/pins", { method: "POST", body });
      if (!reply.ok) throw new Error((await reply.json().catch(() => ({}))).message);
      URL.revokeObjectURL(this._form.preview);
      this._form = null;
      await this._read();
    } catch (trouble) {
      if (this._form) Object.assign(this._form, { busy: false, trouble: trouble.message || "That didn’t save. Please try again." });
    }
    this._draw();
    this._inUse();
  }

  async _unpin(pinned) {
    try {
      await this._hass.callWS({ type: "inglenook/board/unpin", pin: pinned.id });
      this._looking = null;
    } catch {
      this._trouble = "That didn’t work. Please try again.";
    }
    await this._read();
    this._draw();
    this._trouble = null;
  }

  _pinForm() {
    const form = this._form;
    const today = this._board.days[0].date;
    const close = () => {
      if (form.preview) URL.revokeObjectURL(form.preview);
      this._form = null;
      this._draw();
    };
    return el("div", { class: "over", role: "dialog", "aria-label": "Pin a photo" }, el("div", { class: "form" },
      el("h1", { style: { fontSize: "28px", lineHeight: "34px" } }, "Pin a photo"),
      form.trouble ? el("p", { class: "notice", role: "alert", style: { margin: "0" } }, form.trouble) : null,
      form.preview ? el("img", { src: form.preview, alt: "The photo you chose" }) : null,
      el("label", {}, form.preview ? "Choose a different photo" : "Take or choose a photo", el("input", { type: "file", accept: "image/*", "data-key": "file", onchange: (event) => this._choose(event.target.files[0]) })),
      el("label", {}, "What is it?", withValue(el("input", { type: "text", maxlength: "60", placeholder: "Winter fair", "data-key": "title", oninput: (event) => (form.title = event.target.value) }), form.title)),
      el("label", {}, "When is it? You can leave this out", withValue(el("input", { type: "date", min: today, "data-key": "day", oninput: (event) => (form.day = event.target.value) }), form.day)),
      el("p", {}, "It comes down the day after. With no date, it stays until someone takes it down. Anyone in the room can see it, visitors included."),
      el("div", { class: "buttons" },
        el("button", { type: "button", class: "plain", "data-key": "cancel", onclick: close }, "Cancel"),
        el("button", { type: "button", class: "strong", "data-key": "pin", disabled: form.busy || !form.photo ? "" : null, onclick: () => this._pinIt() }, form.busy ? "Pinning" : "Pin it"))));
  }

  _thisScreen() {
    const areas = Object.values(this._hass.areas ?? {}).sort((a, b) => a.name.localeCompare(b.name));
    const pick = (event) => {
      try {
        if (event.target.value) localStorage.setItem("inglenook-room", event.target.value);
        else localStorage.removeItem("inglenook-room");
      } catch { /* a browser that keeps nothing has no room */ }
      this._listen();
    };
    return el("div", { class: "over", role: "dialog", "aria-label": "This screen" }, el("div", { class: "form" },
      el("h1", { style: { fontSize: "28px", lineHeight: "34px" } }, "This screen"),
      el("label", {}, "Which room is it in?", el("select", { "data-key": "room", onchange: pick },
        el("option", { value: "" }, "It moves about"),
        areas.map((area) => el("option", { value: area.area_id, selected: area.area_id === this._room ? "" : null }, area.name)))),
      el("p", {}, "Then you can ask the speaker in that room to “show me the meal plan”. Leave a phone on “It moves about”."),
      this._hass.user?.is_admin ? this._wallPart() : null,
      el("div", { class: "buttons" },
        el("button", { type: "button", class: "plain", "data-key": "ha", onclick: () => this._leave() }, "Open Home Assistant"),
        el("button", { type: "button", class: "strong", "data-key": "ok", onclick: () => { this._settings = false; this._draw(); } }, "Done"))));
  }

  /** Anyone at a signed-in screen can reach the whole of Home Assistant, locks included. */
  _wallPart() {
    const area = this._hass.areas?.[this._room];
    const links = this._links;
    if (!links) this._askLinks({ do: "list" });
    const row = (link) => el("li", {}, el("span", {}, this._hass.areas?.[link.room]?.name ?? "A room that’s gone", el("span", { class: "who" }, `Made ${said(dayOf(link.made), { day: "numeric", month: "long" })}${link.open ? ", open now" : ""}`)),
      el("button", { type: "button", class: "plain", "data-key": `l${link.id}`, style: { marginLeft: "auto" }, onclick: () => this._askLinks({ do: "remove", link: link.id }) }, "Take back"));
    return el("section", { class: "group", style: { margin: "0", display: "flex", flexDirection: "column", gap: "14px" } }, el("h2", { style: { margin: "0" } }, "Keep it on a wall"),
      el("p", { style: { margin: "0" } }, "Anyone standing at this screen can open Home Assistant and use everything in it, locks included. On a wall, use a link of its own instead. It shows the board, ticks lists, runs timers and turns recipes, and can’t do anything else."),
      this._linkTrouble ? el("p", { class: "notice", role: "alert" }, this._linkTrouble) : null,
      area ? null : el("p", {}, "Pick its room first."),
      el("div", { class: "buttons", style: { justifyContent: "flex-start", flexWrap: "wrap" } },
        el("button", { type: "button", class: "strong", "data-key": "wall", disabled: area ? null : "", onclick: () => this._toTheWall() }, this._sure ? "Yes, sign out and use the link" : "Use a link on this screen"),
        el("button", { type: "button", class: "plain", "data-key": "copy", disabled: area ? null : "", onclick: () => this._linkFor() }, "Make a link for another screen")),
      this._sure ? el("p", {}, "This signs Home Assistant out in this browser. You’ll need your password to sign in here again.") : null,
      this._made ? el("label", {}, "Open this on the other screen. It’s only shown once", withValue(el("input", { type: "text", readonly: "", "data-key": "link", onfocus: (event) => event.target.select() }), this._made)) : null,
      links?.length ? el("ul", {}, links.map(row)) : null);
  }

  async _askLinks(ask) {
    try {
      const { links, path } = await this._hass.callWS({ type: "inglenook/board/links", ...ask });
      this._links = links;
      this._linkTrouble = null;
      if (this._settings) this._draw();
      return path;
    } catch (trouble) {
      this._links ??= [];
      this._linkTrouble = trouble?.message ?? "That didn’t work. Please try again.";
      if (this._settings) this._draw();
      return null;
    }
  }

  async _linkFor() {
    const path = await this._askLinks({ do: "make", room: this._room });
    if (path) this._made = location.origin + path;
    this._draw();
  }

  async _toTheWall() {
    if (!this._sure) {
      this._sure = true;
      return this._draw();
    }
    const path = await this._askLinks({ do: "make", room: this._room });
    if (!path) return;
    // Tried before signing out, or this could leave somebody looking at a blank page
    if (!(await linkWorks(path))) {
      this._sure = false;
      const newest = this._links?.at(-1);
      if (newest) await this._askLinks({ do: "remove", link: newest.id });
      this._linkTrouble = "The link doesn\u2019t work from here, so you\u2019re still signed in. It has to be opened on the home\u2019s own network.";
      return this._draw();
    }
    // Taken back at Home Assistant too, so what this browser kept is no use to anyone
    await this._hass.auth?.revoke?.().catch(() => {});
    try {
      localStorage.removeItem("hassTokens");
    } catch { /* it keeps nothing */ }
    window.location.assign(path);
  }

  _look() {
    const { pinned, sure } = this._looking;
    return el("div", { class: "over", role: "dialog", "aria-label": pinned.title },
      el("div", { style: { textAlign: "center" } }, el("h1", { style: { fontSize: "28px", lineHeight: "34px" } }, pinned.title), el("p", {}, this._when(pinned))),
      this._photo(pinned),
      el("div", { class: "buttons" },
        this._hass.onTheWall ? null : el("button", { type: "button", class: "plain", "data-key": "down", onclick: () => {
          if (sure) this._unpin(pinned);
          else { this._looking.sure = true; this._draw(); }
        } }, sure ? "Yes, take it down and delete it" : "Take it down"),
        el("button", { type: "button", class: "strong", "data-key": "close", onclick: () => { this._looking = null; this._draw(); } }, "Close")));
  }

  /** What's on, with anything pinned for that day. */
  _eventsOn(day) {
    const pinned = (this._board.pins ?? []).filter((each) => each.day === day.date);
    return [...pinned.map((each) => ({ time: "Pinned", title: each.title, who: [] })), ...day.events];
  }

  /** What's on a list now, with anything just ticked still there to put back. */
  _items(list) {
    const items = (list.items ?? []).map((item) => ({ item, done: false }));
    for (const { list: id, item, done } of this._done.values()) {
      if (id !== list.id) continue;
      const here = items.find((each) => each.item.uid === item.uid);
      if (here) here.done = done;
      else if (done) items.push({ item, done });
    }
    return items;
  }

  // --- drawing --------------------------------------------------------------

  _draw() {
    const style = el("style", {}, CSS);
    const view = this._cooking && this._recipe && !this._form && !this._setting ? this._recipeView() : this._page === null ? this._cork() : this._app();
    const at = this.shadowRoot.activeElement?.getAttribute("data-key");
    const scrolled = this.shadowRoot.querySelector(".body")?.scrollTop ?? 0;
    this.shadowRoot.replaceChildren(...[style, view, this._camera, this._last, this._alarm, this._called, this._siren].filter(Boolean));
    const box = this.shadowRoot.querySelector('.app:not(.camera):not(.done) > [role="dialog"]');
    if (box) {
      box.setAttribute("aria-modal", "true");
      for (const each of box.parentNode.children) if (each !== box) each.inert = true;
    }
    const opened = box && box.getAttribute("aria-label") !== this._opened;
    this._opened = box?.getAttribute("aria-label") ?? null;
    if (opened) box.querySelector("input:not([type=file]), select, button")?.focus();
    if (at) this.shadowRoot.querySelector(`[data-key="${CSS_escape(at)}"]`)?.focus();
    const body = this.shadowRoot.querySelector(".body");
    if (body) body.scrollTop = scrolled;
    this._count();
    this._clock();
  }

  _clock() {
    const clock = this.shadowRoot.querySelector(".clock");
    const now = new Date();
    if (clock) clock.textContent = now.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
    const pins = this._board?.pins ?? [];
    if (this.shadowRoot.querySelector(".cork") && pins.length > 1 && this._turn !== `${Math.floor(Date.now() / TURN_MS) % pins.length} ${pins.length}`) this._draw();
    // Midnight here. Going by whether the two dates match would never stop, on a tablet
    // whose own date is wrong
    if (this._date && this._date !== now.toDateString()) this._soon();
    this._date = now.toDateString();
  }

  _card(number, name, ...inside) {
    return el("section", { class: `card ${name}`, style: { transform: `rotate(${TILTS[number % TILTS.length]}deg)` } }, pin(number), el("div", { class: "clip" }, inside));
  }

  _event(event) {
    return el("li", {}, el("span", { class: "time" }, event.time ?? "All day"), el("span", {}, event.title, " ", el("span", { class: "who" }, event.who.join(" and "))));
  }

  _cork() {
    // The button is beside the cards and not around them, or a screen reader would say
    // only the button's name and nothing of the day
    const cork = el("div", { class: "cork", onclick: () => this._open(0) });
    const wake = el("button", { type: "button", class: "wake", "data-key": "wake", "aria-label": "Use the family screen" });
    cork.style.backgroundImage = `url(${this._files}/cork.webp)`;
    if (!this._board) {
      cork.append(el("div", { class: "head" }, this._card(0, "", el("h1", { class: "marker" }, this._lost ? "Can’t reach home just now" : "One moment"))), wake);
      return cork;
    }
    const [today, ...later] = this._board.days;
    const date = dayOf(today.date);
    const pins = this._board.pins ?? [];
    const chores = (most) => this._board.chores.length ? this._card(3, "", el("h2", { class: "marker" }, "Still to do"), this._glance(this._board.chores, most)) : null;
    const meals = () => this._board.has_meals ? this._card(4, "yellow", el("h2", { class: "marker" }, "Meals"), el("p", { style: { fontSize: "1.4em" } }, today.meals.join(", ") || "Nothing planned")) : null;
    const shopping = (most) => this._board.shopping.length ? this._card(5, "yellow", el("h2", { class: "marker" }, "Shopping"), this._glance(this._board.shopping, most)) : null;
    const day = (most) => this._card(2, "", el("h2", { class: "marker" }, "Today"), this._today(today, most));
    const middle = pins.length
      ? [el("div", { class: "column" }, day(5), meals()), this._flyer(pins), el("div", { class: "column side" }, chores(3), shopping(3))]
      : [day(6), el("div", { class: "column" }, chores(7)), el("div", { class: "column side" }, meals(), shopping(this._board.has_meals ? 4 : 7))];
    if (pins.length) cork.classList.add("showing");
    cork.append(
      el("div", { class: "head" },
        this._card(0, "", el("h1", { class: "marker" }, said(date, { weekday: "long", day: "numeric", month: "long" }))),
        this._running(true),
        this._lost ? this._card(6, "yellow", el("p", { class: "marker", role: "status" }, "Can’t reach home")) : null,
        this._card(1, "", el("p", { class: "clock marker" }))),
      ...middle,
      el("div", { class: "soon" }, later.map((day, number) => this._card(number + 1, this._eventsOn(day).length < 3 ? "roomy" : "",
        el("h2", {}, said(dayOf(day.date), { weekday: "short", day: "numeric" })),
        this._few(this._eventsOn(day), day.meals.length ? 3 : 4, (event) => el("p", {}, `${event.time ?? ""} ${event.title}`.trim())),
        day.meals.length ? el("p", { style: { color: "#5B4B10", background: "#FBE58A" } }, day.meals.join(", ")) : null))),
      wake,
    );
    return cork;
  }

  /** One photo at a time, big enough to read. They take turns, half a minute each. */
  _flyer(pins) {
    const number = Math.floor(Date.now() / TURN_MS) % pins.length;
    const pinned = pins[number];
    this._turn = `${number} ${pins.length}`;
    return el("div", { class: "flyers" }, el("figure", { class: "flyer", style: { transform: `rotate(${TILTS[number % TILTS.length]}deg)` } },
      pin(number), this._photo(pinned), el("p", {}, [pinned.title, this._when(pinned)].filter(Boolean).join(", "))));
  }

  /** The first few, and how many more, so nothing is dropped without saying so. */
  _few(things, most, draw) {
    if (things.length <= most) return things.map(draw);
    return [...things.slice(0, most - 1).map(draw), el("p", { class: "quiet" }, `and ${things.length - most + 1} more`)];
  }

  _today(day, most) {
    if (this._lost) return el("p", {}, "Can’t reach home just now, so this may be out of date.");
    const out = [];
    if (this._board.unread) out.push(el("p", { class: "quiet" }, "A calendar couldn’t be read, so something may be missing."));
    // What's over makes room for what's still to come
    const now = Date.now();
    const events = this._eventsOn(day).filter((event) => !event.ends || Date.parse(event.ends) > now);
    out.push(events.length || !day.events.length ? el("ul", {}, this._few(events, most, (event) => this._event(event))) : el("p", { class: "quiet" }, "Nothing more today"));
    return out;
  }

  _glance(lists, most) {
    if (lists.some((list) => list.items === null)) return el("p", { class: "quiet" }, "Couldn’t read this list.");
    const items = lists.flatMap((list) => list.items);
    if (!items.length) return el("p", { class: "quiet" }, "All done");
    return el("ul", {}, this._few(items, most, (item) => el("li", {}, el("span", { class: "box", "aria-hidden": "true" }), el("span", {}, item.text))));
  }

  _app() {
    const board = this._board;
    const pages = board?.pins ? PAGES : PAGES.slice(0, 5);
    const go = (page) => () => this._open(Math.max(0, Math.min(pages.length - 1, page)));
    const app = el("div", { class: "app" },
      el("header", { class: "top" },
        el("div", {}, el("h1", {}, PAGES[this._page]), el("p", {}, board ? said(dayOf(board.days[0].date), { weekday: "long", day: "numeric", month: "long" }) : "")),
        el("div", { style: { display: "flex", gap: "12px" } },
          this._recipe ? el("button", { type: "button", class: "plain", "data-key": "recipe", onclick: () => { this._cooking = true; this._draw(); } }, "Recipe") : null,
          el("button", { type: "button", class: "plain", "data-key": "timer", onclick: () => this._setTimer() }, "Timer"),
          this._hass.onTheWall ? null : el("button", { type: "button", class: "plain", "data-key": "this", onclick: () => { this._settings = true; this._links = this._made = this._sure = null; this._draw(); } }, "This screen"),
          el("button", { type: "button", class: "plain", "data-key": "done", onclick: () => this._rest() }, "Back to the corkboard"))),
      this._running(false),
      el("main", { class: "body" },
        this._trouble ? el("p", { class: "notice", role: "alert" }, this._trouble) : null,
        this._lost ? el("p", { class: "notice" }, "Can’t reach home just now, so this may be out of date.") : null,
        board?.unread && this._page < 2 ? el("p", { class: "notice" }, "A calendar couldn’t be read, so something may be missing.") : null,
        board ? el("div", { class: "cols" }, this._groups(board)) : null),
      el("nav", { "aria-label": "Pages" }, pages.map((name, page) => el("button", { type: "button", "data-key": `page${page}`, "aria-current": page === this._page ? "page" : null, onclick: go(page) }, name))),
      this._form ? this._pinForm() : this._looking ? this._look() : this._settings ? this._thisScreen() : this._setting ? this._timerForm() : null);
    let from = null;
    app.addEventListener("pointerdown", (event) => {
      from = [event.clientX, event.clientY];
      this._inUse();
    });
    app.addEventListener("pointerup", (event) => {
      if (!from) return;
      const [across, down] = [event.clientX - from[0], event.clientY - from[1]];
      from = null;
      if (!this._form && !this._looking && !this._settings && !this._setting && Math.abs(across) > 80 && Math.abs(across) > 2 * Math.abs(down)) go(this._page + (across < 0 ? 1 : -1))();
    });
    app.addEventListener("keydown", (event) => {
      this._inUse();
      if (event.key !== "Escape" || !(this._form || this._looking || this._settings || this._setting)) return;
      if (this._form?.preview) URL.revokeObjectURL(this._form.preview);
      this._form = this._looking = this._setting = null;
      this._settings = false;
      this._draw();
    });
    return app;
  }

  _group(name, rows, empty) {
    return el("section", { class: "group" }, el("h2", {}, name), rows.length ? el("ul", {}, rows) : el("p", { class: "empty" }, empty));
  }

  _groups(board) {
    const long = (day, number) => (number === 0 ? "Today" : number === 1 ? "Tomorrow" : said(dayOf(day.date), { weekday: "long", day: "numeric", month: "long" }));
    const events = (day, number) => this._group(long(day, number), this._eventsOn(day).map((event) => this._event(event)), "Nothing to show");
    const lists = (which, empty) => which.length ? which.map((list) => list.items === null
      ? this._group(list.name, [], "Couldn’t read this list")
      : this._group(list.name, this._items(list).map(({ item, done }) => el("li", { class: "tap" },
        el("button", { type: "button", class: "tick", "aria-pressed": String(done), "data-key": `${list.id} ${item.uid}`, onclick: () => this._tick(list, item, !done) },
          el("span", { class: "ring", "aria-hidden": "true" }), el("span", {}, item.text)))), "All done"))
      : this._group(empty, [], "Pick a list in Inglenook’s settings in Home Assistant");
    if (this._page === 0) return [events(board.days[0], 0), ...(board.chores.length ? [lists(board.chores, "Chores")].flat() : []), events(board.days[1], 1)];
    if (this._page === 1) return board.days.map(events);
    if (this._page === 2) return this._group("Meal plan", board.has_meals ? board.days.map((day, number) => el("li", {}, el("span", {}, day.meals.join(", ") || "Nothing planned", el("span", { class: "who" }, long(day, number))))) : [], "Pick a meal calendar in Inglenook’s settings in Home Assistant");
    if (this._page === 3) return lists(board.chores, "Chores");
    if (this._page === 4) return lists(board.shopping, "Shopping");
    return [
      ...(board.pins ?? []).map((pinned) => el("button", { type: "button", class: "photo", "data-key": pinned.id, onclick: () => { this._looking = { id: pinned.id, pinned }; this._draw(); } },
        this._photo(pinned), el("span", {}, pinned.title), el("span", {}, this._when(pinned) || "No date"))),
      el("section", { class: "group" }, el("p", { class: "empty" }, "A flyer, a school letter or a drawing. On a phone, open this page there to take the photo."),
        this._hass.onTheWall ? null : el("button", { type: "button", class: "strong", "data-key": "new", style: { marginTop: "12px" }, onclick: () => { this._form = { title: "", day: "" }; this._draw(); this._inUse(); } }, "Pin a photo")),
    ];
  }
}

function withValue(input, value) {
  input.value = value;
  return input;
}

const secondsLeft = (timer) => (timer.paused ? timer.left : (timer.due - Date.now()) / 1000);

/** 1:05, or 1:02:05 for an hour or more. */
function countdown(seconds) {
  const left = Math.max(0, Math.ceil(seconds));
  const [hours, minutes, rest] = [Math.floor(left / 3600), Math.floor(left / 60) % 60, String(left % 60).padStart(2, "0")];
  return hours ? `${hours}:${String(minutes).padStart(2, "0")}:${rest}` : `${minutes}:${rest}`;
}

/** Shrunk here first, which is quicker and leaves behind where it was taken. */
/** Does a wall link open, from this browser on this network? */
function linkWorks(path) {
  return new Promise((done) => {
    const socket = new WebSocket(`${location.origin.replace(/^http/, "ws")}/api/inglenook/screen`);
    const say = (works) => {
      clearTimeout(late);
      done(works);
      socket.close();
    };
    const late = setTimeout(() => say(false), 6_000);
    socket.onopen = () => socket.send(JSON.stringify({ key: path.split("#")[1] }));
    socket.onmessage = ({ data }) => say(JSON.parse(data).type === "ready");
    socket.onclose = socket.onerror = () => say(false);
  });
}

async function smaller(file) {
  const photo = await createImageBitmap(file, { imageOrientation: "from-image" });
  const scale = Math.min(1, LONGEST_SIDE / Math.max(photo.width, photo.height));
  const canvas = el("canvas", { width: Math.round(photo.width * scale), height: Math.round(photo.height * scale) });
  const paper = canvas.getContext("2d");
  paper.fillStyle = "#FFFFFF";
  paper.fillRect(0, 0, canvas.width, canvas.height);
  paper.drawImage(photo, 0, 0, canvas.width, canvas.height);
  return new Promise((done, fail) => canvas.toBlob((blob) => (blob ? done(blob) : fail(new Error("empty"))), "image/jpeg", 0.86));
}

const CSS_escape = (text) => window.CSS.escape(text);

if (!customElements.get("inglenook-board")) customElements.define("inglenook-board", InglenookBoard);
