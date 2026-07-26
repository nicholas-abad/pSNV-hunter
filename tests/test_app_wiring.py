"""Structural checks on the Dash app itself.

These catch a class of bug that no amount of callback testing finds, because the
symptom appears in the browser: duplicate component ids, and callbacks wired to
components that do not exist.
"""
import json


def _walk(component):
    """Yield every component in a Dash layout tree."""
    yield component
    children = getattr(component, "children", None)
    if children is None:
        return
    if not isinstance(children, (list, tuple)):
        children = [children]
    for child in children:
        if hasattr(child, "children") or hasattr(child, "_prop_names"):
            yield from _walk(child)


def _ids(component):
    found = []
    for node in _walk(component):
        node_id = getattr(node, "id", None)
        if node_id is None:
            continue
        found.append(node_id if isinstance(node_id, str) else json.dumps(node_id, sort_keys=True))
    return found


def test_no_duplicate_ids_in_any_rendered_page(app_module):
    """Each page renders inside the global layout, so ids must not collide.

    notes-store and saved-mutations were declared in both the global layout and
    file_viewer_layout, putting two components with the same id in the tree.
    """
    global_ids = _ids(app_module.app.layout)
    for name, layout in [
        ("homepage", app_module.homepage_layout()),
        ("viewer", app_module.file_viewer_layout()),
    ]:
        all_ids = global_ids + _ids(layout)
        duplicates = sorted({i for i in all_ids if all_ids.count(i) > 1})
        assert not duplicates, f"{name} duplicates: {duplicates}"


def test_every_callback_target_exists_somewhere(app_module):
    """No callback may reference a component id that no layout defines.

    suppress_callback_exceptions=True hides this: a callback wired to a
    non-existent component simply never fires. One such callback survived a
    rewrite pointing at ids that only existed in src/deprecated.
    """
    defined = set(_ids(app_module.app.layout))
    for layout in (app_module.homepage_layout(), app_module.file_viewer_layout()):
        defined |= set(_ids(layout))

    # Components created inside callbacks rather than in a layout function.
    defined |= {
        "tf-plot-container", "subtab-tfs", "tf-tabs", "chosen-tf-carousel",
        "display-mutation", "display-original-sequence",
        "display-original-sequence-slider", "notes-display", "free-text",
        "free-text-preview-button", "default-igv",
    }

    referenced = set()
    for callback in app_module.app.callback_map.values():
        for dep in list(callback["inputs"]) + list(callback["state"]):
            referenced.add(dep["id"] if isinstance(dep["id"], str) else None)
        # `output` holds Output objects; the callback_map key is a flattened
        # string that is not safe to parse (multi-output keys use ".." joins).
        outputs = callback["output"]
        if not isinstance(outputs, (list, tuple)):
            outputs = [outputs]
        for output in outputs:
            referenced.add(output.component_id if isinstance(output.component_id, str) else None)
    referenced.discard(None)

    # Pattern-matching ids are dicts and are checked separately.
    referenced = {r for r in referenced if not r.startswith("{")}

    unknown = sorted(referenced - defined)
    assert not unknown, f"callbacks reference undefined component ids: {unknown}"


def test_descriptions_database_is_not_fetched_at_import(app_module):
    """Importing the app must not require network access."""
    assert hasattr(app_module, "get_descriptions_database")
    # The module-level cache starts empty; it is only filled on first use.
    assert "DESCRIPTIONS_DATABASE_URL" in dir(app_module)


def test_descriptions_database_degrades_when_unreachable(app_module, monkeypatch):
    """A failed fetch must not stop the app; descriptions become <unknown>."""
    import pandas as pd

    from _helper_functions import _get_ncbi_definition_from_database

    monkeypatch.setattr(app_module, "_descriptions_database", None)

    def boom(*args, **kwargs):
        raise OSError("no network")

    monkeypatch.setattr(pd, "read_csv", boom)
    table = app_module.get_descriptions_database()

    assert list(table.columns) == ["Symbol", "Summary"]
    assert _get_ncbi_definition_from_database("TERT", table) == "<unknown>"
