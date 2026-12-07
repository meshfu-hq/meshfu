# The MeshFu website

A static site: no build step, no scripts, nothing loaded from any other server. It is meant for GitHub Pages
with the custom domain in `CNAME`.

- `index.html`, `style.css`, `img/`: the site.
- `licenses.html`: written by `tools/site_licenses.py`, run where a full MeshFu is installed (inside the container
  image), so that it lists what a release holds. Regenerate it for each release.
- The screenshots come from a test instance with simulated radios and made-up data.

To publish: serve this folder as the site's root (GitHub Pages, "deploy from a branch", this folder), and point the
domain's DNS at GitHub Pages.
