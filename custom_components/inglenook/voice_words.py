"""Fixed lines said by the conversation entity itself. They live here, away from
Home Assistant, so that manner.py and the fast tests can read them."""

NOT_FROM_HERE = "I can't find that, or it isn't something I can do from in here."
WHAT_TO_DO = "I'm not sure what you'd like me to do that to. Could you say which one?"
TOO_LONG = "That's a lot for me to take in at once. Could you say it in a sentence?"
DAY_OFF = "I can't see the calendar from here. It can be switched on in Inglenook's settings"
NO_MEALS = "I can't see a meal plan from here. A calendar of meals can be picked in Inglenook's settings"
NO_TV = "I can't find a TV that I can use. It has to be shown to Assist in Home Assistant"
HALF_DONE = "I may only have done half of that. Could you check?"
LIST_NOT_READ = "I couldn't get to the shopping list, so I haven't changed it."
LIST_NOT_SAVED = "I couldn't save all of that to the shopping list. Could you check it?"
NOT_ON_THE_LIST = "I can't see that on the shopping list."
KEEP_ASKING = "All right, I'll keep asking."
NOT_GUARDED = (
    "I've stopped, because something in Home Assistant could let a request get past my rules. "
    "Look in Home Assistant's settings, where it says what to repair"
)
NOT_AT_HOME = (
    "I only work with a voice and speech recognition that run at home. One of mine "
    "doesn't. Change it in Home Assistant, under Voice assistants"
)
