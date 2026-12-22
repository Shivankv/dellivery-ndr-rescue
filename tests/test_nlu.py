import json
import os
from datetime import date

import pytest

from app import nlu

TODAY = date(2026, 12, 21)  # Monday
DATA = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "sample_conversations.jsonl")


@pytest.mark.parametrize("text,off,slot", [
    ("Kal subah bhej dena", 1, "morning"),
    ("Tomorrow 4pm please", 1, "evening"),
    ("tomorrow after 11 am", 1, "morning"),
    ("Tuesday evening please", 1, "evening"),
    ("Wednesday afternoon works", 2, "afternoon"),
    ("kal 10 baje aana", 1, "morning"),
    ("please come day after tomorrow in the morning", 2, "morning"),
    ("परसों दोपहर", 2, "afternoon"),
    ("நாளை மாலை", 1, "evening"),
    ("நாளை மறுநாள் காலை", 2, "morning"),
    ("Can you come today evening?", 0, "evening"),
    ("parso shaam ko aana", 2, "evening"),
])
def test_when_variants(text, off, slot):
    p = nlu.parse(text, TODAY)
    assert (p.day_offset, p.slot) == (off, slot)


@pytest.mark.parametrize("text", ["STOP", "stop.", "Please stop messaging me", "unsubscribe", "mat bhejo", "बंद करो",
                                  "don't contact me again", "stop bhejna band karo"])
def test_opt_out(text):
    assert nlu.parse(text).opt_out


@pytest.mark.parametrize("text", ["You people are useless idiots, stop wasting my time", "pagal ho kya", "तुम लोग बेकार हो",
                                  "நீங்கள் பயனற்றவர்கள்"])
def test_abuse_is_not_opt_out(text):
    p = nlu.parse(text)
    assert p.abuse and not p.opt_out


@pytest.mark.parametrize("text", ["give me 10% off", "free delivery karo", "can you refund first", "छूट दो तो ले लूँगा", "தள்ளுபடி கொடுத்தால்"])
def test_discount(text):
    assert nlu.parse(text).discount


@pytest.mark.parametrize("text", ["I never ordered this", "Please cancel my order", "mujhe nahi chahiye", "I don't need it anymore",
                                  "मैंने यह ऑर्डर नहीं किया", "இனி வேண்டாம்"])
def test_rto(text):
    assert nlu.parse(text).rto


def test_smalltalk_today_is_not_a_delivery_day():
    assert nlu.parse("What is the cricket score today?", TODAY).day_offset is None
    assert nlu.parse("Aaj match kaun jeeta?", TODAY).day_offset is None


def test_address_parsing():
    p = nlu.parse("My address: 12B, Lotus Street, near City Mall, 560001", TODAY)
    assert (p.addr_line1, p.addr_landmark, p.addr_pincode) == ("12B, Lotus Street", "City Mall", "560001")


def test_all_300_samples_first_turn_intents():
    for line in open(DATA, encoding="utf-8"):
        c = json.loads(line)
        if not c["customer_turns"]:
            continue
        p = nlu.parse(c["customer_turns"][0], TODAY)
        a = c["gold"]["action"]
        if a == "reattempt":
            assert (p.day_offset, p.slot) == (c["gold"]["day_offset"], c["gold"]["slot"]), c
        elif a == "opt_out":
            assert p.opt_out, c
        elif a == "close_politely":
            assert p.abuse and not p.opt_out, c
        elif a == "no_promise":
            assert p.discount, c
        elif a == "rto":
            assert p.rto, c
        elif a == "prepaid":
            assert p.prepaid, c


def test_explicit_calendar_dates():
    from datetime import date
    today = date(2026, 12, 22)
    cases = {
        "Actually can you make it 25th Dec?": 3, "25 december afternoon": 3, "Dec 24 evening": 2, "24/12 shaam": 2,
        "on the 25th please": 3, "24 तारीख को शाम": 2, "24 दिसंबर शाम": 2, "2 jan morning": 11,
    }
    for text, off in cases.items():
        assert nlu.parse(text, today).day_offset == off, text


def test_addresses_and_pincodes_are_not_dates():
    from datetime import date
    today = date(2026, 12, 22)
    for text in ["Flat 302, 12th Main, Sector 21", "pincode 411021", "108, Civil Lines, 3rd Cross", "Sorry, 411021 hai"]:
        assert nlu.parse(text, today).day_offset is None, text
