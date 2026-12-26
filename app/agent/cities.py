"""Which city a new address is in. The TMS's pincode lookup names none today (docs: TMS findings).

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
# India Post's sorting districts (the first three digits) for the large cities.
AREAS = {"110": "Delhi", "226": "Lucknow", "302": "Jaipur", "400": "Mumbai", "411": "Pune", "500": "Hyderabad",
         "560": "Bengaluru", "600": "Chennai", "641": "Coimbatore", "700": "Kolkata", "800": "Patna"}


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


def of(pincode: str, tms: str | None, named: str | None, old_pincode: str | None, old: str | None) -> str | None:
    """None means the customer has to be asked: the old city is kept only within the same pincode area."""
    same_area = old_pincode and old_pincode[:3] == pincode[:3]
    return tms or named or AREAS.get(pincode[:3]) or (old if same_area else None)
