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
