"""What the customer said, taken from the platform's speech-to-text and not from the voice agent's own account.

The agent's model fills "said" itself, so it could put a "yes" there that nobody spoke. Sarvam offers its call
transcript only after a call ends, so the words come from the other place its speech-to-text reports them: the
customer's chat page, live. Whoever holds the chat link can already type "yes" there, so this grants nothing new.
The words are used; "said" is only compared with them. Anything unclear means: ask again.
"""
import asyncio
import re
from collections import defaultdict

from app.agent import private
from app.agent.address import VOCAB, has_address_signal, has_phrase, made_of, normalise, parse_address, phrases

FRESH_SECONDS = 20  # older words were not an answer to what was just asked
KEPT = 50
REPEAT_SECONDS = 60  # a tool request sent again within this time gets the first answer again


class Heard:
    """Words waiting to be used, for one server process. A restart loses them, and the agent asks again."""

    def __init__(self):
        self._waiting: dict[str, list[tuple[float, str, int | None]]] = {}
        self._answers: dict[str, tuple[float, str, dict]] = {}
        self._failures: dict[str, int] = {}
        self.turns: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)  # one turn at a time per case

    def remember(self, call: str, said: str, answer: dict, now: float) -> None:
        for other in [k for k, v in self._answers.items() if v[0] < now - REPEAT_SECONDS]:
            del self._answers[other]
        self._answers[call] = (now, said, answer)

    def repeated(self, call: str, said: str, now: float) -> dict | None:
        """The answer already given to this same request. Only asked when nothing new has been heard."""
        at, asked, answer = self._answers.get(call, (0.0, None, None))
        return answer if asked == said and at >= now - REPEAT_SECONDS else None

    def failed(self, call: str) -> int:
        """How many turns in a row could not be used, counting this one."""
        self._failures[call] = self._failures.get(call, 0) + 1
        return self._failures[call]

    def understood(self, call: str) -> None:
        self._failures.pop(call, None)

    def add(self, case_id: str, words: str, now: float, message_id: int | None = None) -> None:
        for other in [k for k, v in self._waiting.items() if not v or v[-1][0] < now - FRESH_SECONDS]:
            del self._waiting[other]
        self._waiting.setdefault(case_id, []).append((now, words, message_id))
        del self._waiting[case_id][:-KEPT]

    def take(self, case_id: str, now: float) -> tuple[str, int | None]:
        """Everything recently heard and not yet used, then forgotten: no word answers two questions.

        With it, the id of the last saved message, which the replies will answer."""
        fresh = [(words, saved) for at, words, saved in self._waiting.pop(case_id, []) if at >= now - FRESH_SECONDS]
        return " ".join(words for words, _ in fresh), fresh[-1][1] if fresh else None


def _meaning(text: str) -> tuple:
    """The parts that can lead to a booking: yes or no, the day, the slot and any number."""
    text = normalise(text)
    groups = ["yes", "no", "negation", *(f"days.{d}" for d in VOCAB["days"]),
              *(f"weekdays.{d}" for d in VOCAB["weekdays"]), *(f"slots.{s}" for s in VOCAB["slots"])]
    found = {group for group in groups if has_phrase(text, phrases(group))}
    if found & {"no", "negation"}:
        found = found - {"negation"} | {"no"}
    # Containing a yes word is not saying yes: "okay wait" and a reported "yes" disagree
    found |= {f"only_{answer}" for answer in ("yes", "no") if made_of(text, phrases(answer))}
    return found, sorted(re.findall(r"\d+", text))


def agrees(heard: str, said: str) -> bool:
    return _meaning(heard) == _meaning(said)


def is_address(text: str) -> bool:
    """Addresses are typed, never taken from a call."""
    said = normalise(text)
    return bool(re.search(r"\d{6}", re.sub(r"[\s\-]", "", said)) or has_address_signal(said)
                or private.names_a_place(said) or parse_address(said).line1)
