"""Name normalisation and comparison. Fixed rules only: no AI, no randomness.

Every name becomes a list of tokens. A token carries a normalised spelling and a
"skeleton" (consonants on one shared alphabet), so أحمد, احمد, Ahmed and Ahmad compare.
"""
import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache

from rapidfuzz.fuzz import ratio

STRONG, SIMILAR, NONE = 2, 1, 0

_DIACRITICS = re.compile(r"[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed\u0640]")
_AR = re.compile(r"[\u0621-\u064a\u066e-\u06d3]")
_AR_FOLD = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي", "ئ": "ي", "ؤ": "و",
                          "ة": "ه", "ء": "", "ک": "ك", "ی": "ي", "ې": "ي", "ۀ": "ه", "ہ": "ه", "ھ": "ه"})
_AR_SKEL = {"ب": "b", "پ": "b", "ت": "t", "ث": "T", "ٹ": "t", "ج": "g", "گ": "g", "ح": "h", "خ": "X",
            "چ": "S", "د": "d", "ذ": "d", "ڈ": "d", "ر": "r", "ړ": "r", "ز": "z", "ژ": "z", "س": "s",
            "ش": "S", "ص": "s", "ض": "d", "ط": "t", "ظ": "z", "غ": "g", "ف": "f", "ڤ": "f", "ق": "k",
            "ك": "k", "ل": "l", "م": "m", "ن": "n", "ه": "h"}
_LAT_ARTICLES = {"al", "el", "ul", "ur", "ar", "as", "ash", "at", "az", "an", "ad", "ed", "ud", "es", "il"}
_FILLER = {"bin", "ben", "ibn", "bint", "ould", "بن", "ابن", "بنت", "mr", "mrs", "ms", "dr", "eng",
           "the", "of", "for", "and", "و"}
_COMPANY = {"company", "co", "ltd", "limited", "llc", "inc", "corp", "corporation", "sae", "est", "group",
            "شركه", "شركة", "مؤسسه", "موسسه", "المحدوده", "محدوده", "مجموعه", "شمم", "ذمم"}


@dataclass(frozen=True)
class Token:
    ar: bool
    norm: str
    skel: str
    alt: str = ""    # second reading when "al/el" may or may not be the article
    canon: str = ""  # very common names that share consonants but are different names


@dataclass(frozen=True)
class Name:
    raw: str
    tokens: tuple
    unsupported: bool  # contains letters from a script these rules cannot read


# Mohamed/Mahmoud, Hassan/Hussein and Ahmed/Hamed share consonants, so they are told apart by name.
_CANON_AR = {"محمد": "mohamed", "محمود": "mahmoud", "احمد": "ahmed", "حسن": "hassan", "حسين": "hussein",
             "حامد": "hamed", "حمد": "hamad", "حميد": "hamid"}
_CANON_LAT = [(re.compile(r), n) for r, n in (
    (r"m[ou]?h?h?am+[aeiou]{0,2}[dt]|mohd|muhamed|mohmed", "mohamed"), (r"mahm[ou]{1,2}d", "mahmoud"),
    (r"ahh?m[aeiou]d|achmad|akhmed", "ahmed"), (r"h[ou]s+[aeiy]{1,3}n", "hussein"), (r"has+[ae]n", "hassan"))]
_STRICT = str.maketrans("T", "t")
_LOOSE = str.maketrans("gXzST", "kkdss")


def _canon_lat(w):
    return next((n for r, n in _CANON_LAT if r.fullmatch(w)), "")


def _collapse(s):
    return re.sub(r"(.)\1+", r"\1", s)


def _skel_ar(w):
    if w.startswith("عبد") and len(w) > 4:
        return "bd" + _skel_ar(w[3:])
    s = "".join(_AR_SKEL.get(c, "") for c in w)
    if len(s) > 1 and s.endswith("h"):
        s = s[:-1]
    return _collapse(s) or w[:1]


def _skel_lat(w):
    if w.startswith("abd") and len(w) > 4:
        return "bd" + _skel_lat(w[3:])
    w = re.sub(r"c(?=[eiy])", "s", w.replace("dj", "g"))
    for a, b in (("kh", "X"), ("sh", "S"), ("ch", "S"), ("gh", "g"), ("th", "T"), ("dh", "d"), ("ph", "f")):
        w = w.replace(a, b)
    s = "".join(c for c in w.translate(str.maketrans("cqjpvx", "kkgbfk")) if c not in "aeiouyw")
    if len(s) > 1 and s.endswith("h"):
        s = s[:-1]
    return _collapse(s) or w[:1]


def _arabic_tokens(words):
    out = []
    i = 0
    while i < len(words):
        w = words[i]
        nxt = words[i + 1] if i + 1 < len(words) else None
        if w == "عبد" and nxt:
            w, i = w + nxt, i + 1
        elif w in ("ابو", "ابي", "ابا", "ام") and nxt:
            w, i = "ابو" * (w != "ام") + "ام" * (w == "ام") + re.sub(r"^ال(?=..)", "", nxt), i + 1
        i += 1
        if w in ("الدين", "الله") and out:
            out[-1] += {"الدين": "دين", "الله": "له"}[w]
            continue
        if w.startswith("عبد") and len(w) > 4:
            w = "عبد" + re.sub(r"^ال(?=.)", "", w[3:])
        else:
            if len(w) > 4 and w.startswith("ال"):
                w = w[2:]
            w = re.sub(r"(?<=..)الدين$", "دين", w)
            w = re.sub(r"(?<=..)الله$", "له", w)
        out.append(w)
    return [Token(True, w, _skel_ar(w), "", _CANON_AR.get(w, "")) for w in out if w]


def _latin_tokens(words):
    out = []
    i = 0
    while i < len(words):
        w = words[i]
        i += 1
        if re.fullmatch(r"abd(?:[aeiou]{0,2}[lr]?)", w) and i < len(words):
            if words[i] in _LAT_ARTICLES and i + 1 < len(words):
                i += 1
            nxt = words[i]
            i += 1
            nxt = "lah" if re.fullmatch(r"[aeu]?l+ah", nxt) else re.sub(r"^[ae]l-?(?=....)", "", nxt)
            out.append("abd" + nxt)
            continue
        if w in ("abu", "abou", "abo", "abi", "aboul", "abul", "um", "umm", "om") and i < len(words):
            if words[i] in _LAT_ARTICLES and i + 1 < len(words):
                i += 1
            out.append(("um" if "m" in w else "abu") + words[i])
            i += 1
            continue
        if w in _LAT_ARTICLES and i < len(words):
            continue
        if re.fullmatch(r"(?:[aeu][ld])?d+(?:i|ee|y)ne?", w) and out:
            out[-1] += "din"
            continue
        if re.fullmatch(r"[aeu]?l+ah", w) and out:
            out[-1] += "lah"
            continue
        m = re.fullmatch(r"abd[aeiou]{0,2}(?:l(?=.))?(.{2,})", w)
        if m:
            w = "abd" + m.group(1)
        else:
            w = re.sub(r"^[ae]l(?=[^aeiou]...)", "", w)
            w = re.sub(r"(?<=..)(?:[aeiu][ld])d*(?:i|ee)ne?$", "din", w)
            w = re.sub(r"(?<=..)[aeu]ll?ah$", "lah", w)
        out.append(w)
    return [Token(False, w, _skel_lat(w), _skel_lat(w[2:]) if re.match(r"[ae]l[aeiou]...", w) else "", _canon_lat(w))
            for w in out if w]


@lru_cache(maxsize=50000)
def parse(raw, company=False):
    s = unicodedata.normalize("NFKC", raw or "")
    s = _DIACRITICS.sub("", s).translate(_AR_FOLD).lower()
    s = "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))
    s = s.replace("ı", "i").replace("ø", "o").replace("ł", "l").replace("ß", "ss").replace("æ", "ae")
    s = re.sub(r"['’‘`ʿʾʼ]", "", s)
    unsupported = any(c.isalpha() and not _AR.match(c) and not ("a" <= c <= "z") for c in s)
    words = re.findall(r"[a-z0-9]+|[\u0621-\u064a\u066e-\u06d3]+", s)
    drop = _FILLER | (_COMPANY if company else set())
    kept = [w for w in words if w not in drop] or words
    ar = [w for w in kept if _AR.match(w)]
    lat = [w for w in kept if not _AR.match(w)]
    return Name(raw, tuple(_arabic_tokens(ar) + _latin_tokens(lat)), unsupported)


@lru_cache(maxsize=400000)
def token_sim(a, b):
    if a.canon and b.canon:
        return (1.0 if a.ar == b.ar else 0.97) if a.canon == b.canon else 0.75
    if a.ar == b.ar and a.norm == b.norm:
        return 1.0
    x, y = a.skel.translate(_STRICT), b.skel.translate(_STRICT)
    same = x == y or (a.alt and a.alt.translate(_STRICT) == y) or (b.alt and b.alt.translate(_STRICT) == x)
    loose = a.skel.translate(_LOOSE) == b.skel.translate(_LOOSE)
    if a.ar == b.ar:
        r = ratio(a.norm, b.norm) / 100
        if same:
            return max(r, 0.93 if r >= 0.7 and len(a.skel) >= 2 else 0.80)
        if loose and r >= 0.7:
            return max(r, 0.88)
        return r if r >= 0.8 else r * 0.6
    if same:
        return 0.95 if len(a.skel) >= 2 else 0.88
    if loose and len(a.skel) >= 2:
        return 0.90
    return ratio(x, y) / 100 * 0.8


def joined_key(tokens):
    return "".join(t.skel for t in tokens).translate(_LOOSE)


def _joined(a, b):
    """Same letters, different spacing: Walijan / Wali Jan."""
    x, y = joined_key(a), joined_key(b)
    return ratio(x, y) / 100 if min(len(x), len(y)) >= 5 and len(a) != len(b) else 0


def _w(v):
    return v if v >= 0.75 else v * 0.3   # one completely different word must sink the whole name


def _ordered(s, l):
    """Best in-order alignment of every token of the shorter name inside the longer one."""
    m, n = len(s), len(l)
    neg = -9.0
    prev = [0.0] * (n + 1)
    for i in range(1, m + 1):
        cur = [neg] * (n + 1)
        for j in range(i, n + 1):
            cur[j] = max(cur[j - 1], prev[j - 1] + _w(token_sim(s[i - 1], l[j - 1])))
        prev = cur
    return prev[n] / m


def _unordered(s, l):
    left, total = list(l), 0.0
    for t in s:
        best = max(left, key=lambda x: token_sim(t, x))
        total += _w(token_sim(t, best))
        left.remove(best)
    return total / len(s)


def compare(query, listed, single_ok=False):
    """Return (level, score 0-100)."""
    a, b = query.tokens, listed.tokens
    if not a or not b:
        return NONE, 0
    s, l = (a, b) if len(a) <= len(b) else (b, a)
    m, n = len(s), len(l)
    if m == 1:
        # One word is not enough to identify a person: it only counts against another single word,
        # or when the listed person has no other name (single_ok).
        best = token_sim(s[0], l[0])
        if n == 1 and best >= 0.93:
            return STRONG, round(best * 100)
        if single_ok and best >= 0.93 and len(s[0].skel) >= 3:
            return SIMILAR, round(best * 100)
        if n == 1 and best >= 0.88:
            return SIMILAR, round(best * 100)
        if n == 2 and _joined(a, b) >= 0.95:
            return SIMILAR, 95
        return NONE, round(best * 50)
    o = _ordered(s, l)
    score = round(o * 100)
    if o >= 0.93 and (m >= 3 or m == n):
        return STRONG, score
    # A two-word name inside a longer one must share the first name (father + grandfather alone is noise).
    if (o >= 0.86 and (m >= 3 or m == n)) or (o >= 0.93 and token_sim(a[0], b[0]) >= 0.88):
        return SIMILAR, score
    u = _unordered(s, l) if m >= 3 or m == n else 0
    if u >= 0.95:
        return SIMILAR, round(u * 100)
    j = _joined(a, b)
    if j >= 0.95:
        return SIMILAR, round(j * 100)
    return NONE, max(score, 0)
