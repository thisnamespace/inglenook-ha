/* Letting a guest in, for a grown-up signed in to Home Assistant. They make a code, the
 * guest's phone uses it, both screens show the same number, and the grown-up says yes or no.
 * A wall screen never loads this, and home wouldn't listen to it if it did.
 */
const KINDS = { babysitter: "Babysitter", grandparent: "Grandparent or regular", friend: "Visiting friend" };
const UNTIL = { tonight: "Tonight", tomorrow: "Tomorrow night", week: "A week", date: "A date" };
const SVG = "http://www.w3.org/2000/svg";
const FAILED = "That didn’t work. Please try again.";

const when = (iso, how) => new Date(iso).toLocaleString("en-GB", how);
const said = (iso) => `${when(iso, { hour: "2-digit", minute: "2-digit" })} on ${when(iso, { weekday: "long", day: "numeric", month: "long" })}`;
const ago = (iso) => new Date(iso).toDateString() === new Date(Date.now()).toDateString() ? `today at ${when(iso, { hour: "2-digit", minute: "2-digit" })}` : when(iso, { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

export class GuestDesk {
  constructor({ el, ask, listen, changed, using }) {
    Object.assign(this, { el, ask, changed, using, guests: [], waiting: [], may: false });
    this._listen = listen;
  }

  async read() {
    this._now(await this.ask(""));
    if (this.may && !this.stop) this.stop = await this._listen((now) => { this._now(now); this.changed(); });
  }

  _now(now) {
    const before = new Set(this.waiting.map((each) => each.id));
    Object.assign(this, { may: false, guests: [], waiting: [] }, now);
    // Whoever has just knocked with the code that's up. Somebody else's stays on the page behind
    const knocked = this.making?.code && this.waiting.find((each) => !before.has(each.id) && each.label === this.making.label);
    if (knocked) this.making = { knocked: knocked.id, label: knocked.label };
    else if (this.making?.knocked && !this.answering && !this.waiting.some((each) => each.id === this.making.knocked)) this.making = null; // answered on another screen, or gone
  }

  /** While a code is being made or answered, nothing else draws over it. */
  get busy() {
    return Boolean(this.making);
  }

  close() {
    clearInterval(this._counting);
    const unused = this.making?.code?.id;
    if (unused) this.ask("/forget", { code: unused }).catch(() => {});
    this.making = this.sure = this.trouble = null;
  }

  get css() {
    return `
.guests { grid-column: 1 / -1; display: grid; gap: 24px; width: min(720px, 100%); }
.guests .group li { flex-wrap: wrap; padding: 12px 16px; }
.guests .group li > span { flex: 1 1 200px; min-width: 0; overflow-wrap: anywhere; }
.guests .does { display: flex; gap: 10px; }
.guests > p, .letting p { color: var(--muted); font-size: 17px; line-height: 23px; }
.same { font-size: 56px; line-height: 60px; font-weight: 700; letter-spacing: .06em; font-variant-numeric: tabular-nums; color: var(--tint); }
.guests li .same { flex: none; font-size: 34px; line-height: 40px; }
.letting { gap: 18px; }
.letting h1 { font-size: 28px; line-height: 34px; }
.choose { display: flex; flex-wrap: wrap; gap: 10px; }
.choose [aria-pressed="true"] { background: var(--tile); color: var(--on-tile); }
.choose h2 { width: 100%; margin: 0; font-size: 17px; line-height: 22px; }
.square { display: block; width: min(300px, 78vw); margin: 0 auto; padding: 14px; border-radius: 16px; background: #FFFFFF; }
.letting .code { text-align: center; color: var(--ink); font: 700 30px/36px ui-monospace, Menlo, Consolas, monospace; letter-spacing: .06em; }
.letting .where { text-align: center; color: var(--ink); overflow-wrap: anywhere; user-select: all; }
.letting .middle { text-align: center; }
.letting .buttons > * { flex: 1; min-height: 56px; padding: 0 8px; font-size: 18px; white-space: nowrap; }
`;
  }

  view() {
    const { el } = this;
    const about = (each) => el("span", { class: "who" }, `${KINDS[each.kind]}, until ${said(each.until)}`);
    return el("section", { class: "guests", "aria-label": "Guests" },
      this.trouble && !this.making ? el("p", { class: "notice", role: "alert" }, this.trouble) : null,
      this.open === false ? el("p", { class: "notice", role: "alert" }, "Guests can’t connect just now. Home Assistant says why, under Settings and Repairs.") : null,
      el("div", {}, el("button", { type: "button", class: "strong", "data-key": "letin", onclick: () => this._start() }, "Let a guest in")),
      this.waiting.length ? el("section", { class: "group" }, el("h2", {}, "Waiting for a yes"), el("ul", {}, this.waiting.map((each) => el("li", {},
        el("span", {}, each.label, about(each), each.again ? el("span", { class: "who" }, "They’ve been let in before. Their phone has a new place on the network.") : null), this._same(each),
        el("span", { class: "does" }, this._no(each), this._yes(each)))))) : null,
      el("section", { class: "group" }, el("h2", {}, "Guests"), this.guests.length ? el("ul", {}, this.guests.map((each) => el("li", {},
        el("span", {}, each.label, about(each), el("span", { class: "who" }, each.open ? "Their page is open now" : each.seen ? `Their page was last open ${ago(each.seen)}` : "They haven’t opened their page yet")),
        el("button", { type: "button", class: "plain", "data-key": `off ${each.id}`, onclick: () => this._remove(each) }, this.sure === each.id ? "Yes, end it now" : "End it"))))
        : el("p", { class: "empty" }, "Nobody at the moment")),
      el("p", {}, "A guest’s page works on the home’s own network, until the time you chose. Ending it clears an open page at once. What each kind of guest has is in Inglenook’s settings, under Guests."));
  }

  _same({ number }) {
    return this.el("strong", { class: "same", "aria-label": [...number].join(" ") }, `${number.slice(0, 2)} ${number.slice(2)}`);
  }

  _yes(each) {
    return this.el("button", { type: "button", class: "strong", "data-key": `yes ${each.id}`, disabled: this.answering ? "" : null, onclick: () => this._answer(each, true) }, "Yes, it matches");
  }

  _no(each) {
    return this.el("button", { type: "button", class: "plain", "data-key": `no ${each.id}`, disabled: this.answering ? "" : null, onclick: () => this._answer(each, false) }, "No");
  }

  async _do(what, more) {
    this.trouble = null;
    try {
      return (await this.ask(what, more)) ?? true;
    } catch (trouble) {
      this.trouble = trouble?.message || FAILED;
      return null;
    }
  }

  async _answer(each, yes) {
    if (this.answering) return;
    this.answering = true;
    this.changed();
    const now = await this._do("/answer", { request: each.id, yes });
    this.answering = false;
    if (this.making?.knocked === each.id) this.making = yes && now ? { done: each.label } : null;
    if (now) this._now(now);
    this.changed();
    this.using();
  }

  async _remove(each) {
    if (this.sure !== each.id) {
      this.sure = each.id;
      return this.changed();
    }
    this.sure = null;
    const now = await this._do("/remove", { guest: each.id });
    if (now) this._now(now);
    this.changed();
  }

  _start() {
    this.trouble = this.sure = null;
    this.making = { label: "", kind: "babysitter", until: "tonight", day: "" };
    this.changed();
    this.using();
  }

  async _make() {
    const { making } = this;
    if (making.busy) return;
    if (!making.label.trim()) this.trouble = "Type who it’s for first.";
    else if (making.until === "date" && !making.day) this.trouble = "Pick the last day first.";
    else {
      making.busy = true;
      this.changed();
      const made = await this._do("/make", { label: making.label.trim(), kind: making.kind, until: making.until, ...(making.until === "date" ? { day: making.day } : {}) });
      if (this.making !== making) return void (made && this.ask("/forget", { code: made.id }).catch(() => {}));
      making.busy = false;
      if (made) {
        this.making = { label: making.label.trim().replace(/\s+/g, " "), code: made, ends: Date.now() + made.seconds * 1000 };
        clearInterval(this._counting);
        this._counting = setInterval(() => {
          if (!this.making?.code) return clearInterval(this._counting);
          if (Date.now() < this.making.ends) return undefined;
          this.close();
          this.trouble = "That code has run out. Make another when they’re ready.";
          return this.changed();
        }, 1_000);
      }
    }
    this.changed();
    this.using();
  }

  dialog() {
    const { el, making } = this;
    if (!making) return null;
    const shut = () => { this.close(); this.changed(); };
    const knocked = making.knocked && this.waiting.find((each) => each.id === making.knocked);
    const [name, inside] = making.done ? ["Let in", this._done(making, shut)] : knocked ? ["Is this them?", this._knocked(knocked)] : making.code ? ["Their code", this._code(making, shut)] : ["Let a guest in", this._form(making, shut)];
    return el("div", { class: "over letting", role: "dialog", "aria-label": name }, el("div", { class: "form" }, this.trouble ? el("p", { class: "notice", role: "alert", style: { margin: "0" } }, this.trouble) : null, inside));
  }

  _form(making, shut) {
    const { el } = this;
    const typed = el("input", { type: "text", maxlength: "40", placeholder: "Nana Jo", "data-key": "label", oninput: (event) => (making.label = event.target.value) });
    typed.value = making.label;
    const day = el("input", { type: "date", min: this.today, "data-key": "day", oninput: (event) => (making.day = event.target.value) });
    day.value = making.day;
    const choose = (title, all, which) => el("div", { class: "choose", role: "group", "aria-label": title }, el("h2", {}, title), Object.entries(all).map(([key, words]) =>
      el("button", { type: "button", class: "plain", "data-key": key, "aria-pressed": String(making[which] === key), onclick: () => { making[which] = key; this.changed(); } }, words)));
    return [
      el("h1", {}, "Let a guest in"),
      el("label", {}, "Who is it?", typed),
      choose("They’re a", KINDS, "kind"),
      choose("Until", UNTIL, "until"),
      making.until === "date" ? el("label", {}, `The last day, up to ${this.most_days ?? 31} days away`, day) : null,
      el("p", {}, "It stops at 4 in the morning after that. You can end it sooner."),
      el("div", { class: "buttons" }, el("button", { type: "button", class: "plain", "data-key": "cancel", onclick: shut }, "Cancel"),
        el("button", { type: "button", class: "strong", "data-key": "make", disabled: making.busy ? "" : null, onclick: () => this._make() }, "Make a code")),
    ];
  }

  _code({ label, code }, shut) {
    const { el } = this;
    return [
      el("h1", { class: "middle" }, `A code for ${label}`),
      el("p", { class: "middle" }, "On their phone, join the home’s Wi-Fi, then point the camera at this."),
      this._square(code.squares),
      el("p", { class: "middle" }, "Or open this address and type the code"),
      el("p", { class: "where" }, code.address), el("p", { class: "code" }, code.code),
      el("p", { class: "middle" }, "It works once, for ten minutes. Then this will ask you whether it’s them."),
      el("div", { class: "buttons" }, el("button", { type: "button", class: "plain", "data-key": "cancel", onclick: shut }, "Never mind")),
    ];
  }

  _knocked(each) {
    const { el } = this;
    return [
      el("h1", { class: "middle" }, `Does ${each.label}’s phone say this?`),
      el("p", { class: "middle" }, this._same(each)),
      el("p", { class: "middle" }, `${KINDS[each.kind]}, until ${said(each.until)}. If their phone has a different number, or no number, say no. Somebody else may have used the code.`),
      el("div", { class: "buttons" }, this._no(each), this._yes(each)),
    ];
  }

  _done({ done }, shut) {
    const { el } = this;
    return [el("h1", { class: "middle" }, `${done} is in`), el("p", { class: "middle" }, "Their page is opening on their phone now. You can end it here whenever you like."),
      el("div", { class: "buttons" }, el("button", { type: "button", class: "strong", "data-key": "ok", onclick: shut }, "Done"))];
  }

  /** The square a camera reads, with the white edge it needs. */
  _square(rows) {
    const svg = document.createElementNS(SVG, "svg"), path = document.createElementNS(SVG, "path");
    svg.setAttribute("class", "square");
    svg.setAttribute("role", "img");
    svg.setAttribute("aria-label", "A square for their phone’s camera. The same address and code are written underneath");
    svg.setAttribute("viewBox", `0 0 ${rows.length} ${rows.length}`);
    svg.setAttribute("shape-rendering", "crispEdges");
    path.setAttribute("d", rows.flatMap((row, down) => [...row].map((dark, across) => (dark === "1" ? `M${across} ${down}h1v1h-1z` : ""))).join(""));
    path.setAttribute("fill", "#000000");
    svg.append(path);
    return svg;
  }
}
