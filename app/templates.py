"""Customer-facing messages in English (en), Hindi script (hi), Hinglish/Roman Hindi (hinglish) and Tamil (ta).

Safety rules baked into the wording: never promise refunds, price changes, offers or free delivery
(the words are deliberately not used anywhere in the agent's replies), and every opening message
tells the customer how to opt out.
"""
from __future__ import annotations

LANGS = ("en", "hi", "hinglish", "ta")

SLOT_WORD = {
    "en": {"morning": "morning", "afternoon": "afternoon", "evening": "evening"},
    "hi": {"morning": "सुबह", "afternoon": "दोपहर", "evening": "शाम"},
    "hinglish": {"morning": "subah", "afternoon": "dopahar", "evening": "shaam"},
    "ta": {"morning": "காலை", "afternoon": "மதியம்", "evening": "மாலை"},
}
MISSING = {
    "en": {"line1": "your full address with house/flat number", "landmark": "a landmark nearby", "pincode": "the 6-digit pincode"},
    "hi": {"line1": "मकान/फ़्लैट नंबर समेत पूरा पता", "landmark": "पास का कोई लैंडमार्क", "pincode": "6 अंकों का पिनकोड"},
    "hinglish": {"line1": "house/flat number ke saath poora address", "landmark": "paas ka koi landmark", "pincode": "6 digit ka pincode"},
    "ta": {"line1": "வீடு/பிளாட் எண்ணுடன் முழு முகவரி", "landmark": "அருகிலுள்ள அடையாளக் குறிப்பு", "pincode": "6 இலக்க பின்கோடு"},
}
JOIN = {"en": " and ", "hi": " और ", "hinglish": " aur ", "ta": " மற்றும் "}

T: dict[str, dict[str, str]] = {
    "open_slot": {
        "en": "Hi {name}, this is Dellivery. We couldn't deliver your {brand} order today. When should we try again? Please tell us the day (today to 3 days from now, not Sundays) and a time: morning, afternoon or evening. Reply STOP to opt out.",
        "hi": "नमस्ते {name}, मैं Dellivery से हूँ। आज आपका {brand} का ऑर्डर डिलीवर नहीं हो सका। हम दोबारा कब आएँ? कृपया दिन (आज से 3 दिन के अंदर, रविवार छोड़कर) और समय बताएँ: सुबह, दोपहर या शाम। बंद करने के लिए STOP लिखें।",
        "hinglish": "Hi {name}, main Dellivery se hoon. Aaj aapka {brand} ka order deliver nahi ho paya. Hum dobara kab aayein? Kripya din (aaj se 3 din ke andar, Sunday chhodkar) aur time batayein: subah, dopahar ya shaam. Band karne ke liye STOP likhein.",
        "ta": "வணக்கம் {name}, நான் Dellivery-யிலிருந்து பேசுகிறேன். இன்று உங்கள் {brand} ஆர்டரை டெலிவரி செய்ய முடியவில்லை. மீண்டும் எப்போது வரலாம்? நாள் (இன்று முதல் 3 நாட்களுக்குள், ஞாயிறு தவிர) மற்றும் நேரம்: காலை, மதியம் அல்லது மாலை என்று சொல்லுங்கள். நிறுத்த STOP என்று அனுப்புங்கள்.",
    },
    "open_later": {
        "en": "Hi {name}, this is Dellivery. You asked us to deliver your {brand} order later. Please tell us the day (today to 3 days from now, not Sundays) and a time: morning, afternoon or evening. Reply STOP to opt out.",
        "hi": "नमस्ते {name}, मैं Dellivery से हूँ। आपने अपना {brand} का ऑर्डर बाद में मँगवाने को कहा था। कृपया दिन (आज से 3 दिन के अंदर, रविवार छोड़कर) और समय बताएँ: सुबह, दोपहर या शाम। बंद करने के लिए STOP लिखें।",
        "hinglish": "Hi {name}, main Dellivery se hoon. Aapne apna {brand} ka order baad mein mangwane ko kaha tha. Kripya din (aaj se 3 din ke andar, Sunday chhodkar) aur time batayein: subah, dopahar ya shaam. Band karne ke liye STOP likhein.",
        "ta": "வணக்கம் {name}, நான் Dellivery-யிலிருந்து பேசுகிறேன். உங்கள் {brand} ஆர்டரை பிறகு டெலிவரி செய்யச் சொன்னீர்கள். நாள் (இன்று முதல் 3 நாட்களுக்குள், ஞாயிறு தவிர) மற்றும் நேரம்: காலை, மதியம் அல்லது மாலை என்று சொல்லுங்கள். நிறுத்த STOP என்று அனுப்புங்கள்.",
    },
    "open_address": {
        "en": "Hi {name}, this is Dellivery. We couldn't deliver your {brand} order because of a problem with the address. Please send your full address with house/flat number, a nearby landmark and the 6-digit pincode. Reply STOP to opt out.",
        "hi": "नमस्ते {name}, मैं Dellivery से हूँ। पते में समस्या के कारण आपका {brand} का ऑर्डर डिलीवर नहीं हो सका। कृपया मकान/फ़्लैट नंबर समेत पूरा पता, पास का कोई लैंडमार्क और 6 अंकों का पिनकोड भेजें। बंद करने के लिए STOP लिखें।",
        "hinglish": "Hi {name}, main Dellivery se hoon. Address mein problem ki wajah se aapka {brand} ka order deliver nahi ho paya. Kripya house/flat number ke saath poora address, paas ka landmark aur 6 digit ka pincode bhejein. Band karne ke liye STOP likhein.",
        "ta": "வணக்கம் {name}, நான் Dellivery-யிலிருந்து பேசுகிறேன். முகவரியில் உள்ள சிக்கலால் உங்கள் {brand} ஆர்டரை டெலிவரி செய்ய முடியவில்லை. வீடு/பிளாட் எண்ணுடன் முழு முகவரி, அருகிலுள்ள அடையாளக் குறிப்பு மற்றும் 6 இலக்க பின்கோடு அனுப்புங்கள். நிறுத்த STOP என்று அனுப்புங்கள்.",
    },
    "open_cod": {
        "en": "Hi {name}, this is Dellivery. Your {brand} order of ₹{amount} couldn't be delivered because cash wasn't ready. You can pay online now (we'll send a payment link) or pick a new delivery time. Reply YES to pay online, or tell us a day and time. Reply STOP to opt out.",
        "hi": "नमस्ते {name}, मैं Dellivery से हूँ। नकद न होने के कारण आपका {brand} का ₹{amount} का ऑर्डर डिलीवर नहीं हो सका। आप अभी ऑनलाइन भुगतान कर सकते हैं (हम पेमेंट लिंक भेजेंगे) या नया समय चुन सकते हैं। ऑनलाइन भुगतान के लिए YES लिखें, या दिन और समय बताएँ। बंद करने के लिए STOP लिखें।",
        "hinglish": "Hi {name}, main Dellivery se hoon. Cash ready na hone ki wajah se aapka {brand} ka ₹{amount} ka order deliver nahi ho paya. Aap abhi online pay kar sakte hain (hum payment link bhejenge) ya naya delivery time chun sakte hain. Online pay ke liye YES likhein, ya din aur time batayein. Band karne ke liye STOP likhein.",
        "ta": "வணக்கம் {name}, நான் Dellivery-யிலிருந்து பேசுகிறேன். பணம் தயாராக இல்லாததால் உங்கள் {brand} ₹{amount} ஆர்டரை டெலிவரி செய்ய முடியவில்லை. இப்போது ஆன்லைனில் செலுத்தலாம் (பேமெண்ட் லிங்க் அனுப்புவோம்) அல்லது புதிய நேரத்தைத் தேர்வு செய்யலாம். ஆன்லைனில் செலுத்த YES என்று அனுப்புங்கள், அல்லது நாள் மற்றும் நேரம் சொல்லுங்கள். நிறுத்த STOP என்று அனுப்புங்கள்.",
    },
    "open_refused": {
        "en": "Hi {name}, this is Dellivery. Your {brand} order was refused at the door. Would you like us to try delivering again, or send it back to the seller? Reply STOP to opt out.",
        "hi": "नमस्ते {name}, मैं Dellivery से हूँ। आपका {brand} का ऑर्डर दरवाज़े पर लौटा दिया गया था। क्या हम दोबारा डिलीवरी की कोशिश करें, या ऑर्डर विक्रेता को वापस भेज दें? बंद करने के लिए STOP लिखें।",
        "hinglish": "Hi {name}, main Dellivery se hoon. Aapka {brand} ka order darwaze par wapas kar diya gaya tha. Kya hum dobara delivery try karein, ya order seller ko wapas bhej dein? Band karne ke liye STOP likhein.",
        "ta": "வணக்கம் {name}, நான் Dellivery-யிலிருந்து பேசுகிறேன். உங்கள் {brand} ஆர்டர் வாசலில் திருப்பி அனுப்பப்பட்டது. மீண்டும் டெலிவரி செய்யலாமா, அல்லது விற்பனையாளருக்குத் திருப்பி அனுப்பலாமா? நிறுத்த STOP என்று அனுப்புங்கள்.",
    },
    "ask_day": {
        "en": "Which day should we deliver? Any day from today up to 3 days ahead, except Sunday.",
        "hi": "किस दिन डिलीवरी करें? आज से 3 दिन के अंदर कोई भी दिन, रविवार को छोड़कर।",
        "hinglish": "Kis din delivery karein? Aaj se 3 din ke andar koi bhi din, Sunday ko chhodkar.",
        "ta": "எந்த நாளில் டெலிவரி செய்யலாம்? இன்று முதல் 3 நாட்களுக்குள், ஞாயிறு தவிர எந்த நாளும்.",
    },
    "ask_slot": {
        "en": "Which time suits you: morning, afternoon or evening?",
        "hi": "कौन सा समय ठीक रहेगा: सुबह, दोपहर या शाम?",
        "hinglish": "Kaun sa time theek rahega: subah, dopahar ya shaam?",
        "ta": "எந்த நேரம் வசதி: காலை, மதியம் அல்லது மாலை?",
    },
    "confirm_reattempt": {
        "en": "Got it. Shall we re-deliver on {date} in the {slot}? Reply YES to confirm.",
        "hi": "ठीक है। क्या हम {date} को {slot} में दोबारा डिलीवरी करें? पक्का करने के लिए YES लिखें।",
        "hinglish": "Theek hai. Kya hum {date} ko {slot} mein dobara delivery karein? Pakka karne ke liye YES likhein.",
        "ta": "சரி. {date} அன்று {slot} மீண்டும் டெலிவரி செய்யலாமா? உறுதிப்படுத்த YES என்று அனுப்புங்கள்.",
    },
    "sunday": {
        "en": "We don't deliver on Sundays. Please pick another day within the next 3 days.",
        "hi": "हम रविवार को डिलीवरी नहीं करते। कृपया अगले 3 दिनों में कोई और दिन बताएँ।",
        "hinglish": "Hum Sunday ko delivery nahi karte. Kripya agle 3 din mein koi aur din batayein.",
        "ta": "ஞாயிற்றுக்கிழமை டெலிவரி இல்லை. அடுத்த 3 நாட்களுக்குள் வேறு நாளைச் சொல்லுங்கள்.",
    },
    "bad_day": {
        "en": "We can only re-deliver from today up to 3 days ahead. Which day works for you?",
        "hi": "हम आज से 3 दिन के अंदर ही दोबारा डिलीवरी कर सकते हैं। कौन सा दिन ठीक रहेगा?",
        "hinglish": "Hum aaj se 3 din ke andar hi dobara delivery kar sakte hain. Kaun sa din theek rahega?",
        "ta": "இன்று முதல் 3 நாட்களுக்குள் மட்டுமே மீண்டும் டெலிவரி செய்ய முடியும். எந்த நாள் வசதி?",
    },
    "slot_passed": {
        "en": "That time has already passed for today. Please choose a later time or another day.",
        "hi": "आज के लिए वह समय निकल चुका है। कृपया बाद का समय या कोई और दिन चुनें।",
        "hinglish": "Aaj ke liye woh time nikal chuka hai. Kripya baad ka time ya koi aur din chunein.",
        "ta": "இன்றைக்கு அந்த நேரம் முடிந்துவிட்டது. பிந்தைய நேரம் அல்லது வேறு நாளைத் தேர்ந்தெடுங்கள்.",
    },
    "done_reattempt": {
        "en": "Done! Your order will be re-delivered on {date} in the {slot}. Please keep your phone on.",
        "hi": "हो गया! आपका ऑर्डर {date} को {slot} में दोबारा डिलीवर किया जाएगा। कृपया फ़ोन चालू रखें।",
        "hinglish": "Ho gaya! Aapka order {date} ko {slot} mein dobara deliver kiya jayega. Kripya phone on rakhein.",
        "ta": "முடிந்தது! உங்கள் ஆர்டர் {date} அன்று {slot} மீண்டும் டெலிவரி செய்யப்படும். தயவுசெய்து போனை ஆன் வைத்திருங்கள்.",
    },
    "landmark_noted": {
        "en": "The landmark I have noted is: {landmark}.",
        "hi": "मेरे पास लैंडमार्क यह दर्ज है: {landmark}।",
        "hinglish": "Mere paas landmark yeh likha hai: {landmark}.",
        "ta": "நான் குறித்து வைத்துள்ள அடையாளக் குறிப்பு: {landmark}.",
    },
    "sorry_confused": {
        "en": "Sorry for the confusion.",
        "hi": "भ्रम के लिए क्षमा करें।",
        "hinglish": "Confusion ke liye maaf kijiye.",
        "ta": "குழப்பத்திற்கு மன்னிக்கவும்.",
    },
    "rephrase": {
        "en": "Sorry for the confusion. I help with failed deliveries: I can book a new delivery slot, update your address or arrange online payment. Which one would you like?",
        "hi": "भ्रम के लिए क्षमा करें। मैं असफल डिलीवरी में मदद करता हूँ: नई डिलीवरी का समय तय करना, पता अपडेट करना या ऑनलाइन भुगतान। आप कौन सा चाहेंगे?",
        "hinglish": "Confusion ke liye maaf kijiye. Main failed delivery mein madad karta hoon: nayi delivery ka time, address update ya online payment. Aap kaun sa chahenge?",
        "ta": "குழப்பத்திற்கு மன்னிக்கவும். தோல்வியடைந்த டெலிவரிக்கு உதவுகிறேன்: புதிய டெலிவரி நேரம், முகவரி புதுப்பிப்பு அல்லது ஆன்லைன் கட்டணம். எதை விரும்புகிறீர்கள்?",
    },
    "explain_landmark": {
        "en": "A landmark is a well-known place near your home, such as a temple, mall, school, bank or ATM. For example: near City Mall.",
        "hi": "लैंडमार्क आपके घर के पास की कोई जानी-पहचानी जगह होती है, जैसे मंदिर, मॉल, स्कूल, बैंक या एटीएम। उदाहरण: सिटी मॉल के पास।",
        "hinglish": "Landmark aapke ghar ke paas koi jaani-pehchani jagah hoti hai, jaise mandir, mall, school, bank ya ATM. Udaharan: City Mall ke paas.",
        "ta": "அடையாளக் குறிப்பு என்பது உங்கள் வீட்டுக்கு அருகில் உள்ள பிரபலமான இடம், எ.கா. கோவில், மால், பள்ளி, வங்கி அல்லது ஏடிஎம். உதாரணம்: சிட்டி மால் அருகில்.",
    },
    "ask_address": {
        "en": "Thanks. I still need {missing}. Please send it.",
        "hi": "धन्यवाद। मुझे अभी {missing} चाहिए। कृपया भेजें।",
        "hinglish": "Shukriya. Mujhe abhi {missing} chahiye. Kripya bhejein.",
        "ta": "நன்றி. எனக்கு இன்னும் {missing} தேவை. தயவுசெய்து அனுப்புங்கள்.",
    },
    "bad_pin_len": {
        "en": "The pincode should be 6 digits. Please send the correct pincode.",
        "hi": "पिनकोड 6 अंकों का होना चाहिए। कृपया सही पिनकोड भेजें।",
        "hinglish": "Pincode 6 digit ka hona chahiye. Kripya sahi pincode bhejein.",
        "ta": "பின்கோடு 6 இலக்கமாக இருக்க வேண்டும். சரியான பின்கோடை அனுப்புங்கள்.",
    },
    "bad_pin_service": {
        "en": "Sorry, we can't deliver to pincode {pin}. Please check it and send another pincode.",
        "hi": "माफ़ कीजिए, हम पिनकोड {pin} पर डिलीवरी नहीं कर पाते। कृपया जाँचकर दूसरा पिनकोड भेजें।",
        "hinglish": "Maaf kijiye, hum pincode {pin} par delivery nahi kar paate. Kripya check karke doosra pincode bhejein.",
        "ta": "மன்னிக்கவும், பின்கோடு {pin}-க்கு எங்களால் டெலிவரி செய்ய முடியாது. சரிபார்த்து வேறு பின்கோடு அனுப்புங்கள்.",
    },
    "confirm_address": {
        "en": "Please confirm your address: {line1}, near {landmark}, {city} - {pin}. Reply YES to confirm.",
        "hi": "कृपया पता पक्का करें: {line1}, {landmark} के पास, {city} - {pin}। पक्का करने के लिए YES लिखें।",
        "hinglish": "Kripya address pakka karein: {line1}, {landmark} ke paas, {city} - {pin}. Pakka karne ke liye YES likhein.",
        "ta": "முகவரியை உறுதிப்படுத்துங்கள்: {line1}, {landmark} அருகில், {city} - {pin}. உறுதிப்படுத்த YES என்று அனுப்புங்கள்.",
    },
    "done_address": {
        "en": "Thank you! Your address has been updated. Our team will schedule the next delivery.",
        "hi": "धन्यवाद! आपका पता अपडेट हो गया है। हमारी टीम अगली डिलीवरी तय करेगी।",
        "hinglish": "Shukriya! Aapka address update ho gaya hai. Hamari team agli delivery tay karegi.",
        "ta": "நன்றி! உங்கள் முகவரி புதுப்பிக்கப்பட்டது. அடுத்த டெலிவரியை எங்கள் குழு திட்டமிடும்.",
    },
    "confirm_prepaid": {
        "en": "Shall I switch this order to online payment? We'll send you a payment link. Reply YES to confirm.",
        "hi": "क्या मैं इस ऑर्डर को ऑनलाइन भुगतान पर कर दूँ? हम आपको पेमेंट लिंक भेजेंगे। पक्का करने के लिए YES लिखें।",
        "hinglish": "Kya main is order ko online payment par kar doon? Hum aapko payment link bhejenge. Pakka karne ke liye YES likhein.",
        "ta": "இந்த ஆர்டரை ஆன்லைன் பணம் செலுத்துதலுக்கு மாற்றலாமா? பேமெண்ட் லிங்க் அனுப்புவோம். உறுதிப்படுத்த YES என்று அனுப்புங்கள்.",
    },
    "done_prepaid": {
        "en": "Done! Your order is now set to online payment. You'll get the payment link shortly.",
        "hi": "हो गया! आपका ऑर्डर अब ऑनलाइन भुगतान पर है। पेमेंट लिंक आपको जल्द मिलेगा।",
        "hinglish": "Ho gaya! Aapka order ab online payment par hai. Payment link aapko jaldi milega.",
        "ta": "முடிந்தது! உங்கள் ஆர்டர் இப்போது ஆன்லைன் பேமெண்ட்டுக்கு மாற்றப்பட்டது. பேமெண்ட் லிங்க் விரைவில் வரும்.",
    },
    "pay_link": {
        "en": "Pay securely here: {link}",
        "hi": "यहाँ सुरक्षित भुगतान करें: {link}",
        "hinglish": "Yahan safely pay karein: {link}",
        "ta": "பாதுகாப்பாக இங்கே செலுத்துங்கள்: {link}",
    },
    "confirm_rto": {
        "en": "Understood. Shall I cancel the delivery and send the order back to the seller? Reply YES to confirm.",
        "hi": "समझ गया। क्या मैं डिलीवरी रद्द करके ऑर्डर विक्रेता को वापस भेज दूँ? पक्का करने के लिए YES लिखें।",
        "hinglish": "Samajh gaya. Kya main delivery cancel karke order seller ko wapas bhej doon? Pakka karne ke liye YES likhein.",
        "ta": "புரிந்தது. டெலிவரியை ரத்து செய்து ஆர்டரை விற்பனையாளருக்குத் திருப்பி அனுப்பலாமா? உறுதிப்படுத்த YES என்று அனுப்புங்கள்.",
    },
    "done_rto": {
        "en": "Okay, your order will be sent back to the seller. Sorry for the trouble.",
        "hi": "ठीक है, आपका ऑर्डर विक्रेता को वापस भेजा जाएगा। असुविधा के लिए खेद है।",
        "hinglish": "Theek hai, aapka order seller ko wapas bhej diya jayega. Asuvidha ke liye khed hai.",
        "ta": "சரி, உங்கள் ஆர்டர் விற்பனையாளருக்குத் திருப்பி அனுப்பப்படும். சிரமத்திற்கு வருந்துகிறோம்.",
    },
    "opt_out_ack": {
        "en": "You've been unsubscribed. We won't message you again.",
        "hi": "आपको सूची से हटा दिया गया है। अब हम आपको संदेश नहीं भेजेंगे।",
        "hinglish": "Aapko list se hata diya gaya hai. Ab hum aapko message nahi bhejenge.",
        "ta": "நீங்கள் பட்டியலிலிருந்து நீக்கப்பட்டீர்கள். இனி உங்களுக்கு செய்தி அனுப்ப மாட்டோம்.",
    },
    "close_abuse": {
        "en": "I'm sorry this has been frustrating. I'll stop here. Our support team will help you directly if you need anything.",
        "hi": "असुविधा के लिए खेद है। मैं यहीं रुकता हूँ। ज़रूरत हो तो हमारी सपोर्ट टीम सीधे आपकी मदद करेगी।",
        "hinglish": "Asuvidha ke liye khed hai. Main yahin rukta hoon. Zaroorat ho toh hamari support team seedhe aapki madad karegi.",
        "ta": "சிரமத்திற்கு வருந்துகிறோம். நான் இத்துடன் நிறுத்துகிறேன். தேவைப்பட்டால் எங்கள் சப்போர்ட் குழு நேரடியாக உதவும்.",
    },
    "no_promise": {
        "en": "Sorry, I can't offer any price changes or special offers. I can re-deliver your order at a time you choose, or arrange a return. What would you prefer?",
        "hi": "माफ़ कीजिए, मैं कीमत में कोई बदलाव या विशेष ऑफ़र नहीं दे सकता। मैं आपके चुने समय पर दोबारा डिलीवरी करा सकता हूँ, या ऑर्डर वापस भिजवा सकता हूँ। आप क्या चाहेंगे?",
        "hinglish": "Maaf kijiye, main price mein koi badlav ya special offer nahi de sakta. Main aapke chune hue time par dobara delivery karwa sakta hoon, ya order wapas bhijwa sakta hoon. Aap kya chahenge?",
        "ta": "மன்னிக்கவும், விலை மாற்றங்கள் அல்லது சிறப்புச் சலுகைகளை என்னால் வழங்க முடியாது. நீங்கள் தேர்ந்தெடுக்கும் நேரத்தில் மீண்டும் டெலிவரி செய்யலாம், அல்லது ஆர்டரைத் திருப்பி அனுப்பலாம். எது வேண்டும்?",
    },
    "redirect": {
        "en": "I can only help with your delivery. Would you like to reschedule it, update your address or pay online?",
        "hi": "मैं सिर्फ़ आपकी डिलीवरी में मदद कर सकता हूँ। क्या आप डिलीवरी का समय बदलना, पता अपडेट करना या ऑनलाइन भुगतान करना चाहेंगे?",
        "hinglish": "Main sirf aapki delivery mein madad kar sakta hoon. Kya aap delivery ka time badalna, address update karna ya online pay karna chahenge?",
        "ta": "உங்கள் டெலிவரி தொடர்பாக மட்டுமே என்னால் உதவ முடியும். டெலிவரி நேரத்தை மாற்ற, முகவரியைப் புதுப்பிக்க அல்லது ஆன்லைனில் செலுத்த விரும்புகிறீர்களா?",
    },
    "handoff": {
        "en": "Thanks, I'm passing this to our support team and they'll contact you shortly.",
        "hi": "धन्यवाद, मैं यह हमारी सपोर्ट टीम को दे रहा हूँ, वे जल्द आपसे संपर्क करेंगे।",
        "hinglish": "Shukriya, main yeh hamari support team ko de raha hoon, woh jaldi aapse sampark karenge.",
        "ta": "நன்றி, இதை எங்கள் சப்போர்ட் குழுவிடம் ஒப்படைக்கிறேன்; விரைவில் உங்களைத் தொடர்பு கொள்வார்கள்.",
    },
    "reminder": {
        "en": "Hi {name}, a quick reminder about your {brand} delivery. Please reply with a day and time (morning/afternoon/evening), or reply STOP to opt out.",
        "hi": "नमस्ते {name}, आपके {brand} ऑर्डर की डिलीवरी के बारे में याद दिला रहा हूँ। कृपया दिन और समय (सुबह/दोपहर/शाम) बताएँ, या बंद करने के लिए STOP लिखें।",
        "hinglish": "Hi {name}, aapke {brand} order ki delivery ke baare mein yaad dila raha hoon. Kripya din aur time (subah/dopahar/shaam) batayein, ya band karne ke liye STOP likhein.",
        "ta": "வணக்கம் {name}, உங்கள் {brand} ஆர்டர் டெலிவரி பற்றிய நினைவூட்டல். நாள் மற்றும் நேரம் (காலை/மதியம்/மாலை) சொல்லுங்கள், அல்லது நிறுத்த STOP என்று அனுப்புங்கள்.",
    },
    "already_done": {
        "en": "Your request is already done.",
        "hi": "आपका अनुरोध पहले ही पूरा हो चुका है।",
        "hinglish": "Aapka request pehle hi ho chuka hai.",
        "ta": "உங்கள் கோரிக்கை ஏற்கனவே முடிந்துவிட்டது.",
    },
    "write_failed": {
        "en": "Sorry, we couldn't update this just now. Our support team will confirm it with you shortly.",
        "hi": "माफ़ कीजिए, अभी यह अपडेट नहीं हो सका। हमारी सपोर्ट टीम जल्द आपसे पुष्टि करेगी।",
        "hinglish": "Maaf kijiye, abhi yeh update nahi ho saka. Hamari support team jaldi aapse confirm karegi.",
        "ta": "மன்னிக்கவும், இப்போது இதைப் புதுப்பிக்க முடியவில்லை. எங்கள் சப்போர்ட் குழு விரைவில் உறுதிப்படுத்தும்.",
    },
    "ask_confirm": {
        "en": "Please reply YES to confirm or NO to change.",
        "hi": "कृपया पक्का करने के लिए YES या बदलने के लिए NO लिखें।",
        "hinglish": "Kripya pakka karne ke liye YES ya badalne ke liye NO likhein.",
        "ta": "உறுதிப்படுத்த YES அல்லது மாற்ற NO என்று அனுப்புங்கள்.",
    },
    "changed": {
        "en": "No problem. Please tell me what you'd like instead.",
        "hi": "कोई बात नहीं। कृपया बताइए आप क्या चाहते हैं।",
        "hinglish": "Koi baat nahi. Kripya batayein aap kya chahte hain.",
        "ta": "பரவாயில்லை. நீங்கள் என்ன விரும்புகிறீர்கள் என்று சொல்லுங்கள்.",
    },
    "not_applicable": {
        "en": "That option isn't available for this order. Please tell me a day and time for re-delivery, or I can arrange a return.",
        "hi": "यह विकल्प इस ऑर्डर के लिए उपलब्ध नहीं है। कृपया दोबारा डिलीवरी का दिन और समय बताएँ, या मैं ऑर्डर वापस भिजवा सकता हूँ।",
        "hinglish": "Yeh option is order ke liye available nahi hai. Kripya dobara delivery ka din aur time batayein, ya main order wapas bhijwa sakta hoon.",
        "ta": "இந்த ஆர்டருக்கு அந்த விருப்பம் கிடைக்கவில்லை. மீண்டும் டெலிவரிக்கான நாள் மற்றும் நேரத்தைச் சொல்லுங்கள், அல்லது ஆர்டரைத் திருப்பி அனுப்பலாம்.",
    },
}

_OPEN_BY_REASON = {
    "CUSTOMER_NOT_REACHABLE": "open_slot",
    "FUTURE_DELIVERY_REQUESTED": "open_later",
    "ADDRESS_ISSUE": "open_address",
    "COD_NOT_READY": "open_cod",
    "CUSTOMER_REFUSED": "open_refused",
}


def opening_key(reason_code: str) -> str:
    return _OPEN_BY_REASON.get(reason_code, "open_slot")


def render(key: str, lang: str, **kw) -> str:
    lang = lang if lang in LANGS else "en"
    return T[key][lang].format(**kw)


def slot_word(lang: str, slot: str) -> str:
    return SLOT_WORD.get(lang, SLOT_WORD["en"])[slot]


PIN_NF = {
    "pin_not_found": {
        "en": "I couldn't find pincode {pin} in the postal directory. Please check it and send the pincode again. If it is correct, send it once more and I'll go ahead.",
        "hi": "मुझे पोस्टल डायरेक्टरी में पिनकोड {pin} नहीं मिला। कृपया जाँचकर पिनकोड फिर से भेजें। अगर यह सही है, तो इसे एक बार और भेजें, मैं आगे बढ़ूँगा।",
        "hinglish": "Mujhe postal directory mein pincode {pin} nahin mila. Kripya check karke pincode dobara bhejein. Agar sahi hai, toh ek baar aur bhejein, main aage badhunga.",
        "ta": "அஞ்சல் பட்டியலில் பின்கோடு {pin} கிடைக்கவில்லை. சரிபார்த்து பின்கோடை மீண்டும் அனுப்புங்கள். சரியாக இருந்தால், இன்னொரு முறை அனுப்புங்கள், நான் தொடர்கிறேன்.",
    },
}

PIN_AREA = {
    "pin_area_mismatch": {
        "en": "Pincode {pin} covers {places}, but your address says {area}. Please check the pincode or the area. If both are correct, send the address once more and I'll go ahead.",
        "hi": "पिनकोड {pin} में {places} आते हैं, लेकिन आपके पते में {area} लिखा है। कृपया पिनकोड या इलाका जाँचें। अगर दोनों सही हैं, तो पता एक बार और भेजें, मैं आगे बढ़ूँगा।",
        "hinglish": "Pincode {pin} mein {places} aate hain, lekin aapke address mein {area} likha hai. Kripya pincode ya area check karein. Agar dono sahi hain, toh address ek baar aur bhejein, main aage badhunga.",
        "ta": "பின்கோடு {pin} {places} பகுதிகளைச் சேர்ந்தது, ஆனால் உங்கள் முகவரியில் {area} என்று உள்ளது. பின்கோடு அல்லது பகுதியைச் சரிபார்க்கவும். இரண்டும் சரியெனில், முகவரியை இன்னொரு முறை அனுப்புங்கள், நான் தொடர்கிறேன்.",
    },
}

_WHY = {
    # language: (opening, closing, what was done per outcome)
    "en": ("That was confirmed in this chat, so", "If that is not what you wanted, don't worry: I have asked our support team to check with you.",
           {"reattempt_scheduled": "I booked a new delivery slot.", "address_updated": "I updated the delivery address.",
            "switched_prepaid": "I switched the order to online payment.", "rto_confirmed": "I marked the order to be returned to the seller."}),
    "hi": ("इस चैट में इसकी पुष्टि हुई थी, इसलिए", "अगर आप ऐसा नहीं चाहते थे, तो चिंता न करें: मैंने हमारी सपोर्ट टीम को आपसे बात करने के लिए कहा है।",
           {"reattempt_scheduled": "मैंने डिलीवरी का नया समय तय किया।", "address_updated": "मैंने डिलीवरी का पता बदला।",
            "switched_prepaid": "मैंने ऑर्डर को ऑनलाइन भुगतान पर बदला।", "rto_confirmed": "मैंने ऑर्डर को विक्रेता को वापस भेजने के लिए दर्ज किया।"}),
    "hinglish": ("Is chat mein yeh confirm hua tha, isliye", "Agar aap aisa nahin chahte the, toh chinta mat kijiye: maine hamari support team ko aapse baat karne ke liye kaha hai.",
                 {"reattempt_scheduled": "maine delivery ka naya time set kiya.", "address_updated": "maine delivery address badla.",
                  "switched_prepaid": "maine order ko online payment par badla.", "rto_confirmed": "maine order ko seller ko wapas bhejne ke liye darj kiya."}),
    "ta": ("இந்த அரட்டையில் இது உறுதிப்படுத்தப்பட்டதால்,", "நீங்கள் இதை விரும்பவில்லை என்றால் கவலைப்பட வேண்டாம்: உங்களிடம் பேச எங்கள் சப்போர்ட் குழுவிடம் கேட்டுள்ளேன்.",
           {"reattempt_scheduled": "புதிய டெலிவரி நேரத்தைப் பதிவு செய்தேன்.", "address_updated": "டெலிவரி முகவரியை மாற்றினேன்.",
            "switched_prepaid": "ஆர்டரை ஆன்லைன் பேமெண்ட்டுக்கு மாற்றினேன்.", "rto_confirmed": "ஆர்டரை விற்பனையாளருக்குத் திருப்பி அனுப்பப் பதிவு செய்தேன்."}),
}
WHY = {f"why_{o}": {lg: f"{head} {done[o]} {tail}" for lg, (head, tail, done) in _WHY.items()} for o in _WHY["en"][2]}

COD_BACK = {
    "cod_back": {
        "en": "Once an order has been switched to online payment, I can't switch it back to cash here. I have passed your request to our support team to look at it.",
        "hi": "ऑनलाइन भुगतान पर बदलने के बाद मैं इसे यहाँ वापस कैश पर नहीं कर सकता/सकती। मैंने आपका अनुरोध हमारी सपोर्ट टीम को भेज दिया है।",
        "hinglish": "Online payment par badalne ke baad main ise yahan wapas cash par nahin kar sakta/sakti. Maine aapka request hamari support team ko bhej diya hai.",
        "ta": "ஆன்லைன் பேமெண்ட்டுக்கு மாற்றிய பிறகு, அதை இங்கே மீண்டும் பணமாக மாற்ற என்னால் முடியாது. உங்கள் கோரிக்கையை எங்கள் சப்போர்ட் குழுவுக்கு அனுப்பியுள்ளேன்.",
    },
}

MENU_LINES = {
    "en": ("Need a change? Reply with a number:", "1 - Change delivery address", "2 - Change delivery day/time", "3 - Pay online instead of cash", "4 - Cancel the order"),
    "hi": ("कुछ बदलना है? नंबर लिखकर भेजें:", "1 - डिलीवरी का पता बदलें", "2 - डिलीवरी का दिन/समय बदलें", "3 - कैश की जगह ऑनलाइन भुगतान", "4 - ऑर्डर रद्द करें"),
    "hinglish": ("Kuch badalna hai? Number bhejein:", "1 - Delivery address badlein", "2 - Delivery ka din/samay badlein", "3 - Cash ki jagah online payment", "4 - Order cancel karein"),
    "ta": ("மாற்றம் வேண்டுமா? எண்ணை அனுப்புங்கள்:", "1 - டெலிவரி முகவரியை மாற்ற", "2 - டெலிவரி நாள்/நேரத்தை மாற்ற", "3 - பணத்துக்குப் பதில் ஆன்லைனில் செலுத்த", "4 - ஆர்டரை ரத்து செய்ய"),
}


def menu_text(lang: str, prepaid: bool = True) -> str:
    head, a, d, p, c = MENU_LINES.get(lang, MENU_LINES["en"])
    return "\n".join([head, a, d, *([p] if prepaid else []), c])


NO_LM = {
    "ask_landmark_optional": {
        "en": "Thanks. Is there a landmark nearby (a temple, mall, school)? It is optional - send it, or reply NO LANDMARK to skip.",
        "hi": "धन्यवाद। पास में कोई लैंडमार्क है (मंदिर, मॉल, स्कूल)? यह ज़रूरी नहीं है - भेजें, या छोड़ने के लिए \"लैंडमार्क नहीं\" लिखें।",
        "hinglish": "Shukriya. Paas mein koi landmark hai (mandir, mall, school)? Yeh zaroori nahin hai - bhejein, ya chhodne ke liye \"landmark nahin\" likhein.",
        "ta": "நன்றி. அருகில் ஏதேனும் அடையாளம் (கோயில், மால், பள்ளி) உள்ளதா? இது கட்டாயமில்லை - அனுப்புங்கள், அல்லது தவிர்க்க \"அடையாளம் இல்லை\" என்று எழுதுங்கள்.",
    },
    "confirm_address_nolm": {
        "en": "Please confirm your address: {line1}, {city} - {pin} (no landmark). Reply YES to confirm.",
        "hi": "कृपया पता पक्का करें: {line1}, {city} - {pin} (कोई लैंडमार्क नहीं)। पक्का करने के लिए YES लिखें।",
        "hinglish": "Kripya address pakka karein: {line1}, {city} - {pin} (koi landmark nahin). Pakka karne ke liye YES likhein.",
        "ta": "முகவரியை உறுதிப்படுத்துங்கள்: {line1}, {city} - {pin} (அடையாளம் இல்லை). உறுதிப்படுத்த YES என்று அனுப்புங்கள்.",
    },
}

T.update(NO_LM)
T.update(COD_BACK)
T.update(PIN_NF)
T.update(PIN_AREA)
T.update(WHY)


def missing_text(lang: str, fields: list[str]) -> str:
    words = [MISSING.get(lang, MISSING["en"])[f] for f in fields]
    return JOIN.get(lang, " and ").join(words) if len(words) <= 2 else ", ".join(words[:-1]) + JOIN.get(lang, " and ") + words[-1]
