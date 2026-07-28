# Vendored Bootstrap CSS

`bootstrap.min.css` here is an unmodified copy of Bootstrap, vendored so that
pSNV Hunter renders correctly **offline**. Loading it from a CDN (which is what
`dbc.themes.BOOTSTRAP` does) leaves the app unstyled without network access.

Dash serves everything under `src/assets/` automatically, so this file needs no
registration. `run_visualization_tool.py` therefore passes **no**
`external_stylesheets` — that is deliberate, not an omission.

## Current version

* Bootstrap **5.3.6**, downloaded from
  `https://cdn.jsdelivr.net/npm/bootstrap@5.3.6/dist/css/bootstrap.min.css`
* sha256 `a31a97d0b41c95bbebb09b7c2329a4c672129f8369d96cb6ad8f638e84250c48`

The version must track what `dash-bootstrap-components` expects — dbc 2.x is
built against Bootstrap 5.3.x. To confirm which version the installed dbc would
otherwise fetch:

```
uv run python -c "import dash_bootstrap_components as dbc; print(dbc.themes.BOOTSTRAP)"
```

## History

This was previously Bootstrap 5.1.3, and `external_stylesheets=[dbc.themes.BOOTSTRAP]`
was left in place alongside it. The result was that Bootstrap loaded **twice** —
once from the CDN, then this file — and because assets are served after external
stylesheets, the older vendored copy silently overrode the newer CDN one. After
dbc was upgraded to 2.0.4 that meant styling dbc 2.x components with 5.1.3 CSS.
Both halves are now consistent: one Bootstrap, 5.3.6, served locally.
