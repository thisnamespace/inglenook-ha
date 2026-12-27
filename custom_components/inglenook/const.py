"""Constants for the Inglenook integration. No secrets, no personal settings."""

DOMAIN = "inglenook"

# Config entry keys. Values are entered on the machine and stored by Home
# Assistant, never committed to this repo.
CONF_API_KEY = "api_key"
CONF_CLIMATE_MIN = "climate_min"
CONF_CLIMATE_MAX = "climate_max"

# Routing: the small model first, the larger one only when needed.
MODEL_SMALL = "claude-haiku-5-5"
MODEL_LARGE = "claude-sonnet-5-6"
