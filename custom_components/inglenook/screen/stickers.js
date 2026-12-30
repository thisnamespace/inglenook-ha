/* A child's chores and stickers, for a grown-up signed in on their own phone. The grown-up
 * says a chore is done and hands the phone over, and the child picks the sticker. Chores and
 * presents are changed here too. A wall screen never loads this, and home wouldn't listen to
 * it if it did.
 */
const THEMES = { space: "Space", meadow: "Meadow", sea: "Sea" };
const LIKED = "Favourites", OURS = "Our own";
const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const MOST_CHORES = 6, MOST_PRESENTS = 6, FEWEST = 3, MOST = 30, USUAL = 10;

export class StickerSheet {
  constructor({ el, files, stamp, ask, send, look, smaller, changed, using, owner }) {
    Object.assign(this, { el, files, stamp, ask, send, look, smaller, changed, using, owner, children: [], groups: {}, own: [], across: 16, things: [], ideas: {}, which: 0 });
    this._photos = new Map();
    this._ours = new Map(); // the family's own stickers, each fetched once
    this._pictures = new Map(); // what each child's frame shows, by what it was drawn from
  }

  async read() {
    const { children, groups, across, own = [], things = [], ideas = {} } = await this.ask("");
    Object.assign(this, { children, groups, across, own, things, ideas, every: Object.values(groups).flat() });
    this.which = Math.min(this.which, Math.max(0, children.length - 1));
  }

  get css() {
    return `
.child { grid-column: 1 / -1; display: grid; gap: 24px; grid-template-columns: repeat(auto-fit, minmax(min(340px, 100%), 1fr)); align-items: start; }
.names, .themes, .kinds { display: flex; flex-wrap: wrap; gap: 10px; }
.names { grid-column: 1 / -1; }
.names [aria-pressed="true"], .themes [aria-pressed="true"], .kinds [aria-pressed="true"] { background: var(--tile); color: var(--on-tile); }
.framed { display: block; width: 100%; aspect-ratio: 16 / 10; border-radius: 16px; background: var(--sunk); }
.group li.chore { flex-wrap: wrap; padding-top: 12px; padding-bottom: 12px; }
.week { display: grid; grid-template-columns: repeat(7, minmax(0, 1fr)); gap: 4px; width: 100%; }
.week button { display: grid; justify-items: center; align-content: start; gap: 2px; min-height: 64px; padding: 5px 0; border: 0; border-radius: 10px; background: transparent; color: var(--muted); font-size: 13px; line-height: 16px; }
.week button[aria-current] { background: var(--sunk); color: inherit; font-weight: 700; }
.week button:disabled { opacity: .45; }
.chore [aria-pressed="true"] { box-shadow: inset 0 0 0 2px var(--tile); }
.week .st { width: 40px; height: 40px; }
.week .space { width: 28px; height: 28px; margin: 6px; border: 2px dashed var(--line); border-radius: 50%; }
.chore > span { flex: 1; min-width: 120px; }
.st { flex: none; width: 56px; height: 56px; background: url(${this.files}/stickers.webp${this.stamp}) no-repeat; background-size: ${this.across * 100}% auto; }
.st.own { background: none; object-fit: contain; }
.th { flex: none; width: 44px; height: 44px; background: url(${this.files}/things.webp${this.stamp}) no-repeat; background-size: ${this.across * 100}% auto; }
.saving { display: flex; align-items: center; gap: 14px; margin: 0; padding: 14px 16px; background: var(--card); border-radius: 16px; font-size: 20px; line-height: 26px; }
.saving img, .present img { width: 64px; height: 64px; border-radius: 50%; object-fit: cover; }
.under { display: flex; flex-wrap: wrap; gap: 10px; margin-top: 12px; }
.change { gap: 16px; }
.change > * { width: min(640px, 100%); margin-left: auto; margin-right: auto; }
.change h1 { font-size: 28px; line-height: 34px; }
.choices { display: grid; grid-template-columns: repeat(auto-fill, minmax(158px, 1fr)); gap: 8px; }
.choice { display: flex; border-radius: 14px; background: var(--card); }
.choice > button { min-height: 60px; border: 3px solid transparent; border-radius: 14px; background: transparent; color: inherit; font-size: 18px; }
.choice > button:first-child { flex: 1; display: flex; align-items: center; gap: 10px; min-width: 0; padding: 4px 8px; text-align: left; line-height: 21px; }
.choice > [aria-pressed="true"] { border-color: var(--tile); background: var(--sunk); font-weight: 600; }
.choice > .drop { padding: 0 14px; color: var(--muted); }
.foot { position: sticky; bottom: calc(-24px - env(safe-area-inset-bottom, 0px)); display: grid; gap: 10px; padding: 12px 0 calc(24px + env(safe-area-inset-bottom, 0px)); background: var(--page); text-align: center; }
.foot .buttons > * { flex: 1; min-height: 52px; }
.adding { display: flex; gap: 10px; }
.adding input, .present input[type="text"] { flex: 1; min-width: 0; min-height: 48px; padding: 0 14px; border: 1px solid var(--line); border-radius: 12px; background: var(--card); color: inherit; font: inherit; font-size: 18px; }
.present { display: grid; gap: 12px; padding: 14px 16px; border-radius: 16px; background: var(--card); }
.present > div { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; }
.present output { min-width: 108px; text-align: center; font-size: 18px; }
.present label.plain { display: inline-flex; align-items: center; cursor: pointer; }
.present label.plain input { position: absolute; opacity: 0; width: 1px; height: 1px; }
.present label.plain:focus-within { outline: 3px solid var(--tile); }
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
    this.picking = this.swapping = this.giving = this.made = this.trouble = null;
  }

  /** While something is being chosen, nothing draws over it. */
  get busy() {
    return Boolean(this.picking || this.swapping || this.giving);
  }

  get child() {
    return this.children[this.which];
  }

  /** One picture, cut out of the file that holds them all. */
  _cut(kind, names, name) {
    const number = Math.max(0, names.indexOf(name));
    const rows = Math.ceil(names.length / this.across);
    return this.el("i", { class: kind, ...(kind === "st" ? { role: "img", "aria-label": said(name) } : { "aria-hidden": "true" }), style: { backgroundPosition: `${((number % this.across) / (this.across - 1)) * 100}% ${rows > 1 ? (Math.floor(number / this.across) / (rows - 1)) * 100 : 0}%` } });
  }

  _sticker(name) {
    const own = this.own.find(({ id }) => id === name);
    // One that's been taken away is a star, as it is on the frame
    return own ? this._our(own) : this._cut("st", this.every, this.every.includes(name) ? name : "glowing-star");
  }

  /** One the family made, sent from a grown-up's phone. */
  _our({ id, name }) {
    const image = this.el("img", { class: "st own", alt: name });
    if (!this._ours.has(id)) {
      const url = this.look(`own/${encodeURIComponent(id)}`).then((picture) => URL.createObjectURL(picture));
      url.catch(() => this._ours.delete(id));
      this._ours.set(id, url);
    }
    this._ours.get(id).then((url) => (image.src = url)).catch(() => {});
    return image;
  }

  _called(name) {
    return this.own.find(({ id }) => id === name)?.name ?? said(name);
  }

  _thing(name) {
    return this._cut("th", this.things, name ?? "glowing-star");
  }

  async _do(what, more = {}) {
    const { id } = this.child;
    this.trouble = null;
    try {
      this._now(await this.ask(what, { child: id, ...more }));
      return true;
    } catch {
      this.trouble = "That didn’t save. Please try again.";
      return false;
    } finally {
      this.changed();
    }
  }

  _now(child) {
    this.children = this.children.map((each) => (each.id === child.id ? child : each));
  }

  view() {
    const { el, child } = this;
    const today = child.today;
    const chore = ({ text, week, picture, often, many }) => {
      const sticker = week[today];
      return el("li", { class: "chore" }, sticker ? this._sticker(sticker) : this._thing(picture), el("span", {}, text),
        el("button", { type: "button", class: sticker ? "plain" : "strong", "data-key": `chore ${text}`, onclick: () => this._pick(text, sticker, today) }, !sticker ? "Done, pick a sticker" : often ? "Again, pick another" : "Change it"),
        el("button", { type: "button", class: "plain", "data-key": `often ${text}`, "aria-pressed": String(Boolean(often)), onclick: () => this._do("/often", { chore: text, often: !often }) }, often ? "One every time" : "One a day"),
        el("div", { class: "week" }, week.map((each, day) => el("button", { type: "button", "data-key": `day ${day} ${text}`, "aria-label": `${text}, ${DAYS[day]}${each ? `: ${this._called(each)}` : ""}`, "aria-current": day === today ? "date" : null, disabled: day > today ? "" : null, onclick: () => this._pick(text, each, day) }, DAYS[day].slice(0, 3), each ? this._sticker(each) : el("i", { class: "space" }), many?.[day] > 1 ? el("b", {}, `×${many[day]}`) : null))));
    };
    const got = Math.min(child.path.length, child.goal);
    const [present] = child.presents;
    return el("section", { class: "child", "aria-label": child.name },
      this.children.length > 1 ? el("div", { class: "names" }, this.children.map((each, number) => el("button", { type: "button", class: "plain", "data-key": `name ${each.id}`, "aria-pressed": String(number === this.which), onclick: () => { this.close(); this.which = number; this.changed(); } }, each.name))) : null,
      this.trouble ? el("p", { class: "notice", role: "alert", style: { gridColumn: "1 / -1", margin: "0" } }, this.trouble) : null,
      el("div", { class: "group" }, this._picture(child)),
      el("section", { class: "group" }, el("h2", {}, `${child.name}’s chores this week`),
        child.chores.length ? el("ul", {}, child.chores.map(chore)) : el("p", { class: "empty" }, "None yet. Choose up to six."),
        el("div", { class: "under" }, el("button", { type: "button", class: child.chores.length ? "plain" : "strong", "data-key": "swap", onclick: () => this._swap() }, child.chores.length ? "Swap chores" : "Choose chores"))),
      el("section", { class: "group" }, el("h2", {}, "Saving stickers for"),
        el("p", { class: "saving" }, present?.photo ? this._photo(child, present) : null, el("span", {}, `${present ? present.name : "A present"}: ${got} of ${child.goal}`)),
        el("div", { class: "under" },
          got === child.goal ? el("button", { type: "button", class: "strong", "data-key": "given", onclick: () => this._do("/given") }, `${child.name} has had it`) : null,
          el("button", { type: "button", class: present ? "plain" : "strong", "data-key": "presents", onclick: () => this._give() }, present ? "Presents" : "Choose a present"))),
      el("section", { class: "group" }, el("h2", {}, "Theme"), el("div", { class: "themes" }, Object.entries(THEMES).map(([theme, name]) => el("button", { type: "button", class: "plain", "data-key": `theme ${theme}`, "aria-pressed": String(child.theme === theme), onclick: () => this._do("/theme", { theme }) }, name)))),
      this.owner ? this._frame(child) : null);
  }

  /** Just what the frame shows, so a grown-up can see it from the kitchen. */
  _picture(child) {
    const image = this.el("img", { class: "framed", alt: `What ${child.name}’s frame shows` });
    const { liked, framed, known, days, ...drawn } = child;
    const key = JSON.stringify(drawn);
    const kept = this._pictures.get(child.id);
    if (kept?.key !== key) {
      kept?.url.then((url) => URL.revokeObjectURL(url)).catch(() => {});
      const url = this.ask("/picture", { child: child.id }).then((raw) => URL.createObjectURL(new Blob([Uint8Array.from(atob(raw), (letter) => letter.charCodeAt(0))], { type: "image/jpeg" })));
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
      this.made ? [el("code", { class: "address" }, this.made), el("p", { style: { margin: "8px 4px" } }, "Open this address in the browser of a tablet or a photo frame, or put it in an e-paper frame’s settings. It’s only shown once. It gets this picture and works their lamps, at home only, and nothing else.")] : null,
      el("div", { class: "themes" },
        el("button", { type: "button", class: "plain", "data-key": "address", onclick: () => { if (child.framed && !this.sure) { this.sure = true; this.changed(); } else make(); } }, this.sure ? "Yes, make a new one and stop the old one" : child.framed ? "Make a new address" : "Make its address"),
        child.framed ? el("button", { type: "button", class: "plain", "data-key": "unframe", onclick: remove }, "Turn the frame off") : null));
  }

  _pick(chore, sticker, day) {
    const liked = this.child.liked.length > 3;
    this.picking = { chore, sticker, day, had: sticker, kind: liked ? LIKED : Object.keys(this.groups)[0] };
    this.changed();
    this.using();
  }

  // --- chores ----------------------------------------------------------------

  _swap() {
    const { child } = this;
    this.trouble = null;
    this.swapping = { chosen: child.chores.map(({ text }) => text), typed: "", started: [], age: this._age() };
    this.changed();
    this.using();
  }

  /** The ages to open at: whichever has most of the chores they've got now. Nobody is asked how
   * old a child is, and every age is there for every child. */
  _age() {
    const now = new Set(this.child.chores.map(({ text }) => text.toLowerCase()));
    const fits = ([, some]) => some.filter(({ text }) => now.has(text.toLowerCase())).length;
    return Object.entries(this.ideas).reduce((best, each) => (best && fits(best) >= fits(each) ? best : each), null)?.[0];
  }

  /** The first six for that age, on a chart with nothing on it yet. What's been tapped already
   * stays, and another age's six take the place of these. */
  _start() {
    const { swapping } = this;
    const six = this.ideas[swapping.age].slice(0, MOST_CHORES).map(({ text }) => text);
    const tapped = swapping.chosen.filter((each) => !swapping.started.includes(each));
    swapping.chosen = [...new Set([...tapped, ...six])].slice(0, MOST_CHORES);
    swapping.started = swapping.chosen.filter((each) => !tapped.includes(each));
    this.trouble = null;
    this.changed();
    this.using();
  }

  /** What there is to choose from: the ones they've had, then some ideas. Each is there once. */
  _choices() {
    const { child } = this;
    const had = [...child.chores, ...child.known, ...this.swapping.chosen.map((text) => ({ text }))];
    const seen = new Set(), pictures = new Map(Object.values(this.ideas).flat().map(({ text, picture }) => [text.toLowerCase(), picture]));
    return Object.entries({ "Today and before": had, ...this.ideas }).map(([kind, some]) => [kind, some.filter(({ text }) => !seen.has(text.toLowerCase()) && seen.add(text.toLowerCase())).map(({ text, picture }) => ({ text, picture: picture ?? pictures.get(text.toLowerCase()) }))]).filter(([, some]) => some.length);
  }

  _swapping() {
    const { el, child, swapping } = this;
    const own = new Set(child.known.map(({ text }) => text));
    const ideas = new Set(Object.values(this.ideas).flat().map(({ text }) => text.toLowerCase()));
    const add = () => {
      const text = swapping.typed.trim().replace(/\s+/g, " ").slice(0, 40);
      if (!text) return;
      this.trouble = null;
      const known = this._choices().flatMap(([, some]) => some).find((each) => each.text.toLowerCase() === text.toLowerCase())?.text ?? text;
      if (swapping.chosen.includes(known)) swapping.typed = "";
      else if (swapping.chosen.length >= MOST_CHORES) this.trouble = "That’s six already. Take one off first.";
      else { swapping.chosen.push(known); swapping.typed = ""; }
      this.changed();
    };
    const tap = (text) => (event) => {
      const button = event.target.closest("button"), on = swapping.chosen.includes(text), say = button.closest(".change").querySelector('[role="status"]');
      if (!on && swapping.chosen.length >= MOST_CHORES) return void (say.textContent = "That’s six already. Take one off first.");
      swapping.chosen = on ? swapping.chosen.filter((each) => each !== text) : [...swapping.chosen, text];
      // Without drawing it all again, which would lose their place in it
      button.setAttribute("aria-pressed", String(!on));
      say.textContent = counted(swapping.chosen.length);
      this.using();
    };
    const save = async () => {
      if (await this._do("/chores", { chores: swapping.chosen })) { this.swapping = null; this.changed(); }
    };
    const choices = ([kind, some]) => el("section", { class: "group" }, el("h2", {}, kind), el("div", { class: "choices" }, some.map(({ text, picture }) => el("div", { class: "choice" },
      el("button", { type: "button", "data-key": `choice ${text}`, "aria-pressed": String(swapping.chosen.includes(text)), onclick: tap(text) }, this._thing(picture), text),
      own.has(text) && !ideas.has(text.toLowerCase()) ? el("button", { type: "button", class: "drop", "data-key": `drop ${text}`, "aria-label": `Forget ${text}`, onclick: () => { swapping.chosen = swapping.chosen.filter((each) => each !== text); this._do("/forget_chore", { chore: text }); } }, "×") : null))));
    const all = this._choices(), ages = Object.keys(this.ideas);
    return el("div", { class: "over change", role: "dialog", "aria-label": "Swap chores" },
      el("h1", {}, `${child.name}’s chores`),
      el("div", { class: "adding" },
        valued(el("input", { type: "text", maxlength: "40", placeholder: "One of your own", "aria-label": "One of your own", "data-key": "own", oninput: (event) => { swapping.typed = event.target.value; this.using(); }, onkeydown: (event) => { if (event.key === "Enter") add(); } }), swapping.typed),
        el("button", { type: "button", class: "plain", "data-key": "add", onclick: add }, "Add")),
      all.filter(([kind]) => !(kind in this.ideas)).map(choices),
      ages.length ? el("section", { class: "group" }, el("h2", {}, "Ideas by age"), el("p", { style: { margin: "0 4px 12px" } }, "The ages are only a guide. Mix them however suits your child."),
        el("div", { class: "themes" }, ages.map((age) => el("button", { type: "button", class: "plain", "data-key": `age ${age}`, "aria-pressed": String(age === swapping.age), onclick: () => { swapping.age = age; this.changed(); this.using(); } }, age))),
        child.chores.length ? null : el("div", { class: "under" }, el("button", { type: "button", class: "plain", "data-key": "start", onclick: () => this._start() }, "Start with six for this age"))) : null,
      all.filter(([kind]) => kind === swapping.age).map(choices),
      el("div", { class: "foot" }, el("p", { role: "status" }, this.trouble ?? counted(swapping.chosen.length)), el("div", { class: "buttons" },
        el("button", { type: "button", class: "plain", "data-key": "not", onclick: () => { this.close(); this.changed(); } }, "Cancel"),
        el("button", { type: "button", class: "strong", "data-key": "save", onclick: save }, "Save"))));
  }

  // --- presents --------------------------------------------------------------

  _give() {
    this.trouble = null;
    const { presents, goal } = this.child;
    this.giving = presents.length ? presents.map((each) => ({ ...each })) : [{ name: "", goal }];
    this.changed();
    this.using();
  }

  /** Everything on the list, as home should have it. What's still blank is left off. */
  async _keep() {
    const named = this.giving.filter((each) => each.name.trim());
    if (!(await this._do("/presents", { presents: named.map(({ id, name, goal }) => ({ ...(id ? { id } : {}), name: name.trim(), goal })) }))) return false;
    this.child.presents.forEach((kept, number) => Object.assign(named[number], kept));
    return true;
  }

  async _shoot(present, file) {
    if (!file) return;
    if (!present.name.trim()) {
      this.trouble = "Give it a name first.";
      return void this.changed();
    }
    present.busy = true;
    this.changed();
    try {
      const photo = await this.smaller(file).catch(() => { throw new Error("That doesn’t look like a photo."); });
      if (await this._keep()) {
        const body = new FormData();
        body.append("photo", photo, "photo.jpg");
        this._now(await this.send(`${encodeURIComponent(this.child.id)}/${encodeURIComponent(present.id)}`, body));
        present.photo = this.child.presents.find(({ id }) => id === present.id)?.photo;
      }
    } catch (trouble) {
      this.trouble = trouble.message || "That didn’t save. Please try again.";
    }
    present.busy = false;
    this.changed();
    this.using();
  }

  _photo(child, present) {
    const image = this.el("img", { alt: "" });
    if (!this._photos.has(present.photo)) {
      const url = this.look(`${encodeURIComponent(child.id)}/${encodeURIComponent(present.id)}`).then((photo) => URL.createObjectURL(photo));
      url.catch(() => this._photos.delete(present.photo));
      this._photos.set(present.photo, url);
    }
    this._photos.get(present.photo).then((url) => (image.src = url)).catch(() => {});
    return image;
  }

  _giving() {
    const { el, child, giving } = this;
    const step = (present, by) => (event) => {
      present.goal = Math.max(FEWEST, Math.min(MOST, present.goal + by));
      event.target.closest(".present").querySelector("output").textContent = `${present.goal} stickers`;
      this.using();
    };
    const save = async () => {
      if (await this._keep()) { this.giving = null; this.changed(); }
    };
    return el("div", { class: "over change", role: "dialog", "aria-label": "Presents" },
      el("h1", {}, `${child.name}’s presents`),
      el("p", {}, `${child.name} is saving for the first one. When it’s earned, the next one takes its place.`),
      this.trouble ? el("p", { class: "notice", role: "alert" }, this.trouble) : null,
      giving.map((present, number) => el("section", { class: "present", "aria-label": present.name || "A new present" },
        el("div", {}, present.photo ? this._photo(child, present) : null,
          valued(el("input", { type: "text", maxlength: "40", placeholder: "Space sticker set", "aria-label": "What is it?", "data-key": `named ${number}`, oninput: (event) => { present.name = event.target.value; this.using(); } }), present.name)),
        el("div", {},
          el("button", { type: "button", class: "plain", "data-key": `less ${number}`, "aria-label": "Fewer stickers", onclick: step(present, -1) }, "−"),
          el("output", {}, `${present.goal} stickers`),
          el("button", { type: "button", class: "plain", "data-key": `more ${number}`, "aria-label": "More stickers", onclick: step(present, 1) }, "+")),
        el("div", {},
          el("label", { class: "plain" }, present.busy ? "Saving the photo" : present.photo ? "Change the photo" : "Add a photo of it", el("input", { type: "file", accept: "image/*", "data-key": `photo ${number}`, disabled: present.busy ? "" : null, onchange: (event) => this._shoot(present, event.target.files[0]) })),
          number ? el("button", { type: "button", class: "plain", "data-key": `sooner ${number}`, onclick: () => { giving.splice(number - 1, 0, giving.splice(number, 1)[0]); this.changed(); } }, "Move up") : null,
          el("button", { type: "button", class: "plain", "data-key": `remove ${number}`, onclick: () => { giving.splice(number, 1); this.changed(); } }, "Remove")))),
      giving.length < MOST_PRESENTS ? el("button", { type: "button", class: "plain", "data-key": "another", onclick: () => { giving.push({ name: "", goal: giving.at(-1)?.goal ?? USUAL }); this.changed(); } }, giving.length ? "Add the next one" : "Add a present") : null,
      el("div", { class: "foot" }, el("div", { class: "buttons" },
        el("button", { type: "button", class: "plain", "data-key": "not", onclick: () => { this.close(); this.changed(); } }, "Cancel"),
        el("button", { type: "button", class: "strong", "data-key": "save", onclick: save }, "Save"))));
  }

  dialog() {
    return this.picking ? this._picking() : this.swapping ? this._swapping() : this.giving ? this._giving() : null;
  }

  /** The child's own part: big, and nothing on it but stickers. */
  _picking() {
    const { el, child, picking } = this;
    const kinds = [...(child.liked.length > 3 ? [LIKED] : []), ...(this.own.length ? [OURS] : []), ...Object.keys(this.groups)];
    const names = picking.kind === LIKED ? child.liked : picking.kind === OURS ? this.own.map(({ id }) => id) : this.groups[picking.kind];
    const stick = async () => {
      const { chore, sticker } = picking;
      this.picking = null;
      await this._do("/give", { chore, sticker, day: child.days[picking.day] });
    };
    const back = async () => {
      this.picking = null;
      await this._do("/take_back", { chore: picking.chore, day: child.days[picking.day] });
    };
    return el("div", { class: "over pick", role: "dialog", "aria-label": "Pick a sticker" },
      el("h1", {}, `Well done, ${child.name}!`), el("p", {}, `Pick a sticker for “${picking.chore}”${picking.day === child.today ? "" : ` on ${DAYS[picking.day]}`}`),
      el("div", { class: "kinds" }, kinds.map((kind) => el("button", { type: "button", class: "plain", "data-key": `kind ${kind}`, "aria-pressed": String(kind === picking.kind), onclick: () => { picking.kind = kind; this.changed(); } }, kind))),
      el("div", { class: "grid" }, names.map((name) => el("button", { type: "button", "data-key": `st ${name}`, "aria-label": this._called(name), "aria-pressed": String(name === picking.sticker), onclick: (event) => {
        picking.sticker = name;
        // Without drawing the sheet again, which would lose their place in it
        const chosen = event.target.closest("button");
        for (const each of chosen.parentNode.children) each.setAttribute("aria-pressed", String(each === chosen));
        chosen.closest(".pick").querySelector('[data-key="stick"]').removeAttribute("disabled");
        this.using();
      } }, this._sticker(name)))),
      el("div", { class: "buttons" },
        el("button", { type: "button", class: "plain", style: { minHeight: "56px" }, "data-key": "not", onclick: () => { this.close(); this.changed(); } }, "Not now"),
        picking.had ? el("button", { type: "button", class: "plain", style: { minHeight: "56px" }, "data-key": "back", onclick: back }, "Take it back") : null,
        el("button", { type: "button", class: "strong", "data-key": "stick", disabled: picking.sticker ? null : "", onclick: stick }, "Stick it on")));
  }
}

const counted = (many) => (many ? `${many} of up to six. Tap to add one or take it off.` : "Tap up to six.");

function valued(input, value) {
  input.value = value;
  return input;
}

function said(name) {
  return name.replaceAll("-", " ");
}
