"""What may be said aloud. Replies go to a voice service, so none may carry a name, address or AWB."""
import re

from app.agent.privacy import LONG_NUMBER

ON_SCREEN = {"en": "Please read the message on your screen, and answer yes or no.",
             "hi": "कृपया अपनी स्क्रीन पर संदेश पढ़ें, और हाँ या ना में जवाब दें।",
             "hinglish": "Screen par message padhiye, aur haan ya na mein jawab dijiye.",
             "ta": "உங்கள் திரையில் உள்ள செய்தியைப் படித்து, ஆம் அல்லது இல்லை என்று சொல்லுங்கள்."}
BY_TEAM = {"en": "Our team will help you in the chat. Goodbye.",
           "hi": "हमारी टीम चैट में आपकी मदद करेगी। नमस्ते।",
           "hinglish": "Hamari team chat mein aapki madad karegi. Namaste.",
           "ta": "எங்கள் குழு அரட்டையில் உங்களுக்கு உதவும். வணக்கம்."}
TIME_UP = {"en": "The time for this call is over. Please continue in the chat. Goodbye.",
           "hi": "इस कॉल का समय पूरा हुआ। कृपया चैट में जारी रखें। नमस्ते।",
           "hinglish": "Is call ka time poora hua. Chat mein jaari rakhiye. Namaste.",
           "ta": "இந்த அழைப்பின் நேரம் முடிந்தது. அரட்டையில் தொடருங்கள். வணக்கம்."}
SAY_AGAIN = {"en": "Sorry, please say that again.",
             "hi": "माफ़ कीजिए, मैं समझ नहीं पाया। कृपया दोबारा कहें।",
             "hinglish": "Maaf kijiye, samajh nahi aaya. Ek baar phir boliye.",
             "ta": "மன்னிக்கவும், புரியவில்லை. மீண்டும் சொல்லுங்கள்."}
TYPE_IT = {"en": "Please do not say your address. Type it in the chat on your screen.",
           "hi": "कृपया अपना पता बोलें नहीं। उसे स्क्रीन पर चैट में लिखें।",
           "hinglish": "Apna address boliye nahi. Screen par chat mein type kijiye.",
           "ta": "உங்கள் முகவரியைச் சொல்ல வேண்டாம். திரையில் உள்ள அரட்டையில் தட்டச்சு செய்யுங்கள்."}
CHAT_NOW = {"en": "Please continue in the chat on your screen. Goodbye.",
            "hi": "कृपया अपनी स्क्रीन पर चैट में जारी रखें। नमस्ते।",
            "hinglish": "Screen par chat mein jaari rakhiye. Namaste.",
            "ta": "உங்கள் திரையில் உள்ள அரட்டையில் தொடருங்கள். வணக்கம்."}
NOTED = {"en": "We have noted this and will confirm in the chat.",
         "hi": "हमने इसे नोट कर लिया है और चैट में पुष्टि करेंगे।",
         "hinglish": "Humne note kar liya hai, chat mein confirm karenge.",
         "ta": "இதைக் குறித்துக்கொண்டோம், அரட்டையில் உறுதிப்படுத்துவோம்."}
STOP_ASK = {"en": "Should we stop contacting you?",
            "hi": "क्या हम आपसे संपर्क करना बंद कर दें?",
            "hinglish": "Kya hum aapse contact karna band kar dein?",
            "ta": "உங்களைத் தொடர்பு கொள்வதை நிறுத்தட்டுமா?"}
OKAY = {"en": "Okay.", "hi": "ठीक है।", "hinglish": "Theek hai.", "ta": "சரி."}
# Said on a call only. In the chat these words are left to the usual rules, which do not opt anyone out.
STOP_CALLING = ["stop calling", "stop calling me", "please stop calling", "please stop calling me",
                "stop calling me please"]
LANGUAGE_NAMES = {"en": "English", "hi": "Hindi", "hinglish": "Hindi", "ta": "Tamil"}


def in_language(lines: dict[str, str], language: str) -> str:
    return lines.get(language, lines["en"])


def private_values(case, pii: dict) -> list[str]:
    held = [case["awb"], case["city"], *pii.values(), *case["draft"].values(), *str(pii.get("name") or "").split()]
    keep = {"reschedule", "reattempt", "address", "prepaid", "morning", "afternoon", "evening", "rto"}
    return [v.casefold() for v in held if isinstance(v, str) and len(v) >= 4 and v not in keep
            and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", v)]


def safe(replies: list[str], private: list[str], language: str) -> str:
    """The replies as one thing to say, or a pointer to the screen if any of them holds something private."""
    said = " ".join(replies)
    folded = said.casefold()
    if re.search(r"\d{6}", said) or LONG_NUMBER.search(said) or any(value in folded for value in private):
        return in_language(ON_SCREEN, language)
    return said
