# Developer notes

## Running the tests

    pip install pytest
    pytest -q

CI runs the same on every pull request. The place-rule tests are the spec the
integration must satisfy; keep them green.

## The place rule

`custom_components/inglenook/place_rule.py` decides, in code, what a request from
a room-class place may do, and refuses everything else with one fixed answer and
no model call. Resolution of words into an intent and a category happens upstream
in Home Assistant; the rule judges the resolved category, never the raw text.

## What the guard cannot see

The guard judges a request only when Home Assistant hands it to this agent. Two
things in a voice pipeline run first, checked against 2026.12.2:

- **Prefer handling commands locally.** With this on, Home Assistant carries out
  a command it recognises, locks included, and never calls this agent. Turn it
  off on every pipeline that uses Inglenook.
- **Sentence triggers.** An automation that starts from a spoken sentence always
  runs before the agent. Don't give one an action a room may not do.

## Names shared by two devices

If a light and a lock answer to the same name, or one has the other's name as an
alias, a room is refused both. Home Assistant picks between them by area after
the guard has run, so the guard can't tell which it will be. Rename one of them.

## General questions

A question goes to a model only when it isn't about the home. Three checks come
first, and any of them stops it:

1. Home Assistant recognised a request that a room may not make.
2. The words ask for something a room never gets ("disarm the alarm").
3. Home Assistant's looser reading finds a command, or a real device or place,
   including ones hidden from Assist.

What is sent to Anthropic is the fixed prompt in `brain.py` and the words of that
one question, with private words swapped for aliases. No room, device or earlier
question goes with it.

The model is picked from a list in the options. `MODELS` in `const.py` holds it. To
add one, check it accepts the request in `brain.py`, then name it in
`translations/en.json`. The same model answers and searches, in one call.

The daily limit is set in the options and starts at 50. A question counts before
it is sent, even if it then fails. Nought switches this off. Only the date and the
count are stored. Set a monthly spending limit at the provider as well.

## Choosing what a room may use

The integration's options have a box for each kind of control. `controls.py` holds
the whole list. Locks, doors, alarms, cameras, sirens and plugs have no box, so
ticking everything still leaves them out. Which lights, speakers and radiators can
be used is set in Settings > Voice assistants > Expose.

A new kind of control should start unticked. Leave it out of `DEFAULT_CONTROLS`.

Scenes are picked one by one. A room runs a scene only if everything it changes is
a light, speaker or TV. That's checked when it's picked and again each time it's
asked for. A scene that doesn't list what it changes, such as one made in another
maker's app, can't be used.

## Private words

`shield.py` turns "what should Sam cook" into "what should Person A cook" before it
is sent, and puts the name back in the answer. It always hides:

- people Home Assistant knows
- words typed into the options, such as a surname or a street
- any full UK postcode, phone number or email address

A place is sent as it is: "weather in Brighton" has to say Brighton. A place that is
a zone in Home Assistant is hidden only when the question ties it to someone, as in
"what can Sam do in Brighton" or "we live in Brighton".

It can't hide what nobody has told it. A name that is also a word, such as Will, is
hidden only with a capital in mid-sentence or an apostrophe. Don't type a town into
the options, because words there are hidden every time.

## Web search

Off until its box is ticked. Anthropic runs the search, so there is still only one
outside service. Each question may use 2 searches, and the only location sent is
the country set in Home Assistant. Websites can be blocked in the options. The
model has no other tool, so the most a bad page can do is spoil an answer.

## Conversions

`convert.py` answers "6 ounces in grams" at home. Nothing is sent and it doesn't
count towards the daily limit. Pints, gallons and fluid ounces are the UK's, so those
are left to the model if Home Assistant's country is the United States. Cups are
always left to it.
