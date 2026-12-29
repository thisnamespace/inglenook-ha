/* A child's chores and stickers, for a grown-up signed in on their own phone. The grown-up
 * says a chore is done and hands the phone over, and the child picks the sticker. A wall
 * screen never loads this, and home wouldn't listen to it if it did.
 */
const THEMES = { space: "Space", meadow: "Meadow", sea: "Sea" };
const LIKED = "Favourites";

export class StickerSheet {
  constructor({ el, files, stamp, ask, changed, using, owner }) {
    Object.assign(this, { el, files, stamp, ask, changed, using, owner, children: [], groups: {}, across: 16, picking: null, which: 0 });
    this._pictures = new Map(); // what each child's frame shows, by what it was drawn from
  }

  async read() {
    const { children, groups, across } = await this.ask("");
    Object.assign(this, { children, groups, across, every: Object.values(groups).flat() });
    this.which = Math.min(this.which, Math.max(0, children.length - 1));
  }

  get css() {
    return `
.child { grid-column: 1 / -1; display: grid; gap: 24px; grid-template-columns: repeat(auto-fit, minmax(min(340px, 100%), 1fr)); align-items: start; }
.names, .themes, .kinds { display: flex; flex-wrap: wrap; gap: 10px; }
.names { grid-column: 1 / -1; }
.names [aria-pressed="true"], .themes [aria-pressed="true"], .kinds [aria-pressed="true"] { background: var(--tile); color: var(--on-tile); }
.framed { display: block; width: 100%; aspect-ratio: 800 / 480; border-radius: 16px; background: var(--sunk); }
.chore { flex-wrap: wrap; }
.chore > span { flex: 1; min-width: 120px; }
.st { flex: none; width: 56px; height: 56px; background: url(${this.files}/stickers.webp${this.stamp}) no-repeat; background-size: ${this.across * 100}% auto; }
.saving { padding: 14px 16px; background: var(--card); border-radius: 16px; font-size: 20px; line-height: 26px; }
.address { display: block; margin: 0; padding: 12px 14px; border-radius: 12px; background: var(--sunk); font: 15px/20px ui-monospace, monospace; overflow-wrap: anywhere; user-select: all; }
.pick { align-items: center; gap: 14px; overflow: hidden; padding-bottom: calc(18px + env(safe-area-inset-bottom, 0px)); text-align: center; }
.pick h1 { font-size: 30px; line-height: 36px; }
.pick p { font-size: 18px; color: var(--muted); }
.kinds { justify-content: center; }
.grid { flex: 1; min-height: 0; width: min(760px, 100%); overflow-y: auto; display: grid; grid-template-columns: repeat(auto-fill, minmax(76px, 1fr)); gap: 6px; padding: 10px; border-radius: 20px; background: var(--card); align-content: start; justify-items: center; }
.grid button { padding: 4px; border: 3px solid transparent; border-radius: 18px; background: transparent; }
.grid button[aria-pressed="true"] { border-color: var(--tile); background: var(--sunk); }
.grid .st { display: block; width: 66px; height: 66px; }
.pick .buttons { width: min(760px, 100%); }
.pick .strong { flex: 1; min-height: 56px; font-size: 20px; }
@media (prefers-reduced-motion: no-preference) { .grid button:active .st { transform: scale(1.15); } }
`;
  }

  close() {
    this.picking = null;
    this.made = this.trouble = null;
  }

  get child() {
    return this.children[this.which];
  }

  /** One sticker, cut out of the picture that holds them all. */
  _sticker(name) {
    const { el } = this;
    const number = Math.max(0, this.every.indexOf(name));
    const rows = Math.ceil(this.every.length / this.across);
    return el("i", { class: "st", role: "img", "aria-label": said(name), style: { backgroundPosition: `${((number % this.across) / (this.across - 1)) * 100}% ${rows > 1 ? (Math.floor(number / this.across) / (rows - 1)) * 100 : 0}%` } });
  }

  async _do(what, more = {}) {
    const { id } = this.child;
    this.trouble = null;
    try {
      const child = await this.ask(what, { child: id, ...more });
      this.children = this.children.map((each) => (each.id === id ? child : each));
      return true;
    } catch {
      this.trouble = "That didn’t save. Please try again.";
      return false;
    } finally {
      this.changed();
    }
  }

  view() {
    const { el, child } = this;
    const chore = ({ text, sticker }) => el("li", { class: "chore" }, sticker ? this._sticker(sticker) : null, el("span", {}, text),
      el("button", { type: "button", class: sticker ? "plain" : "strong", "data-key": `chore ${text}`, onclick: () => this._pick(text, sticker) }, sticker ? "Change it" : "Done, pick a sticker"),
      sticker ? el("button", { type: "button", class: "plain", "data-key": `back ${text}`, onclick: () => this._do("/take_back", { chore: text }) }, "Take it back") : null);
    const got = Math.min(child.path.length, child.goal);
    return el("section", { class: "child", "aria-label": child.name },
      this.children.length > 1 ? el("div", { class: "names" }, this.children.map((each, number) => el("button", { type: "button", class: "plain", "data-key": `name ${each.id}`, "aria-pressed": String(number === this.which), onclick: () => { this.close(); this.which = number; this.changed(); } }, each.name))) : null,
      this.trouble ? el("p", { class: "notice", role: "alert", style: { gridColumn: "1 / -1", margin: "0" } }, this.trouble) : null,
      el("div", { class: "group" }, this._picture(child)),
      el("section", { class: "group" }, el("h2", {}, `${child.name}’s chores today`), el("ul", {}, child.chores.map(chore))),
      el("section", { class: "group" }, el("h2", {}, "Saving stickers for"), el("p", { class: "saving" }, `${child.reward}: ${got} of ${child.goal}`),
        got === child.goal ? el("button", { type: "button", class: "strong", style: { marginTop: "12px" }, "data-key": "again", onclick: () => this._do("/start_again") }, `${child.name} has had it, so start again`) : null),
      el("section", { class: "group" }, el("h2", {}, "Theme"), el("div", { class: "themes" }, Object.entries(THEMES).map(([theme, name]) => el("button", { type: "button", class: "plain", "data-key": `theme ${theme}`, "aria-pressed": String(child.theme === theme), onclick: () => this._do("/theme", { theme }) }, name)))),
      this.owner ? this._frame(child) : null);
  }

  /** Just what the frame shows, so a grown-up can see it from the kitchen. */
  _picture(child) {
    const image = this.el("img", { class: "framed", alt: `What ${child.name}’s frame shows` });
    const { liked, framed, ...drawn } = child;
    const key = JSON.stringify(drawn);
    const kept = this._pictures.get(child.id);
    if (kept?.key !== key) {
      kept?.url.then((url) => URL.revokeObjectURL(url)).catch(() => {});
      const url = this.ask("/picture", { child: child.id }).then((raw) => URL.createObjectURL(new Blob([Uint8Array.from(atob(raw), (letter) => letter.charCodeAt(0))], { type: "image/png" })));
      url.catch(() => this._pictures.delete(child.id));
      this._pictures.set(child.id, { key, url });
    }
    this._pictures.get(child.id).url.then((url) => (image.src = url)).catch(() => {});
    return image;
  }

  _frame(child) {
    const { el } = this;
    const make = async () => {
      try {
        const { path } = await this.ask("/key", { child: child.id, do: "make" });
        this.made = location.origin + path;
        child.framed = true;
      } catch {
        this.trouble = "That didn’t work. Please try again.";
      }
      this.sure = false;
      this.changed();
    };
    const remove = async () => {
      await this.ask("/key", { child: child.id, do: "remove" }).then(() => (child.framed = false)).catch(() => (this.trouble = "That didn’t work. Please try again."));
      this.made = null;
      this.changed();
    };
    return el("section", { class: "group" }, el("h2", {}, "The frame in their room"),
      this.made ? [el("code", { class: "address" }, this.made), el("p", { style: { margin: "8px 4px" } }, "Put this address in the frame’s settings. It’s only shown once. It gets this picture and works their lamps, at home only, and nothing else.")] : null,
      el("div", { class: "themes" },
        el("button", { type: "button", class: "plain", "data-key": "address", onclick: () => { if (child.framed && !this.sure) { this.sure = true; this.changed(); } else make(); } }, this.sure ? "Yes, make a new one and stop the old one" : child.framed ? "Make a new address" : "Make its address"),
        child.framed ? el("button", { type: "button", class: "plain", "data-key": "unframe", onclick: remove }, "Turn the frame off") : null));
  }

  _pick(chore, sticker) {
    const liked = this.child.liked.length > 3;
    this.picking = { chore, sticker, kind: liked ? LIKED : Object.keys(this.groups)[0] };
    this.changed();
    this.using();
  }

  /** The child's own part: big, and nothing on it but stickers. */
  dialog() {
    if (!this.picking) return null;
    const { el, child, picking } = this;
    const kinds = [...(child.liked.length > 3 ? [LIKED] : []), ...Object.keys(this.groups)];
    const names = picking.kind === LIKED ? child.liked : this.groups[picking.kind];
    const stick = async () => {
      const { chore, sticker } = picking;
      this.picking = null;
      await this._do("/give", { chore, sticker });
    };
    return el("div", { class: "over pick", role: "dialog", "aria-label": "Pick a sticker" },
      el("h1", {}, `Well done, ${child.name}!`), el("p", {}, `Pick a sticker for “${picking.chore}”`),
      el("div", { class: "kinds" }, kinds.map((kind) => el("button", { type: "button", class: "plain", "data-key": `kind ${kind}`, "aria-pressed": String(kind === picking.kind), onclick: () => { picking.kind = kind; this.changed(); } }, kind))),
      el("div", { class: "grid" }, names.map((name) => el("button", { type: "button", "data-key": `st ${name}`, "aria-label": said(name), "aria-pressed": String(name === picking.sticker), onclick: (event) => {
        picking.sticker = name;
        // Without drawing the sheet again, which would lose their place in it
        const chosen = event.target.closest("button");
        for (const each of chosen.parentNode.children) each.setAttribute("aria-pressed", String(each === chosen));
        chosen.closest(".pick").querySelector('[data-key="stick"]').removeAttribute("disabled");
        this.using();
      } }, this._sticker(name)))),
      el("div", { class: "buttons" },
        el("button", { type: "button", class: "plain", style: { minHeight: "56px" }, "data-key": "not", onclick: () => { this.close(); this.changed(); } }, "Not now"),
        el("button", { type: "button", class: "strong", "data-key": "stick", disabled: picking.sticker ? null : "", onclick: stick }, "Stick it on")));
  }
}

function said(name) {
  return name.replaceAll("-", " ");
}
