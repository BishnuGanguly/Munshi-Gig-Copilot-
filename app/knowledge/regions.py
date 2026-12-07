"""Indian states and union territories, and the words riders use for them.

Some articles apply only in some states (a state's gig-worker law). An article lists them in its header:

    regions: [karnataka]

Such an article is served when:
    - the question names one of its regions ("Bengaluru mein gig workers ka kanoon"), or
    - the question names no region and the rider's region is one of them, or
    - neither is known; the answer then says where it applies (see generation.format_sources).
A question that names another region ("Delhi mein ..."), or a rider known to be elsewhere, does not get it.

Region ids are lowercase slugs. Aliases include common spellings, Hindi names and big gig-work cities. Short or
ambiguous words ("UP", "MP", "Kota") are left out on purpose: a false match would hide the right article.
"""
from . import text as T

REGIONS: dict[str, tuple[str, ...]] = {
    # slug: (display name, aliases...)
    "andhra-pradesh": ("Andhra Pradesh", "andhra", "vijayawada", "visakhapatnam", "vizag", "आंध्र प्रदेश"),
    "arunachal-pradesh": ("Arunachal Pradesh", "itanagar"),
    "assam": ("Assam", "guwahati", "असम"),
    "bihar": ("Bihar", "patna", "बिहार", "पटना"),
    "chhattisgarh": ("Chhattisgarh", "raipur", "छत्तीसगढ़"),
    "goa": ("Goa", "panaji", "गोवा"),
    "gujarat": ("Gujarat", "ahmedabad", "surat", "vadodara", "गुजरात", "अहमदाबाद"),
    "haryana": ("Haryana", "gurugram", "gurgaon", "faridabad", "हरियाणा", "गुड़गांव", "गुरुग्राम"),
    "himachal-pradesh": ("Himachal Pradesh", "himachal", "shimla", "हिमाचल"),
    "jharkhand": ("Jharkhand", "ranchi", "jamshedpur", "झारखंड"),
    "karnataka": ("Karnataka", "bengaluru", "bangalore", "mysuru", "mysore", "hubli", "mangaluru",
                  "कर्नाटक", "बेंगलुरु", "बैंगलोर"),
    "kerala": ("Kerala", "kochi", "thiruvananthapuram", "केरल"),
    "madhya-pradesh": ("Madhya Pradesh", "indore", "bhopal", "मध्य प्रदेश", "इंदौर", "भोपाल"),
    "maharashtra": ("Maharashtra", "mumbai", "bombay", "pune", "nagpur", "thane", "महाराष्ट्र", "मुंबई", "पुणे"),
    "manipur": ("Manipur", "imphal"),
    "meghalaya": ("Meghalaya", "shillong"),
    "mizoram": ("Mizoram", "aizawl"),
    "nagaland": ("Nagaland", "kohima"),
    "odisha": ("Odisha", "orissa", "bhubaneswar", "ओडिशा"),
    "punjab": ("Punjab", "ludhiana", "amritsar", "पंजाब"),
    "rajasthan": ("Rajasthan", "jaipur", "jodhpur", "udaipur", "राजस्थान", "जयपुर", "जोधपुर"),
    "sikkim": ("Sikkim", "gangtok"),
    "tamil-nadu": ("Tamil Nadu", "tamilnadu", "chennai", "madras", "coimbatore", "madurai", "तमिलनाडु", "தமிழ்நாடு",
                   "சென்னை"),
    "telangana": ("Telangana", "hyderabad", "तेलंगाना", "हैदराबाद"),
    "tripura": ("Tripura", "agartala"),
    "uttar-pradesh": ("Uttar Pradesh", "lucknow", "noida", "ghaziabad", "kanpur", "varanasi", "उत्तर प्रदेश",
                      "लखनऊ", "नोएडा"),
    "uttarakhand": ("Uttarakhand", "dehradun", "उत्तराखंड"),
    "west-bengal": ("West Bengal", "bengal", "kolkata", "calcutta", "पश्चिम बंगाल", "कोलकाता"),
    "andaman-nicobar": ("Andaman and Nicobar Islands", "andaman", "port blair"),
    "chandigarh": ("Chandigarh", "चंडीगढ़"),
    "dadra-nagar-haveli-daman-diu": ("Dadra and Nagar Haveli and Daman and Diu", "daman", "silvassa"),
    "delhi": ("Delhi", "new delhi", "dilli", "दिल्ली"),
    "jammu-kashmir": ("Jammu and Kashmir", "jammu", "kashmir", "srinagar"),
    "ladakh": ("Ladakh", "leh"),
    "lakshadweep": ("Lakshadweep",),
    "puducherry": ("Puducherry", "pondicherry"),
}


def _key(words: str) -> str:
    return " ".join(T.tokens(words))


_ALIASES: dict[str, str] = {}
for _slug, _names in REGIONS.items():
    for _name in (_slug.replace("-", " "),) + _names:
        _ALIASES[_key(_name)] = _slug


def name(slug: str) -> str:
    return REGIONS[slug][0] if slug in REGIONS else slug


def normalize(value: str | None) -> str | None:
    """A region id from an id, a name or a city ("Bengaluru" -> "karnataka"); None if not recognised."""
    if not value or not value.strip():
        return None
    return _ALIASES.get(_key(value))


def mentioned(text: str) -> set[str]:
    """The regions a question names, by any of their names (whole words only)."""
    words = T.tokens(text)
    found = set()
    for n in (3, 2, 1):
        for i in range(len(words) - n + 1):
            slug = _ALIASES.get(" ".join(words[i:i + n]))
            if slug:
                found.add(slug)
    return found


def applies(doc_regions: list[str], named: set[str], rider: str | None) -> bool:
    """Whether an article limited to `doc_regions` may answer this question (see the module docstring)."""
    if not doc_regions:
        return True
    if named:
        return bool(named & set(doc_regions))
    if rider:
        return rider in doc_regions
    return True
