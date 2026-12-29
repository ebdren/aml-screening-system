"""Reading list files. A file that is not exactly what we expect raises ListError; nothing is guessed."""
import csv, hashlib, io, re, urllib.request, zipfile
from datetime import date

from defusedxml import ElementTree as ET

from .names import parse

UN_URL = "https://scsanctions.un.org/resources/xml/en/consolidated.xml"


class ListError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _t(e, tag):
    return " ".join((e.findtext(tag) or "").split())


def parse_un(raw):
    try:
        root = ET.fromstring(raw)
    except Exception as e:
        raise ListError("UNREADABLE", f"UN file is not valid XML ({type(e).__name__})")
    if root.tag != "CONSOLIDATED_LIST" or root.find("INDIVIDUALS") is None or root.find("ENTITIES") is None:
        raise ListError("STRUCTURE", "UN file does not have the expected structure")
    out = []
    for tag, kind, pre in (("INDIVIDUAL", "person", "INDIVIDUAL"), ("ENTITY", "company", "ENTITY")):
        for e in root.iter(tag):
            name = " ".join(x for x in (_t(e, k) for k in ("FIRST_NAME", "SECOND_NAME", "THIRD_NAME", "FOURTH_NAME")) if x)
            orig = _t(e, "NAME_ORIGINAL_SCRIPT")
            no = _t(e, "REFERENCE_NUMBER")
            if not no or not parse(name, kind == "company").tokens:
                raise ListError("RECORD", f"UN record {no or _t(e, 'DATAID')} has no usable name or number")
            aliases = []
            for a in e.findall(pre + "_ALIAS"):
                n = _t(a, "ALIAS_NAME")
                if n:
                    aliases.append([n, _t(a, "QUALITY")])
            docs = [re.sub(r"\W", "", _t(d, "NUMBER")).upper() for d in e.findall(pre + "_DOCUMENT")]
            dob = [_t(d, "DATE") or _t(d, "YEAR") or _t(d, "NOTE") for d in e.findall("INDIVIDUAL_DATE_OF_BIRTH")]
            nat = [" ".join((v.text or "").split()) for v in e.findall("NATIONALITY/VALUE")]
            out.append(dict(list_no=no, kind=kind, name_ar=orig, name_en=name, aliases=aliases,
                            docs=[d for d in docs if len(d) >= 5], id_masked="", dob=", ".join(filter(None, dob))[:80],
                            nationality=", ".join(filter(None, nat))))
    return out, (root.get("dateGenerated") or "")[:10]


LOCAL_HEAD = ["list_no", "name_ar", "name_en", "national_id_masked", "kind"]


def parse_local(raw):
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ListError("UNREADABLE", "Local file is not UTF-8 text")
    rd = csv.DictReader(io.StringIO(text))
    if rd.fieldnames != LOCAL_HEAD:
        raise ListError("STRUCTURE", "Local file does not have the expected columns")
    out = []
    for i, r in enumerate(rd, 2):
        m = (r["national_id_masked"] or "").strip()
        if not r["list_no"] or not (r["name_ar"] or r["name_en"]) or r["kind"] not in ("person", "company"):
            raise ListError("RECORD", f"Local file line {i} is incomplete")
        if m and not re.fullmatch(r"[*\d]{14}", m):
            raise ListError("RECORD", f"Local file line {i} has a malformed ID")
        out.append(dict(list_no=r["list_no"], kind=r["kind"], name_ar=r["name_ar"], name_en=r["name_en"], aliases=[],
                        docs=[], id_masked=m, dob="", nationality="Egypt"))
    return out, ""


_MONTHS = {m: i for i, g in enumerate(("يناير", "فبراير", "مارس", "ابريل أبريل", "مايو", "يونيو", "يوليو", "اغسطس أغسطس",
                                       "سبتمبر سبتمير", "اكتوبر أكتوبر", "نوفمبر", "ديسمبر"), 1) for m in g.split()}
_ALIAS = re.compile(r"^\s*(?:و?شهرته|حركي|اسم اخر|سابق الادراج بالاسم|يحمل جنسية \S+ باسم)\s*[:/]?\s*")


def _one(v):
    return " ".join(str(v).split()) if v is not None else ""


def _eg_id(v):
    """The official file shows the last four digits, or a birth date instead. Anything else stops the update."""
    s = _one(v)
    if not s:
        return "", ""
    m = re.fullmatch(r"\*+(\d{4})|(\d{4})\*+", s)   # some cells were typed left to right; the visible part is still the ending
    if m:
        return "*" * 10 + (m.group(1) or m.group(2)), ""
    m = re.fullmatch(r"(\d{1,2}) (\S+) (\d{4})", s)
    if m and m.group(2) in _MONTHS:
        return "", date(int(m.group(3)), _MONTHS[m.group(2)], int(m.group(1))).isoformat()
    if not any(c.isdigit() for c in s):
        return "", ""
    raise ListError("RECORD", "The Egyptian list has an ID in an unknown format")


def parse_eg(raw):
    """Official Egyptian list (mlcu.org.eg), Excel file with three sheets."""
    import openpyxl
    try:
        z = zipfile.ZipFile(io.BytesIO(raw))
        if sum(i.file_size for i in z.infolist()) > 200_000_000:
            raise ValueError("too large")
        wb = openpyxl.load_workbook(io.BytesIO(raw), read_only=False, data_only=True)
    except Exception as e:
        raise ListError("UNREADABLE", f"The Egyptian list is not a readable Excel file ({type(e).__name__})")
    sh = {_one(s.title): list(s.iter_rows(values_only=True)) for s in wb}
    try:
        people, ents, firms = sh["الإرهابيين"], sh["الكيانات الإرهابية"], sh["الشخصيات الاعتبارية"]
        ok = [_one(x) for x in people[0][:8]] == ["الاسم", "الاسم بالانجليزية (الصيغة الاساسية)", "الاسم بالانجليزية صيغة بديلة 1", "الاسم بالانجليزية صيغة بديلة 2",
                                                 "اسم اخر", "الرقم القومي", "جواز السفر", "الجنسية"] \
            and _one(ents[1][1]) == "اسم الكيان" and _one(firms[1][1]) == "اسم الشخص الاعتباري"
    except (KeyError, IndexError):
        ok = False
    if not ok:
        raise ListError("STRUCTURE", "The Egyptian list does not have the expected sheets and columns")
    out = {}

    def add(kind, name_ar, name_en, aliases, docs, masked, dob, nat, ref):
        q = parse(name_ar or name_en, kind == "company")
        if not q.tokens or q.unsupported:
            raise ListError("RECORD", "The Egyptian list has a name that cannot be read")
        key = "EG-" + hashlib.sha256("|".join([kind, " ".join(t.norm for t in q.tokens), masked, dob]).encode()).hexdigest()[:8].upper()
        r = out.setdefault(key, dict(list_no=key, kind=kind, name_ar=name_ar, name_en=name_en, aliases=[], docs=[], id_masked=masked,
                                     dob=dob, nationality=nat, reference=""))
        for a in aliases:
            if a and [a, ""] not in r["aliases"]:
                r["aliases"].append([a, ""])
        r["docs"] += [d for d in docs if d not in r["docs"]]
        refs = [x for x in r["reference"].split("؛ ") if x]
        if ref and ref not in refs:
            r["reference"] = "؛ ".join(refs + [ref])[:400]

    for row in people[1:]:
        if not any(_one(x) for x in row):
            continue
        ar, en = _one(row[0]), _one(row[1])
        if not ar:
            raise ListError("RECORD", "The Egyptian list has a person without a name")
        masked, dob = _eg_id(row[5])
        al = [_one(row[2]), _one(row[3])] + [_ALIAS.sub("", x).strip() for x in str(row[4] or "").split("\n")]
        docs = [d for d in re.findall(r"[A-Z0-9]{6,}", str(row[6] or "").upper())]
        add("person", ar, en, al, docs, masked, dob, _one(row[7]) or "", _one(row[9]))
    for rows, c_en in ((ents, True), (firms, False)):
        for row in rows[2:]:
            full = str(row[1] or "").strip()
            if not full:
                continue
            al = [_one(x) for x in re.split(r"[\n/]", str(row[4] or ""))] if c_en else []
            add("company", _one(full.split("\n")[0]), _one(row[3]) if c_en else "", al, [], "", "", _one(row[2]) if c_en else "", _one(row[5] if c_en else row[4]))
    return list(out.values()), ""


def file_date_from_url(url):
    """The Egyptian file states its date only in its file name."""
    from urllib.parse import unquote
    m = re.search(r"(\d{1,2}) (\S+) (20\d{2})", unquote(url or ""))
    return date(int(m.group(3)), _MONTHS[m.group(2)], int(m.group(1))).isoformat() if m and m.group(2) in _MONTHS else ""


def download_un(url=UN_URL, timeout=40):
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "aml-screening-demo"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read(60_000_000)
    except Exception as e:
        raise ListError("DOWNLOAD", f"UN list could not be downloaded ({type(e).__name__})")
    return raw


PARSERS = {"un": parse_un, "eg": parse_eg, "local": parse_local}
