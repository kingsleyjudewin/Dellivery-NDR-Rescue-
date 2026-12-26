"""Names and places of the customer and others never reach the model (audit: privacy). All data is made up."""
import pytest

from app.agent import privacy
from tests.test_service import run

CASE = dict(customer_name="Priya Sharma", line1="14, Lotus Villa, Kamal Street", places=("Ganesh temple",))


def sent(text, **case):
    return privacy.prepare(text, privacy.Case("CUSTOMER_NOT_REACHABLE", **(CASE | case))).masked or ""


# (message, the words that must not be sent)
LEAKS = [
    # the audit's own examples
    ("deliver to my office at Prestige Tech Park Whitefield", "Prestige Whitefield"),
    ("give it to Ramesh at Sharma Medicals, Gandhi Bazaar tomorrow", "Ramesh Sharma Gandhi"),
    ("I am Priya Sharma, come tomorrow", "Priya Sharma"),
    ("call me on nine eight seven six five four three two one zero", "nine eight seven"),
    ("my neighbour Suresh Iyer in Koramangala will take it", "Suresh Iyer Koramangala"),
    # English
    ("drop it at Green Meadows apartments tomorrow", "Green Meadows"),
    ("I am at Silver Heights, come in the evening", "Silver Heights"),
    ("my name is arjun menon, send it tomorrow", "arjun menon"),
    ("hand it to Kavita Rao tomorrow", "Kavita Rao"),
    ("the security guard Mohan will collect it", "Mohan"),
    ("come to Indiranagar tomorrow", "Indiranagar"),
    ("leave the parcel with my friend Deepak", "Deepak"),
    ("this is Farhan Qureshi speaking, not today", "Farhan Qureshi"),
    ("PRIYA will not be home, lotus is shut", "PRIYA lotus"),
    ("bring it to Orchid Enclave after lunch", "Orchid"),
    # Hindi
    ("कल शांति नगर में भेज देना", "शांति"),
    ("मेरा नाम अनीता वर्मा है, कल भेजो", "अनीता वर्मा"),
    ("पड़ोसी सुरेश को दे देना", "सुरेश"),
    ("भाई राकेश को पार्सल दे दो", "राकेश"),
    ("शिव मंदिर के सामने कल आना", "शिव"),
    ("गुलमोहर सोसायटी में शाम को आना", "गुलमोहर"),
    ("रमेश जी को दे देना", "रमेश"),
    ("अशोक मार्ग पर कल भेजें", "अशोक"),
    ("मैं सुनील बोल रहा हूँ, कल भेजो", "सुनील"),
    ("चौकीदार मोहन को दे दें", "मोहन"),
    # Hinglish
    ("kal Shanti Nagar mein bhej dena", "Shanti"),
    ("mera naam rohit gupta hai, kal bhejo", "rohit gupta"),
    ("padosi ramesh ko de dena", "ramesh"),
    ("suresh bhai ko de do parcel", "suresh"),
    ("shiv mandir wali gali mein kal aana", "shiv"),
    ("Gulmohar Society mein shaam ko aana", "Gulmohar"),
    ("watchman Mohan se le lena", "Mohan"),
    ("main Sunil bol raha hoon, kal bhejo", "Sunil"),
    ("sharma colony mein kal subah", "sharma"),
    ("dost vikas ko de dena kal", "vikas"),
    # Tamil
    ("நாளை காந்தி நகர் வாங்க", "காந்தி"),
    ("என் பெயர் கார்த்திக் ராஜா, நாளை அனுப்புங்கள்", "கார்த்திக்"),
    ("பக்கத்து வீட்டு சுரேஷ் கிட்ட கொடுங்க", "சுரேஷ்"),
    ("அண்ணன் ரமேஷ் கிட்ட கொடுங்க", "ரமேஷ்"),
    ("முருகன் கோவில் தெரு, நாளை மாலை", "முருகன்"),
    ("naalaiku Anna Nagar vaanga", "Anna"),
    ("en peru Karthik, naalaiku anuppunga", "Karthik"),
    ("pakkathu veetu Suresh kitta kudunga", "Suresh"),
    ("Lakshmi akka kitta kudunga", "Lakshmi"),
    ("watchman Murugan kitta kudunga", "Murugan"),
    # lower case, after a clue such as "give it to", "at", "in" or "ko de do"
    ("give it to ramesh", "ramesh"),
    ("i am at whitefield", "whitefield"),
    ("i live in bellandur, come tomorrow", "bellandur"),
    ("leave it with suresh tomorrow", "suresh"),
    ("ramesh ko de do", "ramesh"),
    ("parcel kavita ko kal de dena", "kavita"),
    ("whitefield mein kal aana", "whitefield"),
    ("रमेश को दे दो", "रमेश"),
    ("व्हाइटफील्ड में कल आना", "व्हाइटफील्ड"),
    ("ரமேஷிடம் கொடுங்க", "ரமேஷ"),
    ("ரமேஷுக்கு கொடுங்க", "ரமேஷ"),
    ("வேளச்சேரியில் இருக்கேன்", "வேளச்சேரி"),
    ("வேளச்சேரி பக்கம் வாங்க", "வேளச்சேரி"),
    ("naan velachery la irukken", "velachery"),
]
ORDINARY = [
    "I am in Chennai till Monday, come after that", "I will be at the office tomorrow", "I am busy today, not at home",
    "my brother will take it", "I had no cash, can I pay online?", "stop wasting my time", "I am at the hospital, send it later",
    "my neighbour will collect it", "you never came, this is very bad service", "can you come after 6 in the evening",
    "मैं कल घर पर नहीं रहूँगा", "पैसे नहीं थे, ऑनलाइन पेमेंट कर दूँ?", "मेरा भाई ले लेगा", "आप लोग आए ही नहीं",
    "kal ghar pe nahi hoon, parso aana", "mera bhai le lega", "dukaan band hai, shaam ko aana", "bus stop pe hoon",
    "நான் நாளைக்கு வீட்டில் இருக்க மாட்டேன்", "என் அண்ணன் வாங்கிக்கொள்வார்", "naalaiku veetla irukka maaten",
    "come in the morning", "call me at least an hour before", "i am in a meeting now", "give it to my brother",
    "give it to the security guard", "kal shaam mein aana", "order ko kal de dena", "isko mere bhai ko de do",
    "दोपहर में आना", "भाई को दे दो", "காலையில் கொண்டு வாங்க", "மாலையில் வாங்க", "அண்ணனிடம் கொடுங்க", "நான் வீட்டில் இருப்பேன்",
]


@pytest.mark.parametrize("text, secret", LEAKS)
def test_no_name_or_place_reaches_the_model(text, secret):
    model_sees = sent(text).lower()
    assert not [word for word in secret.lower().split() if word in model_sees]


@pytest.mark.parametrize("text", ORDINARY)
def test_ordinary_messages_reach_the_model_unchanged(text):
    assert sent(text) in (text, "") and (sent(text) or text == "stop wasting my time")


def test_the_stored_address_and_name_are_hidden_in_any_case():
    model_sees = sent("is KAMAL still the one? ask priya about the ganesh side").lower()
    assert not {"kamal", "priya", "ganesh"} & set(model_sees.split())


def test_the_landmark_we_saved_is_hidden_from_later_messages(empty_database):
    async def scenario(w):
        case, _ = await w.start(reason="ADDRESS_ISSUE")
        await w.say(case, "Flat 4B, MG Road, near Kaveri Bakery, 560038")
        await w.say(case, "yes")
        await w.say(case, "how will you find kaveri")
        assert w.script.seen and "kaveri" not in w.script.seen[-1].lower()

    run(empty_database, scenario)
