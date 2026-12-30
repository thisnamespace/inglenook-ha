/* The family's screen. A corkboard while it's resting, and Inglenook's own plain look
 * once someone touches it.
 *
 * Everything on it is drawn as text, never as markup, because a calendar invitation or a
 * list item can be written by a stranger. Nothing is loaded from the internet.
 */
const NEW = new URL(import.meta.url).search; // on every picture too, or a browser shows the ones it kept from before an update
const PAGES = ["Today", "Week", "Meals", "Chores", "Shopping", "Pinned", "Playing", "Stickers", "Guests", "Family", "Person"]; // as home asks for them by name
const [HOME, CALENDAR, MEALS, TO_DO, SHOPPING, PINNED, PLAYING, STICKERS, GUESTS, FAMILY, PERSON] = PAGES.keys();
// The app's own places, in its order. Everything else is a page inside Family, with one way back
const PLACES = [[HOME, "Home", "home"], [CALENDAR, "Calendar", "calendar"], [FAMILY, "Family", "family"]];
const TITLES = { [CALENDAR]: "This week", [FAMILY]: "Family", [MEALS]: "Meals", [TO_DO]: "To do", [SHOPPING]: "Shopping list", [PINNED]: "Pinned", [PLAYING]: "Playing", [STICKERS]: "Stars and stickers", [GUESTS]: "Guests" };
// Line drawings, 24 square, the same ones as the app
const LINES = {
  home: "M4 11l8-7 8 7v9h-5.5v-5a2.5 2.5 0 0 0-5 0v5H4z", calendar: "M6.5 5h11A2.5 2.5 0 0 1 20 7.5v10a2.5 2.5 0 0 1-2.5 2.5h-11A2.5 2.5 0 0 1 4 17.5v-10A2.5 2.5 0 0 1 6.5 5zM4 10h16M8.5 3v4M15.500 3v4",
  family: "M9 4.500a3.500 3.500 0 1 0 0 7a3.500 3.500 0 1 0 0-7M2.500 20c0-4 3-6 6.500-6s6.500 2 6.500 6M16 5a3.500 3.500 0 0 1 0 6.500M18 14.500c2.200.8 3.500 2.600 3.500 5.500",
  settings: "M12 9a3 3 0 1 0 0 6a3 3 0 1 0 0-6M12 3v3M12 18v3M3 12h3M18 12h3M5.600 5.600l2.100 2.100M16.300 16.300l2.100 2.100M18.400 5.600l-2.100 2.100M7.700 16.300l-2.100 2.100",
  todo: "M5 7l1.500 1.500L9.500 5.500M5 16l1.500 1.500L9.500 14.500M13 7h7M13 16h7", basket: "M4 9h16l-1.600 10H5.600zM8 9l3-5M16 9l-3-5", meals: "M7 3v7a2 2 0 0 1-4 0V3M5 3v18M17 21v-7h-3V8c0-3 1.500-5 3-5z", playing: "M9 18V6l10-2v12M9 18a2.500 2.500 0 1 1-5 0a2.500 2.500 0 1 1 5 0M19 16a2.500 2.500 0 1 1-5 0a2.500 2.500 0 1 1 5 0",
  pinned: "M9 4h6l-1 6 3 3v2H7v-2l3-3zM12 15v6", star: "M12 4l2.400 5 5.600.7-4.100 3.800 1.100 5.500-5-2.800-5 2.800 1.100-5.500L4 9.700 9.600 9z", guests: "M5 21V4h10v17M3 21h18M15 7h4v14M12 12v.1", screen: "M5 5h14a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2zM9 21h6",
  timer: "M12 6.500a7.500 7.500 0 1 0 0 15a7.500 7.500 0 1 0 0-15M12 10v4l2.500 1.500M9.500 3h5", board: "M4 5h16v14H4zM8 9h3v4H8zM14 9h3M14 13h3", recipe: "M5 5c3-1 5-1 7 .500 2-1.500 4-1.500 7-.500v14c-3-1-5-1-7 .500-2-1.500-4-1.500-7-.500zM12 5.500v14", on: "M9.500 6l6 6-6 6", back: "M14.500 6l-6 6 6 6",
};
const DISCS = 6; // colours for people, in the order the calendars name them
const EVENING = 17; // from this hour, tomorrow comes before what's left to do
const LONGEST_SIDE = 1800;
const TURN_MS = 30_000;
const MINUTES = [1, 3, 5, 10, 15, 20, 30, 45, 60];
const LAST_SECONDS = 10;
const RING_MS = 2 * 60_000;
const DONE_MS = 5 * 60_000;
const GONE_MS = 5_000; // past nought, with no word from home
const CATCH_UP_MS = 3_000; // for a speaker to say it has the volume it was given
const PINS = ["red", "blue", "yellow", "green", "white"];
const DAYS = ["#A8443B", "#2F6D8C", "#4E7D46", "#B07A1E", "#75508A", "#3D6B66"];
const FONTS = { Hand: "patrick-hand", Pen: "reenie-beanie", Felt: "covered-by-your-grace", Menu: "playfair-display-italic", "Menu Heading": "playfair-display", Print: "libre-franklin", Digits: "dseg7", Sign: "kaushan-script" };
const ONE_TURN = 1.8; // seconds, at 33 and a third
const TILTS = [-0.9, 0.7, -0.6, 1, -0.8, 0.6];
const SVG = "http://www.w3.org/2000/svg";

const CSS = `
:host { position: fixed; inset: 0; z-index: 10; display: block; overflow: hidden; }
* { box-sizing: border-box; }
h1, h2, p, ul { margin: 0; padding: 0; }
ul { list-style: none; }
button { font: inherit; color: inherit; cursor: pointer; }

/* Resting: one big corkboard, to the edges of the screen. The TV or the tablet is its frame,
   and the shadow round the edge is what that would drop on it. A clock and a menu
   aren't things you'd pin, so they hang on it. Sizes follow the screen, so it reads the same
   on a tablet or a TV */
.cork { position: absolute; inset: 0; overflow: hidden; display: grid; gap: .9em 2.5em; padding: calc(1.7em + env(safe-area-inset-top, 0px)) 2.2em 1.9em 2.1em; font-size: min(1.72vw, 3.05vh); line-height: 1.22; color: #1C2A5E;
  background: #B98B57 center / cover; font-family: "Inglenook Pen", "Inglenook Hand", "Comic Sans MS", cursive; cursor: pointer; grid-template: "title hang" auto "board hang" minmax(0, 1fr) / minmax(0, 1fr) 11.6em; }
.cork h1, .cork h2, .cork h3 { font-weight: 400; margin: 0; }
.felt { font-family: "Inglenook Felt", "Inglenook Hand", cursive; }
.print { font-family: "Inglenook Print", system-ui, sans-serif; }
/* Something real: its picture, shadow and all, sits behind what's written on it */
.real { position: relative; min-width: 0; }
.real::before { content: ""; position: absolute; inset: var(--out, 0); background: var(--picture) center / 100% 100% no-repeat; pointer-events: none; }
.real > * { position: relative; }
.ink { mix-blend-mode: multiply; }
.sheet, .planner { font-size: .84em; }
.page, .index, .planner { -webkit-text-stroke: .022em currentColor; }
.cork .print, .cork .print *, .cork b { -webkit-text-stroke: 0; }
.pin { position: absolute !important; top: -2.5em; left: 50%; width: 5.3em; height: 5.3em; margin-left: -2.45em; z-index: 1; background: var(--pin) center / contain no-repeat; pointer-events: none; }
.pin.left { left: 1.6%; } .pin.right { left: 98.4%; }

.sky { float: right; display: inline-flex; align-items: center; gap: .15em; font-size: .82em; letter-spacing: 0; white-space: nowrap; }
.sky img { width: 1.7em; height: 1.7em; margin: -.35em 0; }
.page .sky { font-size: .62em; margin-top: .3em; }
.planner .sky img { width: 1.5em; height: 1.5em; margin: -.2em 0; }

.hang { grid-area: hang; display: flex; flex-direction: column; align-items: center; justify-content: space-evenly; min-width: 0; min-height: 0; container-type: size; }
.cork.bare { grid-template-columns: minmax(0, 1fr) 9.4em; }
/* Both with air between them, however short the wall is */
.hang > .real, .hang > .deck { font-size: calc(min(100cqw / 11.6, 100cqh / 28.5)); }
.hang.playing > .real, .hang.playing > .deck { font-size: calc(min(100cqw / 11.6, 100cqh / 34)); }
.dial { --out: -12%; width: 8.8em; aspect-ratio: 1; flex: none; }
.clock { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
.hands { position: absolute !important; inset: 0; filter: drop-shadow(.11em .14em .07em rgba(20, 22, 20, .42)); }
.hand { position: absolute; left: 50%; bottom: 50%; transform-origin: 50% 100%; border-radius: .1em .1em 0 0; background: linear-gradient(90deg, #35373A, #101113 45%, #232427); }
.hand.hour { width: .42em; height: 25%; margin-left: -.21em; } .hand.minute { width: .28em; height: 37%; margin-left: -.14em; }
.hand.second { width: .09em; height: 40%; margin-left: -.045em; background: #B3221C; }
.hub { position: absolute; left: 50%; top: 50%; width: .74em; height: .74em; margin: -.37em; border-radius: 50%; background: radial-gradient(circle at 35% 30%, #6A6C70, #17181A 62%); }
@media (prefers-reduced-motion: no-preference) { .hand.second { animation: round 60s steps(60) infinite; } @keyframes round { from { transform: rotate(0); } to { transform: rotate(360deg); } } }
@media (prefers-reduced-motion: reduce) { .hand.second { display: none; } }
/* The week's meals, as a restaurant would print them: the day goes where the price would be */
.menu { --out: -8% -12%; width: 11em; aspect-ratio: 1 / 1.5; flex: none; color: #2A211B; font-family: "Inglenook Menu", Georgia, serif; }
.menu .pages { position: absolute; inset: 10.4% 15.5% 10%; display: flex; flex-direction: column; text-align: center; }
.menu h2 { font: 600 1.28em/1.05 "Inglenook Menu Heading", Georgia, serif; letter-spacing: .13em; text-indent: .13em; text-transform: uppercase; }
.menu .rule { flex: none; width: 3em; height: .5em; margin: .22em auto .3em; background: radial-gradient(circle at 50% 50%, #A97C3A .13em, transparent .15em), linear-gradient(#A97C3A, #A97C3A) 0 50% / 1.15em .05em no-repeat, linear-gradient(#A97C3A, #A97C3A) 100% 50% / 1.15em .05em no-repeat; }
.menu .label { font: 600 .5em/1.3 "Inglenook Print", system-ui, sans-serif; letter-spacing: .16em; text-indent: .16em; text-transform: uppercase; color: #8A6430; }
.menu .tonight { font-size: 1.18em; line-height: 1.08; overflow-wrap: anywhere; }
.menu .tonight.long { font-size: .92em; }
.menu .rest { flex: 1; min-height: 0; overflow: hidden; margin-top: .75em; display: flex; flex-direction: column; justify-content: space-evenly; font-size: .78em; line-height: 1.12; }
.menu .course { display: flex; align-items: baseline; gap: .3em; text-align: left; }
.menu .dish { min-width: 0; max-width: 78%; overflow-wrap: anywhere; }
.menu .dish.none { opacity: .6; }
.menu .dots { flex: 1; min-width: .5em; border-bottom: .08em dotted rgba(42, 33, 27, .6); }
.menu .course .day { flex: none; font: 600 .72em/1 "Inglenook Print", system-ui, sans-serif; color: #8A6430; }

.cork::after { content: ""; position: absolute; inset: 0; box-shadow: inset .3em .42em 1.1em rgba(35, 18, 4, .5), inset -.1em -.1em .6em rgba(35, 18, 4, .28); pointer-events: none; }
.board { grid-area: board; position: relative; min-width: 0; min-height: 0; display: grid; gap: 0 2.1em; grid-template-columns: minmax(0, 1.12fr) minmax(0, 1fr) minmax(0, .82fr); grid-template-rows: minmax(0, 1fr) auto; }
.title { --out: -7.5% -5.02%; grid-area: title; justify-self: start; display: flex; align-items: baseline; gap: .7em; padding: .28em 1.6em .34em .9em; white-space: nowrap; }
.title h1 { font: 400 2em/1.1 "Inglenook Felt", "Inglenook Hand", cursive; color: #22252B; }
.title p { font-size: 1.9em; line-height: 1; -webkit-text-stroke: .02em currentColor; white-space: nowrap; }
.title .pin { font-size: .8em; left: 98%; top: -2.2em; }
/* Pinned where nothing's written */
.page .pin { left: 13%; } .index .pin { left: 82%; }
.page h2 { white-space: nowrap; }
.page .when { font-size: .66em; margin-left: .1em; opacity: .8; }
.sheet { align-self: start; max-height: 100%; display: flex; flex-direction: column; margin-top: 1em; }
.sheet .clip { flex: 0 1 auto; line-height: 1.2; padding-bottom: .4em; min-height: 0; overflow: hidden; }
.column { max-height: 100%; } .column .sheet { align-self: stretch; flex: 0 1 auto; min-height: 0; }
.page { --out: -5.56%; --line: 1.72em; padding: .75em .9em 1em .9em; }
.page .lines { background: linear-gradient(90deg, transparent 0 3.3em, rgba(200, 60, 60, .34) 3.3em 3.36em, transparent 3.36em), repeating-linear-gradient(transparent 0 calc(var(--line) - .12em), rgba(70, 115, 175, .34) calc(var(--line) - .12em) calc(var(--line) - .05em), transparent calc(var(--line) - .05em) var(--line)); min-height: calc(var(--line) * 5); }
.page h2 { font-size: 2em; line-height: 1.075; padding-left: 1.6em; }
.page li, .page p { display: flex; line-height: var(--line); }
.page li > span:last-child { font-size: 1.62em; line-height: calc(var(--line) / 1.62); min-width: 0; }
.page .time { width: 2.3em; margin-right: .5em; text-align: right; flex: none; font-size: 1.25em; line-height: calc(var(--line) / 1.25); white-space: nowrap; }
.page p { font-size: 1.4em; line-height: calc(var(--line) / 1.4); padding-left: 2.6em; }
.who { opacity: .72; }
.index { --out: -7.5% -5.02%; --line: 1.7em; padding: .75em 1.1em .8em; }
.index h2 { font-size: 2.1em; line-height: 1.05; border-bottom: .07em solid rgba(196, 60, 55, .55); margin: 0 -.5em .1em; padding: 0 .5em; }
.index .lines { background: repeating-linear-gradient(transparent 0 calc(var(--line) - .12em), rgba(70, 115, 175, .3) calc(var(--line) - .12em) calc(var(--line) - .05em), transparent calc(var(--line) - .05em) var(--line)); min-height: calc(var(--line) * 4); }
.index li, .index p { display: flex; gap: .6em; line-height: var(--line); }
.index li > span:last-child { font-size: 1.62em; line-height: calc(var(--line) / 1.62); }
.index p { font-size: 1.4em; line-height: calc(var(--line) / 1.4); }
.box { flex: none; width: .92em; height: .92em; margin-top: .42em; }
.sticky { --out: -8%; padding: .8em .9em 1.5em 1em; color: #22252B; font-family: "Inglenook Felt", "Inglenook Hand", cursive; min-height: 11.5em; }
.sticky h2 { font-size: 1.65em; line-height: 1.15; margin-bottom: .12em; text-decoration: underline; text-decoration-thickness: .055em; text-underline-offset: .1em; }
.sticky li, .sticky p { font-size: 1.42em; line-height: 1.17; }
.sticky li { display: flex; gap: .3em; }
.sticky li::before { content: "–"; }
.column { display: flex; flex-direction: column; gap: 1em; min-width: 0; min-height: 0; }
.planner { --out: -9.68% -2.58%; grid-column: 1 / -1; padding: .8em .7em .6em; height: 10em; margin-top: 1.5em; display: grid; grid-template-columns: repeat(6, minmax(0, 1fr)); }
.planner section { min-width: 0; padding: 0 .6em; border-left: .06em solid rgba(60, 64, 72, .3); display: flex; flex-direction: column; overflow: hidden; }
.planner section:first-of-type { border-left: 0; }
.planner h3 { flex: none; font-size: .8em; line-height: 1.6; font-weight: 600; letter-spacing: .05em; text-transform: uppercase; color: #2B2D31; border-bottom: .14em solid var(--day, #B5463C); margin-bottom: .35em; }
.planner p { flex: none; font-size: 1.28em; line-height: 1.02; overflow: hidden; display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; }
/* One kitchen timer, however many are counting. It sits over the corner of the board, on the
   day that's furthest off, and nothing moves to make room for it */
.board .timers { display: contents; } /* or it would take a place of its own */
.egg { --out: -10.71%; position: absolute !important; z-index: 3; right: -1.4em; bottom: -1.2em; width: 11em; font-size: .92em; }
.egg.of1 { --out: -22.2% -10.71%; aspect-ratio: 1.12 / .54; } .egg.of2 { --out: -17.4% -10.71%; aspect-ratio: 1.12 / .69; } .egg.of3 { --out: -14.1% -10.71%; aspect-ratio: 1.12 / .85; }
.egg .lcd { position: absolute; left: 9.4%; right: 9.4%; color: #1B221D; display: flex; flex-direction: column; text-shadow: .05em .05em .03em rgba(30, 40, 30, .2); }
.egg.of1 .lcd { top: 9%; bottom: 42%; } .egg.of2 .lcd { top: 7%; bottom: 33%; } .egg.of3 .lcd { top: 5.8%; bottom: 27%; }
.egg .row { flex: 1; min-height: 0; display: flex; align-items: center; justify-content: space-between; gap: .5em; padding: 0 .3em; }
.egg .row + .row { border-top: .06em solid rgba(27, 34, 29, .28); }
.egg .name { min-width: 0; font-size: .72em; line-height: 1.1; font-weight: 600; overflow: hidden; display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; }
.egg .left { flex: none; font: 400 1.35em/1 "Inglenook Digits", ui-monospace, monospace; font-variant-numeric: tabular-nums; }
.egg.of1 .left { font-size: 1.75em; }
.egg .ending { background: rgba(190, 50, 30, .3); }
/* A record player, there while something's on. It lies under the menu, so no note moves to make
   room for it. Only the label goes round: the light on a real record stays where it is */
.deck { flex: none; position: relative; z-index: 5; width: 11.4em; display: flex; align-items: center; }
.deck .turntable { flex: none; width: 6.1em; }
.deck .sleeve { flex: 1; min-width: 0; margin: 0 0 0 -.55em; }
.cork button.real { appearance: none; display: block; border: 0; padding: 0; background: none; font: inherit; color: inherit; text-align: inherit; }
.turntable { --out: -10.91% -8.45%; width: 100%; aspect-ratio: 1.42 / 1.1; }
.turntable .label { position: absolute; left: 37.32%; top: 50%; width: 32.6%; aspect-ratio: 1; margin: -16.3% 0 0 -16.3%; border-radius: 50%; overflow: hidden; }
.label img { display: block; width: 100%; height: 100%; object-fit: cover; border-radius: 50%; }
.label:has(img)::after { content: ""; position: absolute; inset: 0; border-radius: 50%; box-shadow: inset 0 0 .12em .05em rgba(0, 0, 0, .45); }
.spindle { position: absolute; left: 37.32%; top: 50%; width: .28em; height: .28em; margin: -.14em; border-radius: 50%; background: radial-gradient(circle at 35% 30%, #FFFFFF, #8D8F93 60%, #55575B); box-shadow: .09em .12em .12em rgba(0, 0, 0, .5); }
@media (prefers-reduced-motion: no-preference) { .label.going { animation: round 1.8s linear infinite; } }
.sleeve { --out: -7.5% -5.02%; padding: .3em .45em .4em; text-align: center; }
.sleeve p { overflow: hidden; display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; overflow-wrap: anywhere; }
.sleeve .by { -webkit-line-clamp: 1; }
.sleeve .song { font-size: 1.24em; line-height: 1.04; color: #22252B; } .sleeve .song.long { font-size: 1em; } .sleeve .by { font-size: 1.12em; line-height: 1; }
/* A film gets a ticket */
.ticket { --out: -14.29% -6.41%; flex: none; z-index: 5; width: 11em; margin-top: .8em; aspect-ratio: 1.56 / .7; }
.ticket .pin { left: 88%; top: -2.7em; }
.stub { position: absolute !important; left: 7.5%; right: 28%; top: 11%; bottom: 11%; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: .16em; text-align: center; color: #6E1712; }
.stub .print { font-size: .56em; line-height: 1.2; font-weight: 600; letter-spacing: .12em; text-transform: uppercase; }
.film { flex: none; max-width: 100%; font: 600 .92em/1.05 "Inglenook Menu Heading", Georgia, serif; overflow: hidden; display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; overflow-wrap: anywhere; }
.film.long { font-size: .8em; } .film.longer { font-size: .64em; -webkit-line-clamp: 3; }
.lost { position: absolute !important; z-index: 2; bottom: -.9em; left: 1.5em; min-height: 0; padding: .45em 1.2em .6em; }
.lost p { font-size: 1.3em; }
.uses { display: block; font-size: .72em; line-height: 1.1; font-weight: 400; opacity: .78; }
.cork.showing .board { grid-template-columns: minmax(0, 1fr) minmax(0, 1fr) minmax(0, .8fr); }
.cork.showing .sticky { min-height: 0; padding-bottom: .9em; }
.showing .lines { min-height: 0; }
.showing .side { gap: .5em; } .showing .planner { height: 9.2em; margin-top: 1.2em; }
.showing .side .index { padding: .7em 1em .5em; }
/* The photo gets all the room there is, and its paper fits round it */
.flyers { container-type: size; min-width: 0; min-height: 0; display: flex; justify-content: center; align-items: flex-start; }
.flyer { --out: -8%; margin: 0; padding: .75em .75em .35em; }
.flyer img { display: block; margin: 0 auto; max-width: 100%; max-height: 60vh; max-width: calc(100cqw - 1.8em); max-height: calc(100cqh - 4.6em); box-shadow: inset 0 0 1px rgba(0, 0, 0, .5); }
.flyer p { margin-top: .15em; text-align: center; font-size: 1.35em; line-height: 1.3; color: #22252B; }
.quiet { opacity: .78; }

/* In use: the app's look */
.app { --p0: #CFE6E4; --p1: #F6D9CB; --p2: #EFE0B0; --p3: #E3D6EC; --p4: #D7E4C4; --p5: #D5DCE6; --day: #CFE6E4; --far: #9CCBC7; --near: #6FAFAB; --sun: #FFB38F; --wall: #F4F2ED; --roof: #0E5A61; --door: #C9481C; --quiet: #77777C;
  --page: #F2F2F7; --card: #FFFFFF; --sunk: #E9E9EE; --ink: #000000; --muted: #636366; --line: #C6C6C8; --tile: #0E5A61; --on-tile: #FFFFFF; --tint: #0B4D53; --ember: #9A3410;
  position: absolute; inset: 0; display: flex; flex-direction: column; background: var(--page); color: var(--ink);
  font: 400 17px/22px system-ui, -apple-system, "SF Pro Text", Roboto, "Segoe UI", sans-serif; touch-action: pan-y; }
@media (prefers-color-scheme: dark) {
  .app { --p0: #1D4A4C; --p1: #5A2F1D; --p2: #4D3F10; --p3: #44325A; --p4: #34481F; --p5: #2F3B4D; --day: #123436; --far: #1D4A4C; --near: #2A6164; --sun: #E9C9A8; --wall: #D9D4C8; --roof: #0A2A2D; --door: #FF8656; --quiet: #8E8E93;
    --page: #000000; --card: #1C1C1E; --sunk: #2C2C2E; --ink: #FFFFFF; --muted: #AEAEB2; --line: #38383A; --tile: #62C4C4; --on-tile: #06282B; --tint: #7FD3D2; --ember: #FFA27C; }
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
.app .who { opacity: 1; display: block; font-size: 15px; line-height: 20px; color: var(--muted); }
.tick { display: flex; align-items: center; gap: 14px; width: 100%; min-height: 56px; padding: 8px 16px; border: 0; background: transparent; text-align: left; }
.tick .ring { flex: none; width: 26px; height: 26px; border: 2px solid #77777C; border-radius: 50%; }
.tick[aria-pressed="true"] { color: var(--muted); text-decoration: line-through; }
.tick[aria-pressed="true"] .ring { border-color: var(--tile); background: var(--tile); box-shadow: inset 0 0 0 5px var(--card); }
.notice { margin: 0 0 16px; padding: 12px 16px; border-radius: 16px; background: var(--card); color: var(--ember); }
nav { flex: none; display: grid; grid-auto-flow: column; grid-auto-columns: minmax(0, 220px); justify-content: center; padding: 0 16px env(safe-area-inset-bottom, 0px); border-top: 1px solid var(--line); background: var(--card); }
nav button { display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 3px; min-height: 68px; border: 0; background: transparent; color: var(--muted); font-size: 13px; line-height: 16px; font-weight: 600; }
nav button[aria-current="page"] { color: var(--tint); }
nav .line { width: 27px; height: 27px; } nav [aria-current="page"] .line { stroke: var(--tile); stroke-width: 2.3; }
.line { flex: none; display: block; width: 24px; height: 24px; fill: none; stroke: currentColor; stroke-width: 1.9; stroke-linecap: round; stroke-linejoin: round; }

/* Home: what matters now, on the hill with the house on it */
.ahead { position: relative; flex: none; min-height: 236px; padding: 24px 32px 74px; overflow: hidden; background: var(--day); }
.ahead > svg { position: absolute; bottom: 0; } .ahead .hills { left: 0; width: 100%; height: 78px; } .ahead .house { right: 7%; bottom: 20px; width: 112px; height: 100px; }
.ahead > .bar, .ahead > .most { position: relative; }
.bar { display: flex; align-items: center; justify-content: space-between; gap: 12px; min-height: 44px; }
.bar p { font-weight: 600; }
.ahead .bar p { font-size: 17px; }
.most { margin-top: 12px; max-width: min(720px, 74%); }
.most h1 { font-size: 40px; line-height: 46px; font-weight: 700; letter-spacing: -.5px; overflow-wrap: anywhere; }
.most p { margin-top: 6px; font-size: 20px; line-height: 26px; }
.tools { display: flex; gap: 10px; margin-left: auto; }
.tool { display: flex; align-items: center; gap: 8px; min-width: 44px; min-height: 44px; padding: 0 16px 0 12px; border: 0; border-radius: 999px; background: var(--card); color: var(--ink); font-weight: 600; }
.tool .line { color: var(--tile); }
.backto { display: flex; align-items: center; gap: 4px; min-height: 44px; margin-left: -8px; padding: 0 12px 0 0; border: 0; background: transparent; color: var(--tint); font-weight: 600; }
.places { flex-direction: column; align-items: stretch; gap: 4px; padding-top: 16px; }
.today .body { padding-top: 20px; }
.disc { flex: none; display: grid; place-items: center; width: 34px; height: 34px; border-radius: 50%; color: var(--ink); font-size: 15px; line-height: 1; font-weight: 600; }
.discs { display: flex; margin-left: auto; } .discs .disc + .disc { margin-left: -8px; }
.goes { display: flex; align-items: center; gap: 14px; width: 100%; min-height: 54px; padding: 10px 16px; border: 0; background: transparent; color: inherit; font-size: 18px; line-height: 23px; text-align: left; }
.group li.tap .goes { min-height: 58px; }
.goes > .what { flex: 1; min-width: 0; overflow-wrap: anywhere; } .goes .line { color: var(--tile); } .goes .line.on { width: 18px; height: 18px; color: var(--quiet); }
.goes > .much { flex: 0 1 auto; max-width: 46%; min-width: 0; color: var(--muted); text-align: right; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.group li.tap + li.tap { border-top: 0; } .group li.tap + li.tap .goes, .group li.tap + li.tap .tick { box-shadow: inset 0 1px 0 var(--line); }
.told li > .words { flex: 1; min-width: 0; font-weight: 600; overflow-wrap: anywhere; } .told .who, .told .uses { font-weight: 400; }
.others { display: block; width: 100%; min-height: 48px; border: 0; background: transparent; color: var(--tint); font-size: 17px; }
.people { grid-column: 1 / -1; display: flex; flex-wrap: wrap; gap: 8px 22px; }
.people button { display: flex; flex-direction: column; align-items: center; gap: 6px; min-width: 64px; padding: 4px 0; border: 0; background: transparent; color: inherit; font-size: 15px; line-height: 20px; }
.people .disc { width: 60px; height: 60px; font-size: 23px; }
.views { display: flex; flex-wrap: wrap; align-items: center; gap: 12px 24px; padding: 4px 32px 14px; }
.either { display: grid; grid-auto-flow: column; grid-auto-columns: minmax(96px, 1fr); padding: 2px; border-radius: 12px; background: var(--sunk); }
.either button { min-height: 44px; border: 0; border-radius: 10px; background: transparent; color: inherit; font-size: 16px; }
.either [aria-pressed="true"] { background: var(--card); font-weight: 600; box-shadow: 0 1px 3px rgba(0, 0, 0, .14); }
.whose { display: flex; flex-wrap: wrap; gap: 8px; } .whose button { display: flex; align-items: center; gap: 8px; min-height: 44px; padding: 0 14px 0 5px; border: 1.5px solid transparent; border-radius: 999px; background: var(--card); color: inherit; font-size: 16px; }
.whose button.all { padding: 0 16px; } .whose [aria-pressed="true"] { border-color: var(--tile); font-weight: 600; }
.which { display: grid; grid-template-columns: repeat(7, minmax(0, 1fr)); gap: 4px; width: 100%; max-width: 640px; } .which button { display: grid; justify-items: center; gap: 2px; min-height: 60px; padding: 6px 0; border: 0; border-radius: 14px; background: transparent; color: var(--muted); font-size: 14px; line-height: 18px; }
.which b { font-size: 20px; line-height: 25px; color: var(--ink); } .which [aria-pressed="true"] { background: var(--tile); color: var(--on-tile); } .which [aria-pressed="true"] b { color: inherit; }
.free { grid-column: 1 / -1; margin: 0 16px; color: var(--muted); }
.photo { display: block; width: 100%; padding: 0; border: 0; border-radius: 16px; overflow: hidden; background: var(--card); color: var(--ink); text-align: left; }
.photo img { display: block; width: 100%; height: 240px; object-fit: cover; object-position: 50% 0; background: var(--sunk); }
.photo span { display: block; padding: 10px 16px 0; font-size: 20px; line-height: 25px; }
.photo span + span { padding: 0 16px 12px; font-size: 15px; line-height: 20px; color: var(--muted); }
.player { display: flex; flex-wrap: wrap; gap: 24px; padding: 24px; border-radius: 20px; background: var(--card); grid-column: 1 / -1; }
.player .art { flex: none; align-self: flex-start; width: min(280px, 100%); aspect-ratio: 1; border-radius: 14px; overflow: hidden; background: var(--sunk); display: grid; place-items: center; }
.player .art img { display: block; width: 100%; height: 100%; object-fit: cover; min-width: 0; min-height: 0; }
.player .art.poster img { object-fit: contain; } .player .art img.none { height: auto; padding: 8%; }
.player .says { flex: 1 1 300px; min-width: 0; display: flex; flex-direction: column; align-items: flex-start; gap: 6px; }
.player h2 { margin: 0; font-size: 30px; line-height: 36px; font-weight: 700; color: var(--ink); overflow-wrap: anywhere; }
.player .says > p { font-size: 20px; line-height: 26px; color: var(--muted); }
.player .says > .who { font-size: 15px; line-height: 20px; }
.keys .round { border-radius: 50%; }
.keys { display: flex; align-items: center; gap: 16px; margin: 14px 0; }
.round { width: 64px; min-height: 64px; padding: 0; border-radius: 50%; display: grid; place-items: center; }
.round.main { width: 80px; min-height: 80px; }
.icon { width: 30px; height: 30px; display: block; } .round.main .icon { width: 38px; height: 38px; }
.volume { display: flex; align-items: center; gap: 14px; width: min(440px, 100%); min-height: 48px; margin-bottom: 8px; color: var(--muted); }
.volume input { flex: 1; min-width: 0; height: 44px; accent-color: var(--tile); }
.rooms { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; margin-bottom: 8px; } .rooms p { width: 100%; }
.rooms [aria-pressed="true"] { background: var(--tile); color: var(--on-tile); }
.strong { min-height: 44px; padding: 0 20px; border: 0; border-radius: 12px; background: var(--tile); color: var(--on-tile); font-weight: 600; }
.strong:disabled { opacity: .5; }
.over { position: absolute; inset: 0; z-index: 2; display: flex; flex-direction: column; gap: 16px; padding: 24px 32px; background: var(--page); overflow-y: auto; }
.over > img { flex: 1 1 200px; min-height: 160px; max-width: 100%; object-fit: contain; }
.over .buttons { display: flex; flex-wrap: wrap; justify-content: center; gap: 12px; }
.camera { z-index: 3; }
.camera .over { background: #000000; }
.camera strong { color: #FFFFFF; }
.form { width: min(560px, 100%); margin: 0 auto; display: flex; flex-direction: column; gap: 16px; }
.form .tickbox { flex-direction: row; display: flex; align-items: center; gap: 12px; }
.form .tickbox input { width: 26px; height: 26px; min-height: 0; flex: none; }
.form label { display: flex; flex-direction: column; gap: 6px; font-weight: 600; }
.form input, .form select { font: inherit; font-weight: 400; min-height: 48px; width: 100%; padding: 8px 14px; border: 1px solid #77777C; border-radius: 12px; background: var(--card); color: var(--ink); }
.form img { max-height: 260px; object-fit: contain; }
.form p { color: var(--muted); font-size: 15px; line-height: 20px; }
.running .left { font-variant-numeric: tabular-nums; }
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
.wake { position: absolute; inset: 0; z-index: 4; border: 0; padding: 0; background: transparent; }
.wake:focus-visible { outline-offset: -8px; }
.alert { position: absolute; inset: 0; z-index: 5; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 28px; padding: 32px; text-align: center; background: #A31515; color: #FFFFFF; }
.alert p { font: 700 min(6vw, 54px)/1.2 system-ui, sans-serif; margin: 0; max-width: 22em; }
/* Once seen, a strip along the top, and everything else moves down to make room */
.alert.small { inset: 0 0 auto 0; height: 56px; box-sizing: border-box; padding: 0 24px; gap: 0; overflow: hidden; }
.alert.small p { font-size: 20px; line-height: 26px; max-width: 100%; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
:host([warned]) > .cork, :host([warned]) > .app { top: 56px; }
.alert .plain { font-family: system-ui, sans-serif; background: #FFFFFF; color: #7A0F0F; min-height: 56px; padding: 0 28px; font-size: 20px; }
@media (min-aspect-ratio: 2/1) {
  .cork { grid-template-columns: minmax(0, 1fr) 19.4em; }
  .hang > .real, .hang > .deck { font-size: calc(min(100cqw / 19.4, 100cqh / 20.5)); }
  /* Too short for a third thing underneath, so the clock moves over */
  .hang.playing { display: grid; grid-template: "clock on" auto "menu menu" auto / 8.8em 1fr; gap: 0 1em; align-content: space-evenly; }
  .hang.playing > .real, .hang.playing > .deck { font-size: calc(min(100cqw / 19.4, 100cqh / 20.5)); }
  .hang.playing > .dial { grid-area: clock; } .hang.playing > .menu { grid-area: menu; } .hang.playing > .on { grid-area: on; align-self: center; justify-self: center; width: 9.6em; }
}
/* Too short or too narrow for the menu to hang tall, so it's opened out */
@media (min-aspect-ratio: 2/1), (max-aspect-ratio: 1/1) {
  .menu { --out: -10.7% -5.17%; width: 19em; aspect-ratio: 2.32 / 1.12; }
  .menu::before { background-image: var(--opened); }
  .menu .pages { inset: 13.5% 6.6%; display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14.5%; }
  .menu .front { align-self: center; }
  .menu .rest { margin: 0; }
  .menu h2 { font-size: 1.4em; }
}
@media (max-aspect-ratio: 1/1) {
  .cork { font-size: min(2.6vw, 1.72vh); grid-template: "title" auto "hang" auto "board" minmax(0, 1fr) / minmax(0, 1fr); padding: calc(1.7em + env(safe-area-inset-top, 0px)) 1.9em 1.8em; gap: 1.6em; }
  .hang { flex-direction: row; container-type: normal; }
  .menu { width: 21.5em; }
  .hang > .real { font-size: 1em; }
  .board, .cork.showing .board { grid-template-columns: repeat(2, minmax(0, 1fr)); grid-template-rows: minmax(0, 1.25fr) minmax(0, 1fr) auto; }
  .cork.showing .board { grid-template-rows: minmax(0, 1fr) minmax(0, 1fr) auto; }
  .cork.bare { grid-template-columns: minmax(0, 1fr); }
  .flyers { grid-column: 1 / -1; order: 1; margin-top: 1.6em; }
  .planner { order: 2; grid-template-columns: repeat(3, minmax(0, 1fr)); height: 13.4em; row-gap: .4em; }
  .sheet, .planner { font-size: .92em; }
  .cork .lines { min-height: 0; }
  .cork .sticky { min-height: 0; padding-bottom: .9em; }
  .egg { right: -.9em; }
  .showing .sheet, .showing .planner { font-size: .86em; }
  .showing .planner { height: 12.8em; }
  .planner section:nth-of-type(4) { border-left: 0; }
  .cork:not(.showing) .side { grid-column: 1 / -1; flex-direction: row; }
  .cork:not(.showing) .side .sticky { width: 50%; align-self: flex-start; }
  .flyers:has(.on) { justify-content: space-evenly; } .flyers:has(.on) .flyer { font-size: .9em; } .flyers .on { align-self: center; }
  .flyers:has(.on) img { max-width: calc(100cqw - 15.5em); }
  .cork:not(.showing) .side .on { margin: 1em auto 0; align-self: flex-start; font-size: 1.12em; }
  .recipe { grid-template-columns: minmax(0, 1fr); }
}
@media (max-width: 600px) and (max-aspect-ratio: 1/1) {
  .cork, .cork.showing { font-size: min(3.25vw, 1.72vh); padding: calc(1.5em + env(safe-area-inset-top, 0px)) 1.4em 1.5em; gap: 1.5em; }
  .hang { font-size: .86em; } .dial { width: 7.4em; }
  .menu { width: 20.5em; }
  .title { font-size: .76em; }
  .board, .cork.showing .board { column-gap: 1.2em; }
}
@media (max-width: 600px) {
  .top { flex-direction: column; align-items: flex-start; padding: 16px 16px 8px; }
  .body, .over, .recipe, .app .timers { padding-left: 16px; padding-right: 16px; }
  .top > div:last-child { flex-wrap: wrap; }
  .foot button { min-width: 0; flex: 1; }
  nav { padding-left: 0; padding-right: 0; } nav button { min-height: 62px; font-size: 12px; line-height: 14px; }
  .ahead { min-height: 224px; padding: 16px 20px 72px; } .ahead .house { right: 20px; bottom: 16px; width: 92px; height: 82px; }
  .most { max-width: 100%; margin-top: 8px; } .most h1 { font-size: 31px; line-height: 36px; } .most p { max-width: 68%; font-size: 17px; line-height: 22px; }
  .tool { width: 44px; justify-content: center; padding: 0; } .tool span { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
  .top.places { align-items: stretch; } .views { padding: 4px 16px 12px; } .either { flex: 1 1 100%; } .places { padding-top: 12px; }
  .people { gap: 8px 14px; }
}
`;

/* Resting, the other way: a picture that goes with the week, and the seven days under it. Printed
   and not handwritten, with no paper to pin. The words are on the quiet side of the picture */
const SCENE = `
.scene { position: absolute; inset: 0; overflow: hidden; display: grid; grid-template-rows: 39.8% minmax(0, 1fr) 25.6%; font: 400 min(1.3vw, 2.32vh)/1.24 "Inglenook Print", system-ui, sans-serif; background: #F8FAFB; color: #1C3144; cursor: pointer; }
.scene h1, .scene h2, .scene h3 { margin: 0; font-weight: 700; }
.view { position: relative; padding: calc(2.1em + env(safe-area-inset-top, 0px)) 3.4em 0; background: var(--view) right 38% / cover no-repeat; }
.view .party { position: absolute; inset: 0; background: var(--view) right 38% / cover no-repeat; }
.view > :not(.party) { position: relative; }
.view h1 { font-size: 3.5em; line-height: 1.05; letter-spacing: -.02em; max-width: 13em; }
.view .dates { display: flex; flex-wrap: wrap; gap: .1em 1em; margin-top: .3em; font-size: 1.5em; font-weight: 500; }
.scene .clock { position: static; width: auto; height: auto; clip-path: none; font-weight: 700; font-variant-numeric: tabular-nums; }
.view h1, .view .dates { text-shadow: 0 0 .35em rgba(255, 255, 255, .75), 0 0 1em rgba(255, 255, 255, .5); }
.scene.christmas .view { color: #FFFFFF; } .scene.christmas h1, .scene.christmas .dates { text-shadow: 0 0 .35em rgba(12, 24, 58, .75), 0 0 1em rgba(12, 24, 58, .5); }
.scene .lost { display: inline-block; margin-top: .8em; padding: .5em .9em; border-radius: .5em; background: #FFFFFF; color: #7A2A12; font-weight: 600; }
.seven { display: grid; grid-template-columns: repeat(7, minmax(0, 1fr)); gap: .5em; padding: .55em 2.85em .5em; min-height: 0; }
.seven section { display: flex; flex-direction: column; min-height: 0; padding: .5em .55em .4em; border-radius: .7em; }
.seven h2 { padding-top: .3em; border-top: .19em solid #1C3144; font-size: 1.34em; line-height: 1.2; }
.seven .special { font-size: 1.08em; line-height: 1.15; font-weight: 700; margin-top: .1em; }
.seven .fit { flex: 1; min-height: 0; overflow: hidden; margin-top: .35em; }
.seven .one { margin-bottom: .4em; overflow-wrap: anywhere; }
.seven .one b { font-weight: 700; }
.seven time { font-variant-numeric: tabular-nums; color: #41566A; }
.seven .dinner { flex: none; padding-top: .3em; }
.seven .dinner span { display: block; font-size: .87em; color: #41566A; }
.seven .dinner b { font-weight: 600; display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; overflow: hidden; }
.seven .birthday { background: #FFE0C9; } .seven .birthday .special { color: #9A2610; }
.seven .christmas { background: #FBD9D3; } .seven .christmas .special { color: #9A2610; }
.seven .easter { background: #FFEFB5; } .seven .easter .special { color: #7A3500; }
.seven .new_year { background: #E3DCF5; } .seven .new_year .special { color: #4C2F7A; }
.seven .halloween { background: #FFDDBD; } .seven .halloween .special { color: #7A3500; }
.seven .bonfire { background: #D9DFF2; } .seven .bonfire .special { color: #22377A; }
.seven .festival { background: #CFEDE6; } .seven .festival .special { color: #0B5A52; }
.under { display: grid; grid-auto-flow: column; grid-auto-columns: minmax(0, 1fr); gap: 2.4em; padding: 1em 3.4em calc(1em + env(safe-area-inset-bottom, 0px)); background: var(--band, #DDE8EE); min-height: 0; }
.under > section { display: flex; flex-direction: column; min-height: 0; }
.under h2 { font-size: 1.34em; line-height: 1.2; margin-bottom: .2em; }
.under .fit { flex: 1; min-height: 0; overflow: hidden; }
.under li { display: flex; align-items: center; gap: .5em; min-height: 1.62em; font-size: 1.06em; }
.under .box { flex: none; width: 1em; height: 1em; }
.under figure { margin: 0; min-height: 0; display: flex; align-items: center; gap: 1em; }
.under figure img { height: 100%; max-width: 62%; object-fit: contain; background: #FFFFFF; padding: .3em; box-shadow: 0 .25em .7em rgba(28, 49, 68, .25); }
.under figure p { min-width: 0; font-weight: 600; }
.under .on { align-self: center; justify-self: center; font: 400 1.45em/1.2 "Inglenook Pen", "Inglenook Hand", cursive; }
.scene .quiet { color: #41566A; }
.scene.spring, .scene.easter { --band: #DDEBD6; } .scene.summer { --band: #F3EBC8; } .scene.autumn { --band: #F1DFC9; } .scene.christmas { --band: #DCE6F1; } .scene.partying { --band: #F6DDD0; }
:host([warned]) > .scene { top: 56px; }
@media (max-aspect-ratio: 1/1) {
  .scene { grid-template-rows: 21% minmax(0, 1fr) 19%; font-size: min(2.2vw, 1.42vh); }
  .seven { grid-template-columns: minmax(0, 1fr); grid-auto-rows: minmax(0, 1fr); gap: .25em; padding: .5em 1.8em; }
  .seven section { display: grid; grid-template: "day events dinner" auto "special events dinner" minmax(0, 1fr) / 8.6em minmax(0, 1fr) 11em; column-gap: 1em; padding: .45em .8em; border-top: .12em solid #C9D3DA; border-radius: .5em; }
  .seven h2 { grid-area: day; border: 0; padding: 0; } .seven .special { grid-area: special; } .seven .fit { grid-area: events; margin: 0; } .seven .dinner { grid-area: dinner; padding: 0; }
  .seven br { display: none; } .seven .one { margin-bottom: .15em; }
  .view { padding-left: 2.4em; padding-right: 2.4em; }
  .under { padding-left: 2.6em; padding-right: 2.6em; gap: 1.6em; }
  .under .flyer { grid-column: auto; }
}
@media (max-width: 600px) and (max-aspect-ratio: 1/1) {
  .scene { font-size: min(3.05vw, 1.5vh); grid-template-rows: 19% minmax(0, 1fr) 17%; }
  .view h1 { font-size: 2.5em; } .view .dates { font-size: 1.25em; }
  .seven { padding: .4em 1em; } .seven section { grid-template-columns: 6.6em minmax(0, 1fr) 8em; column-gap: .7em; padding: .4em .5em; }
  .under { padding: .7em 1.5em; }
  .under .shown { display: none; }
}
`;
/* Resting, the third way: a wooden frame with a labelled box for everything, and a hook for each
   person underneath. The boxes sit in rows, so upright they only have to be dealt out again */
const FRAMED = `
.framed { position: absolute; inset: 0; overflow: hidden; display: flex; flex-direction: column; font: 400 min(1.3vw, 2.32vh)/1.24 "Inglenook Print", system-ui, sans-serif; color: #26272A; background: #B98B57 center / cover; cursor: pointer; }
.framed h1, .framed h2, .framed h3 { margin: 0; font-weight: 600; }
.rail, .post { flex: none; position: relative; z-index: 1; }
.rail { height: .72em; background: center / auto 100%; box-shadow: 0 .16em .34em rgba(40, 20, 5, .5); }
.post { width: .72em; background: center / 100% auto; box-shadow: .1em .1em .34em rgba(40, 20, 5, .5); z-index: 0; }
.shelf { display: flex; align-items: stretch; min-height: 0; flex: var(--share, 1) 1 0; }
.head { flex: none; display: flex; align-items: center; justify-content: space-between; gap: 1em; height: calc(4.3em + env(safe-area-inset-top, 0px)); padding: env(safe-area-inset-top, 0px) 1.3em 0; }
.head > * { flex: 1 1 0; min-width: 0; }
.framed .sign { flex: 0 1 auto; align-self: stretch; margin: .22em 0; padding: 0 1.1em; border: .24em solid #7D5330; border-radius: .06em; background: linear-gradient(#FFFEFB, #F4F0E7); box-shadow: 0 .06em .16em rgba(40, 20, 5, .6), inset 0 .03em .08em rgba(40, 20, 5, .5); display: flex; align-items: center; font: 400 2.1em/1.1 "Inglenook Sign", "Inglenook Hand", cursive; color: #1D1D1F; white-space: nowrap; }
.head .plate { display: flex; } .head .plate:last-child { justify-content: flex-end; }
.plate span, .plate time { padding: .3em .8em; background: linear-gradient(100deg, #2B2B2D, #1A1A1B 60%, #262627); color: #FFFFFF; font-weight: 600; font-size: 1.12em; line-height: 1.3; box-shadow: 0 .14em .3em rgba(30, 15, 0, .5); white-space: nowrap; }
.framed .clock { position: static; width: auto; height: auto; clip-path: none; font-variant-numeric: tabular-nums; }
.bay { flex: var(--wide, 1) 1 0; min-width: 0; min-height: 0; position: relative; display: flex; flex-direction: column; padding: .5em .65em .6em; }
.bay > h2 { flex: none; font-size: 1em; line-height: 1.85; letter-spacing: .13em; text-align: center; text-transform: uppercase; color: #FFFFFF; background: linear-gradient(100deg, #2B2B2D, #1A1A1B 60%, #262627); box-shadow: 0 .14em .3em rgba(30, 15, 0, .5); overflow: hidden; }
.leaf { flex: 1; min-height: 0; position: relative; margin-top: .22em; background: linear-gradient(160deg, #FFFFFF, #F6F4EF); box-shadow: 0 1px 1px rgba(0, 0, 0, .25), .12em .28em .5em rgba(40, 20, 5, .42); }
.framed .pin { width: 2.7em; height: 2.7em; margin: 0; top: -1.5em; } .framed .pin.left { left: -1.35em; } .framed .pin.right { left: auto; right: -1.35em; }
.dressing { position: absolute; width: 2.3em; height: 2.3em; right: -.2em; bottom: -.1em; z-index: 1; filter: drop-shadow(.08em .16em .12em rgba(40, 20, 5, .45)); pointer-events: none; }
.framed .pen { font-family: "Inglenook Felt", "Inglenook Hand", cursive; font-size: 1.24em; line-height: 1.02; }
.diary { display: grid; grid-template-columns: repeat(7, minmax(0, 1fr)); }
.diary section { position: relative; display: flex; flex-direction: column; min-height: 0; padding: .45em .45em .2em .55em; border-left: 1px solid #D4D0C7; }
.diary .now { border: 0; background: #FFF4CF; }
.diary h3 { font-size: .92em; line-height: 1.15; text-transform: uppercase; letter-spacing: .03em; } .diary h3 b { display: block; font-size: 1.55em; line-height: 1.05; font-weight: 700; }
.diary .sky { position: absolute; top: .45em; right: .35em; float: none; flex-direction: column; gap: 0; font-size: .82em; line-height: 1.1; } .diary .sky img { margin: 0; width: 2em; height: 2em; }
.diary .special { font-size: .92em; line-height: 1.12; font-weight: 700; margin-top: .25em; }
.diary .fit { flex: 1; min-height: 0; overflow: hidden; margin-top: .3em; }
.diary .one { margin-bottom: .34em; overflow-wrap: anywhere; }
.diary .one > :first-child { display: block; font-size: .78em; line-height: 1.2; color: #55565B; font-variant-numeric: tabular-nums; } .diary .one b { font-weight: 700; }
.diary .one .pen { display: block; font-size: 1.16em; } .framed .more { font-size: .84em; } .soon .more { padding: .3em .95em; }
.diary .birthday { background: #FCE0E9; } .diary .birthday .special { color: #9A1F4E; } .diary .christmas { background: #FBD9D3; } .diary .christmas .special { color: #9A2610; }
.diary .easter { background: #FFEFB5; } .diary .easter .special { color: #7A3500; } .diary .new_year { background: #E3DCF5; } .diary .new_year .special { color: #4C2F7A; }
.diary .halloween { background: #FFDDBD; } .diary .halloween .special { color: #7A3500; } .diary .bonfire { background: #D9DFF2; } .diary .bonfire .special { color: #22377A; }
.diary .festival { background: #CFEDE6; } .diary .festival .special { color: #0B5A52; }
.meals { display: grid; grid-auto-rows: minmax(0, 1fr); }
.meals p { display: flex; align-items: center; min-height: 0; border-top: 1px solid #DCD8CF; } .meals .now { border: 0; background: #FFF4CF; }
.meals b { flex: none; align-self: stretch; width: 3.7em; display: grid; place-items: center; font-size: .82em; font-weight: 600; text-transform: uppercase; background: var(--day); }
.meals .pen { flex: 1; min-width: 0; padding: 0 .5em; display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; overflow: hidden; line-height: .94; }
.framed .none { color: #6B6C70; }
.items { padding: .5em .9em .5em 1.3em; } .items .fit { height: 100%; overflow: hidden; } .items li { padding: .13em 0; color: #2C3A7A; }
.soon { padding: .2em 0; } .soon .fit { height: 100%; overflow: hidden; } .soon .one { display: flex; align-items: baseline; gap: .7em; padding: .34em .8em .22em 1.3em; border-bottom: 1px solid #C9D6E6; }
.soon time { flex: none; width: 3.7em; font-size: .8em; font-weight: 600; color: #55565B; } .soon .pen { min-width: 0; overflow-wrap: anywhere; }
.chalk { flex: 1; min-height: 0; display: flex; flex-direction: column; padding: .2em .7em .5em; background: radial-gradient(at 30% 20%, #3D3F40, #242627 70%); box-shadow: 0 .14em .4em rgba(30, 15, 0, .55); }
.chalk h2 { flex: none; font: 400 1.7em/1.35 "Inglenook Sign", "Inglenook Hand", cursive; text-align: center; color: #F3F1EA; }
.chalk .fit { flex: 1; min-height: 0; overflow: hidden; display: flex; flex-wrap: wrap; justify-content: center; align-content: space-evenly; gap: .4em .8em; padding: .2em .3em .5em; }
.note { width: 6.4em; min-height: 2.9em; padding: .35em .4em; display: grid; place-items: center; text-align: center; overflow-wrap: anywhere; color: #2B2B33; background: var(--note); box-shadow: .06em .2em .3em rgba(0, 0, 0, .45); }
.few .note { font-size: 1.75em; } .some .note { font-size: 1.45em; }
.chalk p { color: #F3F1EA; font-size: 1.05em; } .chalk .more { align-self: center; }
.prints { flex: 1; min-height: 0; margin: .4em 0 0; display: flex; justify-content: space-evenly; align-items: center; gap: .6em; }
.print-of { margin: 0; min-width: 0; max-height: 100%; display: flex; flex-direction: column; padding: .35em .35em .15em; background: #FFFFFF; box-shadow: .12em .28em .45em rgba(40, 20, 5, .45); position: relative; }
.print-of img { min-height: 0; max-width: 100%; height: 6.6em; object-fit: cover; } .print-of p { font-size: .95em; text-align: center; padding: .2em 0 .1em; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
/* As wide as the picture and not as its title, or a long title makes a tall one lose its top */
.print-of p { width: 0; min-width: 100%; white-space: normal; line-height: 1.1; display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; } .print-of p:empty { display: none; }
.bay .on { margin: auto; font: 400 1.35em/1.2 "Inglenook Pen", "Inglenook Hand", cursive; }
.framed .lost { position: absolute; z-index: 2; left: 50%; top: 5.2em; transform: translateX(-50%); padding: .5em .9em; background: #FFE3DC; color: #7A2A12; font-weight: 600; box-shadow: 0 .2em .6em rgba(30, 15, 0, .5); }
.pegs { flex: none; display: flex; justify-content: space-evenly; height: 10.6em; padding: 0 1em env(safe-area-inset-bottom, 0px); background: #EDE3CE center / cover; }
.peg { flex: 1 1 0; min-width: 0; max-width: 19em; position: relative; display: flex; align-items: center; }
.peg .hang-on { flex: none; position: relative; align-self: stretch; width: 7.6em; }
.peg .iron { position: absolute; left: 1.5em; top: .1em; height: 7em; } .peg .bag { position: absolute; left: .2em; top: 2.7em; width: 7.4em; filter: drop-shadow(.2em .34em .28em rgba(40, 25, 10, .4)); }
.peg.empty .hang-on { width: 5.6em; }
.peg .words { min-width: 0; padding: 0 .5em 0 .3em; }
.peg b { display: block; font: 400 1.75em/1.15 "Inglenook Sign", "Inglenook Hand", cursive; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; padding-right: .3em; }
.peg .words span { display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; overflow: hidden; font-weight: 600; line-height: 1.15; } .peg small { display: block; font-size: .84em; font-weight: 500; color: #55565B; }
.many { font-size: .8em; }
:host([warned]) > .framed { top: 56px; }
.framed.upright { font-size: min(1.95vw, 1.34vh); }
.upright .diary { grid-template-columns: minmax(0, 1fr); grid-auto-rows: minmax(0, 1fr); }
.upright .diary section { display: grid; grid-template: "day special" auto "day events" minmax(0, 1fr) / 8.4em minmax(0, 1fr); padding: .35em .7em .2em; border: 0; border-top: 1px solid #D4D0C7; column-gap: .8em; }
.upright .diary h3 { grid-area: day; } .upright .diary .special { grid-area: special; margin: 0 0 .1em; } .upright .diary .fit { grid-area: events; margin: 0; } .upright .diary .sky { right: auto; left: 5.4em; }
.upright .diary .one { display: flex; align-items: baseline; gap: .6em; margin-bottom: .08em; } .upright .diary .one > :first-child { flex: none; min-width: 6.4em; }
.upright .pegs { height: 13em; padding: 0 .4em; }
.upright .peg { flex-direction: column; }
.upright .peg .hang-on { align-self: center; width: 6.4em; height: 8.6em; } .upright .peg .iron { height: 5.6em; left: 1.4em; } .upright .peg .bag { width: 6em; top: 2.2em; }
.upright .peg .words { text-align: center; padding: 0 .15em; max-width: 100%; } .upright .peg .words span { -webkit-line-clamp: 1; } .upright .peg b { font-size: 1.5em; line-height: 1.1; } .upright .peg small { font-size: .76em; white-space: nowrap; }
@media (max-width: 600px) { .framed.upright { font-size: min(3.1vw, 1.62vh); } .framed .sign { font-size: 1.6em; } .head .plate { flex: none; font-size: .86em; } .head .plate:last-child { display: none; } .head { justify-content: space-between; } .upright .pegs { height: 12.4em; } }
`;
const MEAL_DAYS = ["#A98AD6", "#F2799B", "#F39A4A", "#F4CC45", "#86C56B", "#4FB0A5", "#6FA3DE"]; // Sunday first, as dates count
const NOTES = ["#F9A8C4", "#FBE36A", "#A9DCF0", "#C9E88E", "#FFC48A"];
const SKIES = { sunny: "Sunny", part: "Some cloud", cloudy: "Cloudy", fog: "Foggy", rain: "Rain", snow: "Snow", storm: "Storms", windy: "Windy" };
const WHO = ["#A3215B", "#8A4208", "#1F6B3A", "#1D5C94", "#5A3A8C"];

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

/** The dates a board covers: "28 December to 3 January". */
function covers(days) {
  const [first, last] = [dayOf(days[0].date), dayOf(days[days.length - 1].date)];
  const month = first.getMonth() === last.getMonth() ? "" : ` ${said(first, { month: "long" })}`;
  return `${first.getDate()}${month} to ${last.getDate()} ${said(last, { month: "long" })}`;
}

/** The marks everybody knows from a tape recorder. */
const MARKS = {
  play: "M7 4.5v15l12.5-7.5z", pause: "M6.5 4.5h4v15h-4zM13.5 4.5h4v15h-4z",
  next: "M5 5v14l10.5-7zM16.5 5h2.8v14h-2.8z", previous: "M19 5v14L8.5 12zM4.7 5h2.8v14H4.7z",
  back: "M12 5V1.5L6.5 6l5.5 4.5V7a6.5 6.5 0 1 1-6.5 6.5h-2A8.5 8.5 0 1 0 12 5z", forward: "M12 5V1.5L17.5 6 12 10.5V7a6.5 6.5 0 1 0 6.5 6.5h2A8.5 8.5 0 1 1 12 5z",
  quiet: "M4 9.5v5h3.5L12 18.5v-13L7.5 9.5z", loud: "M3 9.5v5h3.5L11 18.5v-13L6.5 9.5zM13.5 8.2a5 5 0 0 1 0 7.6l1.1 1.3a6.7 6.7 0 0 0 0-10.2zM16.3 5a9 9 0 0 1 0 14l1.1 1.3a10.7 10.7 0 0 0 0-16.6z",
};
function drawn(mark, number) {
  const svg = document.createElementNS(SVG, "svg");
  for (const [name, value] of Object.entries({ viewBox: "0 0 24 24", class: "icon", "aria-hidden": "true" })) svg.setAttribute(name, value);
  const shape = document.createElementNS(SVG, "path");
  shape.setAttribute("d", MARKS[mark]);
  shape.setAttribute("fill", "currentColor");
  svg.append(shape);
  if (number) {
    const words = document.createElementNS(SVG, "text");
    for (const [name, value] of Object.entries({ x: 12, y: 16.2, "text-anchor": "middle", "font-size": 7, "font-weight": 700, fill: "currentColor" })) words.setAttribute(name, value);
    words.append(number);
    svg.append(words);
  }
  return svg;
}

function drawing(props, ...inside) {
  const svg = document.createElementNS(SVG, "svg");
  for (const [name, value] of Object.entries({ "aria-hidden": "true", ...props })) svg.setAttribute(name, value);
  for (const [d, fill] of inside) {
    const path = document.createElementNS(SVG, "path");
    path.setAttribute("d", d);
    if (fill) path.setAttribute("style", `fill: var(${fill})`);
    svg.append(path);
  }
  return svg;
}
const line = (name, more = "") => drawing({ viewBox: "0 0 24 24", class: `line ${more}`.trim() }, [LINES[name]]);
/** Two hills across the whole width, and a small house that isn't stretched with them. */
const hills = () => drawing({ viewBox: "0 0 390 78", preserveAspectRatio: "none", class: "hills" }, ["M0 30C70 2 130 16 196 24S320 4 390 20V78H0z", "--far"], ["M0 54C80 34 170 48 240 50S350 42 390 46V78H0z", "--near"]);
const house = () => drawing({ viewBox: "0 0 92 82", class: "house" }, ["M62 6a26 26 0 1 1 0 52a26 26 0 1 1 0-52", "--sun"], ["M10 82V52L34 33L58 52V82z", "--wall"], ["M2 55L34 29L66 55L60 60L34 39L8 60z", "--roof"], ["M28 82V68a6 6 0 0 1 12 0V82z", "--door"]);

/** A number that's always the same for the same words, so nothing moves between drawings. */
function same(words) {
  let sum = 7;
  for (const letter of words) sum = (sum * 31 + letter.codePointAt(0)) % 9973;
  return sum;
}

/** Nobody writes in a perfectly straight line. */
function written(words) {
  const by = same(words);
  return el("span", { style: { display: "inline-block", transform: `rotate(${((by % 13) - 6) / 9}deg) translate(${((by % 7) - 3) / 40}em, ${((by % 5) - 2) / 60}em)` } }, words);
}

const ids = (pins) => pins.map((each) => each.id).join(" ");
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
    this._playing = []; // the speakers and TVs in use here, nearest first
    this._volumes = new Map(); // chosen here a moment ago, whatever the speaker still says
    this._covers = new Map(); // each album's cover, once it has been fetched
    this._alerts = []; // detectors going off now
    this._week = true; // the calendar shows a week, or the day that's chosen
    this._day = 0;
    this._whose = null; // whose days, or everyone's
    this._person = null; // whose page is open
    this._sized = () => this._resting() && this._draw();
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
    window.removeEventListener("resize", this._sized);
    this._stopListening?.then((stop) => stop()).catch(() => {});
    this._stopListening = null;
    this._awake?.release?.().catch(() => {});
    this._desk?.close();
    this._desk?.stop?.();
    this._desk = null;
  }

  _start() {
    if (!this._files) this._files = "/inglenook_screen";
    for (const [kind, file] of Object.entries(FONTS)) {
      const name = `Inglenook ${kind}`;
      if (![...document.fonts].some((font) => font.family.includes(name))) {
        const font = new FontFace(name, `url(${this._files}/fonts/${file}.woff2${NEW})`);
        document.fonts.add(font);
        font.load().then(() => this._resting() && this._draw()).catch(() => {});
      }
    }
    window.addEventListener("resize", this._sized);
    this._read();
    this._listen();
    this._askStickers();
    this._askGuests();
    this._timers = [setInterval(() => { this._read(); this._askStickers(); this._askGuests(); }, 60_000), setInterval(() => this._clock(), 5_000), setInterval(() => this._count(), 250)];
    this._stayAwake();
    // A browser lets go of this whenever the page is hidden, and never takes it up again
    document.addEventListener("visibilitychange", this._woke);
  }

  /** The children's stickers, for a grown-up who's signed in. A wall screen never asks. */
  async _askStickers() {
    if (this._hass.onTheWall || this._sheet) return;
    try {
      const { StickerSheet } = await import(`./stickers.js${NEW}`);
      const sheet = new StickerSheet({ el, files: this._files, stamp: NEW, smaller,
        ask: (what, more) => this._hass.callWS({ type: `inglenook/stickers${what}`, ...more }),
        look: async (which) => { const reply = await this._hass.fetchWithAuth(`/api/inglenook/stickers/${which}`); if (!reply.ok) throw new Error(); return reply.blob(); },
        send: async (which, body) => { const reply = await this._hass.fetchWithAuth(`/api/inglenook/stickers/${which}`, { method: "POST", body }); const said = await reply.json().catch(() => ({})); if (!reply.ok) throw new Error(said.message); return said; },
        changed: () => this._draw(), using: () => this._inUse(), owner: Boolean(this._hass.user?.is_admin) });
      await sheet.read();
      if (!sheet.children.length) return;
      this._sheet = sheet;
      if (!this._busy) this._draw();
    } catch { /* there's no such page then */ }
  }

  /** Who has been let in, for a grown-up who may do that. A wall screen never asks. */
  async _askGuests() {
    if (this._hass.onTheWall || this._desk) return;
    try {
      const { may } = await this._hass.callWS({ type: "inglenook/guests" });
      if (!may) return;
      const { GuestDesk } = await import(`./guests.js${NEW}`);
      const desk = new GuestDesk({ el, ask: (what, more) => this._hass.callWS({ type: `inglenook/guests${what}`, ...more }),
        listen: (hear) => this._hass.connection.subscribeMessage(hear, { type: "inglenook/guests/listen" }),
        changed: () => this._page === GUESTS && this._draw(), using: () => this._inUse() });
      await desk.read();
      this._desk = desk;
      if (!this._busy && this._page !== null) this._draw();
    } catch { /* there's no such page then */ }
  }

  /** Nobody loses what they were typing, or the sticker they were choosing. */
  get _busy() {
    return Boolean(this._form || this._sheet?.busy || this._desk?.busy);
  }

  _resting() {
    return this._page === null && !this._form && Boolean(this.shadowRoot.querySelector(".cork, .scene, .framed"));
  }

  /** The connection has gone. What's up stays up, and says so. */
  away() {
    if (this._lost) return;
    this._lost = true;
    if (!this._busy) this._draw();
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
    if ("playing" in what) this._nowPlaying(what.playing);
    if ("recipe" in what) this._cook(what);
    if ("ringing" in what) this._ringingNow(what.ringing);
    if (!what.page || this._busy) return; // nobody loses what they were typing
    if (what.page === "rest") this._rest();
    else if (what.page === "timers") this._setTimer();
    else {
      const page = PAGES.findIndex((name) => name.toLowerCase() === what.page);
      this._open(page > 0 && page !== PERSON && (this._board?.pins || this._pinned().length || page !== PINNED) ? page : HOME);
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
      place.closest(".running, .row")?.classList.toggle("ending", !timer.paused && left <= LAST_SECONDS);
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
    return !this._camera && !this._busy && !this._setting;
  }

  _running(cork) {
    if (cork) {
      // The next to go off comes first
      const soonest = [...this._counting].sort((one, other) => one.paused - other.paused || secondsLeft(one) - secondsLeft(other));
      const shown = soonest.slice(0, soonest.length > 3 ? 2 : 3);
      const row = (timer) => el("div", { class: "row" }, el("span", { class: "name print" }, this._timerName(timer) + (timer.paused ? ", paused" : "")), " ", el("span", { class: "left", "data-id": timer.id }));
      return el("div", { class: "timers", "data-cork": "" }, shown.length ? this._real("section", `egg of${Math.min(soonest.length, 3)}`, `timer-${Math.min(soonest.length, 3)}`, { "aria-label": "Timers" },
        el("div", { class: "lcd" }, shown.map(row), soonest.length > 3 ? el("div", { class: "row" }, el("span", { class: "name print" }, `and ${soonest.length - 2} more`)) : null)) : null);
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

  // --- what's playing -------------------------------------------------------

  /** The sound comes from the home's own speakers. This only shows it and works it. */
  _nowPlaying(playing) {
    this._playing = playing;
    for (const player of playing) {
      const { volume, until } = this._volumes.get(player.id) ?? {};
      if (player.volume === volume || !(until > Date.now())) this._volumes.delete(player.id);
      else player.volume = volume;
    }
    const wanted = new Set(playing.map((each) => `${each.id} ${each.cover}`));
    for (const [key, cover] of this._covers) {
      if (wanted.has(key)) continue;
      this._covers.delete(key);
      cover.then((url) => url && URL.revokeObjectURL(url)).catch(() => {});
    }
    // Not from under a finger on the volume, nor what someone is typing
    if (this._sliding || this._busy || this._setting || this._settings) return;
    if ([null, HOME, FAMILY, PLAYING].includes(this._page)) this._draw(); // the pages that say what's on
  }

  /** The album's cover, or null if it hasn't one. */
  _cover(player, alt = "") {
    if (!player.cover) return null;
    const key = `${player.id} ${player.cover}`;
    if (!this._covers.has(key)) {
      const wanted = this._hass.callWS({ type: "inglenook/board/cover", player: player.id, room: this._room })
        .then((picture) => picture && URL.createObjectURL(new Blob([Uint8Array.from(atob(picture), (letter) => letter.charCodeAt(0))], { type: "image/jpeg" })));
      wanted.catch(() => this._covers.delete(key));
      this._covers.set(key, wanted);
    }
    const image = el("img", { alt, style: { visibility: "hidden" } });
    this._covers.get(key).then((url) => {
      if (!url) return image.remove();
      image.src = url;
      image.style.visibility = "";
    }).catch(() => image.remove());
    return image;
  }

  /** Where it's playing, unless that's only here. */
  _whereabouts(player) {
    const others = player.others.filter((each) => each.on).map((each) => each.name);
    return others.length ? [player.room, ...others].filter(Boolean).join(" and ") : player.here ? "" : player.room ?? player.name;
  }

  async _press(player, what, more = {}) {
    const before = player.on;
    if (what === "pause" || what === "play") player.on = what === "play"; // so the button answers at once
    this._draw();
    try {
      await this._hass.callWS({ type: "inglenook/board/play", player: player.id, do: what, room: this._room, ...more });
    } catch {
      player.on = before;
      this._say(this._lost ? "That didn’t work. Can’t reach home just now." : "That didn’t work. Please try again.");
    }
  }

  /** At rest: a record going round for music, and a ticket on the board for a film. */
  _nowOn() {
    const [player] = this._playing;
    if (!player) return null;
    const where = this._whereabouts(player);
    const open = (event) => {
      event.stopPropagation(); // the board underneath opens today
      this._open(PLAYING);
    };
    const more = { type: "button", "data-key": "deck", onclick: open, "aria-label": `${[player.title, player.by && (player.what === "film" ? player.by : `by ${player.by}`), where].filter(Boolean).join(", ")}. ${player.on ? "Playing" : "Paused"}. Open the controls` };
    if (player.what === "film") {
      return this._real("button", "ticket on", "ticket", { ...more, tilt: -1.8 }, this._pin(1), el("span", { class: "stub ink" },
        el("span", { class: "print" }, player.on ? "Now showing" : "Paused"), el("span", { class: player.title.length > 30 ? "film longer" : player.title.length > 15 ? "film long" : "film" }, player.title), where ? el("span", { class: "print" }, where) : null));
    }
    const going = player.on && !this._lost;
    const label = el("span", { class: going ? "label going" : "label" }, this._cover(player));
    // Drawn again whenever something changes, and the record shouldn't jump back when it is
    if (going) label.style.animationDelay = `-${((Date.now() / 1000) % ONE_TURN).toFixed(2)}s`;
    return el("div", { class: "deck on" }, this._real("button", "turntable", going ? "player" : "player-off", more, label, el("span", { class: "spindle" })),
      this._real("div", "sleeve", "card", { tilt: -0.8 }, el("p", { class: player.title.length > 15 ? "felt song long" : "felt song" }, player.title), player.by || where ? el("p", { class: "by" }, [player.by, where].filter(Boolean).join(", ")) : null));
  }

  _players() {
    if (!this._playing.length) return this._group("Playing", [], "Nothing is playing in here");
    return this._playing.map((player) => {
      const can = (what) => player.does.includes(what);
      const press = (what, more) => () => this._press(player, what, more);
      const key = (what, name, icon, main) => el("button", { type: "button", class: main ? "strong round main" : "plain round", "data-key": `${what} ${player.id}`, "aria-label": name, onclick: press(what) }, icon);
      const film = player.what === "film";
      const toggle = player.on ? (can("pause") ? key("pause", "Pause", drawn("pause"), true) : null) : can("play") ? key("play", "Play", drawn("play"), true) : null;
      const slide = el("input", { type: "range", min: "0", max: "100", step: "1", "data-key": `volume ${player.id}`, "aria-label": "Volume",
        oninput: () => { this._sliding = true; this._inUse(); },
        onchange: (event) => { this._sliding = false; player.volume = Number(event.target.value); this._volumes.set(player.id, { volume: player.volume, until: Date.now() + CATCH_UP_MS }); this._press(player, "volume", { volume: player.volume }); } });
      return el("section", { class: "group player", "aria-label": player.title },
        el("div", { class: film ? "art poster" : "art" }, this._cover(player) ?? el("img", { alt: "", class: "none", src: `${this._files}/real/${film ? "ticket" : "player-off"}.webp${NEW}` })),
        el("div", { class: "says" },
          el("p", { class: "who" }, [player.on ? "Playing" : "Paused", this._whereabouts(player) || player.name].join(", ")),
          el("h2", {}, player.title), player.by ? el("p", {}, player.by) : null,
          el("div", { class: "keys" },
            film && can("back") ? key("back", "Back 10 seconds", drawn("back", "10")) : can("previous") ? key("previous", "The one before", drawn("previous")) : null,
            toggle,
            film && can("forward") ? key("forward", "On 30 seconds", drawn("forward", "30")) : can("next") ? key("next", "The next one", drawn("next")) : null),
          can("volume") && player.volume !== null ? el("div", { class: "volume" }, drawn("quiet"), withValue(slide, player.volume), drawn("loud"))
            : can("louder") ? el("div", { class: "keys" }, el("button", { type: "button", class: "plain", "data-key": `quieter ${player.id}`, onclick: press("quieter") }, "Quieter"), el("button", { type: "button", class: "plain", "data-key": `louder ${player.id}`, onclick: press("louder") }, "Louder")) : null,
          player.others.length ? el("div", { class: "rooms", role: "group", "aria-label": "Also play it in" }, el("p", { class: "who" }, "Also play it in"),
            player.others.map((other) => el("button", { type: "button", class: "plain", "aria-pressed": String(other.on), "data-key": `${other.id} ${player.id}`, onclick: press(other.on ? "remove" : "add", { other: other.id }) }, other.name))) : null,
          can("off") ? el("button", { type: "button", class: "plain", "data-key": `off ${player.id}`, onclick: press("off") }, `Turn off ${player.name}`) : null));
    });
  }

  // --- a recipe -------------------------------------------------------------

  _cook({ recipe, step, keep }) {
    clearTimeout(this._cookTimer);
    if (!recipe && !this._recipe) return this._inUse(); // nothing cooking, and nothing was, so nothing closes
    if (recipe?.title !== this._recipe?.title) this._had.clear();
    this._recipe = recipe;
    this._step = step;
    this._cooking = Boolean(recipe);
    if (recipe) this._cookTimer = setTimeout(() => this._cook({ recipe: null }), keep * 1000);
    else this._inUse();
    if (this._busy) return; // nobody loses what they were typing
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
          el("button", { type: "button", class: "plain", "data-key": "else", onclick: () => { this._cooking = false; this._open(HOME); } }, "Look at something else"),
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
      if (changed && !this._busy) this._draw(); // nobody loses what they were typing
    } catch {
      const was = this._lost;
      this._lost = true;
      if (!was && !this._busy) this._draw();
    }
  }

  // --- moving about ---------------------------------------------------------

  _open(page) {
    this._page = page;
    if (page !== CALENDAR && page !== PERSON) [this._week, this._day, this._whose] = [true, 0, null];
    this._looking = null;
    this._settings = false;
    this._setting = null;
    this._cooking = false;
    this._sheet?.close();
    this._desk?.close();
    if (page === GUESTS) this._desk?.read().then(() => this._page === GUESTS && !this._busy && this._draw()).catch(() => {});
    if (page === STICKERS) this._sheet?.read().then(() => this._page === STICKERS && !this._busy && this._draw()).catch(() => {});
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
    this._sheet?.close();
    this._desk?.close();
    this._looking = null;
    this._settings = false;
    this._done.clear();
    this._draw();
    this._read();
  }

  _inUse() {
    clearTimeout(this._restTimer);
    this._restTimer = setTimeout(() => this._rest(true), (this._busy ? 600 : this._board?.rest_after ?? 120) * 1000);
  }

  _leave(to = "/") {
    window.location.assign(to);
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

  /** All that's up: what somebody pinned here, then what came from a phone. A phone's has the last
   *  day it's up, which isn't a day that anything is on. Home takes those down. If home can't be
   *  reached, this does, once that day has gone by this screen's own clock. */
  _pinned() {
    const now = new Date(Date.now());
    const today = [now.getFullYear(), String(now.getMonth() + 1).padStart(2, "0"), String(now.getDate()).padStart(2, "0")].join("-");
    const theirs = (this._board?.from_phones ?? []).filter((each) => !this._lost || !each.until || each.until >= today);
    return [...(this._board?.pins ?? []), ...theirs.map((each) => ({ ...each, phone: true }))];
  }

  _named(pinned) {
    return pinned.title || "A picture somebody pinned";
  }

  /** A picture, filled in once it has been fetched as the person signed in. */
  _photo(pinned) {
    const image = el("img", { alt: pinned.phone ? this._named(pinned) : `Photo: ${pinned.title}` });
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
    const up = new Set(this._pinned().map((pinned) => pinned.id));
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

  _upUntil({ until }) {
    return until ? `Up until ${said(dayOf(until), { weekday: "short", day: "numeric", month: "short" })}` : "From a phone";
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

  /** Whether whoever is signed in is on a hook, and their yes or no. Null if there's no hook
   *  for them, so there's nothing to ask. */
  async _askHook(on) {
    try {
      this._hooked = (await this._hass.callWS({ type: "inglenook/board/hook", ...(on === undefined ? {} : { on }) })).on;
    } catch {
      if (on === undefined) this._hooked = null;
    }
    if (this._settings) this._draw();
  }

  _thisScreen() {
    const areas = Object.values(this._hass.areas ?? {}).sort((a, b) => a.name.localeCompare(b.name));
    const pick = (event) => {
      try {
        if (event.target.value) localStorage.setItem("inglenook-room", event.target.value);
        else localStorage.removeItem("inglenook-room");
      } catch { /* a browser that keeps nothing has no room */ }
      this._listen();
      this._draw(); // a room can have a link of its own
    };
    return el("div", { class: "over", role: "dialog", "aria-label": "This screen" }, el("div", { class: "form" },
      el("h1", { style: { fontSize: "28px", lineHeight: "34px" } }, "This screen"),
      el("label", {}, "Which room is it in?", el("select", { "data-key": "room", onchange: pick },
        el("option", { value: "" }, "It moves about"),
        areas.map((area) => el("option", { value: area.area_id, selected: area.area_id === this._room ? "" : null }, area.name)))),
      el("p", {}, "Then you can ask the speaker in that room to “show me the meal plan”. Leave a phone on “It moves about”."),
      this._hooked === null || this._hooked === undefined ? null : el("label", { class: "tickbox" }, el("input", { type: "checkbox", "data-key": "hook", checked: this._hooked ? "" : null, onchange: (event) => this._askHook(event.target.checked) }), "Show on the family’s board when I’m home or out"),
      this._hooked === null || this._hooked === undefined ? null : el("p", {}, "Only you can turn this on or off. It says home, out, or a place your home has named, and what your calendar has you doing. It’s only shown while you or somebody else who has turned this on is home."),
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
    // Anybody in the room could touch this. One from a phone comes down only from a phone, or in Home
    // Assistant's settings
    return el("div", { class: "over", role: "dialog", "aria-label": this._named(pinned) },
      pinned.title ? el("div", { style: { textAlign: "center" } }, el("h1", { style: { fontSize: "28px", lineHeight: "34px" } }, pinned.title), el("p", {}, this._when(pinned))) : null,
      this._photo(pinned),
      el("div", { class: "buttons" },
        this._hass.onTheWall || pinned.phone ? null : el("button", { type: "button", class: "plain", "data-key": "down", onclick: () => {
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
    const style = el("style", {}, CSS, this._board?.look ? (this._board.look.framed ? FRAMED : SCENE) : "", this._page === STICKERS && this._sheet ? this._sheet.css : this._page === GUESTS && this._desk ? this._desk.css : "");
    const view = this._cooking && this._recipe && !this._form && !this._setting ? this._recipeView() : this._page === null ? (!this._board?.look ? this._cork() : this._board.look.framed ? this._framed(this._board.look) : this._scene(this._board.look)) : this._app();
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
    this._up = ids(this._pinned()); // so one that this screen takes down by itself goes at once
    this._fit();
    this._count();
    this._clock();
  }

  _clock() {
    const clock = this.shadowRoot.querySelector(".clock");
    const now = new Date();
    if (clock) {
      clock.textContent = now.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
      const minutes = now.getMinutes() + now.getSeconds() / 60;
      const turn = (which, by) => { const hand = this.shadowRoot.querySelector(`.${which}`); if (hand) hand.style.transform = `rotate(${by}deg)`; };
      turn("hour", 30 * (now.getHours() % 12) + minutes / 2);
      turn("minute", 6 * minutes);
      const second = this.shadowRoot.querySelector(".second");
      if (second) second.style.animationDelay ||= `-${now.getSeconds()}s`;
    }
    const pins = this._pinned();
    if (this.shadowRoot.querySelector(".cork, .scene, .framed") && (this._up !== ids(pins) || pins.length > 1 && this._turn !== `${Math.floor(Date.now() / TURN_MS) % pins.length} ${pins.length}`)) this._draw();
    // Midnight here. Going by whether the two dates match would never stop, on a tablet
    // whose own date is wrong
    if (this._date && this._date !== now.toDateString()) this._soon();
    this._date = now.toDateString();
  }

  /** Something real, from its picture. */
  _real(tag, name, picture, more = {}, ...inside) {
    const { tilt = 0, ...props } = more;
    const thing = el(tag, { ...props, class: `real ${name}` }, inside);
    thing.style.setProperty?.("--picture", `url(${this._files}/real/${picture}.webp${NEW})`);
    if (tilt) thing.style.transform = `rotate(${tilt}deg)`;
    return thing;
  }

  /** That day's weather: a small picture, and the warmest it'll be. */
  _sky(day) {
    const { sky } = day;
    if (!sky) return null;
    return el("span", { class: "sky", "aria-label": `${SKIES[sky.picture] ?? ""}, ${sky.high} degrees` }, el("img", { alt: "", src: `${this._files}/weather/${sky.picture}.webp${NEW}` }), `${sky.high}°`);
  }

  _pin(number, where = "") {
    const pin = el("span", { class: `pin ${where}`, "aria-hidden": "true" });
    pin.style.setProperty?.("--pin", `url(${this._files}/real/pin-${PINS[number % PINS.length]}.webp${NEW})`);
    return pin;
  }

  _event(event, but) {
    const who = event.who.filter((name) => name !== but); // nobody's own page says their name on every line
    return el("li", {}, el("span", { class: "time" }, event.time ?? "All day"), el("span", { class: "words" }, event.title, who.length ? el("span", { class: "who" }, who.join(" and ")) : null), who.length ? el("span", { class: "discs", "aria-hidden": "true" }, who.slice(0, 3).map((name) => this._disc(name))) : null);
  }

  /** For the corkboard, in somebody's handwriting. */
  _jotted(event) {
    return el("li", {}, el("span", { class: "time" }, event.time ?? "All day"), el("span", {}, written([event.title, event.who.join(" and ")].filter(Boolean).join(", "))));
  }

  _cork() {
    // The button is beside the board and not around it, or a screen reader would say
    // only the button's name and nothing of the day
    const cork = el("div", { class: "cork", onclick: (event) => this._tapped(event) });
    const wake = el("button", { type: "button", class: "wake", "data-key": "wake", "aria-label": "Use the family screen" });
    cork.style.backgroundImage = `url(${this._files}/cork.webp${NEW})`;
    const board = el("div", { class: "board" });
    const lost = this._lost ? this._real("section", "sticky lost", "sticky-pink", { tilt: 1.4 }, el("p", { role: "status" }, "Can’t reach home, so this may be out of date")) : null;
    if (!this._board) {
      board.append(lost ?? this._real("section", "sticky lost", "sticky", { tilt: -1 }, el("p", {}, "One moment")));
      cork.append(el("div", { class: "hang" }, this._dial()), board, wake);
      return cork;
    }
    const [today, ...later] = this._board.days;
    const pins = this._pinned();
    // Held upright, there's an empty place beside the shopping, and none under the menu
    const upright = window.innerHeight >= window.innerWidth;
    const day = (most) => this._real("section", "sheet page", "page", { tilt: -0.7, "data-page": 0 }, this._pin(0), el("div", { class: "clip fit ink" }, el("h2", {}, this._sky(today), "Today", el("span", { class: "when" }, ` ${said(dayOf(today.date), { weekday: "short", day: "numeric" })}`)), el("div", { class: "lines" }, this._today(today, most))));
    const chores = (most) => this._board.chores.length ? this._real("section", "sheet index", "card", { tilt: 0.8, "data-page": 3 }, this._pin(1), el("div", { class: "clip fit ink" }, el("h2", {}, "Still to do"), el("div", { class: "lines" }, this._glance(this._board.chores, most, true)))) : null;
    const shopping = (most) => this._board.shopping.length ? this._real("section", "sheet sticky", "sticky", { tilt: -1.6, "data-page": 4 }, el("div", { class: "clip fit ink" }, el("h2", {}, "Shopping"), this._glance(this._board.shopping, most))) : null;
    if (pins.length) cork.classList.add("showing");
    if (!this._board.has_meals) cork.classList.add("bare");
    board.append(
      ...(pins.length
        ? [el("div", { class: "column" }, day(12)), this._flyer(pins, upright ? this._nowOn() : null), el("div", { class: "column side" }, chores(12), shopping(12))]
        : [day(14), el("div", { class: "column" }, chores(14)), el("div", { class: "column side" }, shopping(14), upright ? this._nowOn() : null)]),
      this._real("div", "planner", "planner", { tilt: 0.15, "data-page": 1 }, this._pin(3, "left"), this._pin(4, "right"), later.map((each, number) => this._later(each, number))),
      this._running(true), lost ?? "",
    );
    cork.append(this._title(this._board.days), board, el("div", { class: this._playing.length && !upright ? "hang playing" : "hang" }, this._dial(), this._board.has_meals ? this._menu(this._board.days) : null, upright ? null : this._nowOn()), wake);
    return cork;
  }

  /** Resting under a picture that goes with the week. What the picture is, and which days are
   *  marked, is worked out at home. */
  _scene({ scene, party, title, days: special }) {
    const { days, chores, shopping, has_meals: meals } = this._board;
    const pins = this._pinned();
    const picture = (node, name) => { node.style.setProperty?.("--view", `url(${this._files}/seasons/${name}.webp${NEW})`); return node; };
    const list = (name, page, found, boxes) => found.length ? el("section", { "data-page": page }, el("h2", {}, name), el("div", { class: "fit" }, this._glance(found, 9, boxes))) : null;
    const day = (each, number) => {
      const mark = special[each.date];
      const events = this._besides(each, number, mark);
      return el("section", { class: mark?.kind ?? "", "data-page": number ? 1 : 0 },
        el("h2", {}, this._sky(each), said(dayOf(each.date), { weekday: "short", day: "numeric" })),
        mark ? el("p", { class: "special" }, mark.name) : null,
        el("div", { class: "fit" }, this._few(events, 5, (event) => el("div", {}, el("time", {}, event.time ?? "All day"), " ", event.who.length ? el("b", { style: { color: WHO[same(event.who[0]) % WHO.length] } }, event.who.join(" and ")) : null, " ", el("br"), event.title))),
        meals ? el("p", { class: "dinner", "data-page": 2 }, el("span", {}, "Dinner"), el("b", {}, each.meals.join(", ") || "Not planned"), this._uses(each)) : null);
    };
    return el("div", { class: `scene ${scene}${party ? " partying" : ""}`, onclick: (event) => this._tapped(event) },
      picture(el("header", { class: "view" }, party ? picture(el("div", { class: "party", "aria-hidden": "true" }), "birthday") : null,
        el("h1", {}, title), el("p", { class: "dates" }, el("span", {}, covers(days)), el("time", { class: "clock" })),
        this._lost ? el("p", { class: "lost", role: "status" }, "Can’t reach home, so this may be out of date") : null,
        this._gap() ? el("p", { class: "lost" }, this._gap()) : null), scene),
      el("div", { class: "seven" }, days.map(day)),
      el("div", { class: "under" }, list("Chores", 3, chores, true), list("Shopping", 4, shopping), pins.length ? this._shown(pins) : null, this._nowOn()),
      this._running(true),
      el("button", { type: "button", class: "wake", "data-key": "wake", "aria-label": "Use the family screen" }));
  }

  /** What's on, besides what the day is already named after, and what's over today. */
  _besides(each, number, mark) {
    return this._eventsOn(each)
      .filter((event) => number || !event.ends || Date.parse(event.ends) > Date.now())
      .filter((event) => mark?.kind !== "birthday" || mark.name === "Birthdays" || event.time || !/birthday|b-?day/i.test(event.title))
      .filter((event) => mark?.kind !== "festival" || event.time || event.title !== mark.name);
  }

  /** Resting as a framed board: a labelled box for everything, and who's home underneath. */
  _framed({ title, days: special }) {
    const { days, chores, shopping, soon = [], hooks = [], has_meals: meals } = this._board;
    const pins = this._pinned();
    const file = (name) => `${this._files}/framed/${name}.webp${NEW}`;
    const wooden = (kind) => { const piece = el("i", { class: kind, "aria-hidden": "true" }); piece.style.backgroundImage = `url(${file(kind)})`; return piece; };
    const dressing = (name) => el("img", { class: "dressing", alt: "", src: file(name) });
    const pen = (words, props = {}) => el("span", { ...props, class: `pen ${props.class ?? ""}`.trim() }, words);
    // Everybody has a colour of their own, for as long as there are enough to go round
    const everyone = [...new Set([...hooks.map((each) => each.name), ...days.flatMap((day) => day.events.flatMap((event) => event.who))])];
    const colour = (name) => WHO[everyone.indexOf(name) % WHO.length];
    const bay = (name, page, wide, ...inside) => { const made = el("section", { class: "bay", "data-page": page }, name ? el("h2", {}, name) : null, inside); made.style.setProperty?.("--wide", wide); return made; };
    const day = (each, number) => {
      const mark = special[each.date];
      return el("section", { class: `${number ? "" : "now "}${mark?.kind ?? ""}`.trim(), "data-page": number ? 1 : 0 },
        el("h3", {}, said(dayOf(each.date), { weekday: "short" }), " ", el("b", {}, said(dayOf(each.date), { day: "numeric" }))), this._sky(each),
        mark ? el("p", { class: "special" }, mark.name) : null,
        el("div", { class: "fit" }, this._few(this._besides(each, number, mark), 6, (event) => el("div", {},
          el("span", {}, event.time ?? "All day", " ", event.who.length ? el("b", { style: { color: colour(event.who[0]) } }, event.who.join(" and ")) : null), " ", pen(event.title)))));
    };
    const week = bay("This week", 1, 3.3, el("div", { class: "leaf diary" }, this._pin(0, "left"), this._pin(2, "right"), days.map(day)), dressing("flower"));
    const list = shopping.length ? bay("Shopping", 4, 1, el("div", { class: "leaf items" }, this._pin(1, "left"), this._pin(3, "right"), el("div", { class: "fit pen" }, this._glance(shopping, 14))), dressing("heart")) : null;
    const menu = meals ? bay("Meals", 2, 1.15, el("div", { class: "leaf meals" }, this._pin(0, "right"), days.map((each, number) => {
      const row = el("p", { class: number ? null : "now" }, el("b", {}, said(dayOf(each.date), { weekday: "short" })), " ", pen([each.meals.join(", ") || "Not planned", this._uses(each)].filter(Boolean), each.meals.length ? {} : { class: "none" }));
      row.style.setProperty?.("--day", MEAL_DAYS[dayOf(each.date).getDay()]);
      return row;
    })), dressing("hibiscus")) : null;
    const coming = soon.length ? bay("Coming up", 1, 1.2, el("div", { class: "leaf soon" }, this._pin(3, "left"), this._pin(0, "right"), el("div", { class: "fit" }, this._few(soon, 7, (each) => el("div", {}, el("time", {}, said(dayOf(each.date), { day: "numeric", month: "short" })), " ", pen(each.title))))), dressing("flower")) : null;
    const jobs = chores.flatMap((each) => each.items ?? []);
    const notes = chores.length ? bay(null, 3, 1.75, el("div", { class: `chalk ${jobs.length < 4 ? "few" : jobs.length < 7 ? "some" : ""}`.trim() }, el("h2", {}, "don’t forget"), el("div", { class: "fit" },
      chores.some((each) => each.items === null) ? el("p", { class: "quiet" }, "Couldn’t read this list.") : jobs.length ? this._few(jobs, 10, (job) => {
        const note = pen(job.text, { class: "note" });
        const at = same(job.text);
        note.style.setProperty?.("--note", NOTES[at % NOTES.length]);
        note.style.transform = `rotate(${(at % 7) - 3}deg)`;
        return note;
      }) : el("p", { class: "quiet" }, "All done"))), dressing("star")) : null;
    const small = window.innerWidth < 600;
    const upright = window.innerHeight >= window.innerWidth;
    const photos = pins.length && !small ? bay("Photos", PINNED, 1.25, el("div", { class: "prints" }, this._two(pins).map((pinned, number) => {
      const print = el("figure", { class: "print-of", "data-pin": pinned.phone ? pinned.id : null }, this._pin(number + 1), this._photo(pinned), el("p", { class: "felt" }, [pinned.title, this._when(pinned)].filter(Boolean).join(", ")));
      print.style.transform = `rotate(${number ? 3 : -3}deg)`;
      return print;
    }))) : null;
    const player = small ? null : this._nowOn();
    const playing = player ? bay("On now", PLAYING, 1, player) : null;
    const rows = (upright ? [[2.6, [week]], [1.2, [list, menu]], [1, [notes, photos ?? (small ? null : coming), playing]]] : [[1.32, [week, list, menu]], [1, [coming, notes, photos, playing]]])
      .map(([share, bays]) => [share, bays.filter(Boolean)]).filter(([, bays]) => bays.length);
    const board = el("div", { class: upright ? "framed upright" : "framed", onclick: (event) => this._tapped(event) },
      wooden("rail"),
      el("header", { class: "head" }, el("p", { class: "plate" }, el("span", {}, covers(days))), el("h1", { class: "sign" }, title), el("p", { class: "plate" }, el("time", { class: "clock" }))),
      rows.flatMap(([share, bays]) => {
        const row = el("div", { class: "shelf" }, wooden("post"), bays.flatMap((each) => [each, wooden("post")]));
        row.style.setProperty?.("--share", share);
        return [wooden("rail"), row];
      }),
      wooden("rail"),
      hooks.length ? this._pegs(hooks, colour, file) : null,
      this._lost ? el("p", { class: "lost", role: "status" }, "Can’t reach home, so this may be out of date") : this._gap() ? el("p", { class: "lost" }, this._gap()) : null,
      this._running(true),
      el("button", { type: "button", class: "wake", "data-key": "wake", "aria-label": "Use the family screen" }));
    board.style.backgroundImage = `url(${this._files}/cork.webp${NEW})`;
    return board;
  }

  /** Who's home. Home decides who's here and when there are none at all. If home can't be
   *  reached they come down, because where somebody was isn't where they are. */
  _pegs(hooks, colour, file) {
    if (this._lost) return null;
    const row = el("ul", { class: hooks.length > 5 ? "pegs many" : "pegs", "aria-label": "Who’s home" }, hooks.map((each) => el("li", { class: each.home ? "peg" : "peg empty" },
      el("div", { class: "hang-on", "aria-hidden": "true" }, el("img", { class: "iron", alt: "", src: file("hook") }), each.home ? el("img", { class: "bag", alt: "", src: file(`bag-${WHO.indexOf(colour(each.name))}`) }) : null),
      el("div", { class: "words" }, el("b", { style: { color: colour(each.name) } }, each.name), " ", el("span", {}, each.where), " ", each.until ? el("small", {}, each.until) : null))));
    row.style.backgroundImage = `url(${file("plank")})`;
    return row;
  }

  /** Two pinned photos. With more than that, they take turns. */
  _two(pins) {
    const number = Math.floor(Date.now() / TURN_MS) % pins.length;
    this._turn = `${number} ${pins.length}`;
    return pins.length < 3 ? pins : [pins[number], pins[(number + 1) % pins.length]];
  }

  /** One pinned photo, taking turns. */
  _shown(pins) {
    const number = Math.floor(Date.now() / TURN_MS) % pins.length;
    this._turn = `${number} ${pins.length}`;
    return el("figure", { class: "shown", "data-page": PINNED, "data-pin": pins[number].phone ? pins[number].id : null }, this._photo(pins[number]), el("p", {}, [pins[number].title, this._when(pins[number])].filter(Boolean).join(", ")));
  }

  /** The page for whatever was touched: the shopping note opens the whole shopping list. The
   *  button that wakes the board covers it all, so this looks underneath. From a keyboard, or
   *  on bare cork, it's today. */
  _touched(event) {
    return Number(this._under(event, "data-page") ?? 0);
  }

  _under({ clientX, clientY, detail }, what) {
    if (!detail) return null;
    const under = this.shadowRoot.elementsFromPoint?.(clientX, clientY) ?? [];
    return under.map((each) => each.closest(`[${what}]`)).find(Boolean)?.getAttribute(what) ?? null;
  }

  /** A picture from a phone opens bigger straight away. Anything else opens its page. */
  _tapped(event) {
    const [page, its] = [this._touched(event), this._under(event, "data-pin")];
    this._open(page);
    const pinned = its && this._pinned().find((each) => each.id === its);
    if (!pinned) return;
    this._looking = { id: its, pinned };
    this._draw();
  }

  _dial() {
    return this._real("section", "dial", "clock", {}, el("time", { class: "clock" }),
      el("div", { class: "hands", "aria-hidden": "true" }, el("i", { class: "hand hour" }), el("i", { class: "hand minute" }), el("i", { class: "hand second" }), el("i", { class: "hub" })));
  }

  /** What this board is, and the days it covers. */
  _title(days) {
    return this._real("header", "title", "card", { tilt: -0.4 }, this._pin(2), el("h1", {}, "The week ahead"), el("p", {}, covers(days)));
  }

  _menu(days) {
    const [today, ...later] = days;
    const tonight = today.meals.join(", ") || "Not planned";
    const menu = this._real("section", "menu", "menu", { "data-page": 2 }, el("div", { class: "pages" },
      el("div", { class: "front" }, el("h2", {}, "Menu"), el("div", { class: "rule" }), el("p", { class: "label" }, "Tonight"), " ", el("p", { class: tonight.length > 22 ? "tonight long" : "tonight" }, tonight, this._uses(today))),
      el("div", { class: "rest fit" }, later.map((day) => el("div", { class: "course one" },
        el("span", { class: day.meals.length ? "dish" : "dish none" }, day.meals.join(", ") || "Not planned", this._uses(day)), el("span", { class: "dots" }), " ", el("span", { class: "day" }, said(dayOf(day.date), { weekday: "short" })))))));
    menu.style.setProperty?.("--opened", `url(${this._files}/real/menu-open.webp${NEW})`);
    return menu;
  }

  _later(day, number) {
    const events = this._eventsOn(day);
    const section = el("section", { class: "fit" }, el("h3", { class: "print" }, this._sky(day), said(dayOf(day.date), { weekday: "short", day: "numeric" })),
      this._few(events, 6, (event) => el("p", { class: "ink" }, `${event.time ?? ""} ${event.title}`.trim())));
    section.style.setProperty?.("--day", DAYS[number % DAYS.length]);
    return section;
  }

  /** One photo at a time, big enough to read. They take turns, half a minute each. */
  _flyer(pins, beside) {
    const number = Math.floor(Date.now() / TURN_MS) % pins.length;
    const pinned = pins[number];
    this._turn = `${number} ${pins.length}`;
    return el("div", { class: "flyers" }, this._real("figure", "flyer", "photo", { tilt: TILTS[number % TILTS.length], "data-page": PINNED, "data-pin": pinned.phone ? pinned.id : null },
      this._pin(number + 2), this._photo(pinned), el("p", { class: "felt" }, [pinned.title, this._when(pinned)].filter(Boolean).join(", "))), beside);
  }

  /** The first few, and how many more, so nothing is dropped without saying so. */
  _few(things, most, draw) {
    const drawn = (all) => all.map((each) => { const one = draw(each); one.classList.add("one"); return one; });
    if (things.length <= most) return drawn(things);
    return [...drawn(things.slice(0, most - 1)), this._more(things.length - most + 1)];
  }

  _more(hid, alone) {
    return el("p", { class: "quiet more", "data-hid": hid }, alone ? `${hid} things` : `and ${hid} more`);
  }

  /** Paper is only so big. What doesn't fit is counted, and never cut through the middle.
   *  The longest list gives way first, since two may be sharing the same space. */
  _fit() {
    const boxes = [...this.shadowRoot.querySelectorAll(".fit")].map((box) => ({ box, ones: [...box.querySelectorAll(".one")] }));
    const spills = ({ box, ones }) => ones.length && box.scrollHeight > box.clientHeight && box.scrollHeight - box.clientHeight > parseFloat(getComputedStyle(ones[0]).fontSize) * 0.15;
    for (let turn = 0; turn < 200; turn += 1) {
      const [longest] = boxes.filter((each) => (each.ones.length > 1 || (each.ones.length && each.box.querySelector(".more"))) && spills(each)).sort((one, other) => other.ones.length - one.ones.length);
      if (!longest) return;
      const more = longest.box.querySelector(".more");
      const last = longest.ones.pop();
      const now = this._more(Number(more?.getAttribute("data-hid") ?? 0) + 1, !longest.ones.length);
      if (more) { more.replaceWith(now); last.remove(); } else last.replaceWith(now);
    }
  }

  /** Why something may be missing. A phone that's gone quiet isn't mentioned: that could say who's away. */
  _gap() {
    return this._board?.unread ? "A calendar couldn’t be read, so something may be missing."
      : this._board?.quiet ? "Some of this may be out of date." : null;
  }

  /** What a meal uses up, written small under it. */
  _uses(day) {
    return day.uses?.length ? el("small", { class: "uses" }, `Uses ${day.uses.join(" and ")}`) : null;
  }


  _today(day, most) {
    const out = [];
    if (this._gap()) out.push(el("p", { class: "quiet" }, this._gap()));
    // What's over makes room for what's still to come
    const now = Date.now();
    const events = this._eventsOn(day).filter((event) => !event.ends || Date.parse(event.ends) > now);
    out.push(events.length || !day.events.length ? el("ul", {}, this._few(events, most, (event) => this._jotted(event))) : el("p", { class: "quiet" }, "Nothing more today"));
    if (!day.events.length && !events.length && !this._gap()) return el("p", { class: "quiet" }, "Nothing on today");
    return out;
  }

  _glance(lists, most, boxes = false) {
    if (lists.some((list) => list.items === null)) return el("p", { class: "quiet" }, "Couldn’t read this list.");
    const items = lists.flatMap((list) => list.items);
    if (!items.length) return el("p", { class: "quiet" }, "All done");
    return el("ul", {}, this._few(items, most, (item) => el("li", {}, boxes ? this._box(item.text) : null, el("span", {}, written(item.text)))));
  }

  /** A box somebody drew, never quite square. */
  _box(words) {
    const by = (each) => (same(words + each) % 9) / 6;
    const svg = document.createElementNS(SVG, "svg");
    for (const [name, value] of Object.entries({ viewBox: "0 0 24 24", class: "box", "aria-hidden": "true" })) svg.setAttribute(name, value);
    const line = document.createElementNS(SVG, "path");
    line.setAttribute("d", `M${3 + by(1)} ${4 + by(2)} L${20 + by(3)} ${3 + by(4)} L${19.5 + by(5)} ${20 + by(6)} L${3.5 + by(7)} ${20.5 + by(8)} Z`);
    for (const [name, value] of Object.entries({ fill: "none", stroke: "currentColor", "stroke-width": 1.7, "stroke-linejoin": "round" })) line.setAttribute(name, value);
    svg.append(line);
    return svg;
  }

  /** The app's places along the bottom, with everything else inside Family. */
  _app() {
    const board = this._board;
    const [page, place] = [this._page, PLACES.some(([each]) => each === this._page) ? this._page : FAMILY];
    const inside = page !== place;
    const go = (to) => () => this._open(to);
    const beside = (by) => {
      const at = PLACES.findIndex(([each]) => each === page);
      if (inside) return by < 0 && this._open(FAMILY); // the way back, as on a phone
      const to = PLACES[at + by];
      if (to) this._open(to[0]);
    };
    const dialog = this._form ? this._pinForm() : this._looking ? this._look() : this._settings ? this._thisScreen() : this._setting ? this._timerForm() : page === STICKERS ? this._sheet?.dialog() : page === GUESTS ? this._desk?.dialog() : null;
    const app = el("div", { class: page === HOME ? "app today" : "app" },
      page === HOME ? this._mattersNow() : el("header", { class: "top places" },
        el("div", { class: "bar" }, inside ? el("button", { type: "button", class: "backto", "data-key": "family", onclick: go(FAMILY) }, line("back"), "Family") : el("span"), inside ? null : this._tools()),
        el("h1", {}, page === PERSON ? this._person : page === CALENDAR && !this._week && board ? this._long(board.days[this._day], this._day) : TITLES[page])),
      page === CALENDAR && board ? this._views() : null,
      this._running(false),
      el("main", { class: "body" },
        this._trouble ? el("p", { class: "notice", role: "alert" }, this._trouble) : null,
        this._lost ? el("p", { class: "notice" }, "Can’t reach home just now, so this may be out of date.") : null,
        ([HOME, CALENDAR, PERSON].includes(page) || board?.quiet && page < PINNED) && this._gap() ? el("p", { class: "notice" }, this._gap()) : null,
        board ? el("div", { class: "cols" }, this._groups(board)) : null),
      el("nav", { "aria-label": "Places" },
        PLACES.map(([to, name, icon]) => el("button", { type: "button", "data-key": `page${to}`, "aria-current": to === place ? "page" : null, onclick: go(to) }, line(icon), name)),
        !this._hass.onTheWall && this._hass.user?.is_admin ? el("button", { type: "button", "data-key": "settings", onclick: () => this._leave("/config/integrations/integration/inglenook") }, line("settings"), "Settings") : null),
      dialog);
    let from = null;
    app.addEventListener("pointerdown", (event) => {
      from = event.target.type === "range" ? null : [event.clientX, event.clientY]; // sliding the volume isn't turning the page
      this._inUse();
    });
    app.addEventListener("pointerup", (event) => {
      if (!from) return;
      const [across, down] = [event.clientX - from[0], event.clientY - from[1]];
      from = null;
      if (!this._busy && !this._looking && !this._settings && !this._setting && Math.abs(across) > 80 && Math.abs(across) > 2 * Math.abs(down)) beside(across < 0 ? 1 : -1);
    });
    app.addEventListener("keydown", (event) => {
      this._inUse();
      if (event.key !== "Escape" || !(this._busy || this._looking || this._settings || this._setting)) return;
      this._sheet?.close();
      this._desk?.close();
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

  /** A timer, whatever's being cooked, and the way back to the board on the wall. */
  _tools() {
    const tool = (key, icon, name, onclick) => el("button", { type: "button", class: "tool", "data-key": key, onclick }, line(icon), el("span", {}, name));
    return el("div", { class: "tools" },
      this._recipe ? tool("recipe", "recipe", "Recipe", () => { this._cooking = true; this._draw(); }) : null,
      tool("timer", "timer", "Timer", () => this._setTimer()),
      tool("done", "board", !this._board?.look ? "Back to the corkboard" : this._board.look.framed ? "Back to the board" : "Back to the picture", () => this._rest()));
  }

  /** Everybody with a calendar here, then any child with only a chart. Each keeps a colour. */
  _people() {
    return [...new Set([...(this._board?.everyone ?? []), ...(this._sheet?.children ?? []).map((each) => each.name)])];
  }

  _disc(name) {
    const colour = this._people().indexOf(name) % DISCS;
    if (colour < 0) return null; // the bins' calendar isn't anybody
    return el("span", { class: "disc", role: "img", "aria-label": name, style: { background: `var(--p${colour})` } }, [...name.trim()][0]?.toUpperCase() ?? "");
  }

  _long(day, number) {
    return number === 0 ? "Today" : number === 1 ? "Tomorrow" : said(dayOf(day.date), { weekday: "long", day: "numeric", month: "long" });
  }

  /** Today's, without what's over. */
  _toCome(day) {
    const now = Date.now();
    return this._eventsOn(day).filter((event) => !event.ends || Date.parse(event.ends) > now);
  }

  /** The one thing to know, by plain rules: what's next today, then what's first tomorrow. What's
   *  next is what a clock says, and never a guess at what matters to somebody. */
  _mattersNow() {
    const board = this._board;
    const [today, tomorrow] = board?.days ?? [];
    let words = this._lost ? "Can’t reach home" : "One moment";
    let who = [];
    if (today) {
      const timed = (day) => (day?.events ?? []).find((event) => event.time);
      const next = this._toCome(today).find((event) => event.time && event.time !== "Pinned");
      const first = timed(tomorrow);
      const all = today.events.find((event) => !event.time);
      if (next) [words, who] = [`${next.title} at ${next.time}`, next.who];
      else if (new Date(Date.now()).getHours() >= EVENING && first) [words, who] = [`${first.title} at ${first.time} tomorrow`, first.who];
      else if (all) [words, who] = [all.title, all.who];
      else words = today.events.length ? "Nothing more today" : "Nothing on today";
      if (board.unread) [words, who] = [next ? words : "Your day", next ? who : []]; // it can't say there's nothing, when it couldn't look
    }
    const sky = today?.sky;
    const under = [who.length ? `For ${who.join(" and ")}` : null, sky ? `${SKIES[sky.picture] ?? "Today"}, up to ${sky.high}°` : null].filter(Boolean).join(". ");
    return el("header", { class: "ahead" }, hills(), house(),
      el("div", { class: "bar" }, el("p", {}, today ? said(dayOf(today.date), { weekday: "long", day: "numeric", month: "long" }) : ""), this._tools()),
      el("div", { class: "most" }, el("h1", {}, words), under ? el("p", {}, under) : null));
  }

  /** The week or one day, and whose. */
  _views() {
    const either = (week, name) => el("button", { type: "button", "data-key": week ? "week" : "day", "aria-pressed": String(this._week === week), onclick: () => { this._week = week; this._draw(); } }, name);
    const people = this._people();
    const whose = (name) => el("button", { type: "button", class: name ? null : "all", "data-key": `whose ${name ?? ""}`, "aria-pressed": String(this._whose === name), onclick: () => { this._whose = name; this._draw(); } }, name ? this._disc(name) : null, name ?? "Everyone");
    return el("div", { class: "views" },
      el("div", { class: "either", role: "group", "aria-label": "Show" }, either(false, "Day"), either(true, "Week")),
      people.length > 1 ? el("div", { class: "whose", role: "group", "aria-label": "Whose" }, whose(null), people.map(whose)) : null,
      this._week ? null : el("div", { class: "which", role: "group", "aria-label": "Which day" }, this._board.days.map((day, number) => el("button", { type: "button", "data-key": `day${number}`, "aria-label": this._long(day, number), "aria-pressed": String(number === this._day), onclick: () => { this._day = number; this._draw(); } },
        said(dayOf(day.date), { weekday: "short" }), el("b", {}, String(dayOf(day.date).getDate()))))));
  }

  /** What's on, a line for each. */
  _told(name, events, empty, sky) {
    return el("section", { class: "group told" }, el("h2", {}, name, sky ?? null), events.length ? el("ul", {}, events) : el("p", { class: "empty" }, empty));
  }

  _events(day, name) {
    return this._eventsOn(day).filter((event) => !name || event.who.includes(name)).map((event) => this._event(event, name));
  }

  /** The days that have something on, and one line for those that haven't. */
  _days(board, name) {
    const days = board.days.map((day, number) => [this._long(day, number), this._events(day, name), day]);
    const free = days.filter(([, events]) => !events.length).map(([, , day]) => said(dayOf(day.date), { weekday: "long" }));
    return [...days.filter(([, events]) => events.length).map(([long, events, day]) => this._told(long, events, "", this._sky(day))),
      free.length ? el("p", { class: "free" }, free.length === days.length ? "Nothing on this week" : `Nothing on ${free.length > 1 ? `${free.slice(0, -1).join(", ")} or ${free.at(-1)}` : free[0]}`) : null];
  }

  _ticks(list, most = Infinity) {
    return this._items(list).slice(0, most).map(({ item, done }) => el("li", { class: "tap" },
      el("button", { type: "button", class: "tick", "aria-pressed": String(done), "data-key": `${list.id} ${item.uid}`, onclick: () => this._tick(list, item, !done) },
        el("span", { class: "ring", "aria-hidden": "true" }), el("span", {}, item.text))));
  }

  _home(board) {
    const [today, tomorrow] = board.days;
    const events = this._toCome(today).map((event) => this._event(event));
    if (board.has_meals) events.push(el("li", {}, el("span", { class: "time" }, "Dinner"), el("span", { class: "words" }, today.meals.join(", ") || "Nothing planned", this._uses(today))));
    const day = this._told("Today", events, today.events.length ? "Nothing more today" : "Nothing to show");
    const next = this._told("Tomorrow", [...this._events(tomorrow), ...(board.has_meals && tomorrow.meals.length ? [el("li", {}, el("span", { class: "time" }, "Dinner"), el("span", { class: "words" }, tomorrow.meals.join(", ")))] : [])], "Nothing to show", this._sky(tomorrow));
    const left = board.chores.flatMap((list) => this._items(list));
    const few = board.chores.map((list, number) => (number ? this._ticks(list, Math.max(0, 3 - board.chores.slice(0, number).reduce((sum, each) => sum + this._items(each).length, 0))) : this._ticks(list, 3))).flat();
    const jobs = board.chores.some((list) => list.items === null) ? this._group("To do", [], "Couldn’t read this list") : !board.chores.length ? null
      : el("section", { class: "group" }, el("h2", {}, "To do"), few.length ? el("ul", {}, few) : el("p", { class: "empty" }, "All done"),
        left.length > few.length ? el("button", { type: "button", class: "others", "data-key": "more", onclick: () => this._open(TO_DO) }, `${left.length - few.length} more`) : null);
    const playing = this._playing[0] ? el("section", { class: "group" }, el("h2", {}, this._playing[0].on ? "Playing" : "Paused"), el("ul", {}, this._row(PLAYING, "playing", this._playing[0].title, this._whereabouts(this._playing[0]) || this._playing[0].name))) : null;
    return new Date(Date.now()).getHours() >= EVENING ? [day, next, jobs, playing] : [day, jobs, next, playing];
  }

  _row(page, icon, name, much, onclick = () => this._open(page)) {
    return el("li", { class: "tap" }, el("button", { type: "button", class: "goes", "data-key": `to ${name}`, onclick }, line(icon), el("span", { class: "what" }, name), much ? el("span", { class: "much" }, String(much)) : null, line("on", "on")));
  }

  _family(board) {
    const left = (lists) => lists.flatMap((list) => this._items(list)).filter(({ done }) => !done).length || null;
    const people = this._people();
    const card = (...rows) => { const some = rows.filter(Boolean); return some.length ? el("section", { class: "group" }, el("ul", {}, some)) : null; };
    const pinned = this._pinned().length;
    return [
      people.length ? el("div", { class: "people" }, people.map((name) => el("button", { type: "button", "data-key": `person ${name}`, onclick: () => { this._person = name; this._open(PERSON); } }, this._disc(name), name))) : null,
      card(this._row(TO_DO, "todo", "To do", left(board.chores)), this._row(SHOPPING, "basket", "Shopping list", left(board.shopping)), this._row(MEALS, "meals", "Meals", board.has_meals ? board.days[0].meals.join(", ") : null),
        this._sheet ? this._row(STICKERS, "star", "Stars and stickers") : null),
      card(this._playing.length ? this._row(PLAYING, "playing", "Playing", this._playing[0].title) : null, board.pins || pinned ? this._row(PINNED, "pinned", "Pinned", pinned || null) : null,
        this._desk ? this._row(GUESTS, "guests", "Guests") : null,
        this._hass.onTheWall ? null : this._row(FAMILY, "screen", "This screen", null, () => { this._settings = true; this._links = this._made = this._sure = null; this._askHook(); this._draw(); })),
    ];
  }

  /** Somebody's own page: their week, and their chart if they've one. */
  _somebody(board) {
    const which = (this._sheet?.children ?? []).findIndex((each) => each.name === this._person);
    return [which >= 0 ? el("section", { class: "group" }, el("ul", {}, this._row(STICKERS, "star", "Stars and stickers", null, () => { this._sheet.which = which; this._open(STICKERS); }))) : null, ...this._days(board, this._person)];
  }

  _groups(board) {
    const lists = (which, empty) => which.length ? which.map((list) => list.items === null
      ? this._group(list.name, [], "Couldn’t read this list")
      : this._group(list.name, this._ticks(list), "All done"))
      : this._group(empty, [], "Pick a list under Connections, in Inglenook’s settings in Home Assistant");
    if (this._page === HOME) return this._home(board);
    if (this._page === CALENDAR && this._week) return this._days(board, this._whose);
    if (this._page === CALENDAR) { const day = board.days[this._day]; return this._told("What’s on", this._events(day, this._whose), "Nothing to show", this._sky(day)); }
    if (this._page === FAMILY) return this._family(board);
    if (this._page === PERSON) return this._somebody(board);
    if (this._page === MEALS) return this._group("Meal plan", board.has_meals ? board.days.map((day, number) => el("li", {}, el("span", {}, day.meals.join(", ") || "Nothing planned", this._uses(day), el("span", { class: "who" }, this._long(day, number))))) : [], "Pick a meal calendar under Connections, in Inglenook’s settings in Home Assistant");
    if (this._page === TO_DO) return lists(board.chores, "Chores");
    if (this._page === SHOPPING) return lists(board.shopping, "Shopping");
    if (this._page === PLAYING) return this._players();
    if (this._page === STICKERS) return this._sheet.view();
    if (this._page === GUESTS) return this._desk?.view() ?? null;
    return [
      ...this._pinned().map((pinned) => el("button", { type: "button", class: "photo", "data-key": pinned.id, onclick: () => { this._looking = { id: pinned.id, pinned }; this._draw(); } },
        this._photo(pinned), el("span", {}, this._named(pinned)), el("span", {}, pinned.phone ? this._upUntil(pinned) : this._when(pinned) || "No date"))),
      board.pins ? el("section", { class: "group" }, el("p", { class: "empty" }, "A flyer, a school letter or a drawing. On a phone, open this page there to take the photo."),
        this._hass.onTheWall ? null : el("button", { type: "button", class: "strong", "data-key": "new", style: { marginTop: "12px" }, onclick: () => { this._form = { title: "", day: "" }; this._draw(); this._inUse(); } }, "Pin a photo")) : null,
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
