"""The Notes tab and file selection.

Both callbacks were previously untested, and both were among the buggiest --
notes were keyed partly by table position, and selecting a file mutated the
stored dataset.
"""
import pandas as pd
import pytest

from conftest import EXAMPLE_VCFS, as_table_data, read_example


class FakeCallbackContext:
    """Stand-in for dash.callback_context, populated only during a request."""

    def __init__(self, triggered_id):
        self.triggered_id = triggered_id
        self.triggered = True


@pytest.fixture
def records():
    return as_table_data(read_example(EXAMPLE_VCFS[0]))


@pytest.fixture
def submit(app_module, monkeypatch):
    """Invoke manage_notes as though the Save Comment button was pressed."""

    def _submit(note, selected_rows, table_data, store):
        monkeypatch.setattr(
            app_module.dash, "callback_context",
            FakeCallbackContext("free-text-preview-button"),
        )
        return app_module.manage_notes(1, [0], note, selected_rows, table_data, store)

    return _submit


@pytest.fixture
def delete(app_module, monkeypatch):
    """Invoke manage_notes as though an 'x' delete button was pressed."""

    def _delete(row_id, index, selected_rows, table_data, store):
        monkeypatch.setattr(
            app_module.dash, "callback_context",
            FakeCallbackContext({"type": "delete-note", "row_id": row_id, "index": index}),
        )
        return app_module.manage_notes(0, [1], None, selected_rows, table_data, store)

    return _delete


class TestNoteKey:
    """The note key must identify a mutation, never its table position."""

    def test_key_is_independent_of_table_position(self, app_module, records):
        """Regression test for silent note loss.

        The key used to embed the `selected_rows` list, so the same mutation got
        a different key at a different table position. Since the table has native
        sorting and filtering, sorting it detached notes from their mutation.
        """
        row = records[0]
        assert app_module._note_key(row) == app_module._note_key(dict(row))
        # No representation of a row index may leak into the key.
        key = app_module._note_key(row)
        assert "[0]" not in key and "[4]" not in key

    def test_different_mutations_get_different_keys(self, app_module, records):
        keys = {app_module._note_key(r) for r in records}
        assert len(keys) == len(records), "distinct mutations collided on one key"

    def test_key_survives_a_sort(self, app_module, records, submit, clean_uploads):
        """Save a note, reorder the table, and the note must still be found."""
        store = {}
        store, _ = submit("first note", [0], records, store)
        key = app_module._note_key(records[0])
        assert store[key][0]["note"] == "first note"

        # Reverse the table; the same mutation is now at the last position.
        reordered = list(reversed(records))
        new_index = len(reordered) - 1
        assert reordered[new_index] == records[0]
        assert app_module._note_key(reordered[new_index]) == key, (
            "note key changed when the row moved -- notes would be lost on sort"
        )


class TestNotePersistence:
    def test_note_is_stored_and_displayed(self, app_module, records, submit, clean_uploads):
        store, display = submit("interesting promoter SNV", [0], records, store={})
        key = app_module._note_key(records[0])
        assert [n["note"] for n in store[key]] == ["interesting promoter SNV"]
        assert "interesting promoter SNV" in str(display)

    def test_notes_accumulate(self, app_module, records, submit, clean_uploads):
        store = {}
        store, _ = submit("one", [0], records, store)
        store, _ = submit("two", [0], records, store)
        key = app_module._note_key(records[0])
        assert [n["note"] for n in store[key]] == ["one", "two"]

    def test_no_phantom_entry_when_no_file_is_selected(
        self, app_module, records, submit, clean_uploads
    ):
        """Saving a note used to create uploaded_files[None].

        That phantom key then appeared in the uploaded-files table and in the
        dataset download.
        """
        app_module.chosen_filename = None
        submit("a note", [0], records, store={})
        assert None not in clean_uploads
        assert clean_uploads == {}

    def test_note_is_mirrored_into_the_selected_dataset(
        self, app_module, records, submit, clean_uploads
    ):
        clean_uploads["f.vcf"] = read_example(EXAMPLE_VCFS[0])
        app_module.chosen_filename = "f.vcf"

        submit("mirrored", [0], records, store={})

        stored = clean_uploads["f.vcf"]
        assert "notes" in stored.columns
        assert stored.at[0, "notes"][0]["note"] == "mirrored"

    def test_empty_note_is_ignored(self, app_module, records, submit, clean_uploads):
        store, _ = submit("", [0], records, store={})
        assert store == {}


class TestNoteDeletion:
    def test_deleting_a_note(self, app_module, records, submit, delete, clean_uploads):
        store = {}
        store, _ = submit("keep", [0], records, store)
        store, _ = submit("remove", [0], records, store)
        key = app_module._note_key(records[0])

        store, _ = delete(key, 1, [0], records, store)
        assert [n["note"] for n in store[key]] == ["keep"]

    def test_deleting_the_last_note_drops_the_key(
        self, app_module, records, submit, delete, clean_uploads
    ):
        store = {}
        store, _ = submit("only", [0], records, store)
        key = app_module._note_key(records[0])
        store, _ = delete(key, 0, [0], records, store)
        assert key not in store, "mutation lingered in the store with an empty list"

    def test_deleting_an_unknown_row_id(self, app_module, records, delete, clean_uploads):
        """Used to raise KeyError: the store was indexed without checking."""
        store, display = delete("no-such-mutation", 0, [0], records, {})
        assert store == {}
        assert display is not None

    def test_deleting_an_out_of_range_index(
        self, app_module, records, submit, delete, clean_uploads
    ):
        store = {}
        store, _ = submit("only", [0], records, store)
        key = app_module._note_key(records[0])
        store, _ = delete(key, 99, [0], records, store)
        assert [n["note"] for n in store[key]] == ["only"]


class TestNotesGuards:
    @pytest.mark.parametrize(
        "selected_rows,table_data",
        [(None, "records"), ([], "records"), ([0], None), ([0], [])],
    )
    def test_no_selection_is_handled(
        self, app_module, records, submit, selected_rows, table_data, clean_uploads
    ):
        data = records if table_data == "records" else table_data
        store, display = submit("x", selected_rows, data, store={})
        assert display is not None

    def test_none_store_is_tolerated(self, app_module, records, submit, clean_uploads):
        store, _ = submit("x", [0], records, store=None)
        assert isinstance(store, dict)


class TestFileSelection:
    def _select(self, app_module, monkeypatch, name):
        monkeypatch.setattr(
            app_module, "ctx", FakeCallbackContext({"type": "file-link", "name": name})
        )
        return app_module.display_selected_file([1])

    def test_selecting_a_file_does_not_mutate_the_stored_dataset(
        self, app_module, monkeypatch, clean_uploads
    ):
        """Viewing a file used to permanently add a blank `interesting` column.

        df.insert() mutated the frame inside uploaded_files, so the column showed
        up in the dataset download whether or not the user ever saved.
        """
        original = read_example(EXAMPLE_VCFS[0])
        clean_uploads["f.vcf"] = original
        columns_before = list(original.columns)

        data, columns, dropdown, selected, error = self._select(app_module, monkeypatch, "f.vcf")

        assert error == ""
        assert list(clean_uploads["f.vcf"].columns) == columns_before, (
            "selecting a file altered the stored dataset"
        )
        # ...but the table itself is offered the column.
        assert "interesting" in [c["id"] for c in columns]
        assert data and "interesting" in data[0]

    def test_interesting_column_is_a_dropdown(self, app_module, monkeypatch, clean_uploads):
        clean_uploads["f.vcf"] = read_example(EXAMPLE_VCFS[0])
        _, columns, dropdown, _, _ = self._select(app_module, monkeypatch, "f.vcf")
        interesting = next(c for c in columns if c["id"] == "interesting")
        assert interesting["presentation"] == "dropdown"
        assert {o["value"] for o in dropdown["interesting"]["options"]} == {
            "yes", "maybe", "no", " ",
        }

    def test_unknown_file_reports_an_error(self, app_module, monkeypatch, clean_uploads):
        data, columns, dropdown, selected, error = self._select(
            app_module, monkeypatch, "does-not-exist.vcf"
        )
        assert error == "Error: File not found."
        assert data == [] and columns == []

    def test_dropdown_output_is_always_a_mapping(self, app_module, monkeypatch, clean_uploads):
        """Dash expects a dict for the `dropdown` output; one path returned []."""
        clean_uploads["f.vcf"] = read_example(EXAMPLE_VCFS[0])
        for name in ("f.vcf", "does-not-exist.vcf"):
            dropdown = self._select(app_module, monkeypatch, name)[2]
            assert isinstance(dropdown, dict), f"{name} returned {type(dropdown).__name__}"

    def test_selecting_a_saved_file_preserves_interesting_values(
        self, app_module, monkeypatch, clean_uploads
    ):
        """Once saved, the column exists and its values must survive re-selection."""
        df = read_example(EXAMPLE_VCFS[0])
        df.insert(0, "interesting", " ")
        df.at[0, "interesting"] = "yes"
        clean_uploads["f.vcf"] = df

        data, *_ = self._select(app_module, monkeypatch, "f.vcf")
        assert data[0]["interesting"] == "yes"
