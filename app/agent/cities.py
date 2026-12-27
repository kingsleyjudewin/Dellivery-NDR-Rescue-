"""Which city a new address is in. The TMS's pincode lookup names none today (results/TMS_FINDINGS.md).

Whatever this returns is read back to the customer before anything is written.
"""
import unicodedata

NAMES = {
    "Delhi": "delhi|new delhi|दिल्ली|नई दिल्ली|டெல்லி|தில்லி", "Mumbai": "mumbai|bombay|मुंबई|मुम्बई|மும்பை",
    "Pune": "pune|पुणे|புனே", "Bengaluru": "bengaluru|bangalore|बेंगलुरु|बैंगलोर|பெங்களூரு|பெங்களூர்",
    "Hyderabad": "hyderabad|हैदराबाद|ஹைதராபாத்", "Chennai": "chennai|madras|चेन्नई|சென்னை",
    "Kolkata": "kolkata|calcutta|कोलकाता|கொல்கத்தா", "Lucknow": "lucknow|लखनऊ", "Patna": "patna|पटना",
    "Jaipur": "jaipur|जयपुर|ஜெய்ப்பூர்", "Coimbatore": "coimbatore|कोयंबटूर|கோயம்புத்தூர்|கோவை",
    "Ahmedabad": "ahmedabad|अहमदाबाद", "Agra": "agra|आगरा", "Amritsar": "amritsar", "Bhopal": "bhopal|भोपाल",
    "Chandigarh": "chandigarh", "Gurugram": "gurugram|gurgaon|गुरुग्राम", "Indore": "indore|इंदौर",
    "Kanpur": "kanpur|कानपुर", "Kochi": "kochi|cochin", "Ludhiana": "ludhiana", "Madurai": "madurai|மதுரை",
    "Mangaluru": "mangaluru|mangalore", "Mysuru": "mysuru|mysore|मैसूर|மைசூர்", "Nagpur": "nagpur|नागपुर",
    "Nashik": "nashik", "Noida": "noida|नोएडा", "Salem": "salem|சேலம்", "Surat": "surat|सूरत", "Thane": "thane",
    "Tiruchirappalli": "tiruchirappalli|trichy|திருச்சி", "Vadodara": "vadodara|baroda", "Varanasi": "varanasi",
    "Visakhapatnam": "visakhapatnam|vizag", "Warangal": "warangal",
}
ALIASES = {unicodedata.normalize("NFKC", alias): city for city, listed in NAMES.items() for alias in listed.split("|")}
# Only the pincode ranges inside each large city itself. A three-digit sorting district is wider than its
# city (400 also holds Thane and Navi Mumbai, 641 also Tiruppur), so outside these the customer is asked.
RANGES = (("Delhi", 110001, 110097), ("Lucknow", 226001, 226031), ("Jaipur", 302001, 302039),
          ("Mumbai", 400001, 400104), ("Pune", 411001, 411062), ("Hyderabad", 500001, 500100),
          ("Bengaluru", 560001, 560110), ("Chennai", 600001, 600118), ("Coimbatore", 641001, 641049),
          ("Kolkata", 700001, 700107), ("Patna", 800001, 800030))


def known(text: str) -> str | None:
    """The city, if the whole of `text` is one."""
    name = " ".join(w for w in unicodedata.normalize("NFKC", text).lower().replace(".", " ").split()
                    if w not in ("city", "शहर", "நகரம்"))
    return ALIASES.get(name)


def trailing(part: str) -> tuple[str, str | None]:
    """Split "MG Road Bengaluru" into the rest and the city. "Delhi Road" names no city."""
    words = part.split()
    for length in (2, 1):
        if len(words) > length and (city := known(" ".join(words[-length:]))):
            return " ".join(words[:-length]).rstrip(" -–—"), city
    return part, None


def in_range(pincode: str) -> str | None:
    return next((city for city, low, high in RANGES if low <= int(pincode) <= high), None)


def of(pincode: str, tms: str | None, named: str | None, old_pincode: str | None, old: str | None) -> str | None:
    """None means the customer has to be asked: nothing certain, or two sources that disagree."""
    by_pincode = tms or in_range(pincode) or (old if old_pincode == pincode else None)
    if named and by_pincode and (known(named) or named.casefold()) != (known(by_pincode) or by_pincode.casefold()):
        return None  # never choose between them for the customer
    return tms or named or by_pincode
