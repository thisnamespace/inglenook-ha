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
