"""Route files: GPX, KML and TAK data packages, for a saved route (the TAK Server's packages use them). The routes
themselves belong to the Plan and print plugin."""
import io, uuid, zipfile
from xml.sax.saxutils import escape, quoteattr


def gpx(route):
    pts = "".join('<trkpt lat="%.6f" lon="%.6f"/>' % (p[1], p[0]) for p in route["line"])
    wps = "".join('<wpt lat="%.6f" lon="%.6f"><name>%s</name></wpt>' % (s[1], s[0], escape(str(s[2] if len(s) > 2 and s[2] else "Stop %d" % (i + 1)))) for i, s in enumerate(route["stops"]))
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<gpx version="1.1" creator="MeshFu" xmlns="http://www.topografix.com/GPX/1/1">%s<trk><name>%s</name><trkseg>%s</trkseg></trk></gpx>\n'
            % (wps, escape(route["name"]), pts))


def kml(route):
    coords = " ".join("%.6f,%.6f,0" % (p[0], p[1]) for p in route["line"])
    marks = "".join("<Placemark><name>%s</name><Point><coordinates>%.6f,%.6f,0</coordinates></Point></Placemark>"
                    % (escape(str(s[2] if len(s) > 2 and s[2] else "Stop %d" % (i + 1))), s[0], s[1]) for i, s in enumerate(route["stops"]))
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<kml xmlns="http://www.opengis.net/kml/2.2"><Document><name>%s</name>%s<Placemark><name>%s</name>'
            '<LineString><tessellate>1</tessellate><coordinates>%s</coordinates></LineString></Placemark></Document></kml>\n' % (escape(route["name"]), marks, escape(route["name"]), coords))


def tak_package(name, files):
    """A TAK data package (a zip with a manifest) holding the given {name in package: bytes or path}."""
    buf = io.BytesIO()
    uid = str(uuid.uuid4())
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        contents = "".join('<Content ignore="false" zipEntry=%s/>' % quoteattr(n) for n in files)        # quoteattr: a quote in a name cannot break the XML
        z.writestr("MANIFEST/manifest.xml", '<MissionPackageManifest version="2"><Configuration><Parameter name="uid" value="%s"/><Parameter name="name" value=%s/>'
                   '</Configuration><Contents>%s</Contents></MissionPackageManifest>' % (uid, quoteattr(name), contents))
        for n, src in files.items():
            if isinstance(src, (bytes, bytearray)):
                z.writestr(n, src)
            else:
                z.write(src, n)
    return buf.getvalue()
