# inglenook-ha

The home half of Inglenook: a Home Assistant integration, automations and
dashboard config that let the family talk to Inglenook in every room, on their
own Home Assistant.

Nothing personal lives
here: no tokens, keys, network or home addresses, and no real names. See
`AGENTS.md`.

## Layout
- `custom_components/inglenook/` the conversation-entity integration
- `tests/`      the place-rule tests, run in CI before any feature
- `docs/`       setup runbook

## Secrets
Never commit secrets. Copy `secrets.example.yaml` to `secrets.yaml` (git-ignored)
and fill it on the machine, or let Home Assistant hold the tokens. Tests use
invented names only: Sam, Ella, Pip.
