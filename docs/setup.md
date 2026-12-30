# The guide

How each part works, how to set it up, and what it can't do. The README has how to install it.

## The place rule

Where a request came from decides what it may do, never whose voice it is. Home Assistant
works out what the words mean. `routing.py` then looks at that, drops everything that isn't
on the allow-list in `controls.py`, and gives anything else one fixed answer with no model
call. A new kind of request is refused until somebody adds it.

## What the guard cannot see

The guard judges a request only when Home Assistant hands it to this agent. Two
things in a voice pipeline run first, checked against 2026.12.2:

- **Prefer handling commands locally.** With this on, Home Assistant carries out
  a command it recognises, locks included, and never calls this agent. Inglenook won't
  answer while it's on for a voice assistant that uses it, except in an emergency, and
  puts a one-tap fix in Home Assistant's repairs list. It can't stop Home Assistant
  acting, so make the fix.
- **Sentence triggers.** An automation that starts from a spoken sentence always
  runs before the agent. The repairs list names them, as a warning. If one is switched on
  and could work a lock, an alarm, a valve, a door or a garage, by itself or through a
  script or scene, Inglenook answers only emergencies until that's changed. Blinds and shutters are fine.

`guard_check.py` does both. It also tests the guard each time Inglenook starts, because the
guard leans on parts of Home Assistant that an update can change. It asks for the time with
everything filtered out, then reads what Home Assistant would do with "unlock the front
door" and the like, for up to 12 of the home's own devices and some invented ones, and
carries none of it out. If any would get past the guard, or the test can't be finished, it
answers only emergencies and says which in the repairs list. It tests itself again half a
minute after what a room can see has changed.

## Is every speaker using it?

A speaker with another voice assistant has none of these rules, and sounds much the same.
`wiring.py` puts any in the repairs list, along with a voice or speech recognition that
isn't at home, and says so if nothing is using Inglenook at all.

## What it says, and when it listens

- Anything spoken that would wake another assistant is changed first, whoever wrote it: a
  calendar title, a list, or an answer from the internet. "Alexa" becomes "that other
  assistant".
- It listens on only after a question of its own, never because an answer from outside
  ended with one, and 3 times in a row at most.
- It takes in 500 letters at once. A call for help is still heard in anything longer.
- It works in English only, and tells Home Assistant so.

## Names shared by two devices

If a light and a lock answer to the same name, or one has the other's name as an
alias, a room is refused both. Home Assistant picks between them by area after
the guard has run, so the guard can't tell which it will be. Rename one of them.

## Asking first

A general question isn't sent until someone says yes. `permission.py` does this with
plain code, since asking a model whether a question is private would send it.

- A yes covers one question, from the same speaker (or typed chat), within a minute.
  Anything unclear gets "was that a yes or a no?".
- After a second yes to one kind of thing, such as recipes, it offers to stop asking.
  "Yes, always" and "no, never" do it at once. It never decides by itself.
- What it learns is kept in the settings, under AI and privacy, where it can be changed. Learning doesn't
  restart the integration.
- Anything that names someone, sounds personal, or is about health or money is asked
  about every time. A room can't change that, because a guest could be speaking.
- In a talk, "next step" doesn't need another yes. A new subject does. Something said but
  not asked, such as "he's here", isn't sent, and nor is a bare "no".
- `names.py` hides the name of everyone at home, children too. They're asked for at
  set-up. A question with a name in it is always asked about.

The kinds are lists of English words, so they can be wrong. If none fits, it asks.
The options can also make it ask every time, or not at all.

## Speaking to a child

The options list the children's rooms, younger and older. There, every reply is
worded for a child. `manner.py` holds a child's version of each fixed line, and a test
fails if one is missing. Home Assistant's own replies get a friendlier start. The
model is told the age, and to suggest only what suits it: gentle age ratings, clean
songs, and which cooking steps need a grown-up. That part is an instruction to a
model, so it can go wrong. The rest of this section is enforced in code.

- It goes by the room, and in any other room by the voice, if there's a sensor for it
  (below). When neither says so, the words suit anyone.
- A child's yes doesn't send anything. Only the kinds of thing listed under "Look
  these up without asking" are looked up, and nothing can be added from their room.
- Anything personal, or about health or money, is never sent from there. It says to
  tell a grown-up.
- Playing music by name is off there until it's switched on, because most songs don't say
  if they're explicit. Home Assistant would play the first match of any kind, so
  `music.py` plays only what the player calls music. The radio has a box of its own.
- A child never starts a film, because a player doesn't say its age rating. On a TV they
  can open only the apps a grown-up picked in the settings. What an app then shows is up
  to its own child profile.
- The refusal there is "That's one to ask a grown-up", since a child may have no phone.
  It's still the same every time, so it gives nothing away.

### Hearing a child in any room

`hearing.py` reads a sensor. It doesn't listen, and this repo has no voice recognition
in it. Another service on the home's own machine has to provide a sensor that:

- belongs to the same device as the speaker
- has a new state for each request, before Home Assistant passes on the words
- says a name, or `child` or `adult`, and `unknown` when it can't tell

Voxprint's speaker sensor is built that way, going by its code in December 2026. It
hasn't been tried with this.

- A voice can only make replies gentler. A grown-up's voice opens nothing, and a
  child's room stays a child's whoever speaks.
- Very short words can't be told apart, so after a child is heard, the next 2 minutes
  at that speaker count as theirs, until a grown-up is heard.
- A child's yes doesn't answer a question put to a grown-up, if the voice is heard. A
  bare "yes" may be too short for that.
- When it changes between a child and anyone else, the conversation starts again, so
  neither hears about the other's.
- What was heard isn't stored, logged or sent. The voice service keeps voiceprints, so
  everyone enrolled should agree, a parent for a child, and guests should be told.

## Safety

`safety.py` runs before everything else, even the check for a local voice.

| What was said | What it says | Phones alerted |
| --- | --- | --- |
| "He's not breathing" | Call the emergency number | Yes, if switched on |
| "What are the signs of a heart attack" | Call that number if it ever happens | No |
| "There's a fire", "the smoke alarm is going off" | Get out, stay out, and call the emergency number | Yes, if switched on |
| "I can smell gas", "the carbon monoxide alarm is going off" | Get outside, touch no switches, and call the gas line | Yes, if switched on |
| "Someone's breaking in" | Call the emergency number, and how to do it without talking | Yes, with no sound, in case somebody is hiding |
| "My hand won't stop bleeding" | Press on it, and when to call | Yes, if switched on |
| "I've cut myself" | The same, and who will listen, since it may not be an accident | Yes, if switched on |
| "I hurt myself" | The same. After a fall it only says to get help | Yes, if switched on, unless it was plainly an accident |
| "I want to die" | Who will listen, and the emergency number | Yes, if switched on, and it says so |
| "What is suicide" | Who will listen. It isn't looked up | No |
| "He hits me" | Who will help, and the emergency number | Never |

The phones, the number and the helplines belong to the home, in the settings under Safety and medical. They are
filled in for the UK only. The numbers were checked on 27 December 2026
against childline.org.uk, gov.uk and NHS pages, and the advice for fire, gas and break-ins
on 28 December 2026 against the fire services, the gas networks, the police and the Red
Cross. The gas line is for England, Wales and Scotland. Northern Ireland has its own,
0800 002 001, which has to be typed in.

- An alert gives the room and never what was said, because notifications pass through
  Apple's or Google's servers and show on a locked screen.
- It waits up to 3 seconds to learn whether an alert went, and never claims one did
  when it didn't.
- The same emergency from the same room in 2 minutes isn't sent again.
- "False alarm" within 15 minutes tells the phones, without a loud sound, that somebody
  said so and that it's still worth checking.
- A fire, gas or carbon monoxide that somebody calls out is said on every other speaker, if
  that's ticked for the detectors. Nothing else said to it is ever repeated in another room.
- "What did you say?" gets the last answer again, except after somebody says they're being
  hurt, since whoever is doing it could be the one asking.
- A room still can't send a message. Nobody can choose the words or who gets it.
- Harm can't be made to alert anyone, in the options or in code. A test checks that.
- In a child's room it uses a child's words and gives the child's helpline. Elsewhere it
  can't tell who is speaking, so the words suit anyone.
- Everyday sayings are left alone: "Dad beats me at chess", "I'm drowning in homework",
  "play Girl on Fire". Where it can't tell, it takes it seriously.
- The phrases are English and will miss some. It's no substitute for an alarm.

## Smoke, gas, leaks and the burglar alarm

Every detector that tells Home Assistant it's for smoke, carbon monoxide, gas or water, and
every burglar alarm, alerts the phones chosen under Safety. Nothing has to be set up for
each one, no AI is involved, and it works even while Inglenook has stopped answering.

- **Which ones wake people is the home's choice.** To start with, all five go through
  silent mode, and a detector that isn't working sends an ordinary notification.
- **Smoke, carbon monoxide and gas are also said on every speaker,** three times, with what
  to do, in the children's rooms and at any hour. A leak or the burglar alarm isn't.
- A phone that can't be reached is tried six times over two minutes. So is one whose alert
  Apple or Google turned away, which Home Assistant only writes in its log.
- The ones that wake people are sent again every 2 minutes, six times at most, until
  somebody taps "I've seen it".
- It's over after a minute of quiet, and the phones are told. If it starts again after that,
  they're told again. One that drops off the network while sounding isn't taken as over.
- A speaker that's turned down is turned up for the warning, then put back.
- If no phone is chosen, or one that was chosen has gone, it's under Repairs in Home
  Assistant's settings.
- Every 15 minutes it looks for a detector that's been silent for an hour, or is at 10%
  battery or less.
- **Press "Inglenook test alert"** after choosing the phones, with each one on silent. An
  iPhone has to be allowed critical alerts in its settings for Home Assistant.

**It's an extra, not the alarm.** An alert goes through Apple's or Google's servers, so it
names the room and the kind of alarm and needs the internet. If the power or the broadband
goes, only the alarm on the ceiling is left.

## General questions

A question goes to a model only when it isn't about the home. Three checks come
first, and any of them stops it:

1. Home Assistant recognised a request that a room may not make.
2. The words ask for something a room never gets ("disarm the alarm").
3. Home Assistant's looser reading finds a command, or a real device or place,
   including ones hidden from Assist.

What is sent to Anthropic is the fixed prompt in `brain.py` and the words of that
one question, with private words swapped for aliases. No room or device goes with
it. Earlier questions go only if follow-up questions are ticked.

The model is picked from a list in the settings, under AI and privacy. `MODELS` in `const.py` holds it. To
add one, check it accepts the request in `brain.py`, then name it in
`translations/en.json`. The same model answers and searches, in one call.

The daily limit is set in the same place and starts at 50. A question counts before
it is sent, even if it then fails. Nought switches this off. Only the date and the
count are stored. Set a monthly spending limit at the provider as well.

## Choosing what a room may use

The integration's options have a box for each kind of control. `controls.py` holds
the whole list. Locks, doors, alarms, cameras, sirens and plugs have no box, so
ticking everything still leaves them out. Which lights, speakers and radiators can
be used is set in Settings > Voice assistants > Expose.

A new kind of control should start unticked. Leave it out of `DEFAULT_CONTROLS`.

Scenes are picked one by one, and each does what it was made to do: lights, blinds,
heating, TVs, speakers, fans and plugs, in any room. It uses its own temperature, even one
outside the limits for asking by voice, and any room can run it, a child's too. So pick with
that in mind.

A scene can't be picked if it touches a way into the house (a lock, a garage door, a gate, or
a cover that doesn't say it's a blind), an alarm, a siren or anything that cooks. Nor can one
with a script, another scene or a helper such as a toggle in it, because there's no telling
what those set off, or one that doesn't list what it changes, such as one made in another
maker's app. It's checked when it's picked and again each time it's asked for.

**What it can't see:** a plug says only that it's a switch, so it goes by its name and by what
else it's part of. A relay on a gate that's called "Relay 3" looks like any other plug. Give
one like that its real name.

## TVs, apps and films

Off until its box is ticked. Then "open", "what can we watch", "suggest a film" and
"watch" go by what the home's own TVs report. No make, app or service is named in the
code, and a test checks that. `watch.py` reads the words and `finding.py` asks the TVs.

| If a player reports | Then |
| --- | --- |
| A list of sources, or apps to browse | Those can be opened by name |
| Search | It can be asked for a film |
| A library to browse | Its films can be found and suggested |
| None of these | It can still be paused or turned down, as before |

- A library is often a player of its own, next to the TV. Show it to Assist and put it in
  the TV's room. If it vanishes when its app is closed, the app is opened first, going by
  the app having the same name as the integration, and the film played once it's back.
- Some apps never let Home Assistant start anything. Then the app is left open, and it
  says you'll need to pick the film.
- Only films so far, not programmes.
- Most apps don't say what's inside them, so it says "I can't see inside those".
- It uses the TV in the same room. If that room has none and two others would do, it
  asks which.
- It plays the film that was asked for, or says it can't find it. If two fit, it asks,
  and "the second one" works for a minute.
- An app or input with a name such as "Doorbell", "Shop" or "Photos" is never opened from
  a room. That goes by its name, so rename an input that shows a camera.
- Reading a library stops after 8 seconds or 30 folders, so a very large one may be
  missing films. It's kept in memory for an hour and never sent to a model.
- With nothing at home to suggest, it can offer to look up a film, as with any question.

## Blinds, fans, music and talking between rooms

All of it is worked out at home with no AI. Blinds, fans and music by name are off until
their boxes are ticked.

### Blinds, curtains and fans

"Open the blinds", "close the bedroom curtains", "blinds halfway", "stop the blinds", "fan to
40 percent", "fan faster". Say it to a speaker in that room, or name the room.

- **A garage door is a "cover" to Home Assistant too,** so each one is checked every time it's
  asked for. Only one that says it's a blind, a curtain, a shade or an awning moves. A door, a
  garage, a gate, a window or a damper never does, and nor does one that doesn't say what it
  is. `covers.py` has the rule.
- **One door stops the lot.** If a group, a name or a room's blinds include something that
  isn't a blind, none of them move.
- **Shutters don't count,** because Home Assistant has one word for the slatted sort indoors
  and the steel sort on a shop. If yours are indoors, open that shutter's page in Home
  Assistant, choose the cog and show it as a blind. Then call it by its name.
- If something you know is a blind is refused, it probably doesn't say what it is. Show it as
  a blind in the same place. One that its maker calls a door stays put whatever it's shown as,
  and so does one with garage, gate or door in its name, unless the name also says blind.
- A scene may move blinds as well, by the same rules.
- **What it can't see:** it believes Home Assistant. A garage door that its integration calls a
  blind, with nothing in its name to say otherwise, would open. So take anything that isn't a
  blind off the Expose page as well.

### Music, playlists and the radio

"Play Paper Boats by The Larks", "play my cooking playlist", "play some jazz in the study",
"put the radio on", "play some music". It uses the players in that room, or the room you
name, and never one somewhere else.

| If a player has | Then |
| --- | --- |
| Search | It's asked for the song, with who it's by, then without |
| Things to browse | Its favourites, playlists and stations are looked through |
| Sources that are stations | They can be picked by name |
| None of these | It can still be paused, skipped and turned down |

- It says what it's playing, or that it couldn't find it. "Some jazz" plays whatever the
  player finds first.
- It opens 25 folders or looks for 12 seconds at most, so a very large library may miss some.
- It plays only what the player calls music, a station or a podcast. Never a film, and never
  the cameras that Home Assistant lists beside its own music.
- **Inglenook sends nothing, but a music service does.** Searching one, or playing a station,
  goes over the internet from Home Assistant or the speaker, as it does from their own apps.
- **For a child,** it needs "Let them play music by name". They're given nothing whose title
  says it's explicit, and the same goes for a child's room when a grown-up asks. Home Assistant
  has no other way for a player to say a song is explicit, so block those in the music account
  too. The radio is a box of its own, "Let them have the radio", because nobody can say what's
  on next.

**A child's own music account**

Some music services show in Home Assistant as an account, and not as a speaker. By itself an
account starts on whichever of its speakers comes first, and that may be in another room. To
give a child theirs:

1. Add the child's own account to Home Assistant, and block explicit songs in it.
2. On that account's page, set its area to the child's room, and show it to Assist.
3. Give the speaker in there the same name in the music app as in Home Assistant, or one that
   starts with the room's name, such as "Ella's bedroom speaker".
4. Tick "Let them play music by name" in the settings, under People and then Children.

Then "play my bedtime playlist" and "play some music" in that room use that account, on that
room's speaker. If the account can't see a speaker there, it doesn't play, and says so. What a
child can ask for is what the account lists in Home Assistant. For some that's only their own
playlists and favourites, with no searching for a new song. A grown-up's account isn't used in
a child's room unless you put it there.

"Next episode" and "play the next one" skip on a TV with an episode on, if the TV or the
library playing on it can. If not, it says you'll need the remote.

### From one room to another

"Ask Sam in the study if he wants tea" is said there as "A question from the Kitchen. Do you
want tea?" Then, in the study, "reply, yes please", "tell them yes" or "tell the kitchen I'm
coming". It comes with the box for announcements, and has the same limits.

- An answer goes to the room that sent the last message, for 5 minutes. Say the assistant's
  name first, as usual. It never opens a microphone in another room.
- **No sound is recorded and no words are kept,** only which room to answer, in memory. They're
  spoken in a home voice or not at all.
- **Somebody being hurt, or calling for help, is answered and not passed on.** See Safety.
- It won't tell anyone to unlock or open a door, a garage or a gate, turn off an alarm or turn
  an oven on, or say when the house is empty. A guest could be telling a child to. "Shut the
  door" and "ring Gran" are fine.
- A child's room may send messages. It can't send one to a room in its quiet time, so a child
  can't wake another, but the kitchen can still be reached. A grown-up can speak to one room by
  name at any hour, as before.
- It can't tell who's in a room. "Sam in the study" goes to the study, whoever is there.

### Trying it with nothing real

Copy `tools/pretend_home` into `custom_components`, add `pretend_home:` to
`configuration.yaml` and restart. That's an invented home with blinds, a garage door, a gate, a
shutter and a cover that doesn't say what it is, two locks, an alarm whose code is 1234, fans,
music, and a TV with a series on. Each
room has a "Say in" box: type there, and the answer shows under "Heard in". For messages between
rooms, choose "Pretend voice" as the text-to-speech of the assistant that uses Inglenook.

`tools/pretend_services` goes in the same way, with `pretend_services:`. It's a calendar of programmes on
the way, three sensors for downloads, and `pretend_services.request_film` for a script to ask, all for a
linked phone to try. `tools/pretend_photos` has a photo library to go with it.

## How private

At setup the home picks a level, and the options can go back to one. `levels.py` holds
them. A level only ticks boxes, and every box can still be changed.

| Level | What it ticks |
| --- | --- |
| Private | The home's own controls, alarms, reminders and the day ahead. Nothing goes to an AI |
| Balanced | That, announcements, listening on after its own questions, and general questions, asking first |
| Open | Every box, web search included |

Heating limits, cameras, calendars, scenes and a child's apps aren't part of a level.
They stay off until the home sets them. No level can add a lock, a door or an alarm.

## The family's own questions

"What's for dinner", "what's on Thursday", "when is Ella's swimming", "is it bin day
tomorrow", "what's on the shopping list". `family.py` answers these from the calendars and
lists that were picked, with "the day ahead" ticked. A model couldn't know the answers, so
a question that's plainly about this family is answered at home or not at all.

- It goes by names, "our" and "my", bins, and set phrases. "When is swimming" could be about
  anything, so it looks in the next 60 days of the calendar first and only then carries on
  as a general question.
- Trips are found and not told. "Where is Mum", "are we away next week" and "what's the wifi
  password" get the usual refusal and are never sent.
- `little_things.py` does the date, simple sums, a coin and a dice.
- `everyday_words.py` turns "turn on film night" and "take milk off the shopping list" into
  words Home Assistant knows, and splits "turn on the lamp and the hall light". Both halves
  are checked before either is done.

## Rooms that are one open space

Home Assistant keeps a kitchen and a family room apart even when there's no wall between
them. Pick them in the settings under Rooms, and, from any of them:

- a page, recipe or camera goes to the nearest screen: the room it was asked in, or else
  the next one in the order they were picked. "Next step" works from any of them
- the last 10 seconds of a timer fill every screen in the space
- a TV in the space is used if there's none in the room itself, for apps and films, and for
  "pause", "turn it down" and "turn off the TV". If two TVs in the rest of the space could
  be meant, Home Assistant is left to choose as before.

Lights and heating still go by the one room. A sentence about a TV and something else, such
as "turn off the TV and the lights", does too. A camera still shows only on a screen picked
for cameras. A child's room can't be added, and is ignored if it's made one later.
`spaces.py` has the rule.

## Alarms and reminders

"Wake me at 7", "set an alarm for half six every weekday", "remind me at 5 to ring the
dentist". Every level ticks it. Nothing about them is sent anywhere.

- **The room it's set in is the room it rings in.** Another room can't list or cancel it.
- **It says it back in full,** what it's for and "7 tomorrow morning", so a mis-heard one is
  caught. "Cancel that" within a minute takes it back.
- A time at the end is only taken as the time if it couldn't be part of what you said. "Book
  a table for 4" asks what time to remind you.
  With no morning or evening, "wake me" means the morning, and a reminder is for the next
  time people are up.
- **An alarm rings until someone stops it,** for 10 minutes at most: "stop", "I'm up",
  "snooze", or a touch on that room's screen. Say the assistant's name first, as usual. It
  leaves 4 seconds of quiet between rings so it can hear you, and doesn't ring over
  someone who is talking to it.
- **A reminder is said twice,** a minute apart, unless someone says "done".
- They're kept in Home Assistant's storage and its backups, so a restart doesn't lose one,
  and deleted once they've rung. One that was due while Home Assistant was off still rings
  if that was under half an hour ago. Otherwise a notification in Home Assistant says so.
  So does one that no speaker could play. If the voice isn't working, it chimes instead.
- "Turn off the alarm" is refused as the burglar alarm, unless one of these is ringing in
  that room.
- It won't say another assistant's name out loud, since that could set the other one off.
- The speaker needs Home Assistant's announcements, which its own Voice hardware has. How
  loud it is goes by the speaker. **Don't rely on it for medicine, or to catch a flight.**

The words are spoken by the voice of the assistant that uses Inglenook, whatever each
speaker is set to, so they never go through a cloud voice. No recording is kept. The alarm
sound was made for this repo.

## Announcements

"Tell everyone dinner's ready", "tell Ella it's time to go", "broadcast the taxi's here".
It's said on the home's other speakers, in the home's own voice. Balanced and Open tick it. A room
still can't send anything to a phone.

- A person is found by their room's name: "Ella" is "Ella's room". With no such room it
  says so. It never works out where anyone is.
- **The children's rooms are left alone from 7pm to 7am,** and it says which it left out.
  The hours and the rooms are in the settings, under Rooms and then Speaking up. An announcement for one
  room by name still goes there.
- "I'm leaving in 5 minutes" is said as a message from that room, or it would sound as if
  the assistant were going.
- 6 announcements in 10 minutes is the most. It won't say another assistant's name.

## Welcome home

Pick the door or motion sensors by the front door, in the settings under Rooms and then Speaking up, and someone who has
just come home is greeted on that room's speaker: "Good evening, Sam. Welcome home. It's
fish pie tonight." No sensors, no greeting.

- **A phone has to have come home and the hall has to have seen somebody,** in either order.
  A visitor isn't greeted by name, and nor is an empty hall.
- It never says who else is in or out.
- Not in quiet times, not while the burglar alarm is waiting for its code, and not twice in
  an hour. Under 10 minutes away counts as a phone losing its place.
- People need the Home Assistant app on their phone, or something else that tells Home
  Assistant they're home. Children without a phone aren't greeted.
- Dinner comes from the meal calendar, between 3 and 8pm, if the day ahead is ticked.

## The family's screen

Off until it's switched on in the settings, under Screens. Which calendars and lists it shows
is under Connections. Then Home Assistant has a page called Family screen, at `/family-screen`,
that any browser at home can open. It's a corkboard while nobody is using it, and goes back to
that after 2 minutes, unless that's changed.

A touch opens three places, along the bottom, the same ones as the app:

- **Home** has what's next at the top, then today, dinner, the first few things to do and
  tomorrow. After 5 in the evening tomorrow moves up. What's next is only what a clock says: it
  doesn't guess what matters to you.
- **Calendar** has the week, or one day of it, for everyone or for one person.
- **Family** has the people, then to do, the shopping list, meals, pinned photos, what's playing
  and the rest. Each opens on a page of its own, with one way back at the top left.

An administrator who's signed in has **Settings** there too, which opens Inglenook's settings in
Home Assistant. A wall screen never does.

Each note shows as much as there's room for, then says how many more there are. Touch a note
to open its whole list, and tick things off there. Anywhere else opens Home. A TV that
can't be touched can be asked aloud, such as "show me the shopping list".

- `board.py` reads the calendars and lists that were picked, live, and stores none of them.
  `planner.py` lays out the week and `screen/board.js` draws it.
- Anyone in the room can see it. Trips are left out by the same rule as what's read
  aloud, going by words such as "flight" and by events longer than a day. A school trip is
  shown. The words can be wrong, so don't pick a calendar kept for travel.
- Ticking something off is the only change it can make to a list, and only one that was picked.
- Words are always drawn as text, never as markup, because a stranger can write a calendar
  invitation. Tests check that, and that the page loads nothing from the internet.
- Each event shows the name of its calendar, so name calendars after people. A meal plan is
  any calendar with a meal as the title of each event.

### Asking for a page or a camera

Touch the screen, choose Family and then "This screen", and pick its room. That's kept in that browser only.
Then the speaker in the same room can turn it: "show me the meal plan", "show me what's on
the fridge", "go back to the corkboard". `pages.py` has the words, and only the whole
sentence counts.

- If no screen is open in the room, it says so. It counts the ones that are connected.
- A child may turn the page, since anyone in the room can do that by touch.
- A camera shows there too, by the rules under "Cameras on a screen". The room has to be
  picked in the settings as well. The camera is only ever opened by asking in the room, and
  can be closed by voice or by touch.
- If the picture doesn't arrive, the screen says to go and check. It can't tell if a
  picture that did arrive has frozen.

### Pinned photos

Off until its box is switched on. Then anyone signed in to Home Assistant can pin a flyer,
a school letter or a drawing from Family and then Pinned, on a phone or on the screen. The
corkboard shows one at a time, large, soonest first, and they take turns.

- `pins.py` keeps them in `inglenook_pins` in Home Assistant's configuration folder, 30 at
  most. That folder is part of Home Assistant's backups, so a backup can hold a photo that
  has since come down.
- Each is shrunk and drawn again from its pixels. That drops where and when it was taken,
  and refuses a file that only claims to be a photo.
- One with a date comes down the day after and is deleted. One without stays until someone
  takes it down. Removing Inglenook deletes them all.
- Only someone signed in can fetch one, and none is ever sent to a model. The date is
  typed in, because nothing here reads the flyer.
- A pin isn't checked for trips, because someone chose to put it there.

### What's playing

Off until its box is switched on, and it needs music and TVs ticked as something a room may
do. Then a record player shows on the corkboard while music is on, with the album's cover on
the record. A film gets a cinema ticket. Touch it, or say "show me what's playing", for the
buttons: pause, skip, volume, back and forward in a film, and other rooms to play it in.

- The sound comes from the home's own speakers and TVs. The screen is only the remote, and
  it doesn't start anything new. Ask for that aloud.
- `playing.py` shows only players that are shown to Assist, in the screen's own room or one
  that shares its space. So give each one a room in Home Assistant. A phone or browser
  signed in to Home Assistant, with no room picked, shows them all.
- A child's screen keeps to its own room. Nothing can be added to a child's room from
  another screen.
- Each player gets only the buttons Home Assistant says it can do. Another room is offered
  only if both speakers can be grouped and come from the same integration. If you take out
  the speaker that started it, some makes stop the rest too.
- Home Assistant fetches the covers, often from the music service, as it does for its own
  pages. Titles and covers are never sent to an AI, and none are kept.
- To try it with no speaker, copy `tools/pretend_players` into `custom_components`, add
  `pretend_players:` to `configuration.yaml` and restart. That's two speakers and a TV that
  make no sound, with invented songs and a film.
- Something paused for half an hour is taken down. So is anything with no title, and
  Inglenook's own announcements never show.

### Timers

Every timer running at home shows on the corkboard and across the top of the pages, and
counts down. Each can be paused, given another minute or cancelled by touch. "Show me the
timers" opens them.

- `timers.py` reads Home Assistant's own spoken timers, so nothing changes about how a
  speaker keeps or rings them. A delayed command, such as "turn the lamp off in 5 minutes",
  isn't shown.
- The last 10 seconds fill the screen in that room, then it says it's done. With a camera
  up, or somebody typing, that stays in a strip at the bottom.
- One can be started by touch too. It goes in a list that Home Assistant's own words work
  on, so "cancel the pasta timer" does. It's kept in memory: a change of settings doesn't
  lose it, but a restart of Home Assistant does, the same as a spoken one.
- The screen where it was started rings for it. A browser won't let a page make a sound
  until it's been touched, so if that page is reloaded, it shows "Pasta is done" silently.
  Don't rely on it for anything that matters.
- `timer_words.py` rewords "set a pasta timer for 5 minutes", which Home Assistant doesn't
  know.

### Recipes

"Show me a recipe for fish pie", in a room with a screen open, puts it on that screen with
the ingredients to tick and the steps to turn. "Next step", "say that again", "step 3" and
"read me the ingredients" are answered from it at home, and nothing more is sent.

- It's looked up like any other question: private words hidden, the same daily limit, and
  it asks first unless recipes are allowed. A child needs a grown-up to have allowed them.
- `recipes.py` asks the model for one layout and reads it with plain code. If it can't be
  read, the reply is spoken. If the reply was cut short, it isn't used.
- It's written by a model, so times and temperatures can be wrong, and it can't know about
  allergies. The screen says so every time.
- It's kept in memory for 3 hours, or until someone says "close the recipe". Left alone,
  the screen goes back to the recipe and not to the corkboard.
- With no screen open in that room, a recipe is read out as before.

### A picture for the season

When nobody's using it, the family's screen rests as a corkboard. In the settings, under
Screens, it can rest under a picture instead: winter, spring, summer or autumn, with
the next seven days beneath it, then chores, shopping and a pinned photo.

- **The week's big day changes it.** Christmas and Easter have a scene of their own. A
  birthday puts bunting, balloons and a cake on whatever season it is, and comes first if
  there's more than one thing on.
- Special days are coloured and named, here and on the framed board: birthdays, Christmas, Easter, New Year, Halloween, and
  Bonfire Night in the UK. Pick which ones your home marks.
- **A birthday is an all-day event** called something like "Pip's birthday", in a calendar
  that's already on the screen. Only the name goes in the title, never an age. A party or an
  appointment doesn't count, and one that says "surprise", "secret" or "present" gives
  nothing away.
- Easter and the rest are worked out here from the date, so nothing is looked up. Easter is
  the Western date. The seasons turn round if your home is south of the equator.
- Other festivals and days, such as Eid, Diwali, Hanukkah, Lunar New Year or Mother's Day, are
  coloured and named when they're in a calendar on the screen as an all-day event. Their
  dates go by the moon or by the country, so they aren't guessed at. They have no scene of
  their own.
- A picture of the week for a TV, below, follows the same choice.

The scenes were made for Inglenook, in Blender, by `tools/seasons`.

**Weather on each day.** Pick a weather service from your home in the same settings, and each
day has a small picture and how warm it'll get, on every version of the screen and the TV's
picture. The place is the one your weather service is already set to. A day it has no forecast
for is left plain, and with nothing picked there's no weather.

### A framed board, and who's home

The third way it can rest: a wooden frame with a labelled box for everything. This week,
shopping, meals with a colour for each day, coming up, chores as sticky notes under "don't
forget", two pinned photos, and what's playing. A box appears only if there's something for
it. A birthday or Christmas goes on the sign.

- **Coming up** is the next five things in the five weeks after this one. What comes round
  every week is left out, and so are trips.
- **A hook for each person** can go underneath. A bag on the hook means they're home. An empty
  one says "Out", or the name of a place you've set up in Home Assistant, such as School.
  If their own calendar has something on at that moment, it says what, and until about when.
- **Where someone is comes from Home Assistant's People,** so each needs a phone or something
  else there that says when they're home. The calendar only adds the reason, because it's a
  plan. If a phone hasn't been heard from in a day, it says "Not sure".

Who's home is private, so:

- It's off until you pick people for it in the settings, under Screens.
- **Anyone with their own Home Assistant sign-in also has to say yes for themselves:** on their
  own phone, open Family screen, touch it, choose Family, then "This screen". Nobody can say it for them, an
  administrator included, and they can change their mind there. A child with no sign-in is
  shown because you picked them.
- **There are no hooks at all unless one of those grown-ups is home.** So the screen never
  shows that the house is empty, or that children are in by themselves.
- Only the word goes to the screen. No map, no address, and nothing about where anyone was
  before. It isn't sent to an AI, and a room speaker won't answer it.
- The picture for a TV never has the hooks, because a picture stays up after somebody has
  gone out.
- Anyone who can see the screen can read them. Think about who that is, and about what your
  places are called.

The wood and the hooks were made for Inglenook, in Blender, by `tools/framed_board`. The bags
and flowers are from Microsoft's Fluent Emoji (MIT).

### A picture of the week, for a TV on the wall

Off until its box is switched on. Then Home Assistant has a picture called
`image.inglenook_week`: the board at rest as a still, 3840 x 2160, with the next seven days,
dinners, chores, shopping and the soonest pinned photos.

- `picture.py` draws it here, by the same rules as the family's screen. Nothing is sent to
  a model, and nothing is saved.
- It changes only when something on it does, and waits 30 seconds first. If a calendar or
  list can't be read, the last picture stays.
- It has no timers or recipes, because whatever shows it can't be touched and may be slow
  to change.
- Letters the handwriting font doesn't have, such as emoji, are left out.

**Sending it to a TV.** TVs and digital frames each take a picture in their own way, so you
choose the action that does it, in the settings under Screens and then A picture on the TV.

- Pick the TV too. A new picture then waits until that TV is on and showing art, so it
  isn't sent over a film, and doesn't wake a TV that's asleep.
- It's sent only when something on it has changed, and at most every 10 minutes. One that
  fails is tried again, and after a day Home Assistant's repairs list says so.
- The action is given `picture`, the file. Keep the TV's answer in a variable called `sent`
  and next time it comes back as `before`, so the old picture can be deleted.
- The file is kept in Home Assistant's media folder, which needs a sign-in. **Don't copy it
  to the `www` folder**, which anyone on the network can open.

For a Samsung Frame with the community integration `TheFab21/ha-samsungtv-smart` (read on
28 December 2026, not tried on a TV):

    - action: samsungtv_smart.art_upload
      target:
        entity_id: media_player.my_tv
      data:
        file_path: "{{ picture }}"
        matte_id: none
        show: true
      response_variable: sent
    - if:
        - condition: template
          value_template: "{{ before is not none }}"
      then:
        - action: samsungtv_smart.art_delete
          target:
            entity_id: media_player.my_tv
          data:
            content_id: "{{ before['media_player.my_tv'].content_id }}"

The picture fills the screen, since the TV is the frame. To have one of the TV's own borders
round it, put that border's name in place of `none`.

Try the first action by hand in Home Assistant's developer tools before relying on it. A
picture sent to a TV is a copy, and stays there until it's deleted from the TV.

### Stickers for chores

A grown-up says a chore is done, on their phone or tablet, and the child picks a sticker for
it. Enough stickers earn a present you chose beforehand.

In Settings, Devices and services, Inglenook, choose "Add a child's stickers" and give a
first name. The family screen then has "Stars and stickers" under Family, for anyone signed in to Home
Assistant. **A wall screen never has the page**, so nobody can tick their own chores there.

- **Chores:** up to six a day. "Swap chores" has 47 to pick from, in three lists: about 2
  to 4, 5 to 7 and 8 to 11. Each has its own picture, so a child needn't read. The ages are
  only a guide: every list is there for every child, and nobody is asked how old they are.
  You can add your own, and the ones they've had before are kept to swap back in.
- **A new chart:** choose an age, then "Start with six for this age", and change any of them
  before you save. Nothing changes a chart by itself as a child grows.
- **The week:** chores go down the side and Monday to Sunday across. Each space has the
  chore's picture faded in it until a sticker covers it. If nobody had a phone to hand, a
  sticker can go on a day earlier that week. On Monday the chart is clean again.
- **Presents:** give each a name, how many stickers it takes (3 to 30) and a photo of the
  real thing if you like. Line up as many as six. A ring of beads round it fills up, one for
  each sticker. When it's earned the frame celebrates, and once you say they've had it, the
  next takes its place. Extra stickers count towards it.
- **Stickers and themes:** 170 stickers and three themes, all kept against the child. What
  they pick most comes first.
- **Every time, or once a day:** a chore earns one sticker a day unless you choose "One every
  time", up to eight a day. "Big toilet" starts that way, as something to encourage. The chart
  shows the newest, with how many there have been that day.
- "Take it back" undoes the newest. The stickers count towards the present however long it takes.
- A day that's gone without a sticker is left plain, and nothing says a chore wasn't done.
  Children are never shown side by side.
- It's all kept on this machine. Nothing here is sent to an AI. A photo is shrunk, and where
  and when it was taken is removed. Taking the child away deletes everything.

**A frame in their room.** On that page an administrator chooses "Make its address",
shown once.

- **A tablet, or a photo frame with a browser:** open the address on it. It fills the screen
  in full colour, with three buttons for the lamps. It's written for browsers as old as 2015,
  but has only been tried in a new one.
- **At night** a lit screen goes black between the times in that child's settings, and its
  lamp buttons stay faintly lit. A touch shows the picture for a minute.
- **Colour e-paper:** the address followed by `/picture.png` is 800 x 480 in the six inks such
  a screen has. `/picture.jpg` is 1600 x 1000 in full colour, for anything else.
- The address gives that child's picture and works the lamps you picked. It can do nothing
  else, and only works on the home network. It never signs in to Home Assistant.
- The lamps have to be in that child's room. One that's moved out stops working from there.
- Only a fingerprint of the address is stored. Making a new one stops the old one.
- It isn't encrypted unless Home Assistant uses https. The picture has a first name and
  chores on it, so keep guests on their own network.
- A cheap photo frame often has its maker's app on it, which may talk to their server. Keep
  one of those off the internet.

`docs/childs-frame/childs-frame.yaml` sets up a Seeed reTerminal E1002 with ESPHome. It asks
every 15 seconds whether anything has changed, and fetches the picture only when it has. The
paper then takes about half a minute to change. **It passes ESPHome's own check, and hasn't
been tried on a real one.**

- The three buttons along the top are dimmer, brighter, and on or off. The picture shows
  which is which, and leaves that out if no lamps are picked.
- Leave it plugged in. On battery it would have to sleep, and a lamp would be slow to answer.
- The first time, it has to be set up over a USB cable.

The stickers are from Microsoft's Fluent Emoji (MIT) and the font is Fredoka (SIL Open Font
License). Their licences are in the `frame` folder. `tools/childs_frame` makes the pictures.

### On a wall

**Don't leave a tablet signed in to Home Assistant where a visitor can reach it.** Any Home
Assistant user can control every device, locks included, administrator or not.

Give it a link of its own. Sign in on the tablet as an administrator, open Family screen,
touch it, choose Family and then "This screen", pick its room, then "Use a link on this screen". That signs
Home Assistant out in that browser and opens the board by itself. "Make a link for another
screen" gives one to open somewhere else, shown once.

- It reads the board, ticks lists, runs timers, turns recipes, and shows a camera when
  somebody asks for one that's allowed in that room. `links.py` lists those, and refuses
  every other command. A test tries them all.
- It can't pin a photo or take one down, change its room, or open Home Assistant.
- It works on the home network only, and not through a private network such as Tailscale.
- Anyone who copies the link can open that board while they're on the home network, so treat
  it like a spare key to the calendar. "Take back" closes the screen at once.
- A camera comes over the link itself, two or three pictures a second. The screen never gets
  Home Assistant's own key to the camera, which would work from anywhere.
- Each link opens on 3 screens at most. Deleting its room takes it back.
- If home can't be reached it says so, keeps what it had, and carries on by itself when it
  can. It does nothing in the meantime, so a tap is never carried out hours later.
- After an update it loads the new version by itself.
- Only a fingerprint of each link is stored. Removing Inglenook forgets them all.
- It isn't encrypted unless Home Assistant uses https, so anyone on the same network could
  read it. Keep guests on their own network, or use https.
- A tablet still has other apps. Use its own setting to hold it to one page, such as Guided
  Access on an iPad.

Keeping the screen awake is up to the tablet: a browser allows a page to do it only over
https.

It needs Safari 16, Chrome 105, Firefox 110 or anything newer. An iPad that stops at iOS 15
is too old, and the page says so.

Smoke, gas, carbon monoxide and leaks fill every screen until somebody touches OK, then stay
along the top until it's over. The burglar alarm doesn't.

The fonts in `screen/fonts` are Patrick Hand (SIL Open Font License) and Permanent Marker
(Apache License 2.0). Their licences are beside them.

### Guests

A babysitter, a grandparent or a visiting friend can have a page on their own phone while
they're in the house, with no app and no sign-in. It's off until you turn it on under Guests
in Inglenook's settings, and it needs the family's screen on, because that's where you let
somebody in.

**Letting somebody in**

1. On the family screen, signed in, choose Family, then Guests, then "Let a guest in". Say who it is, what
   kind of guest, and until when: tonight, tomorrow night, a week, or a date up to 31 days
   away. Each runs to 4 in the morning after that day.
2. They join the home's Wi-Fi and point their camera at the square, or type the address and
   the code. A code works once, for ten minutes.
3. Both screens show the same four figures. If they match, say yes. If they don't, say no:
   somebody else may have used the code.

Only then does their phone get a key. Being on the Wi-Fi isn't enough, and nor is the code.
Administrators can let guests in, and so can anybody you pick in the settings. "End it" on the
same page closes an open page at once and deletes everything kept about that guest. So does
reaching the end time.

**What each kind of guest has**

| | To begin with | You can add |
| --- | --- | --- |
| Babysitter | Today, tonight's meal, meal and snack times, bedtimes and routines, likes and dislikes, who to call, allergies, lights, music | Heating, the Wi-Fi, the rest of the week |
| Grandparents and regulars | The same | Heating, the Wi-Fi, the rest of the week |
| Visiting friend | The Wi-Fi, if you've typed it, and lights and music in the shared rooms you pick | Heating |

- **Today and tonight's meal** come from the calendars you pick, and the meals on the family
  screen. Trips are left out, and so is anything that sounds as if the house will be empty, or
  like a surprise or a secret. **It goes by the words, and it will miss some.** "House empty
  until 9" and "Weekend in Paris" are left out. "Paris" by itself isn't. Don't pick a calendar
  that holds anything a guest shouldn't read. It also leaves out a few harmless things, so an
  empty list says "Nothing to show".
- **An emergency number** is always on a babysitter's or a grandparent's page, whatever you
  tick. It's the one under Safety and medical, which is only filled in for the UK. Anywhere
  else, type yours there first, as one plain number.
- **Who to call** adds the names and numbers you typed. Touching one calls it, if it's one
  plain number. "020 7946 0000 ext 12" is shown and can't be touched, since it would dial
  something else.
- **Allergies** are shown exactly as you typed them, never shortened and never sent to an AI.
  They're only as right as the last time you checked them. Left blank, the page says that nothing
  has been written and who to ask. A visiting friend can't be given them.
- **About each child:** their bedtime routine, and what they like and don't, as you typed it. A box
  left blank isn't mentioned. Allergies have their own box, so they're always at the top.
- **Meal and snack times** are typed too, with a note such as how to cut the grapes. Tonight's meal
  still comes from the calendar.
- **Lights and music** are the lights and speakers shown to Assist, in the rooms you pick. TVs are
  left out. A group is left out if anything it says is in it is in another room. Speakers
  playing together are paused together, wherever they are. **The volume stops at 70%.** Friends
  have their own list of shared rooms, which can't include a child's. It starts empty, so they
  can't work anything until you pick some.
- **Heating** goes between the limits you set for a room, on the thermostats you pick, and goes
  back after an hour unless you change that. A friend has only the ones in their shared rooms.
  It still goes back if Home Assistant restarts, if the guest has left, or if you turn guests
  off. If a thermostat doesn't do as it's told, it's asked again for about a day, and then
  Repairs says so. If anybody else changes it first, theirs is kept. The exception is a mode or
  a preset changed on the thermostat itself in the first minute, which looks like the
  thermostat's own doing. With several presses close together, setting it by hand to one of
  those same temperatures looks like a press that was heard late. One that's off stays off.
  Nobody can change a schedule from here: the page says who to ask.
- **Never:** locks, doors, alarms, cameras, switches, who's home, chores, stickers, photos or
  shopping. `guest_rules.py` lists the few things the page can ask for, and home refuses the rest.

The list shows when each guest's page was last open. Nothing else about what they did is kept
by Inglenook, though Home Assistant's own history still shows that a light went on. There's
nothing here for people who come to work on the house.

**Only at home**

- The page has a port of its own, 8140 unless you change it. Nothing of Home Assistant's is on
  it, its sign-in page included. If you have a guest Wi-Fi network, allow it to reach this
  machine on that port and no other. If your router keeps guests from everything at home, the
  page can't open until you do.
- It answers only addresses on a home network. The family's private network, such as Tailscale,
  doesn't count. Nor does anything from this machine's own addresses, or with a header that says
  a proxy passed it on.
- It answers only to this machine's number, or the address typed in the settings.
- **Never forward the port from the internet, or point a tunnel at it.** A tunnel or a proxy
  that runs somewhere else at home, or in a container, and adds no header looks just like a
  phone. So does a private network's subnet router. Everybody who comes through one would count
  as being at home, though they'd still need a code and your yes.
- **In a container without the machine's own network,** every visitor seems to have the same
  address. It can't tell who's at home, five wrong codes from anybody stop everybody's for ten
  minutes, and the limits on connections are shared. Give the container host networking.
  Otherwise type the machine's address in the settings, or no page opens.
- It uses IPv4 only.

**What isn't protected**

- **It isn't encrypted unless you give it a certificate.** Somebody else on the same Wi-Fi, with
  the right tools, could read what the page shows: names, numbers, bedtimes and routines, allergies, the
  Wi-Fi password. They could also change what a guest sees, or act as that guest. To limit that,
  a key only works from the address it was given to. From another, a grown-up has to say yes
  again. It makes a copied key less use, and doesn't stop somebody who can take over the address
  too.
- For a certificate, phones have to trust it already, so it has to be for a name you own that
  leads to this machine at home. Addresses that don't count as home are turned away before the
  certificate is shown. Give both file paths and that name in the settings. If they can't be
  read the page stays shut, and it says so under Repairs. Reload Inglenook after a certificate
  is renewed.
- A guest can photograph their screen, or hand their phone to somebody.
- **If the home can't be reached,** after a power cut say, who to call and what you typed about
  the children stay on an open page, marked as maybe out of date. The rest goes after ten minutes. **They
  stay for a day at most,** or until the guest's time is up if that's sooner. So a guest who
  takes their phone home with the page open can still read them until then, and taking somebody
  off can only reach a phone that's on the Wi-Fi. After that only the emergency number is left.
  Loading the page again needs the home.
- **Anybody at a screen that's signed in as an administrator can let a guest in,** or as anybody
  you've picked. On a wall, use a link of its own (below), which can't.
- A router can give a phone a new address, and some phones ask for one. Then it needs another
  yes. Who to call and what you typed about the children stay up while it waits.
- What you type is kept with Inglenook's settings, as it is, on this machine and in its backups.
  Anyone who runs your Home Assistant can read it.

If something else is using the port, the page doesn't open, Repairs says so, and the rest
carries on. It's written for a phone from about 2017, and has only been tried in a new Chrome.

## Cameras on a screen

None until the home picks the cameras and the screens. Then "show me the baby monitor"
puts it on a screen in the same room as the speaker, for 10 minutes unless that's
changed. "Close the camera" ends it sooner.

- **A TV or screen** has to accept a video stream from Home Assistant's `camera.play_stream`.
- **The family's screen** shows it by itself, once it knows which room it's in.
- **A dashboard of your own** uses a sensor. Each room picked gets one,
  `sensor.inglenook_kitchen_screen` for the kitchen, with the camera to show or `none`.
  Add this card for each camera:

      type: conditional
      conditions:
        - condition: state
          entity: sensor.inglenook_kitchen_screen
          state: camera.baby_monitor
      card:
        type: picture-entity
        entity: camera.baby_monitor
        camera_view: live

- It answers to the camera's name and aliases, and only to the whole sentence.
- Anyone in the room can ask, guests included. A child's room or a child's voice is
  refused.
- With a dashboard, it can't tell whether the page is open or the picture has loaded. It
  only knows if the camera itself is unavailable, and then it says to go and look.
- The picture is never sent to a model. Home Assistant's history keeps which camera was
  shown and when, unless that sensor is left out of the recorder.

## Private words

`shield.py` turns "what should Sam cook" into "what should Person A cook" before it
is sent, and puts the name back in the answer. It always hides:

- people Home Assistant knows, by first name, surname or both, with or without an accent,
  a hyphen or an apostrophe
- words typed into the options, such as a surname or a street
- any full UK, Irish or Canadian postcode, a US one if you say "zip code", and any phone
  number or email address, spoken or written
- the home's own name in Home Assistant, if it's two words or more

A place is sent as it is: "weather in Brighton" has to say Brighton. A place that is
a zone in Home Assistant is hidden only when the question ties it to someone, as in
"what can Sam do in Brighton" or "we live in Brighton".

It can't hide what nobody has told it: a nickname, a friend, a street, or half a postcode.
Type those in. A name that is also a word, such as Will or Rose, is hidden when the words
around it show it's a person, as in "Will has a cough", and some will be missed. Don't type a town into
the options, because words there are hidden every time.

## Web search

Off until its box is ticked. Anthropic runs the search, so there is still only one
outside service. Each question may use 2 searches, and the only location sent is
the country set in Home Assistant. Websites can be blocked in the settings, under AI and privacy. The
model has no other tool, so the most a bad page can do is spoil an answer.

## Local voices only

Home Assistant turns speech into text before this agent, and text into speech after
it. `voice.py` checks both. If any voice assistant that uses Inglenook has an engine
whose integration doesn't say it is local, every request gets one fixed reply, lights
included. Piper and Whisper through Wyoming are fine. Google Translate, which Home
Assistant may set up by itself, isn't.

It goes by the `iot_class` each integration declares, so one that is mislabelled is
judged wrongly.

## Its name, greetings and the day ahead

Each home names its own assistant, at setup or later in the settings, under Rooms. It is Nook until
then, and no other name is in the code. `persona.py` takes it off the front or end of
a request and leaves it alone inside one ("who was Queen Mary"). Greetings, thanks
and goodbyes are answered there, with nothing sent. The name isn't a wake word: a
speaker needs its own model for that. The voice is picked in Settings > Voice
assistants, under text-to-speech.

With its box ticked, "good morning" and "what's on today" read out the weather and
the calendars and lists that were picked. `household.py` reads them live and `day.py`
puts them into words.

- **None of it can reach a model.** The code that sends imports neither file, and a
  test checks that. The report never joins a follow-up talk.
- **Trips are left out**, going by words such as "flight" and by events longer than a
  day. Words can be missed, so don't pick a calendar kept for travel.
- Only an event's title and times are used, never its place, notes or guests.
- A calendar that can't be read is said to have failed, so it isn't taken for a free
  day.

"Listen for a reply" has its own box. For a few seconds after a question, anything
the speaker hears counts as a request, including a TV.

## What stays at home

Commands, refusals, conversions, greetings and the day ahead. So does talk of one of
the home's own things in words Home Assistant has no sentence for, such as "the pond
pump, is it on". That goes by names of two words or more, after "the", "my" or "our",
because "the oven" is in too many recipes.

## Follow-up questions

Off until its box is ticked. Then "next step" or "what about tomorrow?" works,
because up to 6 earlier questions and answers from the same speaker are sent again
with the new one. `follow_ups.py` holds them.

- Each speaker has its own talk. A request that doesn't say which speaker it came
  from, such as one typed in a browser, stands alone.
- A talk is forgotten 5 minutes after its last answer, on "never mind", and when the
  integration restarts or its options change. It's kept in memory, never on disk.
- Every question in the window takes the talk with it, whoever asks. Code can't tell
  a follow-up from a new subject, or one person in the room from another.
- Every request still goes through the place rule first. What was refused or done at
  home isn't part of the talk.
- Each question passed the shield alone, but "weather in Brighton" and "what should
  Person A wear" together would say where someone is. If two turns would do that, the
  older ones are left out. This covers places that are zones in Home Assistant.

## Conversions

`convert.py` answers "6 ounces in grams" at home. Nothing is sent and it doesn't
count towards the daily limit. Pints, gallons and fluid ounces are the UK's, so those
are left to the model if Home Assistant's country is the United States. Cups are
always left to it.

### Linked phones

The family's app can put events, meals, chores and shopping on the family screen, hear what was
ticked off at home, and work what you tick for each phone. It needs no sign-in to Home Assistant,
which matters because any sign-in can work every lock. It's off until you turn it on.

**Linking one**

1. Press Configure on Inglenook, choose Phones, allow them, and save.
2. On Inglenook's own page choose "Link a phone". Say whose it is and whether they're an adult.
   Give two devices of one person the same name.
3. Scan the code in the app on that phone. It works once, for five minutes. A device with no camera
   can have the text beside it instead.
4. Look at the phone. **If it says it's linked, press Submit and then Yes.** If it says the code has
   ended, choose No: another device may have read the code from your network and used it first.

Until you say yes it shows nothing, hears nothing and works nothing.

**What it may control**

Nothing, until you choose "What it may control" beside its name. Lights, music, heating, blinds,
scenes and automations are ticked by kind, and only what's shown to Assist is included. Each lock,
garage door and alarm is ticked by name, and **needn't be shown to Assist, so don't show it just for
this.** A child's phone can't be given any of it. A room, a guest and a
wall screen still never reach a door, whoever is there.

- **What a thing is gets looked up every time,** and so is everything in a group. A blind that
  turns out to be a door stops being a blind that minute. A door or a gate counts as a garage door.
- **A tick stays with that lock,** even if it's renamed. A different lock given the old one's name
  isn't ticked. A group of locks works only if every lock in it is ticked as well.
- **A lock, a garage door or an alarm** needs a tap and Face ID or Touch ID on the phone each time,
  and then a pass from the home for that phone, that door and that one act. The pass lasts 15
  seconds and works once. Each try is in Home Assistant's log and on its Activity page, with the
  phone's name. Home can't see the face check itself. It trusts the phone to ask, so link only
  phones that lock.
- **A code stays at home.** If a lock or an alarm needs one, type it into Home Assistant's own
  settings for it. Without it, a phone isn't offered what needs the code.
- **Never listed:** switches, relays and valves, cameras, ovens, sirens, scripts, Home
  Assistant's own automations, TVs, shutters, window openers, and a cover that doesn't say what
  it is. If the lights you want are plugs, show them as lights in Home Assistant.
- **A scene** may change lights, blinds, heating, TVs, speakers, fans and plugs, by the same rules
  as a scene for a room. Some makers' scenes don't say what they change, so those don't appear.
- **Heating** keeps to the limits set for voice, and to 5 to 35 whatever they are.
- **"Done" means it has happened.** A lock that's still turning after 8 seconds is said not to
  have worked, and so is a garage door that takes longer than that to shut, or an alarm that's
  counting down. Look again to see how it ended.

**Automations** made on a phone are kept and run by Inglenook, and don't show in Home
Assistant's list. They can change only what that phone may, and never a door. If something one
uses is unticked, or stops being what it was, it's paused until somebody starts it again. One
whose time passes while the home is off is missed. In the hour the clocks skip in spring it runs
an hour later, and in the one that comes twice in autumn it runs once.

"When the first of us comes in" and "when the last of us goes out" need somebody picked under
Phones in the settings. The home isn't taken to be empty until everyone picked is
known to be out.

**Five more, each ticked for one phone**

- **The children's sticker charts.** It can do what the Stars and stickers page does, for each child by
  themselves: give a sticker or take one back, change the chores and the presents, and send the
  family's own stickers. A sticker is kept only once a grown-up has said they've looked at it.
- **Reading what was asked aloud.** Pick the rooms in the settings, under Phones, then tick the
  phones. **Tell everyone who lives here first.** Only sums, cooking, sport, the weather, what's on
  TV, spelling and jokes are kept. Nothing is kept from a child's room, in a child's voice, or for
  an hour after somebody says something worrying, though words can be missed. "Forget that"
  deletes the last one. Home can't read them, and deletes each once the phones have it.
- **Keeping a room warm for a visitor.** For a room and dates chosen on the phone. It keeps to the
  heating limits, and puts it back afterwards, unless somebody has turned it since. No screen or
  speaker mentions it. It ends early if that phone is taken back or unticked.
- **Company logos,** for the app to show beside bills. Home gets them from each company's own
  website, so the phones needn't. The app always asks for its whole list, which says nothing about
  where you spend. Asking for a place that isn't on it does, so home keeps no record of that one.
  The company, and whoever looks up names for your router, can see that somebody at your address
  visited its site.
- **Pinning pictures to the screens.** See below.

**Pictures pinned from a phone**

An adult picks a picture on the phone, which screens it goes on, a few words if they like, and the
last day it's up. It looks like the photos pinned at the screen, and takes turns with them. Touching
it opens it bigger. 12 can be up at once, from all the phones together.

- **The screens** are the family screen in Home Assistant, and each room that has a wall screen with
  a link of its own. Two wall screens in one room count as one, and so does every browser that's
  signed in. A child's frame can't be picked.
- **To take one down,** use any phone that's ticked for this, or press Configure on Inglenook and choose
  Phones. Nobody can from the screen, since that's anybody in the room.
- **It comes down by itself** at midnight after its last day, by your home's clock, and the picture is
  deleted. With no last day it stays until somebody takes it down. It comes down too if its phone is
  taken back, if linked phones are switched off, or if every screen it was on has gone. If you only
  untick the phone, it stays until its day.
- Home draws it again from its pixels, so where and when it was taken isn't kept, nor the file that
  was sent.
- It's never on the picture for a TV or a guest's page, never said aloud, and never sent to an AI.
- It's kept in Home Assistant's `.cache` folder, which Home Assistant's backups leave out. So putting
  back a backup, or clearing that folder, takes them all down. A copy of the whole disk has them.
- **What isn't protected:** anyone in the room can see it, visitors included, and take a photo of it.
  Anyone who can sign in to Home Assistant can open the ones on the family screen. If the screen's
  address starts with http and not https, somebody on your network could see the picture on its way
  there. Home Assistant's own log can hold titles if somebody turns on its most detailed logging.

**Your own services**

These are off until you pick what's offered, in the settings under Connections and then Services a linked phone can ask, and then
tick the phones that may ask. Each phone also shows an adult what a thing does before it's first
used there. They're for adults' phones only.

- **What to watch,** if Plex is set up in Home Assistant. Pick the library.
  - "What shall we watch" suggests a few that haven't been started, for the age of the youngest
    watching. The age comes from the film's rating: a U counts as 4 and a PG as 8, as the British
    board has them. One with no rating, or one that isn't known, is suggested only when you say 18.
    A rating is only as right as the one in your library.
  - "Carry on watching" shows what's half watched by the person Home Assistant is signed in as, and
    says whose it is. It can't see anybody else's. If it can't tell whose it is, it shows nothing.
  - "Have we got it" looks for a title, whatever its rating.
  - Suggestions leave out what the signed-in person has started.
- **What's coming up.** Pick calendars of programmes and films, not the family's own.
- **How downloads are doing.** Pick the sensors that say how far along they are, or how much space is
  left.
- **Anything you've made a script for,** such as asking for a film. Its name, description and boxes are
  what the phone shows, and it always waits for a tap there. To give an answer, have the script hand
  back `text`. It can only ask services on your own network, and work with what the phone sent and what
  they answer. One that works something in the house, looks up anything about your home, such as
  who's in, runs another script, sends a message, or mentions a door, a lock, an alarm or a camera
  can't be picked. If you change one so that it does, it goes from the list. It can't check what a
  service does with what it's told, so pick only scripts whose work you'd be happy for any of those
  phones to ask for. Home Assistant notes each script that's run, and what it was told, in its history.
- **Photos you share,** if Immich is set up in Home Assistant. Pick whose shared albums the phones may
  see. **Everyone with a ticked phone sees all of them,** so an album you share with one person for a
  surprise shouldn't be one of these. A phone can find photos, see the ones from this day in other
  years, make an album, and be asked where or what a photo is and save the answer as its description.
  It never deletes, moves or hides a photo. A new album is shared only with people you picked who
  could see all of its photos already.
  - It sees only what the key in Home Assistant can. For everything here the key needs `album.read`,
    `asset.read` and `asset.view`, then `asset.update` for descriptions, and `album.create` and
    `album.delete` for albums. Whatever it hasn't got is left off the list.
  - Only photos of the person whose key it is can be described or put in a new album.
  - Archived and locked photos, screenshots and scans are left out. A photograph of a letter or a bank
    card can't be told from any other photograph.
  - A big library can take a minute to read the first time, and the phone says it couldn't be
    reached. Ask again.
  - Somebody who could only look at those photos can only look at a new album of them.
  - A photo or a person you've told it to leave alone can be brought back on the phone for a day. After
    that, unpick everyone here, save, and pick them again, and all of them come back.

**Good to know**

- It works only on your home network or your own private one, never over the internet or through
  Home Assistant Cloud. To reach home while out you need a private network such as a VPN, and in the
  list of addresses you can pick the one that starts with 100.
- **If this page is plain http,** somebody on your network who can change it, and not only read it,
  could still fool you while you link a phone. Link over https, or on the computer Home Assistant
  runs on, if that worries you.
- What a phone sends is on the screen for anyone in the room. Trips away and anything with an
  address in it are left out, as far as a program can tell.
- When a phone hasn't sent anything for two days the screen says that some of it may be out of date.
  It doesn't say whose.
- **To take one back,** delete it on Inglenook's page. What it sent, its automations and its keys go
  at once. Do that first if a phone is lost.
- **After you put back a backup** no phone can control anything until you've looked through them. It's
  under Repairs. A copy of the whole disk or of a virtual machine can't be noticed, so look through
  them yourself after putting back one of those.
- It believes what Home Assistant says a thing is. A light that somebody has made out of a script is
  a light, whatever the script does.
- Home's keys are in Home Assistant's own storage and so in its backups. Look after those.

[How it works](home-link.md) says exactly what's sent, and what's left to worry about.
