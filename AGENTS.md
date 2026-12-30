# Working rules for inglenook-ha

These rules do not bend.

1. **Place decides, not voice.** A room speaker may do lights, music, blinds, fans,
   heating within limits, timers, its own alarms and
   reminders, saying something in the home's other rooms, general questions and
   what is "on the fridge".
   Recognising a voice never unlocks anything.
2. **A room never gets:** private things, locks, doors, garages, gates, burglar alarms, cameras, ovens
   or hobs, buying, sending messages, or when the house will be empty. The
   answer is always "Ask me that on your phone". In a child's room it is always
   "That's one to ask a grown-up".
   One exception, the owner's to make: a camera they have picked may go on a
   screen they have picked, in the same room. Never for a child, and the
   picture never goes to a model.
   A linked phone isn't a room. An adult's may work what an administrator ticked
   for that phone, and nothing until then. A lock, a garage door or an alarm is
   ticked by name, and goes only through `ready` and then `secure`: one phone,
   one thing, one act, 15 seconds, once. Never from a child's phone, a guest's
   page, a screen or a voice, and never in an automation or a scene.
   Nothing for a room, a guest or a screen may import home_control.py.
3. **Code enforces this, never a prompt.** Never give the model a tool or fact
   it must not use. If you can't tell where a request came from, treat it as a
   room.
4. **No Inglenook server.** Everything runs on the family's own machine. It makes
   two kinds of outside call itself. One is to the AI provider, on the family's own key. The
   other is to companies' own public websites for their logos, only while an administrator has
   ticked that for a phone, and only through `logo_fetch.py`.
5. **Urgent alerts never wait for an AI** (smoke, CO, leaks, alarms).
6. **The owner says yes** before anything is bought, cancelled, deleted,
   restarted while the household is using it, or opened to the internet.
7. **This repository is public.** No tokens, keys, addresses, real names or
   details of anyone's home, and no plans or promises about what's coming. Tests
   and pictures use invented people: Sam, Ella, Pip.
8. **Nothing is tied to one home.** Go by what Home Assistant says a device can
   do. No make of device, TV app or service is named in the code, but for
   `connectors/`: one small file for each service that a family may already have
   in Home Assistant and that has to be spoken to in its own way. It uses the
   sign-in that Home Assistant holds and keeps no key. Nothing outside that
   folder knows which there are, a home without one isn't asked about it, and
   everything else works without any.

## How to work
- Tests for the place rule come **before** the feature, and run in CI on every
  pull request: every forbidden thing, asked from a room, from an unknown
  place, and by trick wording, refused with no model call.
- Try it on a spare Home Assistant, never one a family relies on.
- Read Home Assistant's current developer docs before writing code; the
  assistant interfaces change often.
