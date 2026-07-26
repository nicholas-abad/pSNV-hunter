"""Every tab must render for every example row without raising.

This is the broad regression net. The tabs reach into user-supplied columns in a
lot of places, and the failure mode is always the same: an unguarded lookup
raises and the tab renders as a Dash error instead of a figure.
"""
import pytest

from conftest import EXAMPLE_VCFS, as_table_data, read_example, tf_names_for

MAIN_TABS = [
    "tab-patient",
    "tab-gene",
    "tab-tfs",
    "tab-igv",
    "tab-dp",
    "tab-gtp",
    "tab-notes",
]


def _cases():
    for path in EXAMPLE_VCFS:
        records = as_table_data(read_example(path))
        for index in range(len(records)):
            yield path.name, records, index


ROW_CASES = list(_cases())


@pytest.mark.parametrize("tab", MAIN_TABS)
@pytest.mark.parametrize(
    "filename,records,index",
    ROW_CASES,
    ids=[f"{n}-row{i}" for n, _, i in ROW_CASES],
)
def test_main_tab_renders(app_module, tab, filename, records, index):
    result = app_module.display_graph([index], tab, records)
    assert result, f"{tab} produced no component for {filename} row {index}"


@pytest.mark.parametrize(
    "filename,records,index",
    ROW_CASES,
    ids=[f"{n}-row{i}" for n, _, i in ROW_CASES],
)
def test_transcription_factor_subtabs_render(app_module, filename, records, index):
    """Exercise the TF sub-tab flow, which the main-tab sweep does not reach.

    Selecting a TF fans out to five callbacks. The sequence renderer is fed the
    slider callback's real output rather than a hand-made value, so the two stay
    consistent with each other.
    """
    for tf_name in tf_names_for(app_module, records[index]):
        assert app_module.update_tf_plot(tf_name, [index], records) is not None
        assert app_module.display_mutation(tf_name, [index], records) is not None
        assert app_module.display_carousel_for_chosen_tf(tf_name, [index], records) is not None

        minimum, maximum, value, marks = app_module.display_original_sequence_slider(
            tf_name, [index], records
        )
        assert minimum <= maximum
        rendered = app_module.display_original_sequence(
            value, marks, tf_name, [index], records
        )
        assert rendered is not None


def test_no_row_selected_is_handled(app_module):
    """Callbacks fire before a row is picked; none may raise."""
    records = as_table_data(read_example(EXAMPLE_VCFS[0]))
    for tab in MAIN_TABS:
        assert app_module.display_graph(None, tab, records)
        assert app_module.display_graph([], tab, records)
        assert app_module.display_graph([0], tab, None)


def test_unknown_tab_is_handled(app_module):
    records = as_table_data(read_example(EXAMPLE_VCFS[0]))
    assert app_module.display_graph([0], "tab-does-not-exist", records)
