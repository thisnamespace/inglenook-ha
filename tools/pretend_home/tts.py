"""A voice that runs at home and says nothing. Pick it as the text-to-speech of the voice
assistant that uses Inglenook, since Inglenook won't speak in another room without one."""
from homeassistant.components.tts import TextToSpeechEntity


class Voice(TextToSpeechEntity):
    _attr_name, _attr_unique_id = "Pretend voice", "pretend_voice"
    _attr_supported_languages, _attr_default_language = ["en", "en-GB"], "en"

    async def async_get_tts_audio(self, message, language, options):
        return "mp3", b"silence"


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([Voice()])
