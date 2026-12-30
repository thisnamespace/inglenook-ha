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
CONF_FAMILY = "family"  # everyone at home, by name (names.py)
CONF_NAME = "name"
CONF_CALENDARS = "calendars"
CONF_LISTS = "lists"

# Asking before looking something up. The last two are also where what it learns
# is kept, so the owner sees it and can change it.
CONF_ASKING = "asking"
CONF_ALWAYS = "always_look_up"
CONF_NEVER = "never_look_up"
LEARNED = (CONF_ALWAYS, CONF_NEVER)

# Who to call and who to alert (safety.py)
CONF_SAFETY = "safety"

# The children's rooms, by area (manner.py)
CONF_CHILDREN = "children"
CONF_YOUNGER = "younger_rooms"
CONF_OLDER = "older_rooms"
CONF_CHILD_MUSIC = "music_by_name"
CONF_CHILD_RADIO = "radio"
CONF_CHILD_APPS = "apps"
CONF_VOICE_SENSORS = "voice_sensors"
CONF_YOUNGER_NAMES = "younger_names"
CONF_OLDER_NAMES = "older_names"

# Cameras a room's screen may show, once the home picks them (showing.py)
CONF_CAMERAS = "cameras"
CONF_CAMERA_PLAYERS = "players"
CONF_CAMERA_DASHBOARDS = "dashboards"
CONF_CAMERA_MINUTES = "minutes"
DEFAULT_CAMERA_MINUTES = 10

# Speaking without being asked: announcements and a welcome (announce_words.py)
CONF_ALOUD = "aloud"
CONF_QUIET_FROM = "quiet_from"
CONF_QUIET_TO = "quiet_to"
CONF_QUIET_ROOMS = "quiet_rooms"
CONF_WELCOME = "welcome"  # the sensors by the front door
DEFAULT_QUIET_FROM = "19:00:00"
DEFAULT_QUIET_TO = "07:00:00"

# The family's screen (board.py)
# Rooms that are really one space (spaces.py)
CONF_SHARED = "shared_space"

CONF_SCREEN = "screen"
CONF_SCREEN_ON = "on"
CONF_SCREEN_CALENDARS = "calendars"
CONF_SCREEN_MEALS = "meals"
CONF_SCREEN_CHORES = "chores"
CONF_SCREEN_SHOPPING = "shopping"
CONF_SCREEN_PINS = "pins"
CONF_SCREEN_WEATHER = "weather"
CONF_SCREEN_PLAYING = "playing"
CONF_SCREEN_PICTURE = "picture"
CONF_SCREEN_SEND = "picture_send"
CONF_SCREEN_SEND_TV = "picture_tv"
CONF_SCREEN_REST = "rest_after"
CONF_SCREEN_LOOK = "look"
CONF_SCREEN_DAYS = "special_days"
CONF_SCREEN_HOOKS = "hooks"
LOOKS = ("cork", "season", "framed")
DEFAULT_SCREEN_REST = 2

# A child with a frame on their wall (frames.py). Each is a part of the settings of its own
CHILD = "child_frame"
CONF_CHILD_NAME = "name"
CONF_CHILD_ROOM = "room"
CONF_CHILD_LAMPS = "lamps"
CONF_CHILD_DARK_FROM = "dark_from"
CONF_CHILD_DARK_UNTIL = "dark_until"

# Guests, on their own phones while they're in the house (guest_rules.py). The parts each kind
# of guest has are kept under that kind's own name
CONF_GUESTS = "guests"
CONF_GUESTS_ON = "on"
CONF_GUEST_ROOMS = "rooms"
CONF_GUEST_SHARED_ROOMS = "shared_rooms"
CONF_GUEST_THERMOSTATS = "thermostats"
CONF_GUEST_MINUTES = "heating_minutes"
CONF_GUEST_CALENDARS = "calendars"
CONF_GUEST_BEDTIMES = "bedtimes"
CONF_GUEST_CONTACTS = "contacts"
CONF_GUEST_ALLERGIES = "allergies"
CONF_GUEST_CHILDREN = "children"
CONF_GUEST_FOOD = "food"
CONF_GUEST_WIFI = "wifi_name"
CONF_GUEST_WIFI_PASSWORD = "wifi_password"
CONF_GUEST_LET_IN = "who_lets_in"
CONF_GUEST_PORT = "port"
CONF_GUEST_HOST = "address"
CONF_GUEST_CERTIFICATE = "certificate"
CONF_GUEST_CERTIFICATE_KEY = "certificate_key"
DEFAULT_GUEST_PORT = 8140

# A starting point for the boxes (levels.py). It's applied, not stored
CONF_LEVEL = "level"

# How many general questions a day may go to the model. Nought turns it off.
CONF_DAILY_LIMIT = "daily_limit"
DEFAULT_DAILY_LIMIT = 50

# The models the owner can pick from. One model answers every general question and
# does its own searching. Check a new one accepts what brain.py sends before adding
# it, and add its name to translations/en.json.
CONF_MODEL = "model"
DEFAULT_MODEL = "claude-haiku-5-5"
MODELS = (DEFAULT_MODEL, "claude-sonnet-5-6", "claude-opus-5-6")
MAX_TOKENS = 2048  # its thinking counts towards this too
TIMEOUT_SECONDS = 20.0
SEARCH_TIMEOUT_SECONDS = 40.0


def count_store_key(entry_id: str) -> str:
    """Where Home Assistant keeps the day's count of questions."""
    return f"{DOMAIN}.{entry_id}"

# Phones linked to home (home_link_door.py). Each is a part of the settings of its own, like a child
PHONE = "phone"
CONF_PHONE_PERSON = "person"
CONF_PHONE_ADULT = "adult"
CONF_PHONE_NAME = "name"
CONF_PHONE_KINDS = "kinds"
CONF_PHONE_THINGS = "things"
CONF_PHONES = "phone_link"
CONF_PHONES_ON = "on"
CONF_PHONES_SPOKEN = "spoken_rooms"
CONF_PHONES_WHO_COUNTS = "who_counts"
CONF_PHONES_TAKE_DOWN = "take_down"  # what to do now, and never kept

# The family's own services, for a linked phone (abilities.py)
CONF_SERVICES = "services"
CONF_SERVICES_COMING, CONF_SERVICES_DOWNLOADS, CONF_SERVICES_SCRIPTS = "coming", "downloads", "scripts"
