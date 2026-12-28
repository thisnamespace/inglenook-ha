/* The family's screen. A corkboard while it's resting, and Inglenook's own plain look
 * once someone touches it.
 *
 * Everything on it is drawn as text, never as markup, because a calendar invitation or a
 * list item can be written by a stranger. Nothing is loaded from the internet.
 */
const PAGES = ["Today", "Week", "Meals", "Chores", "Shopping"];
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
nav { display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 8px; padding: 10px 24px 14px; border-top: 1px solid var(--line); background: var(--card); }
nav button { min-height: 52px; border: 0; border-radius: 12px; background: transparent; color: var(--ink); font-weight: 600; }
nav button[aria-current="page"] { background: var(--tile); color: var(--on-tile); }
button:focus-visible { outline: 3px solid #0E5A61; outline-offset: 2px; }
@media (max-aspect-ratio: 1/1) {
  .cork { font-size: min(2.7vw, 1.75vh); grid-template-columns: repeat(2, minmax(0, 1fr)); grid-template-rows: auto auto minmax(0, 1fr) auto; }
  .side { grid-column: 1 / -1; flex-direction: row; }
  .side .card { align-self: flex-start; }
  .soon { grid-template-columns: repeat(3, minmax(0, 1fr)); }
}
`;

/** An element. Children are other elements or words, and words are only ever text. */
function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(props)) {
    if (name === "onclick") node.addEventListener("click", value);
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
    this._timers = [setInterval(() => this._read(), 60_000), setInterval(() => this._clock(), 5_000)];
    this._stayAwake();
  }

  /** Browsers allow this only on a secure address. A tablet's own setting does the rest. */
  _stayAwake() {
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
      if (changed) this._draw();
    } catch {
      const was = this._lost;
      this._lost = true;
      if (!was) this._draw();
    }
  }

  // --- moving about ---------------------------------------------------------

  _open(page) {
    this._page = page;
    this._draw();
    this._inUse();
  }

  _rest() {
    clearTimeout(this._restTimer);
    this._page = null;
    this._done.clear();
    this._draw();
    this._read();
  }

  _inUse() {
    clearTimeout(this._restTimer);
    this._restTimer = setTimeout(() => this._rest(), (this._board?.rest_after ?? 120) * 1000);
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
    const view = this._page === null ? this._cork() : this._app();
    const at = this.shadowRoot.activeElement?.getAttribute("data-key");
    const scrolled = this.shadowRoot.querySelector(".body")?.scrollTop ?? 0;
    this.shadowRoot.replaceChildren(style, view);
    if (at) this.shadowRoot.querySelector(`[data-key="${CSS_escape(at)}"]`)?.focus();
    const body = this.shadowRoot.querySelector(".body");
    if (body) body.scrollTop = scrolled;
    this._clock();
  }

  _clock() {
    const clock = this.shadowRoot.querySelector(".clock");
    const now = new Date();
    if (clock) clock.textContent = now.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
    if (this._board && now.toDateString() !== dayOf(this._board.days[0].date).toDateString()) this._soon();
  }

  _card(number, name, ...inside) {
    return el("section", { class: `card ${name}`, style: { transform: `rotate(${TILTS[number % TILTS.length]}deg)` } }, pin(number), el("div", { class: "clip" }, inside));
  }

  _event(event) {
    return el("li", {}, el("span", { class: "time" }, event.time ?? "All day"), el("span", {}, event.title, " ", el("span", { class: "who" }, event.who.join(" and "))));
  }

  _cork() {
    const cork = el("div", { class: "cork", role: "button", tabindex: "0", "aria-label": "Family screen. Touch to use it", onclick: () => this._open(0) });
    cork.addEventListener("keydown", (key) => {
      if (key.key === "Enter" || key.key === " ") this._open(0);
    });
    cork.style.backgroundImage = `url(${this._files}/cork.webp)`;
    if (!this._board) {
      cork.append(el("div", { class: "head" }, this._card(0, "", el("h1", { class: "marker" }, this._lost ? "Can’t reach home just now" : "One moment"))));
      return cork;
    }
    const [today, ...later] = this._board.days;
    const date = dayOf(today.date);
    cork.append(
      el("div", { class: "head" },
        this._card(0, "", el("h1", { class: "marker" }, said(date, { weekday: "long", day: "numeric", month: "long" }))),
        this._card(1, "", el("p", { class: "clock marker" }))),
      this._card(2, "", el("h2", { class: "marker" }, "Today"), this._today(today, 6)),
      el("div", { class: "column" },
        this._board.chores.length ? this._card(3, "", el("h2", { class: "marker" }, "Still to do"), this._glance(this._board.chores, 7)) : null),
      el("div", { class: "column side" },
        this._board.has_meals ? this._card(4, "yellow", el("h2", { class: "marker" }, "Meals"), el("p", { style: { fontSize: "1.4em" } }, today.meals.join(", ") || "Nothing planned")) : null,
        this._board.shopping.length ? this._card(5, "yellow", el("h2", { class: "marker" }, "Shopping"), this._glance(this._board.shopping, this._board.has_meals ? 4 : 7)) : null),
      el("div", { class: "soon" }, later.map((day, number) => this._card(number + 1, day.events.length < 3 ? "roomy" : "",
        el("h2", {}, said(dayOf(day.date), { weekday: "short", day: "numeric" })),
        this._few(day.events, day.meals.length ? 3 : 4, (event) => el("p", {}, `${event.time ?? ""} ${event.title}`.trim())),
        day.meals.length ? el("p", { style: { color: "#5B4B10", background: "#FBE58A" } }, day.meals.join(", ")) : null))),
    );
    return cork;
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
    out.push(el("ul", {}, this._few(day.events, most, (event) => this._event(event))));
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
    const go = (page) => () => this._open(Math.max(0, Math.min(PAGES.length - 1, page)));
    const app = el("div", { class: "app" },
      el("header", { class: "top" },
        el("div", {}, el("h1", {}, PAGES[this._page]), el("p", {}, board ? said(dayOf(board.days[0].date), { weekday: "long", day: "numeric", month: "long" }) : "")),
        el("div", { style: { display: "flex", gap: "12px" } },
          el("button", { type: "button", class: "plain", "data-key": "ha", onclick: () => this._leave() }, "Home Assistant"),
          el("button", { type: "button", class: "plain", "data-key": "done", onclick: () => this._rest() }, "Back to the corkboard"))),
      el("main", { class: "body" },
        this._trouble ? el("p", { class: "notice", role: "alert" }, this._trouble) : null,
        this._lost ? el("p", { class: "notice" }, "Can’t reach home just now, so this may be out of date.") : null,
        board?.unread && this._page < 2 ? el("p", { class: "notice" }, "A calendar couldn’t be read, so something may be missing.") : null,
        board ? el("div", { class: "cols" }, this._groups(board)) : null),
      el("nav", { "aria-label": "Pages" }, PAGES.map((name, page) => el("button", { type: "button", "data-key": `page${page}`, "aria-current": page === this._page ? "page" : null, onclick: go(page) }, name))));
    let from = null;
    app.addEventListener("pointerdown", (event) => {
      from = [event.clientX, event.clientY];
      this._inUse();
    });
    app.addEventListener("pointerup", (event) => {
      if (!from) return;
      const [across, down] = [event.clientX - from[0], event.clientY - from[1]];
      from = null;
      if (Math.abs(across) > 80 && Math.abs(across) > 2 * Math.abs(down)) go(this._page + (across < 0 ? 1 : -1))();
    });
    app.addEventListener("keydown", () => this._inUse());
    return app;
  }

  _group(name, rows, empty) {
    return el("section", { class: "group" }, el("h2", {}, name), rows.length ? el("ul", {}, rows) : el("p", { class: "empty" }, empty));
  }

  _groups(board) {
    const long = (day, number) => (number === 0 ? "Today" : number === 1 ? "Tomorrow" : said(dayOf(day.date), { weekday: "long", day: "numeric", month: "long" }));
    const events = (day, number) => this._group(long(day, number), day.events.map((event) => this._event(event)), "Nothing to show");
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
    return lists(board.shopping, "Shopping");
  }
}

const CSS_escape = (text) => window.CSS.escape(text);

if (!customElements.get("inglenook-board")) customElements.define("inglenook-board", InglenookBoard);
