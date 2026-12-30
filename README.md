# Inglenook

A private voice assistant for the whole family, running on your own Home Assistant.

Ask it for the lights, a timer, what's for dinner or who has swimming today. It answers from
your own calendars and lists, at home. When something has to be looked up, it asks first.

![The family's screen at rest, as a corkboard](docs/images/corkboard.jpg)

## What it does

- **Lights, blinds, fans, timers, heating and lists** by voice, with no AI and no internet.
- **Music by name, playlists, the radio and the next episode,** on the speakers and TVs you have.
- **Alarms and reminders** that ring in the room they were set in.
- **Your family's day:** "what's on today", "when is Ella's swimming", "what's for dinner".
- **"Tell everyone dinner's ready"**, on the other speakers, or "ask Sam in the study if he
  wants tea", and Sam can answer.
- **A family screen** for a tablet: a corkboard at rest, a scene for the season that
  changes for birthdays, Easter and Christmas, or a framed board with a hook that shows who's
  home, for anyone who has said yes to it. Touch it for the week, meals, chores,
  shopping, pinned photos, timers and recipes. A record player shows what's on in that room,
  with buttons for it. It can also draw the week as a picture for a TV on the wall.
- **Stickers for chores.** A grown-up says it's done, the child picks the sticker, and enough
  of them earn a present you chose. A frame in their room shows it, and works their lamps.
- **A page for guests,** on their own phone and only while they're in the house: bedtimes and
  who to call for a babysitter, the Wi-Fi and the living room lights for a friend. You say
  yes to each phone, and until when.
- **Your phones, linked to home.** The family's app puts events, meals, chores and shopping on the
  screen, and works only what you tick for each phone. It can pin a picture to the
  screens you choose too, if you tick that. Locks, garage doors and alarms need a tap
  and Face ID or Touch ID every time.
- **Films and apps** on the TVs your Home Assistant already knows about.
- **Smoke, gas, leak and burglar alarms** sent to your phones, with no AI involved.
- **It speaks differently to children,** and knows what to say if someone isn't all right.
- **General questions and web search,** if you want them, through Anthropic's Claude on your
  own key.

## The one rule

**The room decides what it will do, never the voice.** Anyone can talk to a speaker in a
kitchen, so a room never gets locks, doors, alarms, private things, buying, or when the
house will be empty. Code enforces that before any AI is called, and it tests itself each
time it starts.

## What leaves your home

| | |
| --- | --- |
| Lights, timers, alarms, lists, the calendar, the screen, children's stickers | Nothing from Inglenook. A light or a calendar that lives in somebody's cloud still talks to it |
| Who's home, if you show it | Nothing. Only the word "home", "out" or a place's name goes to the screen in your home |
| Music you ask for | Nothing from Inglenook. Home Assistant or the speaker asks your music service or the radio station for it |
| A message to another room | Nothing. It's spoken in a home voice and not kept |
| A guest's page | Nothing. It goes from your machine to their phone, on your home's network. It isn't encrypted unless you give it a certificate |
| A linked phone | Nothing. It's sealed, and goes between the phone and your home on your own network, never over the internet |
| Company logos, if you tick them for a phone | A visit to each company's own website, as a browser would make, with no name of yours. It's the app's whole list. A place that isn't on it is asked for by itself, and home keeps no record of that |
| Your own services, if you tick them for a phone | Nothing from Inglenook. It asks the services you already have in Home Assistant, such as your photo library, on your own network |
| Speech | Nothing. It refuses to work through a cloud voice |
| A general question you've said yes to | The words, to Anthropic, with your family's names swapped for aliases, and your country. A nickname, a friend or a street it hasn't been told goes as it is |
| Trying your key when you type it in | The key, to Anthropic, and nothing about your home |
| What's playing, if you show it | Nothing from Inglenook. Home Assistant fetches the covers, often from the music service, as its own pages do |
| An alert to your phones | The kind of alarm and the room, through Apple's or Google's notifications |

There's no Inglenook server and no account. You can set it up with no AI at all.

## What you need

- Home Assistant 2026.12.2 or later.
- Speech that runs at home, such as Whisper and Piper through the Wyoming integration.
- A speaker Home Assistant can listen on, such as its Voice Preview Edition. You can try most
  of it by typing first.
- For general questions only, an [Anthropic API key](https://console.anthropic.com). Make one
  just for this, with a monthly spending limit. Questions stop at 50 a day unless you change it.

It understands English, and British English best.

## Install it

**With HACS:** open HACS, then the three dots, then Custom repositories. Add
`https://github.com/thisnamespace/inglenook-ha` as an Integration, download Inglenook and
restart Home Assistant.

**By hand:** copy `custom_components/inglenook` into the `custom_components` folder beside
your `configuration.yaml`, and restart.

Then:

1. Settings, Devices & services, Add integration, **Inglenook**. Give it a name and pick how
   private it should be: Private, Balanced or Open. Leave the key blank if you don't want
   general questions. **Pick the phones to alert**, or nobody hears about smoke or gas.
2. Settings, Voice assistants, Add assistant. Choose Inglenook as the conversation agent, and
   your own speech-to-text and text-to-speech.
3. **Turn "Prefer handling commands locally" off** for that assistant. With it on, Home
   Assistant acts before Inglenook's rules do, so Inglenook won't answer.
4. **Give every speaker that assistant,** on the speaker's own page. One with another assistant
   has none of these rules. Inglenook lists any it finds under Repairs.
5. Under Expose, choose which lights, blinds, speakers and radiators it may use.
6. Press Configure on Inglenook. It opens a short menu, with how each part is set beside it:
   people, rooms, connections, screens, phones, guests, AI and privacy, safety and medical.
7. Press **Inglenook test alert** with each phone on silent.

**Try it on a spare Home Assistant before the one your family relies on.** The
[guide](docs/setup.md) explains every part, and what each one can't do.

![In use, with today, chores and tomorrow](docs/images/in-use.jpg)

![A recipe with a timer running](docs/images/recipe.jpg)

## Please read this first

- **It isn't a safety device.** Keep your smoke and carbon monoxide alarms, and a proper baby
  monitor. An alert can fail for many reasons. In an emergency, call for help yourself.
- **The safety wording is the UK's.** Elsewhere the numbers start blank, so fill them in. It
  follows official advice, and hasn't been reviewed by a professional.
- **It's young.** About 1,900 quick tests and 980 in a real Home Assistant pass on every
  change. It hasn't been widely used on real speakers, phones or TVs.
- Anyone who runs your Home Assistant can read what it keeps.

## Working on it

    pip install pytest
    pytest -q

Those need no Home Assistant. `tests_ha/README.md` has the ones that do. Read `AGENTS.md`
before changing what a room may do: the test for a rule comes before the feature. Tests use
invented names only.

[Sending a change](CONTRIBUTING.md) says what you agree to when you open a pull request.

## Licence

**Free for your own home, and not for business.** You can read it, run it, change it and share
it for any noncommercial purpose, under the
[PolyForm Noncommercial License 1.0.0](LICENSE.md). Charities, schools and public bodies may
use it too. The licence itself is what counts, not this summary.

Selling it, or using it in a paid product or service, needs permission first. Open an issue to
ask. Because of that limit it isn't "open source" in the usual sense.

The two fonts have their own licences, beside them in
[the fonts folder](custom_components/inglenook/screen/fonts). So do the stickers and the font on
a child's frame, in [the frame folder](custom_components/inglenook/frame).

Required Notice: Copyright 2026 thisnamespace (https://github.com/thisnamespace/inglenook-ha)

The people and events in the pictures are invented.
