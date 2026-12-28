"""Earlier questions, kept for a few minutes so the next one can follow on.

"Find a pancake recipe", then "next step". The model remembers nothing between
calls, so the last few questions and answers are sent again each time. They are
kept in memory only, for one speaker, in the form that was sent, with private
words already hidden. Nothing is written to disk.

The timing is in conversation.py, which forgets a talk once it has gone quiet.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .shield import Shield

KEEP_SECONDS = 5 * 60
MAX_TURNS = 6


@dataclass(frozen=True)
class Turn:
    """One question and its answer, as they went to and came from the model."""

    question: str
    answer: str


@dataclass
class _Talk:
    shield: Shield
    turns: list[Turn] = field(default_factory=list)


class FollowUps:
    """The talk each speaker is having."""

    def __init__(self) -> None:
        self._talks: dict[str, _Talk] = {}

    def shield(self, speaker: str) -> Shield | None:
        """The shield this talk is using, so Sam stays Person A all through it."""
        talk = self._talks.get(speaker)
        return talk.shield if talk else None

    def asked_something(self, speaker: str) -> bool:
        """Did the last answer end by asking? Only then does a bare "yes" mean anything."""
        talk = self._talks.get(speaker)
        return bool(talk and talk.turns and talk.turns[-1].answer.rstrip().endswith("?"))

    def earlier(self, speaker: str, question: str) -> list[Turn]:
        """What to send before this question, oldest first.

        Each question was fine to send alone. "Weather in Brighton" and "what
        should Person A wear" together would say where someone is, so this stops
        at the first turn that would tie a person to a place."""
        talk = self._talks.get(speaker)
        going: list[Turn] = []
        for turn in reversed(talk.turns if talk else []):
            words = [question, *(text for t in (turn, *going) for text in (t.question, t.answer))]
            if talk.shield.ties_someone_to_a_place(words):
                break
            going.insert(0, turn)
        return going

    def remember(self, speaker: str, shield: Shield, turn: Turn) -> None:
        """Add a turn. Aliases belong to one shield, so another starts a new talk."""
        talk = self._talks.get(speaker)
        if talk is None or talk.shield is not shield:
            talk = self._talks[speaker] = _Talk(shield)
        talk.turns = [*talk.turns, turn][-MAX_TURNS:]

    def forget(self, speaker: str) -> None:
        self._talks.pop(speaker, None)
