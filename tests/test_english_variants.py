"""English (UK), English (Canada) and English (Australia): the word list, and the files made with it."""
import collections
import glob
import importlib.util
import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_spec = importlib.util.spec_from_file_location("english_variants", os.path.join(ROOT, "tools", "lang", "english_variants.py"))
ev = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ev)
FIELDS = re.compile(r"\{\w+\}")


def test_word_list():
    gb = lambda s: ev.convert(s, "en-GB")
    ca = lambda s: ev.convert(s, "en-CA")
    assert gb("Customize the color") == "Customise the colour" and ca("Customize the color") == "Customize the colour"
    assert gb("COLORS") == "COLOURS" and gb("Favorites only") == "Favourites only" and ca("Neighbors") == "Neighbours"
    assert gb("Center: latitude, longitude") == ca("Center: latitude, longitude") == "Centre: latitude, longitude"
    assert gb("Keep the map centered") == "Keep the map centred"
    assert gb("in feet or meters") == ca("in feet or meters") == "in feet or metres"
    assert gb("Read the SWR meter") == "Read the SWR meter"                         # a measuring device, not a unit
    assert gb("No license needed") == ca("No license needed") == "No licence needed"
    assert gb("a licensed operator") == "a licensed operator"                       # the verb is license in every variant
    assert gb("Pairing canceled.") == ca("Pairing canceled.") == "Pairing cancelled."
    assert gb("Certificate enrollment") == ca("Certificate enrollment") == "Certificate enrolment"
    assert gb("That source is not in the catalog.") == "That source is not in the catalogue." and ca("the catalog") == "the catalog"
    assert gb("analog handhelds") == "analogue handhelds" and ca("analog handhelds") == "analog handhelds"
    assert gb("not authorized") == "not authorised" and ca("not authorized") == "not authorized"
    assert gb("Text size") == "Text size"                                          # not an -ize verb
    assert gb("To practice, add a drill") == "To practise, add a drill"
    assert gb("Practice now and then. Practice messages are marked DRILL.") == "Practise now and then. Practice messages are marked DRILL."   # verb, then noun
    assert gb("programming cable") == ca("programming cable") == "programming cable"   # never programme
    # names, fields, addresses and code stay as written
    for s in ("TAK Server (TAK Product Center)", "GNU General Public License, version 3", "Harbor Scale (Telemetry Harbor)",
              "Neighbor info", "Authorization", "{color} of {0}", "https://www.gnu.org/licenses/gpl-3.0.txt", "colorScheme",
              "track_color", "Colorado"):
        assert gb(s) == s and ca(s) == s, s


def test_variant_files_follow_the_word_list():
    for code in ("en-GB", "en-CA", "en-AU"):
        d = json.load(open(os.path.join(ROOT, "meshfu", "lang", code + ".json"), encoding="utf-8"))
        assert d["_name"] == ev.NAMES[code]
        words = {k: v for k, v in d.items() if not k.startswith("_")}
        assert len(words) > 100 and words["Colors"] == "Colours"
        for us, other in words.items():
            assert other != us and ev.convert(us, code) == other, (code, us)
            assert FIELDS.findall(us) == FIELDS.findall(other), (code, us)
            assert re.sub("[A-Za-z]+", "", us) == re.sub("[A-Za-z]+", "", other), (code, us)   # only letters change
    ca = json.load(open(os.path.join(ROOT, "meshfu", "lang", "en-CA.json"), encoding="utf-8"))
    gb = json.load(open(os.path.join(ROOT, "meshfu", "lang", "en-GB.json"), encoding="utf-8"))
    assert "Customize" not in ca and gb["Customize"] == "Customise"                # Canada falls back to the US sentence


def test_no_language_file_loses_a_field():
    for path in glob.glob(os.path.join(ROOT, "meshfu", "lang", "*.json")):
        d = json.load(open(path, encoding="utf-8"))
        bad = [k for k, v in d.items() if not k.startswith("_") and collections.Counter(FIELDS.findall(k)) != collections.Counter(FIELDS.findall(v))]
        assert bad == [], (os.path.basename(path), bad[:5])
