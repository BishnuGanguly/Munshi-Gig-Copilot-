"""Which script a rider wrote in, and whether a reply is written in it.

A Tamil question answered in Hinglish, or a Tamil "yes" answered in Tamil words spelt in Roman letters, cannot
be read by the rider: the live eval found both. Every reply the model writes is therefore told the rider's
script in plain words (`instruction`) and checked against it afterwards (`mismatch`). Roman letters are not
policed: Hinglish and English riders both write them, and the reply follows the rider's words there.
"""
SCRIPTS = {   # code: (first, last, script name, the language it means, or "" when it stands for several)
    "Deva": ("ऀ", "ॿ", "Devanagari", ""),            # Hindi, Marathi: the rider's own words decide
    "Beng": ("ঀ", "৿", "Bengali", "Bengali"),
    "Guru": ("਀", "੿", "Gurmukhi", "Punjabi"),
    "Gujr": ("઀", "૿", "Gujarati", "Gujarati"),
    "Orya": ("଀", "୿", "Odia", "Odia"),
    "Taml": ("஀", "௿", "Tamil", "Tamil"),
    "Telu": ("ఀ", "౿", "Telugu", "Telugu"),
    "Knda": ("ಀ", "೿", "Kannada", "Kannada"),
    "Mlym": ("ഀ", "ൿ", "Malayalam", "Malayalam"),
}
MIN_LETTERS = 2            # "हाँ", "ஆம்": a one-word yes is enough to know the script
MIN_SHARE = 0.5            # of a reply's non-Roman letters; Roman ones (Swiggy, e-Shram, ₹) are not counted


def _indian_letters(text: str) -> list[str]:
    return [c for c in text or "" if "ऀ" <= c <= "෿" and (c.isalpha() or not c.isascii())]


def indian_script(text: str) -> str | None:
    """The Indian script most of the text's Indian letters are in, or None (Roman letters, digits, nothing)."""
    letters = _indian_letters(text)
    if len(letters) < MIN_LETTERS:
        return None
    counts = {code: sum(lo <= c <= hi for c in letters) for code, (lo, hi, _, _) in SCRIPTS.items()}
    code = max(counts, key=counts.get)
    return code if counts[code] * 2 > len(letters) else None


def share(text: str, code: str) -> float:
    """The share of the text's non-Roman letters written in that script (0 when it has none at all)."""
    lo, hi = SCRIPTS[code][:2]
    letters = [c for c in text or "" if c.isalpha() and not c.isascii()]
    return sum(lo <= c <= hi for c in letters) / len(letters) if letters else 0.0


def instruction(rider_text: str) -> str:
    """One line for the model: the language and script to write in."""
    code = indian_script(rider_text)
    if code is None:
        if sum(c.isascii() and c.isalpha() for c in rider_text or "") >= 3:
            return ("The rider wrote in Roman letters: reply in Roman letters too (Hinglish if they wrote Hindi "
                    "words, English if they wrote English), even if earlier messages were in another script.")
        return ""
    _, _, script, language = SCRIPTS[code]
    if language:
        return (f"The rider wrote in {language}. Write the reply in {language}, in {script} script: not in Roman "
                f"letters, not in Hindi or English. Keep app names (Swiggy, Zomato) and ₹ amounts as they are.")
    return (f"The rider wrote in {script} script. Write the reply in the rider's language (Hindi or Marathi, as "
            f"they used), in {script} script, not in Roman letters.")


def mismatch(reply: str, rider_text: str) -> str | None:
    """Why the reply cannot be read by this rider, or None. A rider writing in an Indian script must get that
    script; one writing in Roman letters (Hinglish, English) must not get a reply mostly in another script."""
    code = indian_script(rider_text)
    if code is None:
        roman = sum(c.isascii() and c.isalpha() for c in rider_text or "")
        letters = [c for c in reply or "" if c.isalpha()]
        other = sum(not c.isascii() for c in letters)
        if roman >= 3 and letters and other / len(letters) > 0.5:
            return f"the rider wrote in Roman letters but {other / len(letters):.0%} of the reply is in another script"
        return None
    got = share(reply, code)
    if got >= MIN_SHARE:
        return None
    _, _, script, language = SCRIPTS[code]
    return f"the rider wrote in {language or script} but {got:.0%} of the reply is in {script} script"
