"""The same behaviour in all four languages (English, Hinglish, Hindi, Tamil): one table per feature."""
import pytest

from app.nlu import parse
from app.templates import render
from tests.test_flows import say

NR, AD, CO, RF = "CUSTOMER_NOT_REACHABLE", "ADDRESS_ISSUE", "COD_NOT_READY", "CUSTOMER_REFUSED"
LANGS = ["en", "hinglish", "hi", "ta"]
FIRST_ADDR = {"en": "Flat 5, Rose Villa, 411021", "hinglish": "Flat 5, Rose Villa, 411021", "hi": "फ्लैट 5, रोज़ विला, 411021", "ta": "பிளாட் 5, ரோஸ் வில்லா, 411021"}
YES = {"en": "yes", "hinglish": "haan", "hi": "हाँ", "ta": "ஆம்"}


async def done_address(env, lang):
    cid, _ = await env.start(reason=AD, lang=lang)
    await say(env, cid, FIRST_ADDR[lang]); await say(env, cid, "no landmark"); await say(env, cid, YES[lang])
    assert env.tms.writes_for("AWB1", "address"), "setup failed"
    return cid


CASES = {
    "thanks": {"en": "thank you so much", "hinglish": "bahut shukriya ji", "hi": "बहुत धन्यवाद", "ta": "மிக்க நன்றி"},
    "change_address": {"en": "I want to change the address", "hinglish": "address badalna hai", "hi": "मुझे पता बदलना है", "ta": "முகவரியை மாற்ற வேண்டும்"},
    "change_time": {"en": "I want to change the delivery time", "hinglish": "delivery ka time badalna hai", "hi": "डिलीवरी का समय बदलना है", "ta": "டெலிவரி நேரத்தை மாற்ற வேண்டும்"},
}


@pytest.mark.parametrize("lang", LANGS)
async def test_thanks_is_silent(env, lang):
    cid = await done_address(env, lang)
    assert await say(env, cid, CASES["thanks"][lang]) == []


@pytest.mark.parametrize("lang", LANGS)
async def test_change_address_after_done(env, lang):
    cid = await done_address(env, lang)
    out = await say(env, cid, CASES["change_address"][lang])
    assert out and out[0].startswith(render("ask_address", lang, missing="")[:12]), out


@pytest.mark.parametrize("lang", LANGS)
async def test_change_time_after_done(env, lang):
    cid = await done_address(env, lang)
    out = await say(env, cid, CASES["change_time"][lang])
    assert out and out[0] == render("ask_day", lang), out


PREV = {"en": "send it to my previous address", "hinglish": "pehle wale address pe bhej do", "hi": "पहले वाले पते पर भेज दीजिए", "ta": "முந்தைய முகவரிக்கு அனுப்புங்கள்"}
SECOND = {"en": "Flat 9, Lotus Street, 411045", "hinglish": "Flat 9, Lotus Street, 411045", "hi": "फ्लैट 9, लोटस स्ट्रीट, 411045", "ta": "பிளாட் 9, லோட்டஸ் தெரு, 411045"}


@pytest.mark.parametrize("lang", LANGS)
async def test_previous_address(env, lang):
    cid = await done_address(env, lang)
    await say(env, cid, CASES["change_address"][lang]); await say(env, cid, SECOND[lang]); await say(env, cid, "no landmark"); await say(env, cid, YES[lang])
    assert len(env.tms.writes_for("AWB1", "address")) == 2
    out = await say(env, cid, PREV[lang])
    assert out and "411021" in out[0], out


LM = {"en": ("Okay, near Hanuman Temple", "Hanuman Temple"), "hinglish": ("Accha, Hanuman Mandir ke paas", "Hanuman Mandir"),
      "hi": ("अच्छा, हनुमान मंदिर के पास", "हनुमान मंदिर"), "ta": ("சரி, அனுமன் கோயில் அருகில்", "அனுமன் கோயில்")}


@pytest.mark.parametrize("lang", LANGS)
async def test_landmark_without_filler(env, lang):
    cid, _ = await env.start(reason=AD, lang=lang)
    await say(env, cid, FIRST_ADDR[lang]); await say(env, cid, LM[lang][0]); await say(env, cid, YES[lang])
    assert env.tms.writes_for("AWB1", "address")[-1]["landmark"] == LM[lang][1], env.tms.writes_for("AWB1", "address")


READBACK = {"en": "which landmark did you save?", "hinglish": "kaun sa landmark save kiya?", "hi": "कौन सा लैंडमार्क सेव किया?", "ta": "எந்த அடையாளம் சேமித்தீர்கள்?"}


@pytest.mark.parametrize("lang", LANGS)
async def test_landmark_read_back(env, lang):
    cid, _ = await env.start(reason=AD, lang=lang)
    await say(env, cid, FIRST_ADDR[lang]); await say(env, cid, LM[lang][0])
    out = await say(env, cid, READBACK[lang])
    assert out and LM[lang][1] in " ".join(out), out


CANCEL = {"en": "cancel my order", "hinglish": "order cancel kar do", "hi": "ऑर्डर कैंसिल कर दो", "ta": "ஆர்டரை ரத்து செய்யுங்கள்"}
PAY = {"en": "I want to pay online", "hinglish": "online pay kar dunga", "hi": "मैं ऑनलाइन भुगतान करूँगा", "ta": "ஆன்லைனில் செலுத்துகிறேன்"}
HUMAN = {"en": "I want to talk to a person", "hinglish": "kisi insaan se baat karni hai", "hi": "मुझे किसी इंसान से बात करनी है", "ta": "மனிதரிடம் பேச வேண்டும்"}


@pytest.mark.parametrize("lang", LANGS)
async def test_cancel_asks_for_confirmation(env, lang):
    cid, _ = await env.start(reason=NR, lang=lang)
    out = await say(env, cid, CANCEL[lang])
    assert out and out[0] == render("confirm_rto", lang), out
    assert env.tms.writes_for("AWB1", "rto") == []


@pytest.mark.parametrize("lang", LANGS)
async def test_pay_online_asks_for_confirmation(env, lang):
    cid, _ = await env.start(reason=CO, lang=lang)
    out = await say(env, cid, PAY[lang])
    assert out and out[0] == render("confirm_prepaid", lang), out


@pytest.mark.parametrize("lang", LANGS)
async def test_human_request(env, lang):
    cid, _ = await env.start(reason=NR, lang=lang)
    out = await say(env, cid, HUMAN[lang])
    assert out and out[0] == render("handoff", lang), out


@pytest.mark.parametrize("lang", LANGS)
async def test_menu_digits(env, lang):
    cid = await done_address(env, lang)
    out = await say(env, cid, "2")
    assert out and out[0] == render("ask_day", lang), out


# ---- a second wording per language for the riskiest intents ----------------------------------------------------------------
V2 = {
    "thanks": {"en": "ok thanks", "hinglish": "theek hai, thanks", "hi": "ठीक है, धन्यवाद", "ta": "சரி, நன்றி"},
    "change_address": {"en": "Actually the address is wrong, can I change it?", "hinglish": "address galat hai, change kar sakte hain?",
                       "hi": "पता गलत है, क्या बदल सकते हैं?", "ta": "முகவரி தவறு, மாற்ற முடியுமா?"},
    "change_time": {"en": "please reschedule the delivery", "hinglish": "delivery reschedule kar do", "hi": "डिलीवरी का दिन बदल दीजिए", "ta": "டெலிவரி தேதியை மாற்றுங்கள்"},
}


@pytest.mark.parametrize("lang", LANGS)
async def test_v2_thanks_is_silent(env, lang):
    cid = await done_address(env, lang)
    assert await say(env, cid, V2["thanks"][lang]) == []


@pytest.mark.parametrize("lang", LANGS)
async def test_v2_change_address(env, lang):
    cid = await done_address(env, lang)
    out = await say(env, cid, V2["change_address"][lang])
    assert out and out[0].startswith(render("ask_address", lang, missing="")[:12]), out


@pytest.mark.parametrize("lang", LANGS)
async def test_v2_change_time(env, lang):
    cid = await done_address(env, lang)
    out = await say(env, cid, V2["change_time"][lang])
    assert out and out[0] == render("ask_day", lang), out


CONFUSED = {"en": "I did not understand", "hinglish": "samajh nahin aaya", "hi": "मुझे समझ नहीं आया", "ta": "எனக்குப் புரியவில்லை"}


@pytest.mark.parametrize("lang", LANGS)
async def test_confused_customer_is_never_sent_to_cancellation(env, lang):
    cid, _ = await env.start(reason=NR, lang=lang)
    out = await say(env, cid, CONFUSED[lang])
    assert out and out[0] != render("confirm_rto", lang), out
    assert env.tms.writes_for("AWB1") == []


@pytest.mark.parametrize("lang", LANGS)
async def test_stop_in_every_language(env, lang):
    word = {"en": "STOP", "hinglish": "STOP", "hi": "बंद करो", "ta": "நிறுத்து"}[lang]
    cid, _ = await env.start(reason=NR, lang=lang)
    await say(env, cid, CONFUSED[lang])            # settles the chat language (a bare STOP keeps it)
    out = await say(env, cid, word)
    assert out and out[0] == render("opt_out_ack", lang), out


COD_PHRASE = {"en": "actually I need to change back to pay on delivery", "hinglish": "delivery ke time paise dunga, wapas badal do",
              "hi": "डिलीवरी पर भुगतान करूँगा, वापस बदल दीजिए", "ta": "டெலிவரியின் போது பணம் செலுத்துகிறேன், மீண்டும் மாற்றுங்கள்"}


@pytest.mark.parametrize("lang", LANGS)
async def test_back_to_pay_on_delivery_without_the_word_cash(env, lang):
    cid, _ = await env.start(reason=CO, lang=lang)
    await say(env, cid, "pay by UPI"); await say(env, cid, "yes")
    assert env.tms.writes_for("AWB1", "payment-mode")
    out = await say(env, cid, COD_PHRASE[lang])
    assert out and out[0].startswith(render("cod_back", lang)), out


@pytest.mark.parametrize("lang", LANGS)
async def test_pincode_not_in_directory_warning_in_every_language(env, lang):
    async def fn(pin):
        return {"not_found": True}
    env.svc.agent.pin_lookup = fn
    cid, _ = await env.start(reason=AD, lang=lang)
    out = await say(env, cid, FIRST_ADDR[lang].replace("411021", "411999") + ", near Park" if lang == "en" else FIRST_ADDR[lang].replace("411021", "411999"))
    assert out and out[0].startswith(render("pin_not_found", lang, pin="411999")[:15]), out


# ---- questioning a change that was already made ----------------------------------------------------------------------------
WHY = {"en": ["why did you change it to online payment?", "I never asked for this"],
       "hinglish": ["online payment kyun kar diya?", "maine yeh nahi bola tha"],
       "hi": ["आपने ऑनलाइन भुगतान क्यों किया?", "मैंने ऐसा नहीं कहा था"],
       "ta": ["ஏன் ஆன்லைன் பேமெண்ட்டுக்கு மாற்றினீர்கள்?", "நான் இதைக் கேட்கவில்லை"]}


@pytest.mark.parametrize("lang,msg", [(lg, m) for lg in LANGS for m in WHY[lg]])
async def test_questioning_a_change_is_explained_and_sent_to_ops(env, lang, msg):
    cid, _ = await env.start(reason=CO, lang=lang)
    await say(env, cid, "pay by UPI"); await say(env, cid, "yes")
    cid_lang = env.svc.store.get_conversation(cid)["state"]["lang"]
    out = await say(env, cid, msg)
    used = env.svc.store.get_conversation(cid)["state"]["lang"]
    assert out and out[0].startswith(render("why_switched_prepaid", used)), (cid_lang, used, out)
    assert used == lang, out
    assert env.svc.store.get_conversation(cid)["needs_ops"] == 1
    assert len(env.tms.writes_for("AWB1", "payment-mode")) == 1 and env.tms.writes_for("AWB1", "rto") == []


@pytest.mark.parametrize("lang", LANGS)
async def test_why_after_an_address_change_does_not_reopen_it(env, lang):
    cid = await done_address(env, lang)
    msg = {"en": "why did you change my address?", "hinglish": "mera address kyun badal diya?",
           "hi": "आपने मेरा पता क्यों बदल दिया?", "ta": "என் முகவரியை ஏன் மாற்றினீர்கள்?"}[lang]
    out = await say(env, cid, msg)
    assert out and out[0].startswith(render("why_address_updated", lang)), out
    assert len(env.tms.writes_for("AWB1", "address")) == 1


# ---- short and colloquial words for the time of day --------------------------------------------------------------------------
@pytest.mark.parametrize("text,slot", [
    ("eve", "evening"), ("tue eve", "evening"), ("evng", "evening"), ("morn", "morning"), ("mrng pls", "morning"), ("aftn", "afternoon"),
    ("sube", "morning"), ("dopehar ko", "afternoon"), ("सबेरे", "morning"), ("सायं", "evening"),
    ("சாயங்காலம்", "evening"), ("saayangalam", "evening"),
    ("christmas eve", None), ("new year eve", None), ("Steve", None)])
def test_short_time_words(text, slot):
    assert parse(text).slot == slot
