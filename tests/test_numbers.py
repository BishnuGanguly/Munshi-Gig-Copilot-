import pytest

from app.text.numbers import words_to_digits


# ---------------------------------------------------------------- as speech-to-text writes them (live edge cases)
@pytest.mark.parametrize("text, expected", [
    ("5 sau ka petrol", "500 ka petrol"),          # live: became "5 100" and the model's 500 was refused
    ("2 hazaar aaye", "2000 aaye"),
    ("2 hazar 5 sau", "2500"),
    ("12 sau", "1200"),
    ("2 sau 50", "250"),
    ("1.5 lakh", "150000"),
    ("aaj 2 lakh aaye", "aaj 200000 aaye"),          # so the over-limit refusal sees 200000, not 2 and 100000
    ("2 हजार", "2000"),
    ("3k aaye", "3000 aaye"),
    ("1.2k mila", "1200 mila"),
    ("five hundred", "500"),
    ("got fifteen hundred from uber", "got 1500 from uber"),
    ("two thousand five hundred", "2500"),
    ("twenty five rupees", "25 rupees"),
])
def test_digits_and_words_mixed_become_one_amount(text, expected):
    assert words_to_digits(text) == expected


@pytest.mark.parametrize("text", ["spent 250 on petrol", "800 900", "Rs.1,200/- aaye", "250.50 ka", "one more entry",
                                  "15 tareekh ko", "2nd ko 500"])
def test_plain_numbers_and_ordinary_words_are_left_alone(text):
    assert words_to_digits(text) == text
