// A guest's page. What it may show and do is decided at home, in guest_rules.py, and never here.
// Everything is drawn as text and never as markup, because a stranger can write a calendar
// event. The only thing kept on the phone is its key. It's written for a phone from 2017.
(function () {
  "use strict";
  var ENDED = 4001, NOT_KNOWN = 4003, FULL = 4008, REFUSED = 4010, BAD_CODE = 4011, OFF = 4013;
  // Away from home this long, and what's no use there goes. What was typed about the
  // children, and who to call, stay for an evening when the power's off
  var CLEAR_AFTER = 10 * 60000;
  var KEEP_FOR = 24 * 3600000; // and never longer than a day, since nobody can take it back from here
  var LET_GO = 1500; // after sliding something, before the page draws over it

  var page = document.getElementById("page"), told = document.getElementById("told");
  var socket = null, open = false, stopped = false, next = 1, pause = 1000, retry = null, lostAt = 0, cleared = false, ahead = 0;
  var asked = {}, hello = null, afterCode = false, day = null, live = null, holding = 0, dial = {}, code = "", inAnEmergency = null, strip = null; // that number, once it's known, is never taken away
  var memory = {}; // for a browser that won't keep anything

  function kept(name, value) {
    try {
      if (value === undefined) return localStorage.getItem("guest-" + name) || memory[name] || "";
      if (value) localStorage.setItem("guest-" + name, value);
      else localStorage.removeItem("guest-" + name);
    } catch (error) { /* then it's asked for again next time */ }
    if (value === undefined) return memory[name] || "";
    memory[name] = value;
    return value;
  }

  // --- drawing ---------------------------------------------------------------

  function el(tag, with_, inside) {
    var node = document.createElement(tag), name;
    for (name in with_ || {}) {
      if (with_[name] === null || with_[name] === undefined || with_[name] === false) continue;
      if (name.indexOf("on") === 0) node.addEventListener(name.slice(2), with_[name]);
      else node.setAttribute(name, with_[name] === true ? "" : with_[name]);
    }
    (Array.isArray(inside) ? inside : [inside]).forEach(function (each) {
      if (each === null || each === undefined || each === false) return;
      node.appendChild(typeof each === "object" ? each : document.createTextNode(String(each)));
    });
    return node;
  }

  function put(nodes) {
    var focused = document.activeElement && document.activeElement.getAttribute("data-key");
    while (page.firstChild) page.removeChild(page.firstChild);
    nodes.forEach(function (each) { if (each) page.appendChild(each); });
    if (!focused) return;
    var again = page.querySelector('[data-key="' + focused + '"]');
    if (again) again.focus();
  }

  function alone(title, words, more) {
    put([el("div", { "class": "alone" }, [el("h1", {}, title)].concat(words.map(function (each) { return el("p", { "class": "quiet" }, each); }), more || [], inAnEmergency ? urgent() : []))]);
    document.title = title;
  }

  var toldFor = null;
  function say(words) {
    told.textContent = words;
    told.className = "up";
    clearTimeout(toldFor);
    toldFor = setTimeout(function () { told.className = ""; told.textContent = ""; }, 4000);
  }

  function icon(shape) {
    var svg = document.createElementNS("http://www.w3.org/2000/svg", "svg"), path = document.createElementNS("http://www.w3.org/2000/svg", "path");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("aria-hidden", "true");
    path.setAttribute("d", { play: "M7 4.500v15l12.500-7.500z", pause: "M6 4.500h4.200v15H6zM13.800 4.500H18v15h-4.200z", next: "M5 5v14l10-7zM16 5h3v14h-3z", previous: "M19 5v14L9 12zM5 5h3v14H5z" }[shape]);
    svg.appendChild(path);
    return svg;
  }

  // --- words -----------------------------------------------------------------

  function at(iso, how) {
    how.timeZone = hello && hello.zone || undefined; // the home's own time, wherever the phone thinks it is
    try {
      return new Date(iso).toLocaleString("en-GB", how);
    } catch (error) {
      delete how.timeZone;
      return new Date(iso).toLocaleString("en-GB", how);
    }
  }
  function clock(iso) { return at(iso, { hour: "2-digit", minute: "2-digit" }); }
  function theDay(date) { return new Date(date + "T12:00:00").toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long" }); }
  function degrees(value) { return (Math.round(value * 10) / 10) + "°"; }
  function minutes(many) { return many === 60 ? "an hour" : many % 60 ? many + " minutes" : many / 60 + " hours"; }
  function host() { return hello && hello.ask || "a grown-up in the house"; }

  // --- the parts of the page ---------------------------------------------------

  function part(title, nodes) { return el("section", { "aria-label": title }, [el("h2", {}, title)].concat(nodes)); }
  function card(rows) { return el("div", { "class": "card" }, rows); }
  function event(each) {
    return el("li", { "class": "row" }, [el("span", { "class": "when" }, each.time || "All day"), el("span", { "class": "grow" }, [each.title, each.who.length ? el("span", { "class": "small" }, each.who.join(", ")) : null])]);
  }
  function events(found) {
    if (found === null) return card([el("p", { "class": "words" }, "The calendar can’t be read just now.")]);
    return card([found.length ? el("ul", {}, found.map(event)) : el("p", { "class": "words" }, "Nothing to show.")]);
  }

  function urgent() {
    return el("a", { "class": "urgent", href: "tel:" + inAnEmergency.dial, "aria-label": "In an emergency, call " + inAnEmergency.number.split("").join(" ") }, ["In an emergency", el("b", {}, inAnEmergency.number)]);
  }

  function calling() {
    if (!hello.call && hello.emergency === undefined) return null;
    return part("Who to call", [
      hello.emergency ? urgent() : hello.emergency === null ? el("p", { "class": "card care words" }, "No emergency number has been set. Ask " + host() + " which one to call.") : null,
      hello.call && hello.call.length ? card([el("ul", {}, hello.call.map(function (each) {
        return el("li", {}, el(each.dial ? "a" : "div", { "class": "row call", href: each.dial ? "tel:" + each.dial : null }, [el("span", { "class": "grow" }, [each.name, each.note ? el("span", { "class": "small" }, each.note) : null]), el("span", { "class": "number" }, each.number)]));
      }))]) : null,
    ]);
  }

  function times(title, rows, what) {
    if (!rows || !rows.length) return null;
    return part(title, [card([el("ul", {}, rows.map(function (each) {
      return el("li", { "class": "row" }, [el("span", { "class": "when" }, each.time), el("span", { "class": "grow" }, [each[what], each.note ? el("span", { "class": "small" }, each.note) : null])]);
    }))])]);
  }

  // Only what somebody typed. A blank one isn't mentioned
  function aboutEach() {
    return (hello.children || []).map(function (child) {
      var rows = [["At bedtime", child.routine], ["Likes", child.likes], ["Doesn’t like", child.dislikes]].filter(function (row) { return row[1]; });
      return rows.length ? part("About " + child.name, [card(rows.map(function (row) { return el("div", { "class": "words about" }, [el("span", { "class": "small" }, row[0]), row[1]]); }))]) : null;
    });
  }

  function slider(key, label, value, low, send) {
    var shown = el("span", { "aria-hidden": "true" }, label);
    return el("div", { "class": "slide" }, [shown, el("input", {
      type: "range", min: low, max: key.most || 100, value: value, step: 1, disabled: !open, "aria-label": label + " of " + key.name, "data-key": key.id + label,
      oninput: function () { holding = Date.now(); },
      onchange: function (event_) { holding = Date.now(); send(Number(event_.target.value)); },
    })]);
  }

  function light(each) {
    return el("li", { "class": "thing" }, [
      el("div", { "class": "top" }, [el("span", { "class": "grow" }, each.name), el("button", {
        type: "button", "class": "switch", role: "switch", "aria-checked": String(each.on), "aria-label": each.name, disabled: !open, "data-key": each.id,
        onclick: function () { each.on = !each.on; ask({ "do": "light", id: each.id, on: each.on }); draw(); },
      })]),
      each.on && each.level !== null ? slider(each, "Brightness", each.level, 1, function (level) { each.level = level; ask({ "do": "light", id: each.id, on: true, level: level }); }) : null,
    ]);
  }

  function player(each) {
    function press(what, words, shape) {
      if (each.does.indexOf(what) < 0) return null;
      return el("button", { type: "button", "aria-label": words + ", " + each.name, disabled: !open, "data-key": each.id + what, "class": what === "play" || what === "pause" ? "strong" : null, onclick: function () {
        if (what === "play" || what === "pause") each.playing = what === "play";
        ask({ "do": "music", id: each.id, press: what });
        draw();
      } }, icon(shape || what));
    }
    var can = each.does.filter(function (what) { return what !== "volume"; }).length;
    return el("li", { "class": "thing" }, [
      el("div", { "class": "top" }, el("span", { "class": "grow" }, [each.title || each.name, el("span", { "class": "small" }, each.title ? [each.by, each.name].filter(Boolean).join(" · ") : each.playing ? "Playing" : "Nothing playing")])),
      can ? el("div", { "class": "presses" }, [press("previous", "Back a track"), each.playing ? press("pause", "Pause") : press("play", "Play"), press("next", "Skip")]) : null,
      each.level !== null && each.does.indexOf("volume") >= 0 ? slider(each, "Volume", each.level, 0, function (level) { each.level = level; ask({ "do": "music", id: each.id, press: "volume", level: level }); }) : null,
    ]);
  }

  function inRooms(title, rooms, draws) {
    if (!rooms || !rooms.length) return null;
    return part(title, rooms.map(function (each) { return el("div", { "class": "card" }, [el("h3", {}, each.room), el("ul", {}, each.things.map(draws))]); }));
  }

  // Pressed a few times, it's sent once
  function turn(each, by) {
    var mine = dial[each.id] || (dial[each.id] = { to: each.to });
    mine.to = Math.min(each.high, Math.max(each.low, Math.round((mine.to + by * each.step) / each.step) * each.step));
    clearTimeout(mine.wait);
    mine.wait = setTimeout(function () { ask({ "do": "heat", id: each.id, to: mine.to }, function () { delete dial[each.id]; draw(); }); }, 900);
    draw();
  }

  function thermostat(each) {
    var to = dial[each.id] ? dial[each.id].to : each.to, room = each.now === null ? null : "It’s " + degrees(each.now) + " in there now";
    if (!each.on) return card([el("div", { "class": "thing" }, [el("div", { "class": "top" }, el("span", { "class": "grow" }, [each.name, room ? el("span", { "class": "small" }, room) : null])), el("p", { "class": "quiet" }, "This is switched off. If you’re cold, ask " + host() + ".")])]);
    return card([el("div", { "class": "thing" }, [
      el("div", { "class": "top" }, el("span", { "class": "grow" }, [each.name, room ? el("span", { "class": "small" }, room) : null])),
      el("div", { "class": "warm" }, [
        el("button", { type: "button", "aria-label": "Cooler, " + each.name, disabled: !open || to <= each.low, "data-key": each.id + "less", onclick: function () { turn(each, -1); } }, "−"),
        el("strong", {}, [degrees(to), el("small", {}, "Set to")]),
        el("button", { type: "button", "aria-label": "Warmer, " + each.name, disabled: !open || to >= each.high, "data-key": each.id + "more", onclick: function () { turn(each, 1); } }, "+"),
      ]),
      each.until
        ? [el("p", { "class": "note" }, "Goes back to " + degrees(each.before) + " at " + clock(each.until) + "."), el("button", { type: "button", "class": "wide", disabled: !open, "data-key": each.id + "back", onclick: function () { ask({ "do": "as_before", id: each.id }); } }, "Put it back now")]
        : [el("button", { type: "button", "class": "strong wide", disabled: !open || each.to >= each.high, "data-key": each.id + "boost", onclick: function () { ask({ "do": "warmer", id: each.id }); } }, "Warmer for " + minutes(hello.minutes))],
    ].reduce(function (all, one) { return all.concat(one); }, []))]);
  }

  function heating() {
    if (!live || !live.heating || !live.heating.length) return null;
    return part("Heating", live.heating.map(thermostat).concat(el("p", { "class": "quiet after" }, "Any change is only for now, and goes back by itself. To change when the heating comes on, ask " + host() + ".")));
  }

  function draw() {
    if (!hello) return;
    var today = cleared ? null : day, now = cleared ? null : live;
    document.title = "Your visit";
    put([
      strip ? needsAYes() : lostAt ? el("p", { "class": "lost", role: "alert" }, "Can’t reach the home, so this may be out of date. The rest of it only works on the home’s Wi-Fi.") : null,
      el("header", { "class": "first" }, [el("h1", {}, "Hello, " + hello.label), el("p", { "class": "quiet" }, today ? theDay(today.date) : ""), el("p", { "class": "quiet" }, "This page is yours until " + clock(hello.until) + " on " + at(hello.until, { weekday: "long", day: "numeric", month: "long" }) + ".")]),
      hello.allergies !== undefined ? part("Allergies", [el("div", { "class": "card care" }, el("p", { "class": "words" }, hello.allergies || "Nothing has been written here. Ask " + host() + "."))]) : null,
      calling(),
      today && today.meals !== undefined ? part("Tonight’s meal", [card([el("p", { "class": "words" }, today.meals === null ? "The meal plan can’t be read just now." : today.meals.join(", ") || "Nothing to show.")])]) : null,
      times("Meals and snacks", hello.food, "what"),
      times("Bedtimes", hello.bedtimes, "name"),
    ].concat(aboutEach(), [
      today && today.today !== undefined ? part("Today", [events(today.today)]) : null,
      now ? inRooms("Lights", now.lights, light) : null,
      now ? inRooms("Music", now.music, player) : null,
      now ? heating() : null,
      hello.wifi && !cleared ? part("Wi-Fi", [card([el("div", { "class": "words" }, [el("span", { "class": "small" }, "Network"), el("span", { "class": "password" }, hello.wifi.name)]), hello.wifi.password ? el("div", { "class": "words" }, [el("span", { "class": "small" }, "Password"), el("span", { "class": "password" }, hello.wifi.password)]) : null])]) : null,
      today && today.week !== undefined ? part("The rest of the week", today.week === null ? [events(null)] : today.week.filter(function (each) { return each.events.length; }).map(function (each) { return el("div", { "class": "card" }, [el("h3", {}, theDay(each.date)), el("ul", {}, each.events.map(event))]); })) : null,
      nothing() ? el("p", { "class": "quiet after" }, "There’s nothing on here for you yet. Ask " + host() + ".") : null,
    ]));
  }

  // The router has given the phone a new address. What matters stays up while somebody says yes
  function needsAYes() {
    return el("div", { "class": "lost stays", role: "alert" }, strip.number
      ? [el("p", {}, "This phone has a new place on the network, so a grown\u2011up needs to say yes again. They’ll see this number too:"), el("p", { "class": "digits", "aria-label": strip.number.split("").join(" ") }, strip.number.slice(0, 2) + " " + strip.number.slice(2))]
      : [el("p", {}, "This phone has a new place on the network, and nobody has said yes to it yet. Ask " + host() + " to open Guests on their screen."), el("button", { type: "button", "class": "strong wide", "data-key": "again", onclick: start }, "Try again")]);
  }

  function noYesYet() {
    stopped = true;
    kept("ticket", "");
    if (hello) {
      strip = {};
      return draw();
    }
    alone("This phone needs a yes", ["It has a new place on the network, and nobody has said yes to it. Ask whoever let you in to open Guests on their screen, then try again."], el("button", { type: "button", "class": "strong", onclick: start }, "Try again"));
  }

  function nothing() {
    return live && day && !cleared && hello.allergies === undefined && !hello.call && !hello.emergency && !(hello.bedtimes || []).length && !(hello.food || []).length && !(hello.children || []).length && !hello.wifi && day.meals === undefined && day.today === undefined && day.week === undefined
      && !(live.lights || []).length && !(live.music || []).length && !(live.heating || []).length;
  }

  // Not while a slider is under somebody's thumb
  function drawSoon() {
    var left = holding + LET_GO - Date.now();
    if (left > 0) setTimeout(drawSoon, left);
    else draw();
  }

  // --- the ways in and out -----------------------------------------------------

  function forget() {
    hello = day = live = null;
    dial = {};
    asked = {};
    lostAt = 0;
    cleared = false;
    strip = null;
  }

  function askForCode(title, words) {
    stopped = true;
    forget();
    var box = el("input", { id: "code", type: "text", autocomplete: "off", autocapitalize: "characters", spellcheck: "false", maxlength: "12", placeholder: "K7QM-4XPT", "data-key": "code" });
    alone(title, [words], el("form", { onsubmit: function (event_) {
      event_.preventDefault();
      if (!box.value.replace(/[\s-]/g, "")) return box.focus();
      code = box.value;
      start();
    } }, [el("label", { "for": "code" }, "The code"), box, el("button", { type: "submit", "class": "strong wide" }, "Let me in")]));
  }

  function finished() {
    var ask_ = hello && hello.ask;
    stopped = true;
    kept("key", "");
    kept("ticket", "");
    forget();
    if (socket) socket.onclose = null, socket.close();
    socket = null;
    open = false;
    alone("Thanks for coming", ["Your page has finished, and what was on it has gone from this phone.", "If you still need it, ask " + (ask_ || "whoever let you in") + " for another code."]);
    page.focus();
  }

  function waiting(number, again) {
    if (again && hello) {
      strip = { number: number };
      return draw();
    }
    forget();
    alone(again ? "Just checking it’s you" : "Waiting for a grown\u2011up", [again ? "This phone has a new place on the network, so a grown-up needs to say yes again." : "Somebody in the house needs to say yes. They’ll see this number too:"], [
      el("p", { "class": "digits", "aria-label": number.split("").join(" ") }, number.slice(0, 2) + " " + number.slice(2)),
      el("p", { "class": "quiet" }, "Check it’s the same on theirs. Keep this page open."),
    ]);
  }

  function start() {
    stopped = false;
    pause = 1000;
    connect();
  }

  function connect() {
    clearTimeout(retry);
    var first = {}, mine;
    if (code) first.code = code;
    else {
      if (kept("ticket")) first.ticket = kept("ticket");
      if (kept("key")) first.key = kept("key");
    }
    if (!first.code && !first.ticket && !first.key) return askForCode("Hello", "Type the code you’ve been given, or point your camera at the square on their screen.");
    try {
      mine = socket = new WebSocket((location.protocol === "https:" ? "wss://" : "ws://") + location.host + "/socket");
    } catch (error) {
      return lost();
    }
    mine.onopen = function () { mine.send(JSON.stringify(first)); };
    mine.onmessage = function (message) { if (mine === socket) heard(JSON.parse(message.data)); };
    mine.onclose = function (event_) { if (mine === socket) closed(event_.code, first); };
  }

  function heard(message) {
    if (message.type === "ticket") {
      code = ""; // it's used now
      kept("ticket", message.ticket);
    } else if (message.type === "waiting") {
      waiting(message.number, message.again);
    } else if (message.type === "yes") {
      if (message.key) kept("key", message.key);
      kept("ticket", "");
      pause = 100;
    } else if (message.type === "hello") {
      kept("ticket", "");
      hello = message;
      inAnEmergency = message.emergency || null;
      ahead = new Date(message.now).getTime() - Date.now();
      open = true;
      lostAt = 0;
      cleared = false;
      strip = null;
      if (afterCode) say("That code didn’t work, but you were let in before.");
      afterCode = false;
      pause = 1000;
    } else if (message.type === "live") {
      live = message;
      if (day) drawSoon();
    } else if (message.type === "day") {
      day = message;
      if (live) drawSoon();
    } else if (message.type === "done") {
      var then = asked[message.n];
      delete asked[message.n];
      if (then) then(message.done);
      if (!message.done) say("That didn’t work. Please try again.");
    }
  }

  function closed(why, first) {
    open = false;
    socket = null;
    asked = {};
    dial = {};
    if (hello && !lostAt) lostAt = Date.now();
    if (why === NOT_KNOWN && afterCode) kept("key", ""); // from a visit that's over, so it's a new code they need
    else if (why === ENDED || (why === NOT_KNOWN && first.key)) return finished();
    if (why === BAD_CODE && !first.code && first.key) return noYesYet();
    if (why === NOT_KNOWN || why === BAD_CODE) {
      var hadCode = Boolean(code);
      code = "";
      kept("ticket", "");
      if (hadCode && kept("key")) { // an old square, pointed at again by somebody who's already in
        afterCode = true;
        return start();
      }
      afterCode = false;
      return askForCode("That code didn’t work", "It may have been used already, or have run out. Ask for a new one.");
    }
    if (why === REFUSED) {
      code = "";
      kept("ticket", "");
      if (!kept("key")) return askForCode("Not this time", "A grown-up said no. If that was a mistake, ask them for another code.");
      return noYesYet();
    }
    if (why === OFF) {
      stopped = true;
      forget();
      return alone("Closed for now", ["Guests’ pages have been switched off, and what was on this one has gone. Ask whoever let you in."], el("button", { type: "button", "class": "strong", onclick: start }, "Try again"));
    }
    if (why === FULL) {
      stopped = true;
      forget();
      return alone("Open somewhere else", ["This page is already open in a few places on this phone. Close one, then try again."], el("button", { type: "button", "class": "strong", onclick: start }, "Try again"));
    }
    lost();
  }

  function lost() {
    if (stopped) return;
    strip = null;
    if (hello) {
      if (!lostAt) lostAt = Date.now();
      draw();
    } else if (!page.querySelector(".digits")) away();
    clearTimeout(retry);
    retry = setTimeout(function () { if (!stopped) connect(); }, pause); // it may have ended meanwhile
    pause = Math.min(pause * 2, 15000);
  }

  function away() {
    alone("Can’t reach the house", ["This page only works on the home’s Wi-Fi. Check you’re connected to it. It keeps trying by itself."]);
  }

  function ask(what, then) {
    if (!open || !socket) return say("Can’t reach the house just now.");
    what.n = next++;
    asked[what.n] = then;
    socket.send(JSON.stringify(what));
  }

  // Goes by the clock, so it's right when a phone wakes up hours later
  function look() {
    if (!hello) return;
    if (Date.now() + ahead >= new Date(hello.until).getTime()) return finished();
    if (lostAt && !cleared && Date.now() - lostAt > CLEAR_AFTER) {
      cleared = true;
      draw();
    }
    if (lostAt && Date.now() - lostAt > KEEP_FOR) {
      forget();
      if (stopped) noYesYet();
      else away();
    }
  }

  setInterval(look, 5000);
  document.addEventListener("visibilitychange", function () {
    if (document.visibilityState !== "visible") return;
    look();
    if (!stopped && !socket) { pause = 1000; connect(); }
  });

  try {
    code = decodeURIComponent(location.hash.slice(1));
  } catch (error) { /* it wasn't one of ours */ }
  if (code && window.history.replaceState) history.replaceState(null, "", location.pathname); // so it isn't left in the address bar
  start();
}());
