"""The reply must be readable by the rider: their script, and English for an English rider."""
import pytest

from app.text import script


@pytest.mark.parametrize("text, is_english", [
    ("Got 1200 from Uber and spent 80 on tea", True),
    ("how much did I earn today", True),
    ("Swiggy se 600 aaye", False),
    ("is mahine kitne din kaam kiya", False),
    ("aaj ka hisaab", False),
    ("yes", False),                       # too short to tell: the earlier language stands
    ("स्विगी से 800", False),
])
def test_english_is_told_from_hinglish(text, is_english):
    assert script.english(text) is is_english


def test_an_english_rider_is_told_to_get_english():
    assert "plain English" in script.instruction("Got 1200 from Uber and spent 80 on tea")
    assert "Hinglish if they wrote Hindi" in script.instruction("Swiggy se 600 aaye")


def test_a_hinglish_reply_to_an_english_rider_is_a_mismatch():
    rider = "Got 1200 from Uber and spent 80 on tea"
    assert "Hinglish" in script.mismatch("Uber se ₹1,200 income; chai par ₹80 kharcha. Sahi hai?", rider)
    assert script.mismatch("Income ₹1,200 from Uber, ₹80 on tea. Is that right?", rider) is None
    assert script.mismatch("Uber se ₹1,200 aaye. Sahi hai?", "Uber se 1200 aaye") is None
