"""The Interesting Mutations aggregate view.

A mutation is interesting when its `interesting` column is `yes` or `maybe`. The
view gathers those from every loaded dataset into one table, tagged with the
dataset they came from.
"""
import pandas as pd
import pytest

from conftest import EXAMPLE_VCFS, read_example


class FakeCallbackContext:
    def __init__(self, name):
        self.triggered = True
        self.triggered_id = {"type": "file-link", "name": name}


@pytest.fixture
def marked_datasets(app_module, clean_uploads):
    """Two datasets with a spread of marks, including case/whitespace noise."""
    first = read_example(EXAMPLE_VCFS[0])
    second = read_example(EXAMPLE_VCFS[1])
    for df in (first, second):
        df.insert(0, "interesting", " ")

    first.at[0, "interesting"] = "yes"
    first.at[1, "interesting"] = "no"
    first.at[2, "interesting"] = "maybe"
    second.at[0, "interesting"] = "YES  "   # case and whitespace must not matter
    second.at[1, "interesting"] = ""

    clean_uploads["first.vcf"] = first
    clean_uploads["second.vcf"] = second
    return clean_uploads


@pytest.fixture
def select(app_module, monkeypatch):
    def _select(name):
        monkeypatch.setattr(app_module, "ctx", FakeCallbackContext(name))
        return app_module.display_selected_file([1])

    return _select


class TestCollect:
    def test_gathers_yes_and_maybe_from_every_dataset(self, app_module, marked_datasets):
        aggregate = app_module.collect_interesting_mutations()
        assert len(aggregate) == 3
        assert set(aggregate[app_module.SOURCE_FILE_COLUMN]) == {"first.vcf", "second.vcf"}
        assert set(aggregate["interesting"].str.strip().str.lower()) == {"yes", "maybe"}

    def test_excludes_no_and_blank(self, app_module, marked_datasets):
        aggregate = app_module.collect_interesting_mutations()
        values = aggregate["interesting"].str.strip().str.lower().tolist()
        assert "no" not in values
        assert "" not in values

    def test_source_file_is_the_first_column(self, app_module, marked_datasets):
        aggregate = app_module.collect_interesting_mutations()
        assert aggregate.columns[0] == app_module.SOURCE_FILE_COLUMN

    def test_empty_when_nothing_is_marked(self, app_module, clean_uploads):
        clean_uploads["f.vcf"] = read_example(EXAMPLE_VCFS[0])  # no `interesting` column
        assert app_module.collect_interesting_mutations().empty

    def test_empty_when_marks_exist_but_none_qualify(self, app_module, clean_uploads):
        df = read_example(EXAMPLE_VCFS[0])
        df.insert(0, "interesting", "no")
        clean_uploads["f.vcf"] = df
        assert app_module.collect_interesting_mutations().empty

    def test_datasets_without_the_column_are_skipped_not_fatal(
        self, app_module, marked_datasets
    ):
        marked_datasets["unsaved.vcf"] = read_example(EXAMPLE_VCFS[2])
        assert len(app_module.collect_interesting_mutations()) == 3

    def test_never_aggregates_its_own_output(self, app_module, marked_datasets):
        """Guard against the sentinel being treated as a dataset.

        If the aggregate were ever stored under its own key it would be folded
        back into itself and rows would multiply on each visit.
        """
        marked_datasets[app_module.INTERESTING_MUTATIONS_KEY] = (
            app_module.collect_interesting_mutations()
        )
        assert len(app_module.collect_interesting_mutations()) == 3

    def test_datasets_with_differing_columns_still_combine(self, app_module, clean_uploads):
        a = read_example(EXAMPLE_VCFS[0]).head(1)
        a.insert(0, "interesting", "yes")
        b = read_example(EXAMPLE_VCFS[1]).head(1).drop(columns=["FPKM"])
        b.insert(0, "interesting", "yes")
        clean_uploads["a.vcf"], clean_uploads["b.vcf"] = a, b

        aggregate = app_module.collect_interesting_mutations()
        assert len(aggregate) == 2
        assert "FPKM" in aggregate.columns  # missing for b.vcf, left as NaN
        assert pd.isna(aggregate.loc[aggregate[app_module.SOURCE_FILE_COLUMN] == "b.vcf",
                                     "FPKM"]).all()


class TestSelectingTheView:
    def test_renders_the_aggregate(self, app_module, marked_datasets, select):
        data, columns, dropdown, selected, error = select(app_module.INTERESTING_MUTATIONS_KEY)
        assert error == ""
        assert len(data) == 3
        assert app_module.SOURCE_FILE_COLUMN in data[0]
        assert isinstance(dropdown, dict)
        assert selected == []

    def test_interesting_stays_editable_as_a_dropdown(
        self, app_module, marked_datasets, select
    ):
        _, columns, dropdown, _, _ = select(app_module.INTERESTING_MUTATIONS_KEY)
        interesting = next(c for c in columns if c["id"] == "interesting")
        assert interesting["presentation"] == "dropdown"
        assert "interesting" in dropdown

    def test_nothing_marked_gives_guidance_not_an_error(
        self, app_module, clean_uploads, select
    ):
        """Previously this reported 'Error: File not found.'"""
        clean_uploads["f.vcf"] = read_example(EXAMPLE_VCFS[0])
        data, columns, dropdown, selected, message = select(app_module.INTERESTING_MUTATIONS_KEY)
        assert data == []
        assert "Error: File not found." not in message
        assert "yes" in message and "maybe" in message

    def test_a_real_file_still_selects_normally(self, app_module, marked_datasets, select):
        data, *_ , error = select("first.vcf")
        assert error == ""
        assert len(data) == len(marked_datasets["first.vcf"])
        assert app_module.SOURCE_FILE_COLUMN not in data[0]


class TestTheViewIsNotADataset:
    def test_saving_it_is_refused(self, app_module, marked_datasets):
        app_module.chosen_filename = app_module.INTERESTING_MUTATIONS_KEY
        message = app_module.display_saving_interesting_message(1, [{"a": 1}])
        assert "cannot be saved" in message
        assert app_module.INTERESTING_MUTATIONS_KEY not in marked_datasets, (
            "saving the aggregate created a pseudo-file"
        )

    def test_it_can_still_be_downloaded(self, app_module, marked_datasets, select):
        data, *_ = select(app_module.INTERESTING_MUTATIONS_KEY)
        app_module.chosen_filename = app_module.INTERESTING_MUTATIONS_KEY
        result = app_module.download_current_dataset(1, data)
        assert result["filename"].endswith(".csv")
        assert app_module.SOURCE_FILE_COLUMN in result["content"].splitlines()[0]


class TestNavigationEntry:
    def test_entry_is_listed_with_a_count(self, app_module, marked_datasets):
        items = app_module.update_file_list("/viewer")
        rendered = str(items)
        assert app_module.INTERESTING_MUTATIONS_LABEL in rendered
        assert "3 mutations marked" in rendered

    def test_count_is_singular_for_one(self, app_module, clean_uploads):
        df = read_example(EXAMPLE_VCFS[0]).head(2)
        df.insert(0, "interesting", " ")
        df.at[0, "interesting"] = "yes"
        clean_uploads["f.vcf"] = df
        assert "1 mutation marked" in str(app_module.update_file_list("/viewer"))

    def test_zero_when_nothing_marked(self, app_module, clean_uploads):
        clean_uploads["f.vcf"] = read_example(EXAMPLE_VCFS[0])
        assert "0 mutations marked" in str(app_module.update_file_list("/viewer"))
