"""Unit tests for the row-level helpers, including the sentinel values the
.vcf format uses ("." for "not available") and the None that pandas NaN becomes
once Dash has serialised a row to the browser and back.
"""
import pandas as pd
import pytest

from conftest import EXAMPLE_VCFS, as_table_data, read_example

from _helper_functions import (
    _format_number,
    _get_reverse_complement,
    _get_tfbs_effect,
    _get_information_page,
    _parse_tfbs_entries,
)


def test_reverse_complement():
    assert _get_reverse_complement("ATCG") == "CGAT"
    assert _get_reverse_complement("A") == "T"
    assert _get_reverse_complement("") == ""
    # unknown symbols pass through rather than raising
    assert _get_reverse_complement("N") == "N"


@pytest.mark.parametrize(
    "value,expected",
    [
        (5.0, "5.0"),
        ("5", "5.0"),
        (0, "0.0"),
        (None, "n/a"),
        (".", "n/a"),
        ("", "n/a"),
        ("abc", "n/a"),
        (float("nan"), "n/a"),
    ],
)
def test_format_number(value, expected):
    assert _format_number(value) == expected


@pytest.mark.parametrize("value,expected", [(5.0, "5"), ("5", "5"), (None, "n/a")])
def test_format_number_integral(value, expected):
    assert _format_number(value, decimals=0) == expected


@pytest.mark.parametrize("value", [".", "", None, 3.5, float("nan")])
def test_parse_tfbs_entries_tolerates_non_values(value):
    assert list(_parse_tfbs_entries(value)) == []


def test_parse_tfbs_entries_skips_malformed_entries():
    # second entry has no affinity field, third has an empty name
    entries = list(_parse_tfbs_entries("REL,13.3,.,SEQ;JUSTANAME;,1.0,x"))
    assert [name for name, _ in entries] == ["REL"]


class TestTfbsEffect:
    CREATED, DESTROYED = 11, 0.09

    def effect(self, value, name):
        return _get_tfbs_effect(value, name, self.CREATED, self.DESTROYED)

    def test_created(self):
        assert self.effect("REL,13.3,.,SEQ,1,2,3,logo", "REL") == (13.3, "created")

    def test_destroyed(self):
        assert self.effect("REL,0.01,.,SEQ,1,2,3,logo", "REL") == (0.01, "destroyed")

    def test_between_thresholds_is_unknown(self):
        """The band between the thresholds is neither created nor destroyed.

        Two panels used to disagree here: one reported "<unknown>", the other
        used a two-way split and called it "destroyed".
        """
        affinity, effect = self.effect("NFKB1,1.80,.,SEQ,1,2,3,logo", "NFKB1")
        assert affinity == 1.80
        assert effect == "<unknown>"

    def test_exactly_on_the_thresholds(self):
        assert self.effect("A,11,.,S,1,2,3,l", "A")[1] == "created"
        assert self.effect("A,0.09,.,S,1,2,3,l", "A")[1] == "destroyed"

    @pytest.mark.parametrize("value", [".", "", None])
    def test_sentinel_column(self, value):
        assert self.effect(value, "REL") == (None, "<unknown>")

    def test_absent_tf(self):
        assert self.effect("REL,13.3,.,SEQ,1,2,3,logo", "NOPE") == (None, "<unknown>")

    def test_non_numeric_affinity(self):
        assert self.effect("REL,not_a_number,.,S,1,2,3,l", "REL") == (None, "<unknown>")


@pytest.mark.parametrize(
    "overrides",
    [
        {},
        {"number_of_pcawg_recurrent_mutations": "."},
        {"number_of_pcawg_recurrent_mutations": None},
        {"FPKM": None},
        {"FPKM_Z_score": "."},
        {"CpGislands": None},
        {"allele_frequency": None},
        {"created_tfs_passing_tf_expression_threshold": None},
        {"destroyed_tfs_passing_tf_expression_threshold": None},
        {"num_created_tfs_passing_tf_expression_threshold": None},
    ],
    ids=lambda o: "-".join(o) or "baseline",
)
def test_information_page_survives_missing_values(overrides):
    """Required-column validation cannot catch a present-but-empty cell."""
    record = as_table_data(read_example(EXAMPLE_VCFS[0]))[0]
    row = pd.Series({**record, **overrides})
    assert _get_information_page(row) is not None


def test_cpg_island_missing_reads_as_false():
    """`!= "."` alone reported a missing value as True."""
    record = as_table_data(read_example(EXAMPLE_VCFS[0]))[0]

    def cpg_text(value):
        page = _get_information_page(pd.Series({**record, "CpGislands": value}))
        return str(page)

    assert "'False'" in cpg_text(None) or "False" in cpg_text(None)
    assert "False" in cpg_text(".")
