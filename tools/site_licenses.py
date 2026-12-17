"""Writes the website's licenses page (site/licenses.html) from the same lists the app's About section shows.
Run it where everything MeshFu ships is installed (inside the container image), so the page lists what a release holds:
    python tools/site_licenses.py > site/licenses.html"""
import html, sys

from meshfu import licenses

e = html.escape
s = licenses.summary()


def table(rows):
    body = "".join("<tr><td>%s</td><td>%s</td><td>%s</td></tr>" % (('<a href="%s">%s</a>' % (e(r["home"]), e(r["name"]))) if r.get("home", "").startswith("http") else e(r["name"]), e(r["version"]), e(r["license"])) for r in rows)
    return '<div class="scroll"><table><thead><tr><th>Package</th><th>Version</th><th>License</th></tr></thead><tbody>%s</tbody></table></div>' % body


def foundations(groups):
    out = []
    for part, items in groups:
        rows = "".join('<tr><td><a href="%s">%s</a></td><td>%s %s</td><td>%s</td></tr>' % (e(home), e(name), e(what), e(how), e(terms))
                       for name, what, how, terms, home in items)
        out.append('<h3>%s</h3><div class="scroll"><table><thead><tr><th>Project</th><th>What it does in MeshFu</th><th>Terms</th></tr></thead><tbody>%s</tbody></table></div>' % (e(part), rows))
    return "".join(out)


def credits(rows, credit=True):
    return "".join('<p><strong>%s.</strong> %s <span style="color:var(--soft)">%s.%s</span> <a href="%s">Source</a></p>' % (e(c["name"]), e(c["what"]), e(c["terms"]), (" Credit: " + e(c["credit"]) + ".") if credit and c.get("credit") else "", e(c["home"])) for c in rows)


sys.stdout.write("""<!DOCTYPE html>
<html lang="en" data-theme="dark">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>MeshFu licenses, notices and credits</title>
<meta name="description" content="The open-source software MeshFu is built from, with versions and licenses, conditions of use for some modules, and credits for map and other data.">
<link rel="canonical" href="https://meshfu.com/licenses.html">
<meta name="robots" content="index, follow">
<meta name="theme-color" content="#0f1820">
<meta property="og:type" content="website">
<meta property="og:site_name" content="MeshFu">
<meta property="og:title" content="MeshFu licenses, notices and credits">
<meta property="og:description" content="The open-source software MeshFu is built from, with versions and licenses, conditions of use for some modules, and credits for map and other data.">
<meta property="og:url" content="https://meshfu.com/licenses.html">
<meta property="og:image" content="https://meshfu.com/img/og-meshfu.png">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:alt" content="MeshFu licenses and notices.">
<meta property="og:locale" content="en_US">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="MeshFu licenses, notices and credits">
<meta name="twitter:description" content="The open-source software MeshFu is built from, with versions and licenses, conditions of use for some modules, and credits for map and other data.">
<meta name="twitter:image" content="https://meshfu.com/img/og-meshfu.png">
<link rel="apple-touch-icon" href="img/apple-touch-icon.png">
<link rel="icon" href="img/icon.svg" type="image/svg+xml">
<script src="theme.js"></script>
<link rel="stylesheet" href="style.css">
</head>
<body>
<header class="mast"><div class="wrap"><div class="bar">
  <a class="brand" href="./"><img src="img/logo.svg" alt="">MeshFu</a>
  <nav aria-label="Sections"><a href="./">Home</a><a href="features.html">Features</a><a href="install.html">Get started</a><a href="#built-from">Built from</a><a href="#conditions">Conditions</a><a href="#server">Server</a><a href="#page">Page</a><a href="#data">Data</a><a href="#fetched">Fetched software</a><a href="pocket.html">Pocket</a><a href="radiohead.html">RadioHead</a></nav>
</div></div></header>
<main>
<section><div class="wrap">
  <div class="kicker">Licenses and notices</div>
  <h1 class="pagetitle">What MeshFu is made of, and under which terms</h1>
  <div class="plain">
    <p>MeshFu is free software under the <a href="https://www.gnu.org/licenses/gpl-3.0.html">GNU General Public License, version 3</a> (GPL-3.0-only), with an <a href="https://github.com/meshfu-hq/meshfu/blob/main/LICENSE-EXCEPTION">additional permission</a> for combining it with Reticulum and LXMF. You may use it, study it, change it and pass it on under those terms. It comes with no warranty, to the extent the law allows.</p>
    <p>Anyone who receives a copy of MeshFu, as source or as a container image, is entitled to the source code of that copy. The source is at <a href="https://github.com/meshfu-hq/meshfu">github.com/meshfu-hq/meshfu</a>, with a tag for each release.</p>
    <p>This page lists every software package a full install of MeshFu contains, with its version and license. Inside the app the same list is under Settings, About, where one file holding every license text can be downloaded. That file travels with every copy.</p>
  </div>
</div></section>
<section id="built-from"><div class="wrap">
  <div class="kicker">Trusted projects</div>
  <h2>The projects MeshFu is built from</h2>
  <p class="lede">The main open-source projects and data MeshFu stands on, by part: what each is, how MeshFu uses it, and its terms. The exact version and license of every package follows further down.</p>
  %s
</div></section>
<section id="conditions"><div class="wrap">
  <div class="kicker">Read this first</div>
  <h2>Conditions of use that come with a module</h2>
  <div class="plain">%s</div>
</div></section>
<section id="server"><div class="wrap">
  <div class="kicker">%d packages</div>
  <h2>In the server</h2>
  <p class="lede">Python packages in MeshFu as it ships. The app's About screen lists what a given install holds.</p>
  %s
</div></section>
<section id="page"><div class="wrap">
  <div class="kicker">%d packages</div>
  <h2>In the page</h2>
  <p class="lede">JavaScript packages built into the page your browser loads.</p>
  %s
</div></section>
<section id="data"><div class="wrap">
  <div class="kicker">Credits</div>
  <h2>Data and acknowledgements</h2>
  <div class="plain">%s</div>
</div></section>
<section id="fetched"><div class="wrap">
  <div class="kicker">Not part of MeshFu</div>
  <h2>Software MeshFu fetches at your request</h2>
  <p class="lede">None of these is part of MeshFu or shipped with it. Each is downloaded from its makers when you ask for it, under its own terms.</p>
  <div class="plain">%s</div>
</div></section>
</main>
<footer><div class="wrap">
  <p><strong>MeshFu</strong> · free software under the GNU General Public License, version 3 · <a href="./">Home</a></p>
  <p>Meshtastic® is a registered trademark of Meshtastic LLC. Other names belong to their owners. MeshFu is an independent project and is not affiliated with or endorsed by any of them.</p>
</div></footer>
<div class="kofi-foot" style="text-align:center;padding:0 0 40px">
  <span id="kofi-image"><a href='https://ko-fi.com/X3U521F6CP' target='_blank' rel='noopener'><img height='36' style='border:0px;height:36px;' src='https://storage.ko-fi.com/cdn/kofi5.png?v=6' border='0' alt='Support this project at ko-fi.com' /></a></span>
  <script type='text/javascript' src='https://storage.ko-fi.com/cdn/widget/Widget_2.js'></script>
  <script type='text/javascript'>
    if (window.kofiwidget2) {
      kofiwidget2.init('Support this project on Ko-fi', '#72a4f2', 'X3U521F6CP');
      kofiwidget2.draw();
      document.getElementById('kofi-image').hidden = true; // the button stands in for the picture
    }
  </script>
</div>
</body>
</html>
""" % (foundations(s["foundations"]), "".join('<p><strong>%s</strong> (%s). %s %s <a href="%s">The license</a></p>' % (e(c["name"]), e(c["terms"]), e(c["applies"]), e(c["text"]), e(c["home"])) for c in s["conditions"]),
       len(s["server"]), table(s["server"]), len(s["page"]), table(s["page"]), credits(s["credits"]), credits(s["fetched"], False)))
