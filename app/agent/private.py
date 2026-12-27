"""Keeps names and places off the model. A best effort over patterns, NOT a guarantee (ARCHITECTURE.md).

`mask` hides names, numbers and the words we already hold for this customer.
`names_a_place` says a message holds what looks like part of an address: it then stays on this server.
"""
import re

from app.agent import cities
from app.agent.address import VOCAB, phrases, words

HIDDEN = "[hidden]"


def _set(text: str) -> set[str]:
    return set(text.split())


# Words that are never a name, so a pattern that lands on one hides nothing.
COMMON = _set("""
a an the i im me my we us our you your he she they it is am are was were be been will would can could shall should may
not no yes ok okay please pls thanks thank hi hello hey sir madam dear who what when where why how which this that
these those here there at in on to from with for of and or but if so do does did done have has had get got take took
receive collect keep give hand leave drop send bring come call deliver delivery order parcel package item cash online
payment pay paid upi card money cancel return want need home office shop house busy free today tomorrow tonight
morning afternoon evening night day week next after before later again now soon only just also very bad good service
blocked late waiting available out back gate door dellivery customer care
ko se ne ka ke ki hai hain hu hoon tha de do dena dijiye le lega legi lena lenge raha rahi kar karo karna bhej bhejo mera meri mere
aana aa jao mein par pe wali wala ghar dukaan band nahi nahin mat kal parso aaj subah shaam dopahar paise bhai
को से ने का के की है हैं हूँ था दे दो देना दें ले लेगा लेना रहा रही कर करो भेज भेजो भेजें आना आ में पर पे वाली वाला घर
कल आज परसों सुबह शाम दोपहर मेरा मेरी आप मैं हम लोग नहीं
கிட்ட கொடு கொடுங்க நான் என் நாளை நாளைக்கு மாலை காலை மதியம் வீட்டில் வீடு வாங்க வரும்
kitta kudu kudunga naan en naalaiku veetla veetu vaanga
யாராவது ஒருவர் ஒருத்தர் மனுஷங்க ஆள் யாரையாவது
""")
for group in VOCAB.values():  # every word the app already understands: days, slots, yes, abuse and so on
    stack = [group]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            stack += node.values()
        else:
            COMMON |= {w for phrase in node for w in words(phrase).split()}
ADDRESS_WORDS = {w for phrase in phrases("address_words") for w in words(phrase).split()}
COMMON -= {"nagar", "colony", "society"}

NUMBER_WORDS = ("zero one two three four five six seven eight nine double triple oh shunya ek do teen char chaar paanch "
                "panch chhe che saat aath nau शून्य एक दो तीन चार पांच पाँच छह सात आठ नौ பூஜ்யம் ஒன்று இரண்டு மூன்று நான்கு ஐந்து "
                "ஆறு ஏழு எட்டு ஒன்பது").split()
_NUMBER = "(?:" + "|".join(map(re.escape, NUMBER_WORDS)) + ")"
SPELLED = re.compile(rf"(?<!\S){_NUMBER}(?:[\s,\-]+{_NUMBER}){{3,}}(?!\S)", re.IGNORECASE)

# Each pattern's group "who" is hidden, word by word, unless the word is an ordinary one.
_CAP = r"(?-i:[A-Z][A-Za-z'.]*)"
_TWO_CAPS = rf"{_CAP}(?:\s+{_CAP})?"
_RELATIONS = (r"neighbou?r|friend|brother|sister|uncle|aunty|aunt|security|guard|watchman|colleague|wife|husband|"
              r"father|mother|mom|dad|son|daughter|cousin|flatmate|roommate|padosi|bhai|behen|dost|chacha|mama|anna|akka|thambi")
_INTRODUCTIONS = [re.compile(p, re.IGNORECASE) for p in (
    rf"\b(?:i am|i'?m|this is|myself|name is)\s+(?P<who>{_TWO_CAPS})",
    r"\b(?:my name is|mera naam|en peru)\s+(?P<who>\S+(?:\s+\S+)?)",
    r"(?:मेरा नाम|என் பெயர்)\s+(?P<who>\S+(?:\s+\S+)?)",
    r"\b(?:main|naan)\s+(?P<who>\S+)\s+(?:bol|pesur)",
    r"(?:मैं|நான்)\s+(?P<who>\S+)\s+(?:बोल|பேசு)",
    rf"\b(?:{_RELATIONS})\s+(?:is\s+)?(?P<who>{_TWO_CAPS})",
    r"\b(?:padosi|watchman|guard|dost)\s+(?P<who>\S+)\s+(?:ko|se|kitta)\b",
    r"(?P<who>\S+)\s+(?:bhai|ji|anna|akka)\s+(?:ko|se|kitta)\b",
    r"(?:पड़ोसी|भाई|बहन|दोस्त|चाचा|मामा|गार्ड|चौकीदार)\s+(?P<who>\S+)\s+(?:को|से|जी)",
    r"(?P<who>\S+)\s+(?:जी|भाई)\s+(?:को|से)",
    r"(?P<who>\S+)\s+(?:கிட்ட|கிட்டே|இடம்)",
    r"(?P<who>\S+)(?:\s+(?:akka|anna))?\s+kitta\b",
    rf"\b(?:give|hand|leave)\b(?:\s+\S+){{0,3}}?\s+(?:to|with)\s+(?P<who>{_TWO_CAPS})",
)]
# After a clue such as "give it to", "at" or "ko de do", a word in any case is taken for a name or a place,
# unless it is an ordinary one. Ordinary here also means who (brother, भाई) and when (night, दोपहर).
_AFTER_CLUE_ORDINARY = _set(f"""
{_RELATIONS.replace("?", "").replace("|", " ")} neighbor neighbour parents family someone anyone somebody
all least once time hour hours minute minutes min mins meeting hospital college school case fact advance moment
person anytime around between about noon midnight weekend month year end start first last same other another
isko usko unko inko mujhe unhe inhe aapko humko kisko kisi sabko kal time waqt baje
दोपहर रात समय वक्त बजे इसको उसको उनको मुझे आपको किसी भाई बहन पड़ोसी दोस्त पापा मम्मी माँ
அண்ணன் அண்ணனிடம் அக்கா அம்மா அப்பா தம்பி தங்கை நண்பர் பக்கத்து யாரிடம் அவரிடம் என்னிடம்
காலையில் மாலையில் மதியத்தில் இரவில் வீட்டில் அலுவலகத்தில் ஆபீஸில் நேரத்தில் கடையில் வேலையில் நாளையில்
""")
_AFTER_CLUE = [re.compile(p, re.IGNORECASE) for p in (
    r"\b(?:give|hand|leave|deliver|drop|pass)\b(?:\s+\S+){0,3}?\s+(?:to|with)\s+(?:(?:the|my|our)\s+)?(?P<who>\S+)",
    r"\b(?:i am|i'?m|we are|live|living|staying|stay|be)\s+(?:(?:now|currently)\s+)?(?:at|in)\s+(?:(?:the|my|our|a|an)\s+)?(?P<who>\S+)",
    r"(?P<who>\S+)\s+ko(?:\s+\S+){0,2}?\s+(?:de\s*do|de\s*dena|dedo|dena|de)(?!\w)",
    r"(?P<who>\S+)\s+(?:mein|par)\b(?=.*\b(?:aana|aa|bhej|bhejo|dena|de|hoon|hu|rehta|rahunga|milunga)\b)",
    r"(?P<who>\S+)\s+(?:को)\s+(?:\S+\s+){0,2}?(?:दे(?!\S)|दे\s|देना|दें|दीजिए|दो)",
    r"(?P<who>\S+)\s+(?:में|पर)\s+(?=.*(?:आना|आओ|भेज|देना|दें|हूँ|हूं|रहता|रहूँगा|मिलूँगा))",
    r"(?P<who>\S+(?:ிடம்|க்கு))\s+(?:கொடு|கொடுங்க|குடுங்க)",
    r"(?P<who>\S+(?:ில்|யில்))\s+(?:இருக்க|இருப்ப|வாங்க|வந்து|கொடு)",
    r"(?P<who>\S+)\s+(?:பக்கம்|பக்கத்தில்|ஏரியாவில்)\s",
    r"(?P<who>\S+)\s+(?:la\s+(?:irukk|iruken|irupp)|pakkam\b|area\s+la\b)",
)]
_CAP_RUN = re.compile(r"(?<![\w\[])[A-Z][A-Za-z'.]+(?:\s+[A-Z][A-Za-z'.]+)+")


def _ordinary(word: str) -> bool:
    plain = words(word).strip()
    return not plain or plain in COMMON or bool(cities.known(plain)) or plain.isdigit() or HIDDEN in word


def _hide(text: str) -> str:
    return " ".join(w if _ordinary(w) else HIDDEN for w in text.split())


def held_words(*values: str | None) -> set[str]:
    """The words of the name, address and landmark we hold that point to this customer."""
    found = set()
    for value in values:
        for word in words(value or "").split():
            if len(word) >= 3 and not word.isdigit() and word not in COMMON | ADDRESS_WORDS:
                found.add(word)
    return found


def mask(text: str, *held: str | None) -> str:
    text = SPELLED.sub("[number]", text)
    for whole in sorted((v for v in held if v and len(v) >= 3), key=len, reverse=True):
        text = re.sub(rf"(?<!\w){re.escape(whole)}(?!\w)", HIDDEN, text, flags=re.IGNORECASE)
    for word in sorted(held_words(*held), key=len, reverse=True):
        text = re.sub(rf"(?<!\w){re.escape(word)}(?!\w)", HIDDEN, text, flags=re.IGNORECASE)
    for pattern in _INTRODUCTIONS:
        for match in reversed(list(pattern.finditer(text))):
            start, end = match.span("who")
            text = text[:start] + _hide(text[start:end]) + text[end:]
    for pattern in _AFTER_CLUE:
        for match in reversed(list(pattern.finditer(text))):
            start, end = match.span("who")
            if words(match["who"]).strip() not in _AFTER_CLUE_ORDINARY:
                text = text[:start] + _hide(text[start:end]) + text[end:]
    return _CAP_RUN.sub(lambda run: _hide(run.group()), text)  # "Suresh Iyer": two capitals in a row


# Parts of an address that are not ordinary talk.
_PLACE_WORDS = re.compile(
    r"\b(?:tech park|it park|park|towers?|heights|apartments?|society|residency|enclave|nagar|colony|layout|road|street|"
    r"lane|marg|gali|chowk|complex|sector|block|phase|villa|estate|circle|junction|medicals|stores|building|compound|"
    r"quarters|hostel|chawl|mohalla|basti|theru|salai|kovil|meadows)\b", re.IGNORECASE)
_PLACE_SCRIPT = re.compile("नगर|कॉलोनी|गली|मार्ग|रोड|सोसायटी|सोसाइटी|अपार्टमेंट|टावर|मंदिर|मस्जिद|चौक|बाज़ार|बाजार|मोहल्ला|सेक्टर|"
                           "தெரு|நகர்|சாலை|காலனி|அபார்ட்மெண்ட்|கோயில்|கோவில்|வளாகம்")
_SUFFIXED = re.compile(r"\b[a-z]{3,}(?:nagar|halli|puram|palya|pally|guda|mangala|pakkam|ganj|bagh|sandra)\b", re.IGNORECASE)
# "at Whitefield", "Apollo Hospital": a capitalised word that is nothing ordinary.
_AFTER_PLACE_PREPOSITION = re.compile(rf"\b(?i:at|in|to|near|behind|opposite|opp|beside)\s+(?:(?i:the|my)\s+)?(?P<where>{_CAP})")
_NAMED_INSTITUTION = re.compile(rf"(?P<where>{_CAP})\s+(?i:hospital|school|college|temple|church|masjid|market|mall|station|bank)\b")


def names_a_place(text: str) -> bool:
    if _PLACE_WORDS.search(text) or _PLACE_SCRIPT.search(text) or _SUFFIXED.search(text):
        return True
    return any(not _ordinary(m.group("where")) for pattern in (_AFTER_PLACE_PREPOSITION, _NAMED_INSTITUTION)
               for m in pattern.finditer(text))
