"""Text tools for the knowledge base: tokens in any Indian script, stopwords, fuzzy word matching, numbers.

Python's `\\w` splits Devanagari and Tamil words at their vowel signs (they are combining marks, not letters),
so tokens are built from Unicode categories instead: letters, marks and digits.
"""
import re
import unicodedata

from app.text import normalize_digits

# Question words, fillers and greetings in English, Hinglish and Hindi. A question made only of these has
# nothing to search for ("namaste", "kya hai"), which is how greetings stay out of the knowledge base.
STOPWORDS = frozenset("""
a an the is are was were be been am has have had i me my mine we our you your he she it they them this that these those
what which who whom whose how why when where can could should would will shall do does did done to of in on
at for from by with about as into over under and or but if then than so not no yes please tell me know want
need get got give let any some there here hi hello hey thanks thank ok okay munshi sir madam bhai ji
happen happens happened occur occurred met now just help urgent urgently quickly jaldi
kya kaise kaisa kaisi hai hain ho hoga hogi tha thi the ka ki ke ko se ne di sa mein me main mai mujhe mujhko hum
humko humein aap aapka aapki aapke tum tumhara mera meri mere apna apni apne yeh ye woh wo voh is us un
koi kuch kab kahan kidhar kaun kitna kitni kitne kyun kyon chahiye sakta sakte sakti karna karein kare karo
karu karun kar raha rahi rahe batao bataiye bataye bolo boliye samjhao liye wala wali wale aur ya bhi toh
to na nahi nahin haan acha accha theek namaste namaskar dhanyavad shukriya aaj kal abhi phir dobara aa le lo de
diya liya gaya gayi hua hui hue raha
क्या कैसे कैसा कैसी है हैं हो होगा थी था थे का की के को से में मैं मुझे हम हमें आप आपका आपकी आपके
तुम मेरा मेरी मेरे अपना अपनी अपने यह ये वह वो कोई कुछ कब कहाँ कहां कौन कितना कितनी कितने क्यों
चाहिए सकता सकते सकती करना करें करे करो कर रहा रही रहे बताओ बताइए बताएं बोलो लिए वाला वाली वाले
और या भी तो ना नहीं हाँ हां ठीक नमस्ते धन्यवाद शुक्रिया
""".split())

_NUM = re.compile(r"\d+(?:\.\d+)?")
_GROUPING = re.compile(r"(?<=\d),(?=\d)")


def tokens(text: str) -> list[str]:
    """Lower-cased words of any script; digits converted to 0-9."""
    text = unicodedata.normalize("NFKC", normalize_digits(text or "")).lower()
    out, cur = [], []
    for ch in text:
        if unicodedata.category(ch)[0] in "LMN":
            cur.append(ch)
        elif cur:
            out.append("".join(cur))
            cur = []
    if cur:
        out.append("".join(cur))
    return out


def content_tokens(text: str) -> list[str]:
    """The words worth searching for: no stopwords, no single letters, no duplicates, in order."""
    seen, out = set(), []
    for t in tokens(text):
        if len(t) < 2 or t in STOPWORDS or t in seen:
            continue
        seen.add(t)
        out.append(t)
    return out


def trigrams(word: str) -> set[str]:
    w = f" {word} "
    return {w[i:i + 3] for i in range(len(w) - 2)}


def similar(a: str, b: str) -> float:
    """Trigram overlap of two words (0-1): 'eshram' ~ 'shram', 'pension' ~ 'pensn'."""
    ta, tb = trigrams(a), trigrams(b)
    return len(ta & tb) / len(ta | tb) if ta and tb else 0.0


def matches(word: str, vocabulary: set[str], fuzzy: float = 0.55) -> bool:
    """Whether a query word is in a text's vocabulary: exactly, by a shared stem of 4+ letters (Hindi and English
    endings: 'pension' / 'pensioner', 'बनाएं' / 'बनाना'), or by spelling closeness (mis-transcriptions)."""
    if word in vocabulary:
        return True
    for v in vocabulary:
        n = min(len(word), len(v))
        if n >= 4 and (word.startswith(v[:max(4, n - 2)]) or v.startswith(word[:max(4, n - 2)])):
            return True
        if len(word) >= 4 and len(v) >= 4 and similar(word, v) >= fuzzy:
            return True
    return False


def numbers_in(text: str) -> list[str]:
    """Every number in a text, digits of any script converted, thousands separators removed."""
    return _NUM.findall(_GROUPING.sub("", normalize_digits(text or "")))
