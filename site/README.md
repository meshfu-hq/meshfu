# The MeshFu website

A static site with no build step. Its only outside part is the Ko-fi button, loaded from ko-fi.com. It is meant for GitHub Pages
with the custom domain in `CNAME`.

- The pages (`index.html`, `faq.html`, `loom.html`, `pocket.html` with `pocket/flash/`, `radiohead.html`, `features.html`,
  `roadmap.html`, `404.html`), `style.css`, `theme.js`, `img/`, `robots.txt` and `sitemap.xml`: the site.
- `licenses.html`: written by `tools/site_licenses.py`, run where a full MeshFu is installed (inside the container
  image), so that it lists what a release holds. Regenerate it for each release.
- The screenshots come from a test instance with simulated radios and made-up data.

To publish: serve this folder as the site's root (GitHub Pages, "deploy from a branch", this folder), and point the
domain's DNS at GitHub Pages.
