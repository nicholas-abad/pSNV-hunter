"""The plotting modules, tested directly.

The tab-rendering sweep exercises these through display_graph, which proves they
do not raise on the example data but not much else. These cover the arguments and
edge cases the callbacks do not reach — including two shapes that were real bugs:
gene/position read from the wrong path segments, and a self-retry that recursed
forever.
"""
import pandas as pd
import pytest

import plots._get_deep_pileup_plots as deeppileup
from plots._get_gene_expression_tab_plots import gene_expression_violin_plot
from plots._get_tf_expression_tab_plots import (
    _empty_figure,
    _get_tf_scores,
    tf_expression_violin_plot,
)

from conftest import EXAMPLE_VCFS, read_example

OVERVIEW_HEADER = (
    "Cohort_File\tSamples\tReads\tRel_A\tRel_C\tRel_G\tRel_T\tSNPs_AF>25_%"
    "\tmin_0.90_A\tmin_0.90_C\tmin_0.90_G\tmin_0.90_T"
    "\tmin_2_A\tmin_2_C\tmin_2_G\tmin_2_T\n"
)


@pytest.fixture
def real_overview():
    return "./example_data/deep_pileups/FAM83B/chr6:54711199/Overview.tsv"


@pytest.fixture
def empty_overview(tmp_path):
    """A well-formed Overview.tsv with no cohort rows."""
    path = tmp_path / "GENE" / "chr1:100"
    path.mkdir(parents=True)
    overview = path / "Overview.tsv"
    overview.write_text(OVERVIEW_HEADER)
    return str(overview)


DEEP_PILEUP_PLOTS = [
    deeppileup.af_greater_than_25_scatterplot,
    deeppileup.at_least_two_variant_alleles_scatterplot,
]


class TestDeepPileupTitles:
    """Gene and position are passed in, not parsed out of the file path.

    They used to be read from path.split("/")[-5] and [-4], where the layout is
    <repo>/<gene>/<chr:pos>/Overview.tsv — so titles showed path fragments, and a
    path with fewer than five segments raised IndexError.
    """

    @pytest.mark.parametrize("plot", DEEP_PILEUP_PLOTS)
    def test_title_uses_the_given_gene_and_position(self, plot, real_overview):
        fig = plot(real_overview, True, gene_name="FAM83B", position="chr6:54711199")
        assert "FAM83B" in fig.layout.title.text
        assert "chr6:54711199" in fig.layout.title.text

    @pytest.mark.parametrize("plot", DEEP_PILEUP_PLOTS)
    def test_no_path_fragment_leaks_into_the_title(self, plot, real_overview):
        fig = plot(real_overview, True, gene_name="FAM83B", position="chr6:54711199")
        assert "example_data" not in fig.layout.title.text
        assert "deep_pileups" not in fig.layout.title.text

    @pytest.mark.parametrize("plot", DEEP_PILEUP_PLOTS)
    def test_a_short_relative_path_does_not_raise(self, plot, tmp_path):
        """Used to raise IndexError on any path with fewer than five segments."""
        overview = tmp_path / "Overview.tsv"
        overview.write_text(OVERVIEW_HEADER + "pileup_tumor_X.txt\t1\t1\t0\t0\t0\t0\t5\t0\t0\t0\t0\t1\t0\t0\t0\n")
        assert plot(str(overview), True, gene_name="G", position="chr1:1") is not None


class TestDeepPileupRecursionGuard:
    """Both helpers retry themselves once without the relevance filter.

    The retry was unconditional, so a file yielding no cohorts at all recursed
    forever with identical arguments.
    """

    @pytest.mark.parametrize("plot", DEEP_PILEUP_PLOTS)
    def test_no_cohorts_and_filter_already_off(self, plot, empty_overview):
        fig = plot(empty_overview, False, gene_name="G", position="chr1:100")
        assert fig is not None

    @pytest.mark.parametrize("plot", DEEP_PILEUP_PLOTS)
    def test_no_cohorts_with_the_filter_on(self, plot, empty_overview):
        """The one legitimate retry must still happen, and then stop."""
        fig = plot(empty_overview, True, gene_name="G", position="chr1:100")
        assert fig is not None


class TestDeepPileupContent:
    def test_real_data_produces_traces(self, real_overview):
        fig = deeppileup.af_greater_than_25_scatterplot(
            real_overview, True, gene_name="FAM83B", position="chr6:54711199"
        )
        assert len(fig.data) == 2  # tumour and control
        assert {t.name for t in fig.data} == {"Tumor", "Control"}

    def test_relevance_filter_narrows_the_cohorts(self, real_overview):
        wide = deeppileup.af_greater_than_25_scatterplot(
            real_overview, False, gene_name="F", position="p"
        )
        narrow = deeppileup.af_greater_than_25_scatterplot(
            real_overview, True, gene_name="F", position="p"
        )
        assert len(narrow.data[0].x) <= len(wide.data[0].x)

    def test_ref_and_alt_are_shown_by_default(self, real_overview):
        """Nucleotides other than ref/alt start collapsed into the legend."""
        fig = deeppileup.at_least_two_variant_alleles_scatterplot(
            real_overview, True, ref="C", alt="T", gene_name="F", position="p"
        )
        visible = {t.name for t in fig.data if t.visible is True}
        assert any(n.startswith("C ") for n in visible)
        assert any(n.startswith("T ") for n in visible)
        assert all(not n.startswith("G ") for n in visible)


class TestTfScores:
    JASPAR = "REL,13.2727,.,GGGAGTTTCC,0.29,-1.25,-1.20,logo.png"

    def test_returns_floats(self):
        scores = _get_tf_scores(self.JASPAR, "REL")
        assert scores == (13.2727, 0.29, -1.25, -1.20)
        assert all(isinstance(s, float) for s in scores)

    @pytest.mark.parametrize("value", [".", "", None, 3.5])
    def test_non_values(self, value):
        assert _get_tf_scores(value, "REL") is None

    def test_absent_tf(self):
        assert _get_tf_scores(self.JASPAR, "NOPE") is None

    def test_truncated_entry(self):
        assert _get_tf_scores("REL,13.3,.", "REL") is None

    def test_non_numeric(self):
        assert _get_tf_scores("REL,x,.,S,a,b,c,logo", "REL") is None

    def test_picks_the_right_tf_among_several(self):
        column = self.JASPAR + ";STAT1,16.04,.,GGAG,19.03,-0.69,2.94,other.png"
        assert _get_tf_scores(column, "STAT1")[0] == 16.04


class TestEmptyFigure:
    def test_carries_the_message(self):
        fig = _empty_figure("nothing here")
        assert "nothing here" in fig.layout.title.text
        assert fig.data == ()

    def test_axes_are_hidden(self):
        fig = _empty_figure("x")
        assert fig.layout.xaxis.visible is False
        assert fig.layout.yaxis.visible is False


class TestTfExpressionPlot:
    @pytest.fixture
    def row(self):
        return read_example(EXAMPLE_VCFS[0]).iloc[0]

    def test_plots_a_real_tf(self, row):
        fig = tf_expression_violin_plot(row, "REL")
        assert any(t.type == "violin" for t in fig.data)
        assert any(t.type == "scatter" for t in fig.data)

    def test_scatter_y_values_are_numeric(self, row):
        """Strings here would leave plotly to infer the axis type."""
        for trace in fig_scatters(tf_expression_violin_plot(row, "REL")):
            assert all(isinstance(v, float) for v in trace.y)

    def test_tf_absent_from_the_traces(self, row):
        """Used to raise KeyError."""
        fig = tf_expression_violin_plot(row, "NOT_A_REAL_TF")
        assert "NOT_A_REAL_TF" in fig.layout.title.text
        assert fig.data == ()

    def test_tf_present_but_column_is_the_sentinel(self, row):
        """Used to raise UnboundLocalError on binding_affinity."""
        row = row.copy()
        column = [c for c in row.index if "JASPAR2020" in c and c.endswith("logo)")][0]
        row[column] = "."
        fig = tf_expression_violin_plot(row, "REL")
        assert fig.data == ()

    def test_binding_affinity_appears_in_the_title(self, row):
        assert "Binding Affinity" in tf_expression_violin_plot(row, "REL").layout.title.text


class TestGeneExpressionPlot:
    @pytest.fixture
    def row(self):
        return read_example(EXAMPLE_VCFS[0]).iloc[0]

    def test_plots_violins_and_the_current_mutation(self, row):
        fig = gene_expression_violin_plot(row)
        assert any(t.type == "violin" for t in fig.data)
        assert any(t.type == "scatter" for t in fig.data)

    def test_all_scatter_y_values_are_numeric(self, row):
        """Recurrence markers used to be plotted as the strings they were split
        out as, while the current-gene marker used float() — mixed types on one
        axis."""
        for trace in fig_scatters(gene_expression_violin_plot(row)):
            assert all(isinstance(v, (int, float)) for v in trace.y), trace.y

    def test_title_names_the_gene_and_locus(self, row):
        title = gene_expression_violin_plot(row).layout.title.text
        assert row["GENE"] in title
        assert str(row["POS"]) in title

    def test_no_recurrence_is_handled(self, row):
        row = row.copy()
        column = [c for c in row.index if c.startswith("paths_with_recurrence")][0]
        row[column] = "."
        assert gene_expression_violin_plot(row) is not None

    @pytest.mark.parametrize("index", range(5))
    def test_every_example_row(self, index):
        row = read_example(EXAMPLE_VCFS[0]).iloc[index]
        assert gene_expression_violin_plot(row) is not None


def fig_scatters(fig):
    return [t for t in fig.data if t.type == "scatter" and t.y]
