# Working rules for inglenook-ha

These rules do not bend.

1. **Place decides, not voice.** A room speaker may do lights, music, heating
   within limits, timers, its own alarms and
   reminders, saying something in the home's other rooms, general questions and
   what is "on the fridge".
   Recognising a voice never unlocks anything. No personal information and no
   product plans belong in this repo, only code, tests and neutral dev notes.
2. **A room never gets:** private things, locks, doors, burglar alarms, cameras, ovens
   or hobs, buying, sending messages, or when the house will be empty. The
   answer is always "Ask me that on your phone". In a child's room it is always
   "That's one to ask a grown-up".
   One exception, the owner's to make: a camera they have picked may go on a
   screen they have picked, in the same room. Never for a child, and the
   picture never goes to a model.
3. **Code enforces this, never a prompt.** Never give the model a tool or fact
   it must not use. If you can't tell where a request came from, treat it as a
   room.
4. **No Inglenook server.** Everything runs on the family's own machine. The
   only outside call is to the AI provider, on the family's own key.
5. **Urgent alerts never wait for an AI** (smoke, CO, leaks, alarms).
6. **The owner says yes** before anything is bought, cancelled, deleted,
   restarted while the household is using it, or opened to the internet.
7. **No secrets in git:** no tokens, keys, addresses or real family names. Use
   invented names in tests: Sam, Ella, Pip.

## How to work
- Tests for the place rule come **before** the feature, and run in CI on every
  pull request: every forbidden thing, asked from a room, from an unknown
  place, and by trick wording, refused with no model call.
- One change at a time on the live system, with how to undo it written down.
- Read Home Assistant's current developer docs before writing code; the
  assistant interfaces change often.
- Do not touch the app repo (`thisnamespace/inglenook`); it is another session's.
