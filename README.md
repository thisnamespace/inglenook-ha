# inglenook-ha

The home half of Inglenook: a Home Assistant integration, automations and
dashboard config that let the family talk to Inglenook in every room, on their
own Home Assistant.

**Private until proven. This repo is scaffolding only.** Nothing personal lives
here: no tokens, keys, network or home addresses, and no real names. See
`AGENTS.md`. The build plan and standing brief live in the Inglenook project
(`home-build-plan`, `handoff-inglenook-home`).

## Layout
- `custom_components/inglenook/` the conversation-entity integration (Milestone 3)
- `packages/`   automations: laundry, House check, alerts
- `dashboards/` the Echo Show / kiosk dashboard config
- `tests/`      the place-rule tests, run in CI before any feature
- `docs/`       setup runbook

## Secrets
Never commit secrets. Copy `secrets.example.yaml` to `secrets.yaml` (git-ignored)
and fill it on the machine, or let Home Assistant hold the tokens. Tests use
invented names only: Sam, Ella, Pip.
