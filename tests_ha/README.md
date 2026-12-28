# Real Home Assistant tests

These run real sentences through a real Home Assistant and assert on the service
calls that do (or do not) happen — the place rule proven end to end. They need
`homeassistant` and `pytest-homeassistant-custom-component` installed, so they
are kept out of the fast suite (`tests/`) by `pytest.ini`. CI runs both. On a pull request it
installs `requirements.txt`, and every Monday the newest Home Assistant.

Run them:

    python tests_ha/run.py -o asyncio_mode=auto tests_ha

Invented devices only. No tokens, addresses or real names.
