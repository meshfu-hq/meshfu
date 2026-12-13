"""English (UK), English (Canada) and English (Australia) from MeshFu's US English, by a reviewed word list.

    cd web && node tools/svelte-strings.mjs src ../../meshfu-plugins > /path/page.json && cd ..
    python tools/lang/strings.py /path/page.json --plugins ../meshfu-plugins > /path/strings.json
    python tools/lang/english_variants.py /path/strings.json            # writes meshfu/lang/en-GB.json, en-CA.json, en-AU.json
    python tools/lang/english_variants.py /path/strings.json --review tools/lang/english_variants_review.md

Each file holds only the sentences whose spelling differs; the page falls back to US English for the rest. Words are
changed whole, keeping their capitals, and never inside {fields}, URLs, code-like words or the names below.

The rules, as reviewed (MeshFu's sentences, 2026-12):
- all three: -our (colour, favourite, behaviour, neighbour, honour, labour), -re (centre, theatre; metre, kilometre and
  litre as units only: a measuring device such as an SWR meter stays "meter"), licence as a noun ("licensed" is the
  verb in every variant), defence, offence, grey, acknowledgement, practise as a verb, and the doubled l (cancelled,
  labelled, travelled, modelled, fuelled, signalled, dialled) with enrol and enrolment, which Canadian usage shares
  with British (Canadian universities' "Enrolment Services", the Government of Canada's "enrol").
- UK and Australia only: -ise (customise, organisation, authorised...; analyse), catalogue, analogue, aluminium,
  fulfil, tyre. Canada keeps -ize, catalog, analog, aluminum, tire and program, as Canadian usage does.
- Kept as written everywhere: names (TAK Product Center, Eclipse Public License, Harbor Scale, Meshtastic's "Neighbor
  info" module...), the HTTP header "Authorization", and "Harbor" in the Harbor Scale plugin (the service's own term).
- "program" stays in every variant: in MeshFu it is always software or radio programming, never a broadcast schedule
  (British "programme"); "dialog" would stay for a dialog box (none uses the word today).
"""
import json, os, re, sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

COMMON = {
    "color": "colour", "colors": "colours", "colored": "coloured", "coloring": "colouring", "colorful": "colourful",
    "favorite": "favourite", "favorites": "favourites", "favorited": "favourited",
    "behavior": "behaviour", "behaviors": "behaviours", "neighbor": "neighbour", "neighbors": "neighbours",
    "neighborhood": "neighbourhood", "neighborhoods": "neighbourhoods", "honor": "honour", "labor": "labour",
    "center": "centre", "centers": "centres", "centered": "centred", "centering": "centring",
    "theater": "theatre", "theaters": "theatres",
    "meter": "metre", "meters": "metres", "kilometer": "kilometre", "kilometers": "kilometres", "centimeter": "centimetre",
    "centimeters": "centimetres", "millimeter": "millimetre", "millimeters": "millimetres",
    "liter": "litre", "liters": "litres", "milliliter": "millilitre", "milliliters": "millilitres",
    "license": "licence", "licenses": "licences", "defense": "defence", "offense": "offence", "gray": "grey",
    "canceled": "cancelled", "canceling": "cancelling", "labeled": "labelled", "labeling": "labelling",
    "traveled": "travelled", "traveling": "travelling", "traveler": "traveller", "travelers": "travellers",
    "modeled": "modelled", "modeling": "modelling", "fueled": "fuelled", "fueling": "fuelling",
    "signaled": "signalled", "signaling": "signalling", "dialed": "dialled", "dialing": "dialling",
    "acknowledgment": "acknowledgement", "acknowledgments": "acknowledgements",
    "enroll": "enrol", "enrolls": "enrols", "enrollment": "enrolment", "enrollments": "enrolments",
}
UK_AU = {
    "catalog": "catalogue", "catalogs": "catalogues", "analog": "analogue", "aluminum": "aluminium",
    "fulfill": "fulfil", "fulfills": "fulfils", "fulfillment": "fulfilment", "tire": "tyre", "tires": "tyres",
    "analyze": "analyse", "analyzed": "analysed", "analyzes": "analyses", "analyzing": "analysing",
}
# a word whose spelling depends on its part of speech, changed only where the sentence shows it (practise is the verb)
PHRASES = {"To practice": "To practise", "to practice": "to practise", "Practice now and then": "Practise now and then"}
# -ize words that become -ise in British and Australian spelling (not size, prize, seize, capsize...)
IZE = ("authoriz", "customiz", "optimiz", "organiz", "utiliz", "prioritiz", "minimiz", "maximiz", "synchroniz",
       "recogniz", "finaliz", "summariz", "normaliz", "localiz", "initializ", "apologiz", "realiz", "emphasiz",
       "categoriz", "visualiz", "specializ", "standardiz", "personaliz", "memoriz", "criticiz", "characteriz",
       "randomiz", "serializ", "sanitiz", "centraliz", "stabiliz", "materializ", "favoriz")

# kept as written: names (of programs, licences, agencies, products) and field or header names
KEEP_PHRASES = ("TAK Product Center", "Weather Prediction Center", "Navigation Center", "Interagency Fire Center",
                "Centers for Medicare", "Example Health Center", "Eclipse Public License", "General Public License",
                "Open Database License", "Reticulum License", "MIT License", "Apache License", "Harbor Scale",
                "Telemetry Harbor", "Neighbor info", "Elevation Program", "Colorado")
KEEP_SENTENCES = {"Authorization"}        # an HTTP header's name, shown as typed
METER_DEVICES = re.compile(r"\b(SWR|power|signal|S|field[- ]strength|water|gas|electric)[- ]meters?\b", re.I)

# kept whole: {fields}, URLs, `code`, words with digits, underscores, dots, slashes or capitals inside (camelCase)
PROTECT = re.compile(r"\{[^}]*\}|https?://\S+|`[^`]*`|\b[\w.-]*[_/@][\w./@-]*\b|\b\w*\d\w*\b|\b[a-z]+[A-Z]\w*\b")


def _case(word, new):
    if word.isupper() and len(word) > 1:
        return new.upper()
    if word[0].isupper():
        return new[0].upper() + new[1:]
    return new


def rules(variant):
    table = dict(COMMON)
    if variant in ("en-GB", "en-AU"):
        table.update(UK_AU)
    return table


def convert(text, variant):
    """The sentence in that variant's spelling (the same text when nothing differs)."""
    if text in KEEP_SENTENCES:
        return text
    table = rules(variant)
    keep = [(m.start(), m.end()) for m in PROTECT.finditer(text)]
    keep += [(m.start(), m.end()) for p in KEEP_PHRASES for m in re.finditer(re.escape(p), text)]
    keep += [(m.start(), m.end()) for m in METER_DEVICES.finditer(text)]

    def kept(a, b):
        return any(s <= a and b <= e for s, e in keep)

    def swap(m):
        word = m.group(0)
        if kept(m.start(), m.end()):
            return word
        low = word.lower()
        if low in table:
            return _case(word, table[low])
        if variant in ("en-GB", "en-AU"):
            for stem in IZE:
                if low.startswith(stem) and low[len(stem):] in ("e", "ed", "es", "ing", "ation", "ations", "er", "ers"):
                    return _case(word, low[:len(stem) - 1] + "s" + low[len(stem):])
        return word
    out = re.sub(r"[A-Za-z]+", swap, text)
    for us, other in PHRASES.items():
        out = out.replace(us, other)
    return out


NAMES = {"en-GB": "English (UK)", "en-CA": "English (Canada)", "en-AU": "English (Australia)"}


def build(sentences, variant):
    out = {"_name": NAMES[variant], "_note": "Only the sentences spelled differently from US English; made by tools/lang/english_variants.py."}
    for s in sorted(set(sentences)):
        v = convert(s, variant)
        if v != s:
            out[s] = v
    return out


WATCH = re.compile(r"\b(meter|center|licen[cs]|program|dialog|tire)\w*", re.I)


def why(text, m):
    """Why the word at m is or is not changed, for the review table."""
    a, b, low = m.start(), m.end(), m.group(0).lower()
    for p in KEEP_PHRASES:
        for n in re.finditer(re.escape(p), text):
            if n.start() <= a and b <= n.end():
                return "name (%s): kept" % p
    if text in KEEP_SENTENCES:
        return "HTTP header name: kept"
    if any(n.start() <= a and b <= n.end() for n in PROTECT.finditer(text)):
        return "code, field or address: kept"
    if any(n.start() <= a and b <= n.end() for n in METER_DEVICES.finditer(text)):
        return "a measuring device: meter in every variant"
    if low.startswith("program"):
        return "software or radio programming: program in every variant (programme is for broadcasts only)"
    if low in ("licensed", "licensing", "licensee", "licensees"):
        return "verb form: the same in every variant"
    if low.startswith("licen"):
        return "noun: licence (UK, Canada)"
    if low.startswith("meter"):
        return "unit of length: metre (UK, Canada)"
    if low.startswith("center"):
        return "place or middle: centre (UK, Canada)"
    if low.startswith("tire"):
        return "UK tyre, Canada tire"
    return "dialog box: unchanged"


def review(sentences):
    rows = ["# English variants: sentences with ambiguous words", "",
            "Made by tools/lang/english_variants.py --review. Every MeshFu sentence holding meter, center, license, program,",
            "dialog or tire, with what English (UK) and English (Canada) show.", "",
            "| Sentence | Word | UK | Canada | Why |", "|---|---|---|---|---|"]
    for s in sorted(set(sentences), key=str.lower):
        for m in WATCH.finditer(s):
            word = m.group(0)
            nth = len(re.findall(r"[A-Za-z]+", s[:m.start()]))          # the variants keep the number of words
            gb = re.findall(r"[A-Za-z]+", convert(s, "en-GB"))[nth:nth + 1]
            ca = re.findall(r"[A-Za-z]+", convert(s, "en-CA"))[nth:nth + 1]
            cut = s if len(s) <= 90 else ("…" if m.start() > 40 else "") + s[max(0, m.start() - 40): m.start() + 50] + "…"
            cell = lambda x: x.replace("|", "\\|").replace("\n", " ")
            rows.append("| %s | %s | %s | %s | %s |" % (cell(cut), word, gb[0] if gb else word, ca[0] if ca else word, why(s, m)))
    return "\n".join(rows) + "\n"


def main(argv):
    out_review = None
    if len(argv) == 4 and argv[2] == "--review":
        out_review = argv.pop(3)
        argv.pop(2)
    if len(argv) != 2:
        print(__doc__)
        return 2
    data = json.load(open(argv[1], encoding="utf-8"))
    sentences = data if isinstance(data, list) else list(data)
    if out_review:
        with open(out_review, "w", encoding="utf-8") as fh:
            fh.write(review(sentences))
    for variant in NAMES:
        words = build(sentences, variant)
        path = os.path.join(ROOT, "meshfu", "lang", variant + ".json")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(words, indent=1, ensure_ascii=False) + "\n")
        print("%s: %d sentences differ" % (variant, len(words) - 2))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
