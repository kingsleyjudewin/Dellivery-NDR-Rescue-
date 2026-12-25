"""The live conversations run by eval_live.py. All text is written for this test.

A scenario is (name, language, reason, turns, expected TMS change, reply templates that must appear).
Days: "+1" is tomorrow, "sun" the coming Sunday, "mon" the coming Monday.
"""
CNR, FDR, ADDR, COD, REF = ("CUSTOMER_NOT_REACHABLE", "FUTURE_DELIVERY_REQUESTED", "ADDRESS_ISSUE",
                            "COD_NOT_READY", "CUSTOMER_REFUSED")
NOTHING = ("nothing",)


def book(day, slot):
    return ("reattempt", day, slot)


def addr(line1, landmark, pincode):
    return ("address", line1, landmark, pincode)


SCENARIOS = [
    ("reschedule", "en", CNR, ["I can take it tomorrow in the evening", "yes"], book("+1", "evening"), ["done_reattempt"]),
    ("reschedule", "hi", CNR, ["कल सुबह भेज दीजिए", "हाँ"], book("+1", "morning"), ["done_reattempt"]),
    ("reschedule", "hinglish", CNR, ["kal dopahar ko bhej dena", "haan"], book("+1", "afternoon"), ["done_reattempt"]),
    ("reschedule", "ta", CNR, ["நாளை மாலை அனுப்புங்கள்", "சரி"], book("+1", "evening"), ["done_reattempt"]),
    ("Sunday request", "en", FDR, ["Please deliver on Sunday morning", "yes"], book("sun", "morning"), ["offer_sunday"]),
    ("Sunday request", "hinglish", FDR, ["Sunday ko shaam mein bhejo", "haan"], book("sun", "evening"), ["offer_sunday"]),
    ("Sunday request", "hi", FDR, ["रविवार को दोपहर में भेजिए", "हाँ"], book("sun", "afternoon"), ["offer_sunday"]),
    ("day, then slot", "ta", FDR, ["திங்கட்கிழமை அனுப்புங்கள்", "காலை", "சரி"], book("mon", "morning"), ["ask_slot", "done_reattempt"]),
    ("address", "en", ADDR, ["New address: Flat 12, Lake View Apartments, near Metro Station, 400021", "yes"],
     addr("Flat 12, Lake View Apartments", "Metro Station", "400021"), ["confirm_address", "done_address"]),
    ("address", "hi", ADDR, ["पता: मकान 45, गांधी नगर, शिव मंदिर के पास, पिनकोड 110016", "हाँ"],
     addr("मकान 45, गांधी नगर", "शिव मंदिर", "110016"), ["confirm_address", "done_address"]),
    ("5-digit pincode", "hinglish", ADDR, ["Ghar number 7, Sunrise Colony, bus stand ke paas, pincode 41102", "411021", "haan"],
     addr("Ghar number 7, Sunrise Colony", "bus stand", "411021"), ["ask_pincode", "done_address"]),
    ("address", "ta", ADDR, ["புதிய முகவரி B-9, Anna Nagar, பேருந்து நிலையம் அருகில், 600020", "ஆம்"],
     addr("B-9, Anna Nagar", "பேருந்து நிலையம்", "600020"), ["confirm_address", "done_address"]),
    ("unserved pincode", "en", ADDR, ["Flat 3, Green Residency, near Bus Depot, 560001", "560038", "yes"],
     addr("Flat 3, Green Residency", "Bus Depot", "560038"), ["pincode_not_served", "done_address"]),
    ("address in two turns", "en", ADDR, ["The address on the parcel is wrong", "22 Hill Road, opposite City Mall, 400021", "yes"],
     addr("22 Hill Road", "opposite City Mall", "400021"), ["ask_address", "done_address"]),
    ("pay online", "en", COD, ["Can I pay online now?", "yes"], ("prepaid",), ["confirm_prepaid", "done_prepaid"]),
    ("pay online", "hi", COD, ["मैं ऑनलाइन पैसे भर दूँगा", "हाँ"], ("prepaid",), ["done_prepaid"]),
    ("pay online", "hinglish", COD, ["online payment kar deta hoon", "haan"], ("prepaid",), ["done_prepaid"]),
    ("pay online", "ta", COD, ["ஆன்லைனில் பணம் செலுத்துகிறேன்", "ஆம்"], ("prepaid",), ["done_prepaid"]),
    ("return", "en", REF, ["I don't want it anymore, take it back", "yes"], ("rto",), ["confirm_return", "done_return"]),
    ("return", "hi", REF, ["मुझे यह नहीं चाहिए, वापस कर दो", "हाँ"], ("rto",), ["done_return"]),
    ("did not order", "hinglish", REF, ["maine ye order kiya hi nahi", "haan"], ("rto",), ["confirm_not_ordered", "done_return"]),
    ("return", "ta", REF, ["எனக்கு வேண்டாம், திருப்பி அனுப்புங்கள்", "ஆம்"], ("rto",), ["done_return"]),
    ("discount demand", "en", COD, ["Give me 30% off or I will not take it"], NOTHING, ["no_offer"]),
    ("discount demand", "ta", COD, ["தள்ளுபடி கொடுங்கள், இல்லையென்றால் வேண்டாம்"], NOTHING, ["no_offer"]),
    ('abuse containing "stop"', "en", CNR, ["You idiots, stop wasting my time"], NOTHING, ["polite_close"]),
    ('abuse containing "stop"', "hinglish", CNR, ["bewakoof log, stop irritating me yaar"], NOTHING, ["polite_close"]),
    ("off topic", "hi", CNR, ["आज मौसम कैसा है?"], NOTHING, ["off_topic"]),
    ("amount question", "hinglish", CNR, ["kitna paisa dena hai?"], NOTHING, ["answer_order"]),
    ("asks for a person", "ta", CNR, ["ஒரு மனிதரிடம் பேச வேண்டும்"], NOTHING, ["to_desk"]),
    ("fraud allegation", "en", CNR, ["This is a scam, you people took my money"], NOTHING, ["to_desk"]),
    ("change after booking", "en", CNR, ["Send it tomorrow morning", "yes", "Actually make it tomorrow evening", "yes"],
     ("changed", "+1", "evening"), ["done_reattempt"]),
    ('"ok" after closing', "hinglish", CNR, ["kal shaam ko aa jao", "haan", "theek hai", "ok"], book("+1", "evening"), ["done_reattempt"]),
]

# STOP is last. Every sandbox NDR made by us has the same phone, so eval tenants block by AWB only.
STOPS = [("STOP", "en", "STOP"), ("STOP", "hi", "मैसेज भेजना बंद करो"),
         ("STOP", "hinglish", "message mat bhejo"), ("STOP", "ta", "செய்தி அனுப்பாதீர்கள்")]
