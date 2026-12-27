# inglenook-ha

The home half of Inglenook: a Home Assistant custom integration, automations and
dashboard config that let a household talk to Inglenook in every room, on their
own Home Assistant.

**This repo is code only.** No personal information and no product plans live
here: no tokens, keys, network or home addresses, no names, and no roadmap. See
`AGENTS.md` for the rules the code must honour.

## Layout
- `custom_components/inglenook/` the conversation entity and its place rule
- `packages/`   Home Assistant automation packages
- `dashboards/` kiosk dashboard config
- `tests/`      tests, run in CI
- `docs/`       developer notes

## Develop

    pip install pytest
    pytest -q

## Secrets
Never commit secrets. Copy `secrets.example.yaml` to `secrets.yaml` (git-ignored)
and fill it on the machine, or let Home Assistant hold the tokens. Tests use
invented names only: Sam, Ella, Pip.
