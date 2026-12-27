"""Constants for the Inglenook integration. No secrets, no personal settings."""

DOMAIN = "inglenook"

# Config entry keys. Values are entered on the machine and stored by Home
# Assistant, never committed to this repo.
CONF_API_KEY = "api_key"
CONF_CLIMATE_MIN = "climate_min"
CONF_CLIMATE_MAX = "climate_max"
CONF_CONTROLS = "controls"
CONF_SCENES = "scenes"
CONF_BLOCKED_SITES = "blocked_sites"
CONF_PRIVATE_WORDS = "private_words"

# How many general questions a day may go to the model. Nought turns it off.
CONF_DAILY_LIMIT = "daily_limit"
DEFAULT_DAILY_LIMIT = 50

# One small model answers general questions. The larger one is reserved, unused.
MODEL_SMALL = "claude-haiku-5-5"
MODEL_LARGE = "claude-sonnet-5-6"
MAX_TOKENS = 1024  # its thinking counts towards this too
TIMEOUT_SECONDS = 20.0
SEARCH_TIMEOUT_SECONDS = 40.0


def count_store_key(entry_id: str) -> str:
    """Where Home Assistant keeps the day's count of questions."""
    return f"{DOMAIN}.{entry_id}"
