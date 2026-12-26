"""Is this a request to stop messaging? Decided here, so it works whether or not the model answers.

"yes"   opt the customer out.
"ask"   unclear: ask once, "Should we stop messaging you?".
"never" it uses the word "stop" about something else, so not even the model may opt them out.
None    nothing to do with it.
"""
import re

from app.agent.address import has_phrase, is_phrase, phrases, words

# English, between the refusal and the verb, only these may stand: "do not send me any more messages".
_BETWEEN = r"(?: (?:send|sending|me|us|any|anymore|more|these|this|such|again|further|ever|your|whatsapp|text|sms))*"
_EN = (r"\b(?:dont|do not|never|stop|quit){between} (?:text|texts|texting|message|messages|messaging|msg|msgs|sms|"
       r"contact|contacting|ping|pinging)\b").format(between=_BETWEEN)
_PATTERNS = [re.compile(p) for p in (
    _EN,
    r"\bno more (?:messages|msgs|texts|sms)\b",
    r"\b(?:remove|delete) my (?:number|no)\b",
    # Hinglish: the verb is required, so "message nahi aaya" is left alone.
    r"\b(?:message|messages|msg|msgs|sms)(?: \w+)? (?:mat|na|nahi|band) (?:bhej\w*|kar\w*|kijiye)\b",
    r"\b(?:mat bhej\w*|band kar\w*)(?: \w+)? (?:message|messages|msg|msgs|sms)\b",
    r"(?:मैसेज|मेसेज|संदेश|एसएमएस)(?: \S+)? (?:मत|न|ना|नहीं|बंद) (?:भेज|कर|कीज)",
    r"(?:மெசேஜ்|செய்தி|message|msg)\S*(?: \S+)? (?:அனுப்பாத|அனுப்ப வேண்டாம்|நிறுத்)",
    r"\b(?:message|msg)s?(?: \w+)? (?:anup+a(?:th|dh|d|t)\w*|(?:anup+a )?(?:venam|vendam)|niruth\w*)",
)]
_QUESTION_ABOUT_US = re.compile(r"\b(?:why|when) (?:did|do|have|has) (?:you|u) stop")
_OTHER_STOP = re.compile(r"\bwasting\b.*\btime\b|\bbus stop\b|\bstop calling\b|"
                         r"\bstop (?:the |this |my )?(?:delivery|order|parcel)\b")


def classify(text: str) -> str | None:
    if is_phrase(text, phrases("opt_out_exact")):
        return "yes"
    said = words(text)
    if _QUESTION_ABOUT_US.search(said):
        return "never"
    if has_phrase(text, phrases("opt_out_phrases")) or any(p.search(said) for p in _PATTERNS):
        # "stop messaging me and deliver tomorrow" asks for both: do not guess which they mean
        return "ask" if has_phrase(text, phrases("delivery_words", "days", "weekdays", "slots")) else "yes"
    if _OTHER_STOP.search(said):
        return "never"
    if has_phrase(text, phrases("abuse")):
        return None  # "you are useless, don't bother me" is closed politely, as before
    return "ask" if has_phrase(text, phrases("opt_out_unsure")) else None
