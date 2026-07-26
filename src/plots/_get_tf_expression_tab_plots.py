import plotly.graph_objects as go
import ast
import pandas as pd


def _empty_figure(message: str):
    """A blank figure carrying an explanation, for use in place of raising."""
    fig = go.Figure()
    fig.update_layout(
        title={"text": f"<b>{message}</b>", "x": 0.5, "xanchor": "center"},
        plot_bgcolor="white",
        paper_bgcolor="white",
        xaxis={"visible": False},
        yaxis={"visible": False},
    )
    return fig


def _get_tf_scores(tfbs_value, chosen_tf_name: str):
    """Return ``(binding_affinity, raw, zscore, log)`` as floats for one TF.

    Returns ``None`` when the column is ``"."``/blank, when the TF is absent, or
    when the entry is too short or non-numeric. Scores are converted to floats
    here because they are plotted against the violin traces' numeric y axis.
    """
    if not isinstance(tfbs_value, str) or not tfbs_value.strip() or tfbs_value == ".":
        return None
    for entry in tfbs_value.split(";"):
        fields = entry.split(",")
        if len(fields) < 7 or fields[0] != chosen_tf_name:
            continue
        try:
            return (
                float(fields[1]),
                float(fields[4]),
                float(fields[5]),
                float(fields[6]),
            )
        except (TypeError, ValueError):
            return None
    return None


def tf_expression_violin_plot(
    row: pd.Series,
    chosen_tf_name: str,
    name_of_expression_traces_column: str="expression_traces",
    name_of_cohort_column: str="cohort",
    name_of_tfbs_column: str="JASPAR2020_CORE_vertebrates_non_redundant(tf_name,binding_affinity,seq1,seq2,raw,zscore,log,tf_sequence_logo)",
    name_of_pid_column: str="pid",
):
    expression_trace = ast.literal_eval(row[name_of_expression_traces_column])
    cohort = row[name_of_cohort_column]

    # The tab strip is built from the created/destroyed TF columns, which are not
    # guaranteed to agree with the expression_traces dict or the JASPAR column.
    # Bail out with an explanatory figure instead of raising KeyError.
    if chosen_tf_name not in expression_trace:
        return _empty_figure(
            f"No expression data available for {chosen_tf_name}"
        )
    if cohort not in expression_trace[chosen_tf_name]:
        return _empty_figure(
            f"No expression data for {chosen_tf_name} in cohort {cohort}"
        )

    # Locate this TF in the JASPAR column up front. Previously the scores were
    # read inside the per-selection loop, so a TF missing from the column left
    # `binding_affinity`/`raw`/`zscore`/`log` unbound and raised NameError.
    scores = _get_tf_scores(row[name_of_tfbs_column], chosen_tf_name)
    if scores is None:
        return _empty_figure(
            f"{chosen_tf_name} was not found in the transcription factor column"
        )
    binding_affinity, raw, zscore, log = scores

    fig = go.Figure()

    for selection in ["zscore", "raw", "log"]:
        if selection == "zscore":
            legend_title = "Z-Score"
        elif selection == "raw":
            legend_title = "Raw"
        else:
            legend_title = "Log"

        # Add background traces.
        n = len(expression_trace[chosen_tf_name][cohort][selection])

        fig.add_trace(
            go.Violin(
                y=expression_trace[chosen_tf_name][cohort][selection],
                name=f"<b>{cohort}</b><br>(n={n})",
                box_visible=True,
                meanline_visible=True,
                marker_color="lightgrey",
                legendgroup=selection,
                legendgrouptitle_text=legend_title,
                visible=True if selection == "raw" else "legendonly",
                opacity=0.6,
                line_color="black",
                points="all"
            )
        )
        # Add scatter plot.
        if selection == "zscore":
            score = zscore
        elif selection == "raw":
            score = raw
        else:
            score = log

        fig.add_trace(
            go.Scatter(
                mode="markers",
                x=[f"<b>{cohort}</b><br>(n={n})"],
                y=[score],
                marker_size=13,
                marker_line_width=1,
                marker_color="red",
                text=["Current Gene"],
                legendgroup=selection,
                visible=True if selection == "raw" else "legendonly",
                name=f'{str(row[name_of_pid_column])[:8]}'
            )
        )

    fig.update_layout(
        title={
            "text": f"<b>Gene Expression for {chosen_tf_name}</b> <br>(Binding Affinity {binding_affinity})",
            "y": 0.9,
            "x": 0.5,
            "xanchor": "center",
            "yanchor": "top",
        },
        yaxis_title = "Expression"
    )
    
    fig.update_layout(
        plot_bgcolor='white',  # Set plotting area background to white
        paper_bgcolor='white',  # Set overall figure background to white
        xaxis=dict(
            showline=True,  # Show axis lines
            linecolor='black',  # Color of axis lines
            linewidth=1  # Width of axis lines
        ),
        yaxis=dict(
            showline=True,  # Show axis lines
            linecolor='black',  # Color of axis lines
            linewidth=1,  # Width of axis lines
            ticks='outside',  # Display ticks outside the axis
            tickcolor='black',  # Color of ticks
            tickwidth=2  # Width of ticks
        )
    )
    
    return fig
