"""Rule-based understanding of customer messages in English, Hindi, Hinglish and Tamil.

Rules handle the common, high-stakes cases deterministically (STOP, abuse, slot/day, pincode, yes/no).
Anything the rules cannot place goes to the optional LLM fallback (with PII masked) or to the ops desk.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, timedelta

DEV = "\u0900-\u097F"
TAM = "\u0B80-\u0BFF"


def _w(word: str) -> str:
    """Word boundary that also works for Devanagari / Tamil (where \\b is unreliable)."""
    return rf"(?<![\w{DEV}{TAM}]){word}(?![\w{DEV}{TAM}])"


def _any(*words: str) -> re.Pattern:
    return re.compile("|".join(_w(w) for w in words), re.I)


# ---- language ---------------------------------------------------------------------------------
HINGLISH_TOKENS = {
    "haan", "han", "nahi", "nahin", "kal", "parso", "parson", "aaj", "subah", "subha", "shaam", "dopahar",
    "bhej", "bhejo", "karo", "kar", "hai", "hoon", "tha", "thi", "ghar", "mein", "main", "mai", "ko", "ke",
    "paas", "kripya", "chahiye", "chahie", "bhaiya", "aa", "jao", "do", "dena", "galat", "sahi", "theek",
    "karni", "karna", "karne", "sakti", "sakata", "kijiye", "kijiyega", "deejiye", "dijiye", "bhijva", "bhijwa", "badalna", "badalni",
    "badal", "chahti", "chahta", "vala", "wala", "wali", "vali", "ussi", "usi", "wohi", "vohi", "yeh", "ye", "jo", "pe", "par",
    "thik", "wapas", "dunga", "dungi", "denge", "dega", "degi", "dijiye", "dijiyega", "karunga", "karungi", "karenge", "karwa", "krna", "lunga", "lungi", "chahunga", "chahungi", "dobara", "dobaara", "fir", "bhejiye", "bhejiyega", "bhijwa", "le", "kya", "kyun", "baar", "pagal", "bekaar", "bekar", "dimaag", "mat", "khao", "abhi",
    "pay", "karta", "sakta", "toh", "pehle", "phir", "lunga", "ek", "accha", "batao", "kaun", "jeeta",
    "bhejna", "band", "maine", "aap", "aapka", "apna", "mera", "meri", "mujhe", "tum", "log", "nahi", "ab",
}
EN_TOKENS = {
    "the", "is", "are", "i", "my", "you", "please", "it", "to", "a", "and", "was", "not", "can", "will", "day",
    "tomorrow", "evening", "morning", "afternoon", "address", "wrong", "pincode", "near", "landmark", "want",
    "deliver", "come", "never", "ordered", "cancel", "return", "pay", "online", "cash", "did", "have", "me",
    "this", "that", "with", "for", "of", "in", "on", "missed", "call", "travelling", "sorry", "after", "today",
    "no", "what", "good", "phone", "recommend", "cricket", "score", "people", "useless", "time", "link",
}
EN_FUNCTION = {"the", "is", "are", "i", "my", "you", "it", "to", "a", "and", "was", "not", "can", "will", "this", "that", "with",
               "for", "of", "in", "on", "have", "did", "me", "please", "want", "would", "could", "should"}
# English words that Hindi/Tamil speakers use inside their own sentences: on their own they say nothing about the language
LOANWORDS = {"change", "landmark", "address", "pincode", "pin", "code", "flat", "house", "plot", "road", "street", "ok", "okay", "cancel", "pay",
             "online", "upi", "cash", "delivery", "order", "time", "date", "slot", "sms", "otp", "number", "phone", "call", "whatsapp"}
AMBIGUOUS_SHORT = {"yes", "ok", "okay", "correct", "stop", "no", "sure", "confirm", "thanks", "thank", "you", "yep", "yeah"}


_ADDR_WORDS = re.compile(r"(?i)\b(?:road|rd|street|st|block|phase|stage|cross|nagar|layout|apartments?|apts?|flat|house|sector|colony|society|"
                         r"lane|avenue|floor|tower|villa|residency|enclave|main)\b")


def _looks_like_address(text: str) -> bool:
    return bool(re.search(r"(?<!\d)\d{6}(?!\d)", text) and _ADDR_WORDS.search(text)) or \
        bool(re.search(r"(?i)\b\d+(?:st|nd|rd|th)?\s+main\b|\bmain\s+(?:road|rd|street|st|cross|gate|bazaar)\b", text))


def detect_language(text: str) -> str | None:
    """hi / ta / hinglish / en, or None when the message is too short or ambiguous to tell."""
    if not re.search(f"[{TAM}{DEV}]", text) and FIELD.match(text.strip()):
        return None   # "House No: 24B" / "PIN Code: 641012" are address fields, not a choice of language
    # "5th Main Road" / "Main Rd" is a street, not the Hindi word "main" (= I)
    text = re.sub(r"(?i)\b\d+(?:st|nd|rd|th)?\s+main\b|\bmain\s+(?:road|rd|street|st|cross|gate|bazaar|block)\b", " ", text)
    if re.search(f"[{TAM}]", text):
        return "ta"
    if re.search(f"[{DEV}]", text):
        return "hi"
    toks = re.findall(r"[a-zA-Z']+", text.lower())
    if not toks:
        return None
    if any(t in HINGLISH_TOKENS for t in toks if t not in {"do", "to", "a", "me", "pay", "no", "ok", "he", "so"}):
        # "do"/"pay" are also English words; require another hinglish signal for those
        strong = [t for t in toks if t in HINGLISH_TOKENS and t not in {"do", "to", "a", "me", "pay", "no", "ok", "kar", "le", "ek", "log"}]
        if strong:
            return "hinglish"
    if all(t in AMBIGUOUS_SHORT or t in LOANWORDS for t in toks):
        return None
    if "kar" in toks and any(t in ("do", "dena", "lo", "lena") for t in toks) and not any(t in EN_FUNCTION for t in toks):
        return "hinglish"                      # "order cancel kar do": an English noun plus a Hindi verb is still Hinglish
    if any(t in EN_TOKENS for t in toks):
        return "en"
    return None


# ---- lexicons ---------------------------------------------------------------------------------
STOP_STRICT = re.compile(r"^\W*(stop|unsubscribe|opt[\s-]?out|रुको|बंद|நிறுத்து|ரத்து)\W*$", re.I)
OPT_OUT_LOOSE = re.compile(
    r"(?i)(stop (messag|text|send|contact|call|whatsapp)|do not (message|contact|text)|don'?t (message|contact|text)|"
    r"unsubscribe|message (mat|na) (bhejo|karo)|stop bhejna band|bhejna band karo|msg band|"
    r"मैसेज (मत|न) (भेजो|करो|भेजें)|संदेश (मत|न) भेज|(मैसेज|संदेश|मैसेज).{0,12}बंद|बंद करो|मत भेजो|mat bhejo|nahi bhejna|நிறுத்து|செய்தி அனுப்ப ?வேண்டாம்|மெசேஜ் அனுப்ப ?வேண்டாம்)"
)

HUMAN_REQUEST = re.compile(
    r"(?i)(speak|talk|connect|transfer)\w*\s+(to|with)\s+(a\s+|an\s+|the\s+)?(human|person|agent|executive|manager|someone|representative|support)|"
    r"\b(human|real person|customer care|customer support|call me|call back|phone me|give me a call)\b|"
    r"insaan se|kisi se baat|call kar(o|na|iye)|मुझे कॉल|इंसान से|किसी से बात|कॉल करो|கால் பண்ணுங்க|அழைக்கவும்|மனிதரிடம்")

ABUSE = re.compile(
    "|".join([
        r"idiot", r"useless", r"stupid", r"worst (company|service)", r"go to hell", r"shut up", r"fuck", r"bastard",
        r"scam(mers)?\b", r"wasting my time", r"rubbish", r"morons?", r"jerks?", r"pagal", r"bekaar", r"bekar",
        r"dimaag mat khao", r"harami", r"kutta", r"kamine", r"bakwas", r"chutiy", r"madarch", r"bhench", r"gaali",
        r"बेकार", r"परेशान मत", r"पागल", r"बकवास", r"कमीने", r"बदतमीज", r"मूर्ख", r"निकम्मे",
        r"பயனற்ற", r"தொல்லை", r"முட்டாள்", r"வெட்கம்", r"மோசமான சேவை",
    ]),
    re.I,
)

DISCOUNT = re.compile(
    "|".join([
        r"discount", r"refund", r"cash ?back", r"free (delivery|shipping)", r"\d+ ?% ?(off)?", r"coupon", r"offer",
        r"money back", r"compensat", r"छूट", r"डिस्काउंट", r"रिफंड", r"वापसी राशि", r"पैसे वापस", r"தள்ளுபடி",
        r"ரிஃபண்ட்", r"பணம் திரும்ப", r"free delivery",
    ]),
    re.I,
)

RTO = re.compile(
    "|".join([
        r"never ordered", r"not ordered", r"did(n'?t| not) order", r"didn'?t place", r"cancel", r"don'?t want",
        r"do not want", r"no longer want", r"don'?t need", r"no longer need", r"not needed", r"do not need", r"mujhe nahi chahiye", r"return (it|this|the order)", r"take it back", r"send it back",
        r"order hi nahi kiya", r"maine order nahi", r"order nahi kiya", r"nahi chahiye", r"nahin chahiye",
        r"wapas (le jao|le jaao|kar do|bhej do|lelo)", r"return kar",
        r"ऑर्डर नहीं किया", r"नहीं चाहिए", r"रद्द", r"वापस (ले|भेज)", r"कैंसिल",
        r"ஆர்டர் செய்யவில்லை", r"ரத்து", r"வேண்டாம்", r"திருப்பி அனுப்பு", r"திரும்ப அனுப்பு",
    ]),
    re.I,
)

PREPAID = re.compile(
    "|".join([
        r"\bupi\b", r"pay(ing)? online", r"online pay", r"pay now", r"payment link", r"pay (karta|kar sakta|kar dunga|kar dunga)",
        r"pay kar", r"pay (?:via|by|through|using|with)", r"g ?pay", r"google ?pay", r"phone ?pe", r"paytm", r"\bbhim\b",
        r"digital(?:ly)? pay", r"wallet", r"online (payment|bhugtan)", r"prepaid", r"link bhej", r"net ?banking", r"\bcard\b",
        r"ऑनलाइन", r"भुगतान", r"पेमेंट", r"यूपीआई", r"ஆன்லைன்", r"யுபிஐ", r"செலுத்த", r"பேமெண்ட்",
    ]),
    re.I,
)

YES = re.compile(
    "|".join([_w(w) for w in (
        "yes", "yeah", "yep", "yup", "ok", "okay", "correct", "confirm", "confirmed", "sure", "right", "haan",
        "han", "haa", "ha", "haanji", "sahi", "theek", "thik", "done", "proceed", "हाँ", "हां", "सही", "ठीक",
        "जी", "ஆம்", "ஆமாம்", "சரி",
        "sounds good", "sound good", "go ahead", "fine", "alright", "all right", "perfect", "great", "cool", "book it",
        "kk", "pakka", "pakka hai", "bilkul", "ji", "jee", "ji haan", "aama", "aamam", "sari", "seri", "ok sir", "okk",
        "बिल्कुल", "पक्का", "ठीक है", "ஓகே", "சரிங்க", "👍", "👌", "✅", "🙏",
    )]),
    re.I,
)
NO = re.compile(
    "|".join([_w(w) for w in (
        "no", "nope", "nahi", "nahin", "wrong", "galat", "incorrect", "नहीं", "गलत", "இல்லை", "தவறு",
    )]),
    re.I,
)

OPEN_YES_TOKENS = YES  # alias for readability

# ---- date / slot ------------------------------------------------------------------------------
DAY_AFTER = re.compile(
    "|".join([r"day after tomorrow", r"day after tmrw", r"overmorrow", _w("parso"), _w("parson"), _w("parsu"),
              r"परसों", r"परसो", r"நாளை மறுநாள்", r"நாளைக்கு மறுநாள்", r"நாளை மறு நாள்"]), re.I)
TOMORROW = re.compile(
    "|".join([r"tomorrow", r"tomorow", r"tommorow", r"tomorrw", r"2morrow", r"2moro", r"2mrw", r"\btmw\b", r"\btomo\b",
              r"\btmrw", r"tmr\b", _w("naalai"), _w("nalai"), _w("naalaiku"), _w("naalaikku"), _w("kal"), _w("कल"), r"நாளை", r"நாளைக்கு"]), re.I)
TODAY = re.compile(
    "|".join([r"\btoday\b", r"\btonight\b", r"this (?:morning|afternoon|evening)", _w("aaj"), _w("आज"), _w("indru"),
              _w("inniki"), _w("innaiku"), r"இன்று", r"இன்னைக்கு"]), re.I)

SLOTS = {
    "morning": re.compile("|".join([r"morning", r"\bmorn\b", r"\bmrng\b", _w("sube"), r"before lunch", _w("subah"), _w("subha"), _w("savere"), _w("kaalai"),
                                    _w("kalai"), _w("kaalayil"), r"सुबह", r"सवेरे", r"सबेरे", r"காலை"]), re.I),
    "afternoon": re.compile("|".join([r"afternoon", r"\baftn\b", _w("dopehar"), r"after lunch", r"lunch ?time", r"\bnoon\b", _w("dopahar"), _w("dophar"),
                                      _w("dupahar"), _w("mathiyam"), _w("madhiyam"), r"दोपहर", r"மதியம்", r"மத்தியானம்"]), re.I),
    "evening": re.compile("|".join([r"evening", r"(?<!christmas )(?<!year )(?<!years )(?<!year's )\beve\b", r"\bevn?g\b", _w("saayangalam"), _w("sayangalam"), r"tonight", r"after dinner", r"after work", _w("shaam"), _w("sham"), _w("saanjh"),
                                    _w("maalai"), _w("malai"), r"शाम", r"सायं", r"மாலை", r"சாயங்காலம்", r"சாயந்திரம்"]), re.I),
}
DELIVERY_VERB = re.compile(
    r"(?i)(deliver|come|send|bring|reach|attempt|try|bhej|\baa\b|\baao\b|\bjao\b|aana|dena|भेज|आ\s?(जा|इए|ओ)|आइए|डिलीवर|வாருங்கள்|வாங்க|அனுப்ப|டெலிவரி)"
)
SLOT_HOURS = {"morning": (9, 12), "afternoon": (12, 16), "evening": (16, 20)}

WEEKDAYS = {
    "monday": 0, "mon": 0, "somvar": 0, "somwar": 0, "tuesday": 1, "tue": 1, "tues": 1, "mangalvar": 1, "mangalwar": 1,
    "wednesday": 2, "wed": 2, "budhvar": 2, "budhwar": 2, "thursday": 3, "thu": 3, "thurs": 3, "guruvar": 3,
    "guruwar": 3, "brihaspativar": 3, "friday": 4, "fri": 4, "shukravar": 4, "shukrawar": 4, "saturday": 5,
    "sat": 5, "shanivar": 5, "shaniwar": 5, "sunday": 6, "sun": 6, "ravivar": 6, "raviwar": 6, "itwar": 6,
    "रविवार": 6, "सोमवार": 0, "मंगलवार": 1, "बुधवार": 2, "गुरुवार": 3, "शुक्रवार": 4, "शनिवार": 5,
    "ஞாயிறு": 6, "ஞாயிற்றுக்கிழமை": 6, "திங்கட்கிழமை": 0, "செவ்வாய்க்கிழமை": 1, "புதன்கிழமை": 2, "வியாழக்கிழமை": 3,
    "வெள்ளிக்கிழமை": 4, "சனிக்கிழமை": 5, "திங்கள்": 0, "செவ்வாய்": 1, "புதன்": 2, "வியாழன்": 3, "வெள்ளி": 4, "சனி": 5,
}
DAYS_AHEAD = re.compile(r"(?:in\s+)?(\d)\s*(?:days?|din)(?:\s*(?:baad|later|mein|me))?|(\d)\s*(?:दिन|நாட்கள்)", re.I)

# ---- address ----------------------------------------------------------------------------------
ADDRESS_WORDS = re.compile(
    r"(address|pincode|pin code|\bpin\b|landmark|house|flat|plot|galat hai|ghar ka number|पता|पिनकोड|लैंडमार्क|मकान|फ्लैट|முகவரி|பின்கோடு|வீடு)",
    re.I,
)
LANDMARK_PATTERNS = [
    re.compile(r"(?i)^((?:behind|next to|beside|adjacent to|close to|in front of|across from|back ?side of|above|below)\s+.+)$"),
    re.compile(r"(?i)^(?:near|nearby|opp(?:osite)?\.?|landmark)\s*[:\-]?\s*(.+)$"),
    re.compile(rf"(?i)^(.+?)\s+(?:ke paas|ke pass|ke nazdeek|ke samne|ke saamne|के पास|के नज़दीक|के नजदीक|के सामने)(?:\s+\S+){{0,5}}\s*$"),
    re.compile(rf"^(.+?)\s+(?:அருகில்|பக்கத்தில்|அருகே)(?:\s+\S+){{0,5}}\s*$"),
    re.compile(rf"^(?:लैंडमार्क|लैंडमार्क:|அடையாளம்)\s*[:\-]?\s*(.+)$"),
    re.compile(r"(?i)^landmark (.+)$"),
]
PIN_LABEL = re.compile(rf"(?i)^(?:pincode|pin code|pin|zip|पिनकोड|पिन|பின்கோடு|பின்)?\s*[:\-]?\s*(\d{{4,7}})$")
LEADIN_SPLIT = re.compile(r"[.:।!?]\s+|[.:।!?]$")


CONFUSED = re.compile(
    r"(?i)\b(?:don'?t|do not|didn'?t|did not|can'?t|cannot|couldn'?t)\s+(?:really\s+)?(?:understand|get (?:it|this|that))\b|"
    r"\bnot (?:clear|understood)\b|\bwhat do you mean\b|\bconfus(?:ed|ing)\b|\bi'?m lost\b|"
    r"\b(?:samjh?a|samjh?i|samjhe|samajh|samjha)\s+(?:nahi|nahin|nhi|nai)\b|\b(?:nahi|nahin|nhi)\s+(?:samjh?a|samjh?i|samajh)\b|\bmatlab kya\b|"
    r"समझ\s*(?:में)?\s*नहीं|समझा नहीं|समझी नहीं|कुछ समझ|புரியவில்லை|புரியல|புரியலை|என்ன அர்த்தம்")


_CHANGE = r"(?:chang\w*|badal\w*|badlo|update\w*|correct\w*|edit\w*|modif\w*|reschedul\w*|shift\w*|बदल\w*|बदलना|மாற்ற\w*|மாத்த\w*)"
_PLACE = r"(?:address|add?ress|jagah|jagha|location|place|pata|पता|जगह|लोकेशन|முகவரி|இடம்|ஊர்)"
_TIME = r"(?:time|date|slot|day|din|samay|tarikh|taareekh|दिन|समय|तारीख|तारीख़|தேதி|நேரம்|நாள்)"
WANTS_ADDRESS_CHANGE = re.compile(rf"(?i)(?:{_CHANGE}\W+(?:\w+\W+){{0,6}}{_PLACE}|{_PLACE}\W+(?:\w+\W+){{0,6}}{_CHANGE})")
NO_LANDMARK = re.compile(r"(?i)(?:\bno\s+(?:landmark|land mark)s?\b|\bwithout\s+(?:a\s+)?landmark|\bnothing\s+(?:near|nearby)\b|\bno\s+(?:specific\s+)?landmark\b|"
                         r"\b(?:koi\s+)?landmark\s+(?:nahi|nahin|nhi|nahin\s+hai|nahi\s+hai|nhi\s+hai|hai\s+nahi|hai\s+nahin)\b|\bkoi\s+landmark\s+nahi\w*|"
                         r"\bskip\b|\bnone\b|\bn/?a\b|\bnahi\s+hai\s+koi\b|"
                         r"(?:कोई\s+)?(?:लैंडमार्क|लैण्डमार्क)\s+(?:नहीं|नही)|(?:लैंडमार्क|लैण्डमार्क)\s+कोई\s+नहीं|"
                         r"(?:லேண்ட்மார்க்|லேண்ட் மார்க்|அடையாளம்)\s+(?:எதுவும்\s+)?இல்லை|அருகில்\s+எதுவும்\s+இல்லை)")
# after a switch to online payment: "actually I will pay cash" (the TMS has no write that turns a prepaid order back into COD)
COD_BACK = re.compile(r"(?i)(?:pay(?:ment)?\s+(?:on|at|upon|during)\s+(?:the\s+)?(?:delivery|door|doorstep|arrival|receiving)|pay\s+when\s+(?:it|the\s+order|you)\s+(?:arrives?|is\s+delivered|deliver)|pay\s+(?:at|on)\s+home|pay\s+later|(?:delivery|door|ghar)\s+(?:par|pe|pr|ke\s+time|ke\s+samay)\s+(?:\w+\s+){0,2}(?:pay|payment|paise|paisa|cash|bhugtan)|(?:paise|paisa|payment|pay)\s+(?:\w+\s+){0,2}(?:delivery|ghar|door)\s+(?:par|pe|pr|ke\s+time|ke\s+samay)|डिलीवरी\s+(?:पर|के\s+समय)\s+(?:\S+\s+){0,2}(?:भुगतान|पैसे|पेमेंट)|घर\s+पर\s+(?:\S+\s+){0,2}(?:भुगतान|पैसे|पेमेंट)|டெலிவரி(?:யின்)?\s+(?:போது|நேரத்தில்)\s+(?:\S+\s+){0,2}(?:பணம்|செலுத்த|பேமெண்ட்)|வீட்டில்\s+(?:\S+\s+){0,2}(?:பணம்|செலுத்த)|cash\s+on\s+delivery|\bcod\b|\bcash\b|\bnakad\b|\bnaqad\b|नकद|कैश|कॅश|பணமாக|பணம்\s+கொடுத்து|ரொக்க|கேஷ்|கேஷ்\s+ஆன்)")
# questioning a change that was already made: "why did you change it?", "I never asked for this"
WHY_CHANGED = re.compile(
    r"(?i)(?:\bwhy\b\W+(?:\w+\W+){0,2}?(?:did|have|has|was|were)\b|\bwho\s+(?:told|asked|said)\b|"
    r"\bi\s+(?:never|did\s*n[o']?t)\s+(?:ask|say|said|request|want|confirm|choose)\w*|"
    r"\b(?:kyun|kyon|kyu|kyo|kisne)\b\W*(?:\w+\W+){0,6}?(?:kiya|kia|kiye|kar\s+diya|diya|hua|ho\s+gaya|kaha|bola)\b|"
    r"\b(?:change|switch|cancel|update|badal)\w*\W+(?:\w+\W+){0,3}?(?:kyun|kyon|kyu)\b|"
    r"\bmaine\s+(?:\w+\s+){0,4}?(?:nahi|nahin)\s+(?:kaha|bola|manga)|"
    r"(?:क्यों|क्यूँ|क्यूं|किसने)\s*(?:\S+\s+){0,6}?(?:किया|दिया|हुआ|गया|कहा)|(?:किया|दिया|हुआ|गया)\s+(?:\S+\s+){0,2}?(?:क्यों|क्यूँ|क्यूं)|"
    r"मैंने\s+(?:\S+\s+){0,4}?नहीं\s+(?:कहा|बोला|माँगा|मांगा)|"
    r"ஏன்\s+(?:\S+\s+){0,5}?\S*(?:மாற்றி|ரத்து|செய்)|(?:மாற்றி|ரத்து|செய்த)\S*\s+(?:\S+\s+){0,2}?ஏன்|யார்\s+(?:\S+\s+){0,2}?சொன்ன|"
    r"நான்\s+(?:\S+\s+){0,4}?(?:கேட்கவில்லை|சொல்லவில்லை))")
PREV_ADDRESS = re.compile(r"(?i)(?:\b(?:pehle|pehla|pichla|purana|purani|puraana|previous|old|earlier|original|first|last)\b\W+(?:\w+\W+){0,4}(?:address|pata)|"
                          r"(?:address|pata)\W+(?:\w+\W+){0,3}(?:pehle|pehla|purana|old|previous|earlier)|"
                          r"(?:पहले|पुराना|पुराने|पुरानी|पिछला|पिछले)\s+(?:\S+\s+){0,4}(?:पता|पते|पत्ते|address)|"
                          r"(?:முந்தைய|முன்பு\s+இருந்த|பழைய|முதல்)\s+(?:\S+\s+){0,3}(?:முகவரி)|(?:पता|पते)\s+(?:\S+\s+){0,3}(?:पहले|पुराना|पुराने))")
THANKS_ONLY = re.compile(r"(?i)^\W*(?:(?:bahut|bohot|bahut bahut|dil se|ठीक है|अच्छा|ओके|जी|हाँ जी|சரி|ஓகே|ok(?:ay)?|accha|acha|theek hai|thik hai|ji|haan ji|great|good|fine|cool|alright)\W+)*"
                         r"(?:thanks?(?: you| a lot| so much)?|thank u|thx|ty|shukriya|dhanyavad|dhanyawad|धन्यवाद|शुक्रिया|நன்றி|ok(?:ay)?|accha|acha|theek hai|thik hai|ji|"
                         r"great|good|cool|alright|bye)(?:\W+(?:you|ji|sir|madam|so much|a lot|bahut|bahut bahut))*\W*$")
# "deliver it again" with no day named: the natural answer to "redeliver or return to seller?"
REDELIVER = re.compile(
    r"(?i)(?:\bre-?\s?deliver\w*|\bre-?\s?attempt\w*|\b(?:deliver|send|dispatch|bring|try)\w*\s+(?:it\s+|the\s+order\s+|delivery\s+|again\s+)?(?:once\s+)?again\b|"
    r"\b(?:try|attempt)\s+(?:the\s+)?delivery\s+again\b|\bagain\s+deliver\w*|\bone\s+more\s+(?:time|try|attempt)\b|"
    r"\b(?:dobara|dobaara|phir\s+se|fir\s+se|ek\s+baar\s+aur|ek\s+aur\s+baar|dubara)\s+(?:\w+\s+){0,3}(?:deliver\w*|delivery|bhej\w*|bhijw\w*|try|koshish|bhejiye)|"
    r"\b(?:deliver\w*|delivery|bhej\w*|koshish)\s+(?:\w+\s+){0,2}(?:dobara|dobaara|phir\s+se|fir\s+se|dubara)\b|"
    r"(?:दोबारा|दुबारा|फिर\s+से|एक\s+बार\s+और)\s*(?:\S+\s+){0,3}(?:डिलीवरी|डिलिवर|भेज|कोशिश)|(?:डिलीवरी|डिलिवर|भेज)\S*\s+(?:\S+\s+){0,2}(?:दोबारा|दुबारा|फिर\s+से)|"
    r"(?:மீண்டும்|மறுபடியும்|மறுபடி|திரும்பவும்|இன்னொரு\s+முறை)\s*(?:\S+\s+){0,3}(?:டெலிவரி|முயற்சி|அனுப்ப|கொண்டு)|(?:டெலிவரி\S*)\s+(?:\S+\s+){0,2}(?:மீண்டும்|மறுபடியும்))")
_TA_CHANGE = r"(?:மாற்ற|மாத்த|மாற்றி|புதுப்பி)"
WANTS_TIME_CHANGE_TA = re.compile(rf"(?:நேர|நாள|தேதி)\S*\s+(?:\S+\s+){{0,3}}{_TA_CHANGE}|{_TA_CHANGE}\S*\s+(?:\S+\s+){{0,3}}(?:நேர|நாள|தேதி)")
WANTS_ADDRESS_CHANGE_TA = re.compile(rf"(?:முகவரி|இடம்)\S*\s+(?:\S+\s+){{0,3}}{_TA_CHANGE}|{_TA_CHANGE}\S*\s+(?:\S+\s+){{0,3}}(?:முகவரி|இடம்)")
WANTS_TIME_CHANGE = re.compile(rf"(?i)(?:\breschedul\w*|\bpostpone\w*|\bprepone\w*|{_CHANGE}\W+(?:\w+\W+){{0,6}}{_TIME}|{_TIME}\W+(?:\w+\W+){{0,6}}{_CHANGE})")


@dataclass
class Parsed:
    text: str
    lang: str | None = None
    opt_out: bool = False
    abuse: bool = False
    discount: bool = False
    rto: bool = False
    prepaid: bool = False
    yes: bool = False
    no: bool = False
    day_offset: int | None = None
    weekday: int | None = None
    slot: str | None = None
    addr_line1: str | None = None
    addr_landmark: str | None = None
    addr_pincode: str | None = None
    addr_house: str | None = None       # from "House No: 24B"
    addr_street: str | None = None      # from "Street: Lakshmi Nagar, 2nd Street"
    addr_city: str | None = None        # from "City: Coimbatore"
    addr_cities: tuple = ()             # known cities mentioned anywhere in the message
    addr_extra: bool = False            # an address field we note but do not store ("State: Tamil Nadu")
    confused: bool = False
    wants_address_change: bool = False
    prev_address: bool = False
    cod_back: bool = False
    why_changed: bool = False
    redeliver: bool = False
    no_landmark: bool = False
    thanks: bool = False
    wants_time_change: bool = False
    has_address_words: bool = False
    bare_number: str | None = None
    words: int = 0

    @property
    def has_when(self) -> bool:
        return self.day_offset is not None or self.weekday is not None or self.slot is not None

    @property
    def has_address(self) -> bool:
        return bool(self.addr_line1 or self.addr_landmark or self.addr_pincode or self.addr_house or self.addr_street
                    or self.addr_city or self.addr_extra)


_MONTH_NAMES = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6, "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
    "दिसंबर": 12, "दिसम्बर": 12, "जनवरी": 1, "disambar": 12, "janvari": 1, "டிசம்பர்": 12, "ஜனவரி": 1,
}
_MONTH_RX = (r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|"
             r"nov(?:ember)?|dec(?:ember)?|disambar|janvari|दिसंबर|दिसम्बर|जनवरी|டிசம்பர்|ஜனவரி)")
_DATE_DM = re.compile(r"(?i)(?<!\d)(\d{1,2})(?:st|nd|rd|th)?\s*(?:of\s+)?,?\s*" + _MONTH_RX + r"(?![a-z])")
_DATE_MD = re.compile(r"(?i)(?<![a-z])" + _MONTH_RX + r"\s*,?\s*(\d{1,2})(?:st|nd|rd|th)?(?!\d)")
_DATE_SLASH = re.compile(r"(?<![\d/.\-])(\d{1,2})\s*[/\-.]\s*(\d{1,2})(?:\s*[/\-.]\s*\d{2,4})?(?![\d/]|\s*(?:am|pm|baje|बजे))", re.I)
# a bare day of the month needs an ordinal suffix or "tarikh" (so "Flat 302" or "12th Main" are not dates)
_DATE_DAYONLY = re.compile(
    r"(?i)(?<!\d)(\d{1,2})(?:(?:st|nd|rd|th)\b(?!\s*(?:main|cross|floor|flr|block|road|rd|sector|phase|street|st\b|stage|avenue|ave|lane|gate|ward))"
    r"|\s*(?:तारीख|tarikh|tareekh|தேதி))")


def parse_calendar_date(text: str, today: date | None) -> int | None:
    """'25th Dec', 'Dec 25', '25/12', 'on the 25th', '25 तारीख' -> days from today (None if no explicit date)."""
    if today is None:
        return None
    day = month = None
    m = _DATE_DM.search(text)
    if m:
        day, month = int(m.group(1)), _MONTH_NAMES[m.group(2).lower()[:3]] if m.group(2).isascii() else _MONTH_NAMES[m.group(2)]
    else:
        m = _DATE_MD.search(text)
        if m:
            month = _MONTH_NAMES[m.group(1).lower()[:3]] if m.group(1).isascii() else _MONTH_NAMES[m.group(1)]
            day = int(m.group(2))
        else:
            m = _DATE_SLASH.search(text)
            if m and 1 <= int(m.group(1)) <= 31 and 1 <= int(m.group(2)) <= 12:
                day, month = int(m.group(1)), int(m.group(2))     # Indian order: day/month
            else:
                m = _DATE_DAYONLY.search(text)
                if m:
                    day = int(m.group(1))
                    month = today.month if day >= today.day else (today.month % 12) + 1
    if not day or not month:
        return None
    year = today.year
    try:
        target = date(year, month, day)
        if (today - target).days > 180:
            target = date(year + 1, month, day)
        elif (target - today).days > 185:
            target = date(year - 1, month, day)
    except ValueError:
        return None
    return (target - today).days


def parse_day_offset(text: str, today: date | None = None) -> tuple[int | None, int | None]:
    """Return (day_offset, weekday). day_offset is relative to today; weekday set when a weekday was named."""
    if DAY_AFTER.search(text):
        return 2, None
    if TOMORROW.search(text):
        return 1, None
    if TODAY.search(text):
        return 0, None
    m = DAYS_AHEAD.search(text)
    if m:
        return int(m.group(1) or m.group(2)), None
    cal = parse_calendar_date(text, today)
    if cal is not None:
        return cal, None
    low = text.lower()
    for name, idx in WEEKDAYS.items():
        pat = _w(re.escape(name)) if name.isascii() else re.escape(name)
        if re.search(pat, low if name.isascii() else text):
            if today is None:
                return None, idx
            off = (idx - today.weekday()) % 7
            return off, idx
    return None, None


CLOCK_AMPM = re.compile(r"(?i)(?<![\d:])(\d{1,2})(?::\d{2})?\s*(am|pm)\b")
CLOCK_BAJE = re.compile(r"(?i)(?<!\d)(\d{1,2})\s*(?:baje|bje|बजे|மணி)")


def _slot_from_hour(h24: int) -> str | None:
    if 6 <= h24 < 12:
        return "morning"
    if 12 <= h24 < 16:
        return "afternoon"
    if 16 <= h24 <= 21:
        return "evening"
    return None


def parse_slot(text: str) -> str | None:
    m = CLOCK_AMPM.search(text)
    if m and not any(rx.search(text) for rx in SLOTS.values()):
        h = int(m.group(1)) % 12 + (12 if m.group(2).lower() == "pm" else 0)
        return _slot_from_hour(h)
    m = CLOCK_BAJE.search(text)
    if m and not any(rx.search(text) for rx in SLOTS.values()):
        h = int(m.group(1)) % 12
        return "morning" if 6 <= h <= 11 else "afternoon" if h in (0, 1, 2, 3, 4) else "evening" if 5 <= h <= 8 else None
    hits = [s for s, rx in SLOTS.items() if rx.search(text)]
    if len(hits) == 1:
        return hits[0]
    if len(hits) > 1:  # "tomorrow evening" never hits two, but "afternoon/evening" would; take the first mentioned
        return min(hits, key=lambda s: SLOTS[s].search(text).start())
    return None


CITIES = [
    "Mumbai", "Navi Mumbai", "Thane", "Pune", "Nagpur", "Nashik", "Aurangabad", "Solapur", "Delhi", "New Delhi", "Noida",
    "Gurgaon", "Gurugram", "Ghaziabad", "Faridabad", "Bengaluru", "Bangalore", "Mysuru", "Mysore", "Mangalore", "Hubli",
    "Chennai", "Coimbatore", "Madurai", "Salem", "Tiruchirappalli", "Trichy", "Tirunelveli", "Erode", "Vellore",
    "Hyderabad", "Visakhapatnam", "Vijayawada", "Kolkata", "Howrah", "Ahmedabad", "Surat", "Vadodara", "Rajkot", "Jaipur",
    "Jodhpur", "Kota", "Lucknow", "Kanpur", "Agra", "Varanasi", "Meerut", "Bareilly", "Prayagraj", "Allahabad", "Patna",
    "Ranchi", "Dhanbad", "Bhopal", "Indore", "Jabalpur", "Gwalior", "Raipur", "Chandigarh", "Ludhiana", "Amritsar",
    "Guwahati", "Srinagar", "Kochi", "Thiruvananthapuram", "Kozhikode", "Thrissur", "Goa", "Panaji",
]
STATES = [
    "Tamil Nadu", "Maharashtra", "Karnataka", "Kerala", "Telangana", "Andhra Pradesh", "Gujarat", "Rajasthan",
    "Uttar Pradesh", "Madhya Pradesh", "West Bengal", "Bihar", "Punjab", "Haryana", "Odisha", "Assam", "Jharkhand",
    "Chhattisgarh", "Uttarakhand", "Himachal Pradesh", "Goa", "Jammu and Kashmir", "India",
]
# the same places written in Hindi / Tamil script map to the English name used everywhere else
CITY_ALIASES = {
    "பெங்களூரு": "Bengaluru", "பெங்களூர்": "Bengaluru", "बेंगलुरु": "Bengaluru", "बेंगलूरु": "Bengaluru", "बैंगलोर": "Bengaluru", "बंगलौर": "Bengaluru",
    "சென்னை": "Chennai", "चेन्नई": "Chennai", "கோயம்புத்தூர்": "Coimbatore", "கோவை": "Coimbatore", "कोयंबटूर": "Coimbatore",
    "மதுரை": "Madurai", "மும்பை": "Mumbai", "मुंबई": "Mumbai", "புனே": "Pune", "पुणे": "Pune", "டெல்லி": "Delhi", "दिल्ली": "Delhi",
    "ஹைதராபாத்": "Hyderabad", "हैदराबाद": "Hyderabad", "கொல்கத்தா": "Kolkata", "कोलकाता": "Kolkata", "அகமதாபாத்": "Ahmedabad", "अहमदाबाद": "Ahmedabad",
    "ஜெய்ப்பூர்": "Jaipur", "जयपुर": "Jaipur", "லக்னோ": "Lucknow", "लखनऊ": "Lucknow", "கொச்சி": "Kochi", "திருச்சி": "Trichy",
    "சேலம்": "Salem", "நாக்பூர்": "Nagpur", "नागपुर": "Nagpur", "இந்தூர்": "Indore", "इंदौर": "Indore", "பாட்னா": "Patna", "पटना": "Patna",
}
STATE_ALIASES = ["கர்நாடகா", "कर्नाटक", "தமிழ்நாடு", "तमिलनाडु", "மகாராஷ்டிரா", "महाराष्ट्र", "கேரளா", "केरल", "தெலங்கானா", "तेलंगाना",
                 "ஆந்திரப் பிரதேசம்", "आंध्र प्रदेश", "குஜராத்", "गुजरात", "ராஜஸ்தான்", "राजस्थान", "உத்தரப் பிரதேசம்", "उत्तर प्रदेश",
                 "மேற்கு வங்காளம்", "पश्चिम बंगाल", "பீகார்", "बिहार", "இந்தியா", "भारत"]
CITIES += list(CITY_ALIASES)
STATES += STATE_ALIASES
_CITY_RX = re.compile(r"(?<![A-Za-z])(" + "|".join(sorted((re.escape(c) for c in CITIES), key=len, reverse=True)) + r")(?![A-Za-z])", re.I)
_STATE_EXACT = {x.lower() for x in STATES}
_CITY_EXACT = {x.lower(): CITY_ALIASES.get(x, x) for x in CITIES}

ADDR_LABEL = re.compile(r"(?i)(?:full\s+|correct\s+|new\s+|delivery\s+)*(?:address|addr|முகவரி|पता)\s*[:：]")
FIELD = re.compile(
    r"(?is)^\s*(house(?:\s*(?:no\.?|number))?|flat(?:\s*(?:no\.?|number))?|door(?:\s*(?:no\.?|number))?|plot(?:\s*(?:no\.?|number))?|"
    r"building|apartment|street|road|area|locality|colony|society|sector|city|town|state|district|landmark|"
    r"pin\s*code|pincode|pin|zip)\s*[:：=]\s*(.*)$"
)
_HOUSE_KEYS = ("house", "flat", "door", "plot", "building", "apartment")
LANDMARK_SUFFIX = re.compile(r"(?i)\s+(?:aata|aati|aate|ata|ati|hai|hain|hein|he|h|hi|hoon|hu)\s*$")
_LM_SUFFIX_TAMIL = re.compile(r"(?i)\s+(?:அருகில்|அருகே|பக்கத்தில்|ke paas|ke pass|ke nazdeek|के पास|के नज़दीक|के नजदीक)\s*$")
REQUEST_LIKE = re.compile(
    r"(?i)(please|kindly|thanks|thank you|update|confirm|correct (?:it|the)|kripya|krupya|dhanyavad|shukriya|कृपया|धन्यवाद|"
    r"தயவுசெய்து|நன்றி|உறுதிப்படுத்த|சரிசெய்ய|புதுப்பி|சரியான|அல்ல|இல்லை|is wrong|not |galat|nahi|नहीं|गलत|it is|it's)"
)


_LM_FILLER = {"अच्छा", "अच्छी", "हाँ", "हां", "जी", "तो", "ठीक", "है", "वो", "वह", "यह", "ये", "सुनिए", "देखिए", "ओके", "ओह", "सर", "मैडम",
              "சரி", "ஆமாம்", "ஆம்", "அது", "ஓகே", "ம்ம்", "ஐயா", "அம்மா", "hai", "hain", "near", "nearby", "around","accha", "acha", "achha", "ok", "okay", "haan", "han", "ji", "toh", "to", "so", "well", "hmm", "oh", "arre", "are", "dekhiye",
              "dekho", "actually", "basically", "wo", "woh", "vo", "matlab", "yaar", "sir", "madam", "the", "its", "it's", "it", "is", "at",
              "ya", "yes", "sahi", "theek", "thik", "bas", "bhai", "bhaiya", "ha"}


def clean_landmark(text: str) -> str:
    """Trim trailing verbs and leading filler words ("Accha, Shri Mandir ke paas aata hain" -> "Shri Mandir")."""
    t = _LM_SUFFIX_TAMIL.sub("", LANDMARK_SUFFIX.sub("", text.strip(" .,")))
    while True:
        m = re.match(r"^([^\s,;:\-]+)[\s,;:\-]+(.+)$", t, re.S)
        if m and m.group(1).lower().strip(".!?") in _LM_FILLER:
            t = m.group(2)
        else:
            break
    t = re.sub(r"(?i)\s+(?:ji|sir|madam|जी|சார்)$", "", t)
    t = re.sub(r"(?i)^(?:close to|next to the)\s+", "", t)
    return t.strip(" .,")


def find_cities(text: str) -> tuple:
    seen: list[str] = []
    for m in _CITY_RX.finditer(text):
        c = _CITY_EXACT.get(m.group(1).lower(), m.group(1))
        if c not in seen:
            seen.append(c)
    return tuple(seen)


def _split_parts(body: str) -> list[str]:
    """Split on commas/semicolons and on sentence ends (but not after short abbreviations such as 'No.' or 'St.')."""
    out: list[str] = []
    for chunk in re.split(r"[,;]", body):
        buf = ""
        for tok in re.split(r"(?<=[.।!?])\s+", chunk):
            if buf and re.search(r"(?i)\b(?:no|st|rd|dr|nr|opp|apt|flr|blk|ph)\.$", buf):
                buf += " " + tok
            else:
                if buf:
                    out.append(buf)
                buf = tok
        if buf:
            out.append(buf)
    return [x.strip(" .") for x in out if x.strip(" .")]


def parse_address_ex(text: str) -> dict:
    """Extract address fields from free text. Understands labelled fields ("House No: 24B", "City: Coimbatore")."""
    t = NO_LANDMARK.sub("", text).strip(" .,;") if NO_LANDMARK.search(text) else text
    t = re.sub(r"(?is)^.*?\baddress\s+(?:has\s+)?(?:changed\s+to|is)\s*[:\-]?\s*(?=\S)", "", t, count=1) \
        if re.search(r"(?i)\baddress\s+(?:has\s+)?(?:changed\s+to|is)\b", t) else t
    labels = list(ADDR_LABEL.finditer(t))
    if labels:
        t = t[labels[-1].end():]
    pm = re.search(r"(?<!\d)\d{6}(?!\d)", t)
    if pm and len(re.findall(r"\w+", t[pm.end():])) > 3 and not re.search(r"(?i)landmark|near|opp|அருகில்|के पास|ke paas", t[pm.end():]):
        t = t[: pm.end()]
    t = re.sub(r"\s*[–—-]\s*((?<!\d)\d{6}(?!\d))", r", \1", t)
    t = re.sub(r"(?i)(?<![\d])\b(?!(?:pin\s*code|pincode|pin|zip(?:\s*code)?|code|postal|पिनकोड|पिन|பின்கோடு|பின்)\b)([^\W\d_]+)\s+((?<!\d)\d{6}(?!\d))",
               r"\1, \2", t)      # "Karnataka 560050" -> "Karnataka, 560050" (but keep "pincode 560050")
    res = {"line1": None, "landmark": None, "pincode": None, "house": None, "street": None, "city": None, "extra": False}
    # drop lead-in sentences that carry neither digits nor a labelled field ("The address is wrong.")
    segs = [x for x in re.split(r"[.।!?]\s+|[.।!?]$|\n", t) if x and x.strip()]
    body_parts: list[str] = []
    started = False
    for sg in segs:
        if not started and not (re.search(r"\d", sg) or FIELD.match(sg.split(",")[0])):
            continue
        started = True
        body_parts.append(sg.strip())
    body = ". ".join(body_parts)
    body = re.sub(r"(?i)^(?:it is|it's|its|my address is|address is|the address is|new address is|full address)\s*[:\-]?\s+", "", body)
    body = re.sub(r"(?i)\s+landmark\s*[:\-]?\s+", ", landmark ", body)
    if not body:
        return res
    house: list[str] = []
    street: list[str] = []
    free: list[str] = []
    current = None
    for part in _split_parts(body):
        fm = FIELD.match(part)
        if fm:
            key = re.sub(r"\s+", " ", fm.group(1).lower())
            val = fm.group(2).strip(" .")
            if key.startswith(("city", "town")):
                res["city"], current = val, None
            elif key.startswith(("state", "district")):
                res["extra"], current = True, None
            elif key == "landmark":
                res["landmark"], current = clean_landmark(val), None
            elif key.startswith(("pin", "zip")):
                d = re.sub(r"\D", "", val)
                res["pincode"], current = (d or None), None
            elif key.startswith(_HOUSE_KEYS):
                house.append(val) if val else None
                current = house
            else:
                street.append(val) if val else None
                current = street
            continue
        m = PIN_LABEL.match(part)
        if m:
            res["pincode"], current = m.group(1), None
            continue
        matched = False
        for rx in LANDMARK_PATTERNS:
            lm = rx.match(part)
            if lm:
                lmk = lm.group(1).strip(" .")
                tail = re.search(r"(?i)\b(?:pin ?code|pin|பின்கோடு|पिनकोड)\s*[:\-]?\s*(\d{5,7})\s*$", lmk)
                if tail:
                    res["pincode"] = tail.group(1)
                    lmk = lmk[: tail.start()].strip(" ,.")
                res["landmark"] = clean_landmark(lmk)
                matched, current = True, None
                break
        if matched:
            continue
        low = part.lower()
        if low in _STATE_EXACT:
            res["extra"], current = True, None
            continue
        if low in _CITY_EXACT:
            res["city"], current = _CITY_EXACT[low], None
            continue
        if not re.search(r"\d", part) and REQUEST_LIKE.search(part):
            continue
        (current if current is not None else free).append(part)
    if not res["pincode"]:
        m = re.search(r"(?<!\d)(\d{6})(?!\d)", body)
        if m:
            res["pincode"] = m.group(1)
            strip = lambda xs: [y for y in (re.sub(re.escape(m.group(1)), "", x).strip(" ,-") for x in xs) if y]  # noqa: E731
            house, street, free = strip(house), strip(street), strip(free)
    if free or not (house or street):
        res["line1"] = ", ".join([*house, *street, *free]).strip(" ,") or None
    else:
        res["house"] = ", ".join(house) or None
        res["street"] = ", ".join(street) or None
    return res


def parse_address(text: str) -> tuple[str | None, str | None, str | None]:
    """Extract (line1, landmark, pincode) from a free-text address message."""
    r = parse_address_ex(text)
    line1 = r["line1"] or ", ".join(x for x in (r["house"], r["street"]) if x) or None
    return line1, r["landmark"], r["pincode"]


def parse(text: str, today: date | None = None) -> Parsed:
    t = (text or "").strip()
    p = Parsed(text=t)
    p.confused = bool(CONFUSED.search(t))
    p.wants_address_change = bool(WANTS_ADDRESS_CHANGE.search(t) or WANTS_ADDRESS_CHANGE_TA.search(t))
    p.prev_address = bool(PREV_ADDRESS.search(t)) and not p.has_address
    p.no_landmark = bool(NO_LANDMARK.search(t))
    p.thanks = bool(THANKS_ONLY.match(t.strip()))
    p.wants_time_change = bool(WANTS_TIME_CHANGE.search(t) or WANTS_TIME_CHANGE_TA.search(t)) and not p.wants_address_change
    p.redeliver = bool(REDELIVER.search(t))
    p.why_changed = bool(WHY_CHANGED.search(t))
    p.cod_back = bool(COD_BACK.search(t)) and not p.prepaid
    p.words = len(t.split())
    p.lang = detect_language(t)
    p.opt_out = bool(STOP_STRICT.match(t) and not re.match(r"(?i)^\W*(रद्द|ரத்து)\W*$", t)) or bool(OPT_OUT_LOOSE.search(t))
    p.abuse = bool(ABUSE.search(t)) and not p.opt_out
    p.discount = bool(DISCOUNT.search(t))
    p.rto = bool(RTO.search(t))
    p.prepaid = bool(PREPAID.search(t))
    p.yes = bool(YES.search(t))
    p.no = bool(NO.search(t))
    p.day_offset, p.weekday = parse_day_offset(t, today)
    p.slot = parse_slot(t)
    # "today"/"aaj" alone is usually small talk ("what is the score today?"), not a delivery request
    if p.day_offset == 0 and p.slot is None and not DELIVERY_VERB.search(t):
        p.day_offset = None
    p.has_address_words = bool(ADDRESS_WORDS.search(t))
    m = re.fullmatch(r"\W*(?:sorry\W+|oops\W+|माफ़ करें\W+)?(?:pin(?:code)?\s*)?(\d{5,7})(?:\s*(?:hai|है|ஆகும்|only))?\W*", t, re.I)
    if m:
        p.bare_number = m.group(1)
    else:
        m = re.search(r"(?i)(?:sorry|oops|माफ़|மன்னிக்கவும்)[^\d]{0,20}(\d{5,7})(?!\d)", t)
        if m and not re.search(r"[a-zA-Z\u0900-\u097F\u0B80-\u0BFF]{3,}.*\d.*,", t):
            p.bare_number = m.group(1)
    # an address needs more than a bare time expression; parse only when the message looks like one
    if p.bare_number:
        pass  # a pincode correction ("Sorry, 411021 hai") is not a new address
    elif p.has_address_words or re.search(r"\d", t) and "," in t or FIELD.match(t.split(",")[0]):
        r = parse_address_ex(t)
        p.addr_line1, p.addr_landmark, p.addr_pincode = r["line1"], r["landmark"], r["pincode"]
        p.addr_house, p.addr_street, p.addr_city, p.addr_extra = r["house"], r["street"], r["city"], r["extra"]
        p.addr_cities = find_cities(t) if p.has_address else ()
    # a message that is a single comma-free sentence about time is never an address
    return p


_CHATTER = re.compile(
    r"(?i)\?|\b(?:i|we)\s+(?:already\s+)?(?:told|said|gave|sent|mentioned|wrote)\b|\balready\b|\btold you\b|\bmentioned\b|"
    r"^\s*(?:what|why|how|where|which|who|kya|kyun|kyu|kaun|kaise|kahan|kidhar)\b|बताया|कहा|क्या|क्यों|कौन|சொன்னேன்|என்ன|ஏன்")


def is_chatter(text: str) -> bool:
    """A question or a complaint ("I told you the landmark") - never a piece of an address."""
    return bool(_CHATTER.search(text))


def asks_about_landmark(text: str) -> bool:
    return bool(re.search(r"(?i)landmark|लैंडमार्क|அடையாளம்", text)) and is_chatter(text)


def asks_readback(text: str) -> set:
    """Which saved address fields a question is about ("what pincode do you have?") - empty if it is not such a question."""
    if not is_chatter(text) or asks_about_landmark(text):
        return set()
    want = set()
    if re.search(r"(?i)\bpin(?:\s*code)?\b|पिन|பின்", text):
        want.add("pincode")
    if re.search(r"(?i)\bcity\b|\btown\b|शहर|நகர", text):
        want.add("city")
    if re.search(r"(?i)\baddress\b|\bpata\b|पता|முகவரி|\bflat\b|\bhouse\b", text):
        want |= {"line1", "landmark", "city", "pincode"}
    return want
