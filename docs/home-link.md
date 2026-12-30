# The home link

How the family's app and Inglenook talk at home, version 1. `tools/pretend_phone` is the app's
half of this page as a small Python program, and shares no code with the integration.
`tests/home_link_vectors.json` holds ten finished messages, with the invented keys that open them.

In short: an administrator shows a code in Home Assistant and the app scans it. The phone says that
it's linked, and the administrator says yes. From then on each side seals its messages to the
other's key and signs them with its own. The phone has no sign-in to Home Assistant, because any
sign-in can work every lock.

## What a phone can and can't do

- **Put things on the family screen:** events, meals, chores and shopping. Anyone in the room can
  see them. Trips away and addresses are left out, by the app first and by home again.
- **Hear what was ticked off or wanted at home.** Adults' phones only.
- **Work what an administrator ticked for that phone,** and nothing until then. Lights, music,
  heating, blinds and scenes go straight away. Each lock, garage door and alarm is ticked by name,
  and needs a tap and Face ID or Touch ID on the phone every time. Home can't see that check: it
  trusts the phone to ask.
- **Change the children's sticker charts, read what was asked aloud, and keep a room warm for a
  visitor.** Each is ticked for that phone too, and `things` says which in `also`.
- **Collect company logos** to show beside bills, if that's ticked for it. Home gets them from the
  companies' own websites.
- **Ask the family's own services,** if it's ticked for that: what to watch, what's coming up, how
  downloads are doing, scripts the owner has picked, and photos they share. Nothing changes until an
  adult has read what it does on that phone, and then tapped.
- **Pin a picture to the screens it names,** and take down any that a phone pinned, if that's ticked
  for it.
- **Pass on steps** between two adults' phones. Home holds a sealed envelope in memory and can't
  open it.
- **Never:** cameras, ovens and hobs, sirens, switches or TVs, or a script that works anything in
  the house. A scene may include a TV or a plug, but not a way into the house, an alarm or anything
  that cooks. A child's phone works nothing.

A room speaker still can't touch a lock, a garage door or the alarm, whoever's speaking.

## The code

JSON as text, in a square code and beside it to copy. At most 1,000 characters.

| Field | |
| --- | --- |
| `inglenook`, `v` | `"home-link"` and `1` |
| `name` | what to call this home |
| `address` | scheme, host and port. A private IPv4 address, one in 100.64.0.0/10, or a name ending `.local`. It's the one in Home Assistant's settings, or else the one the administrator has open in their browser |
| `away` | may be left out. A 100. address to try when the first doesn't answer |
| `seal`, `sign` | home's two public keys, X25519 and Ed25519. How the phone knows home from then on |
| `code` | 16 random bytes, good for one phone |
| `until` | five minutes after it was made |

All bytes are base64url with no `=`. All times are UTC in whole seconds, `2026-12-30T08:10:00Z`. All
days are `2026-12-30`. Both sides ignore a field they don't know.

**The code isn't a secret.** Home Assistant's own page is often plain http, so somebody listening on
the network can read it and use it first. But a code is good for one phone, and a phone says that
it's linked only once it has checked home's signature. So Home Assistant asks the administrator
whether the phone in their hand says so. Until the yes, the link shows nothing, hears nothing and
works nothing. No, closing the window, or five minutes without an answer deletes it.

That doesn't stop somebody who can change Home Assistant's page as well as read it. Only https
does, or making the code on the computer Home Assistant runs on.

## A message

`POST`, `application/json`, to `/api/inglenook/phone/` and the kind:

    {"v":1,"kind":"fridge","phone":"…","n":7,"t":"2026-12-30T08:10:00Z","box":"…","sig":"…"}

`phone` is a lower case UUID that the phone makes for each link. `n` is one counter for every kind,
and home takes only a number above the last. Six lines say what a message is, joined by a line feed
with none at the end:

    inglenook-home-link/1
    to-home
    fridge
    7c0e4b1a-52d3-4f6e-9a18-0d3b6f2c9e55
    7
    2026-12-30T08:10:00Z

- `box` is HPKE (RFC 9180) in base mode with X25519, HKDF-SHA256 and ChaCha20-Poly1305, with those
  lines as `info` and no associated data. It's the 32-byte encapsulated key and then the ciphertext.
- `sig` is Ed25519 over the six lines, one line feed and the raw bytes of `box`.
- An answer is the same, with `to-phone`, home's own time, and the `kind`, `phone` and `n` it answers.
- Up to 256 KiB inside and 384 KiB outside. A `link` is at most 8 KiB.

A refusal isn't sealed or signed, so a phone never deletes anything because of one:

| Status | `error` | When |
| --- | --- | --- |
| 400 | `bad_message` | it can't be read, opened or checked |
| 400 | `clock` | `t` is more than 10 minutes from home's clock |
| 403 | `code_ended` | a wrong code, one that's been used, or one that's run out |
| 403 | `not_linked` | home doesn't know this phone |
| 403 | `outside` | it didn't come from the home network or a private one |
| 403 | `not_allowed` | this phone may not do that |
| 409 | `counter` | `n` isn't above `last`, which comes with it. A phone moves up by 1,000 at most and tries once more, since anybody could have sent this |
| 413 | `too_big` | |
| 426 | `version` | |
| 429 | `slow_down` | over 120 messages in a minute from one phone, or home is busy |

404 means that linked phones are switched off.

## The kinds

| Kind | Asks | Answers |
| --- | --- | --- |
| `link` | `code`, `phone_name`, `seal`, `sign` | `name`, `voice` |
| `fridge` | `parts`, and `events`, `meals`, `chores`, `shopping` | `accepted`, `at`, `again` |
| `changes` | `since` | `changes`, `last`, `more` |
| `leave` | nothing | `deleted` |
| `things` | nothing | `on`, `rooms`, `things`, `triggers` |
| `control` | `do`: up to 40 of `thing`, `act`, `to` | `results` |
| `ready` | `thing`, `act` | `pass`, `life` |
| `secure` | `thing`, `act`, `pass`, `checked`, `checked_at` | `results`, with one in it |
| `automations` | `act`, and `automation` or `id` | `automations` |
| `steps` | `put`, `for` | `put`, `found` |
| `charts` | nothing, or `once`, `do` and what it's for | `children`, `stickers`, `own`, `themes`, and `result` |
| `spoken` | `got`, `forgot` | `spoken`, `more`, `forget` |
| `visitors` | nothing, or `once` and `add` or `end` | `rooms`, `visitors`, and `result` |
| `logos` | one of `list`, `from` or `find` | `logos`, `next`, and `ready` and `of` |
| `abilities` | `from` | `list`, `people`, `next`, `of` |
| `do` | `id`, `v`, `with`, `from`, and `once` and `undo` for a change | `show`, `next`, and `result` |
| `pin` | nothing, or `once`, `do` and what it's for. Or `do` of `picture`, and `id` | `pins`, `screens`, `most`, and `result`. Or `picture` |

**The fridge.** Events and meals are whole lists, and replace what that phone sent before. Chores and
shopping are only what's changed, and the newest `at` wins. A part that isn't in `parts` is deleted.
A meal may have `uses`, such as `Sunday's roast`. When one person has two devices, their events and
meals come from whichever sent last, so an old tablet in a drawer doesn't bring old times back.

**Changes** are `shopping.tick`, `shopping.untick`, `chore.tick` with the `day` it was for, and
`shopping.add` for something on the home's own list. They're kept for 30 days. A `chore.tick` is
withdrawn once any phone has sent that chore with a later `due`.

**A pass** is for one phone, one thing and one act. It lasts 15 seconds by a clock that can't be set
back, and is used up by the first try whatever happens. It's what stops an "unlock" being held back
and let go later.

**`ok` means the thing changed.** Home waits up to 8 seconds to see it. For `next`, `stop` and `start`
there's nothing certain to look for, so there it means that Home Assistant did it without an error.

**Automations** are data. Home builds each from its own list of times, sunsets and who's in, keeps it
apart from Home Assistant's own, and pauses it if the phone may no longer work something in it.

**`charts`, `spoken` and `visitors`** answer with how things are now as well as the `result`, which is
`{"ok":true}` or has a `why`. `once` is a new word for each tap. If the answer's lost, the phone
sends the same thing with the same word, and home does it once.

- **`charts`** can do what the Stars and stickers page does: `give`, `take_back`, `chores`, `often`,
  `presents`, `given`, `theme`, `sticker`, `forget_sticker` and `picture`. One child's chart never
  mentions another's, and a day with no sticker says nothing. The family's own stickers are drawn
  again from their pixels, and stay until the last adult's phone has gone.
- **`spoken`** is a few harmless kinds of question from the rooms the owner picked. `spoken_rule.py`
  starts from no. Each is sealed to each phone the moment it's asked, inside the answer that carries
  it, so home can't read what it keeps. The six lines for that have `said` as the third, the
  question's `id` as the fifth and its `at` as the sixth.
- **`visitors`** warms a room from one day to another, inside the home's limits, and puts it back.

**Logos.** `list` gives home the app's whole list, each with an `id` and a `site`. Home gets one every
15 seconds or so, so 240 take an hour, and again after 90 days. `from` collects them, starting at a
place in that list, and `next` is where to carry on. `find` is for up to 10 sites that aren't on it.
That does say where somebody spends, so home answers and forgets.

- Only `https`, on that site or a name under it, wherever it's sent on to.
- Every address the name has must be a public one, and home connects to the address it looked at. So a
  phone can't use this to reach the router, or anything else at home.
- At most 1 MB from one site. A picture is drawn again from its pixels, up to 128 dots each way. An SVG
  is never used, because it can hold more than a picture.
- Some companies keep their logo on another site, or turn away anything that isn't a browser. Then
  there's none.
- The set is in Home Assistant's `.cache` folder, which backups leave out. It goes when no phone is
  ticked for it.

**`pin`** puts a picture on the screens. `put` has an `id` that the phone makes (`pin-` and a lower case
UUID), `jpeg`, and maybe a `title` of up to 40 characters, `until`, the last day it's up, and
`screens`. The same `id` with a new `once` replaces it, and the old one stays up until the new one is
ready. `take_down` has the `id`. `picture` gives one back, as home drew it.

- `screens` lists the ones there are: `family-screen` for people who are signed in, and a room's own id
  for the wall screens there. It's empty while the family screen is off, and then nothing can go up. If
  one that's named isn't there, nothing goes up on any of them.
- A picture is a JPEG of at most 180,000 bytes and 1,600 dots each way. That's looked at before it's
  unpacked. It's drawn again from its pixels, and what was sent isn't kept.
- `why` is `full`, `too_big`, `not_a_picture`, `not_allowed`, `not_clear`, `doing`, or `failed` when
  home couldn't save it. Nothing has changed after any of them.
- One comes down at the first midnight after `until`, by home's clock. It also comes down when its phone
  goes, or when it's on no screen that's still there. The file is deleted.
- `pins` has only what phones have pinned. What somebody pinned at the screen itself isn't mentioned.
- A picture reaches a wall screen over that screen's own link, and only one it's for.

**`abilities` and `do`.** An ability is something the home can do, described as data: a name, a line
that says what it does, a few phrases that ask for it, and what it has to be told. So the app names no
service and needs no update for a new one. The phone shows an adult the line, and keeps a yes for
exactly what was shown. `v` goes up when what it does changes, and an older `v` does nothing.

- `services` and `photos` are two ticks for a phone in Home Assistant, and either puts both kinds in
  `also`. An ability that phone isn't ticked for is `not_allowed`, and none is offered to a child's
  phone.
- Anything that speaks of a lock, a door, a garage, a gate, an alarm or a camera is never offered,
  whoever made it. `ability_rules.py` has the words.
- A `once` is done once. A change that takes longer than the phone waits carries on, answers `doing`,
  and the phone asks again with the same word.
- A phone that's been taken back or unticked while home was busy with its message changes nothing.
- `undo` puts back what a change did, for a day. What it needs for that is only in memory, since it can
  hold somebody's words, so after a restart the answer is `too_late`. It's also `too_late` if somebody
  has changed the same thing since.
- `why` is one of `changed`, `no_such_thing`, `not_allowed`, `not_reached`, `needs`, `doing`,
  `too_late` and `failed`. The log says only what kind of error there was.
- **A script** is an ability only if every step asks a service on the home network, waits, chooses or
  answers. `script_check.py` starts from no: a service has to say it's one, work locally, and come with
  nothing that works the house, and a template may use only what the script was told or was answered.
  It's read each time, not only when it's picked. Its boxes are what it has to be told. If it hands back `text`, or `items` with a `title` each, that's the answer.
- **What somebody has watched** always says whose it was, in `whose`, and is left out if that can't be
  told. `people` is everyone that library names. Anything with an unknown rating has no `age`.
- **Photos** are only those in an album shared with somebody the owner picked. Each picture is drawn
  again without where it was taken or what with. `child` is always left out of a question, since home
  can't tell, and so it only ever asks where or what.

## Taking one back

Delete the phone on Inglenook's page in Home Assistant. Its keys, what it sent and its automations
go at once. Unlinking on the phone does the same. Switching linked phones off deletes what they sent
and keeps the links. Removing Inglenook deletes home's own keys, so every link is dead for good.

**After a backup is restored,** a phone that was taken back since would be linked again. Home keeps
the same random mark in its storage and in a folder that isn't backed up, and changes it at each
start and each time a phone is taken back. When they don't match, no phone may control anything until
an administrator has looked through the list. A copy of the whole disk has both, so it can't be told
apart.

## What's left

- Refusals aren't signed, so somebody on the network can fake one. The worst it does is stop the
  link for a while.
- Anyone with Home Assistant's own files or a backup of them has home's keys. They could read what
  phones send, and pretend to be home to a phone. They couldn't pretend to be a phone.
- A `control` message held back on the network could be let go up to 10 minutes later. That's
  bearable for a lamp. A door has the pass.
