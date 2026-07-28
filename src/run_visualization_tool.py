import dash
from datetime import datetime
import dash_bio as dashbio
from dash import dash_table, dcc, html, Input, Output, State, ctx, ALL
import dash_bootstrap_components as dbc
import pandas as pd
import plotly.express as px
import io
import base64
import os
from dash.dash import no_update

import glob

from plots._get_gene_expression_tab_plots import gene_expression_violin_plot
from plots._get_tf_expression_tab_plots import tf_expression_violin_plot
import plots._get_deep_pileup_plots as deeppileup
from _helper_functions import _get_information_page, _get_reverse_complement, _get_ncbi_definition_from_database, _get_tfbs_effect
from _config import EXAMPLE_FILES, REQUIRED_COLUMNS, DATAFRAME_SETTINGS, PATH_TO_DEEP_PILEUP_REPOSITORY, PATH_TO_GENOME_TORNADO_PLOTS_REPOSITORY
from _visualization_styles import PLOTLY_BOLDED_STYLE, SEPARATION_LINE_FOR_TABS, NUCLEOTIDE_COLORS, UNKNOWN_BASE_COLOR

# Initialize the Dash app with Bootstrap
# Bootstrap is served from src/assets/dash-bootstrap/, not from a CDN, so the
# app renders correctly offline -- see the README in that directory. There is
# deliberately no external_stylesheets: setting it alongside the vendored copy
# loaded Bootstrap twice, and because assets are served after external
# stylesheets the vendored file won, silently overriding the CDN version.
app = dash.Dash(
    __name__,
    suppress_callback_exceptions=True,
    title="pSNV Hunter"
)

app._favicon = "pSNV_Hunter_logo.ico" 

# Define the column names that are within the data files.
NAME_OF_GENE_COLUMN = DATAFRAME_SETTINGS["name_of_the_gene_column"]
NAME_OF_CHROMOSOME_COLUMN = DATAFRAME_SETTINGS["name_of_the_chromosome_column"]
NAME_OF_POSITION_COLUMN = DATAFRAME_SETTINGS["name_of_position_column"]
NAME_OF_REFERENCE_NUCLEOTIDE_COLUMN = DATAFRAME_SETTINGS["name_of_reference_nucleotide_column"]
NAME_OF_ALTERNATIVE_NUCLEOTIDE_COLUMN = DATAFRAME_SETTINGS["name_of_alternative_nucleotide_column"]
NAME_OF_SEQUENCE_CONTEXT_COLUMN = DATAFRAME_SETTINGS["name_of_sequence_context_column"]

NAME_OF_COHORT_COLUMN = DATAFRAME_SETTINGS["name_of_cohort_column"]

NAME_OF_TFBS_COLUMN = DATAFRAME_SETTINGS["name_of_tfbs_column"]
TFBS_BINDING_AFFINITY_CREATION_THRESHOLD = DATAFRAME_SETTINGS["tfbs_binding_affinity_creation_threshold"]
TFBS_BINDING_AFFINITY_DESTRUCTION_THRESHOLD = DATAFRAME_SETTINGS["tfbs_binding_affinity_destruction_threshold"]
NAME_OF_COLUMN_WITH_LIST_OF_CREATED_TFS = DATAFRAME_SETTINGS["name_of_column_with_list_of_created_tfbs"]
NAME_OF_COLUMN_WITH_LIST_OF_DESTROYED_TFS = DATAFRAME_SETTINGS["name_of_column_with_list_of_destroyed_tfbs"]

NAME_OF_PATHS_WITH_RECURRENCE_COLUMN = DATAFRAME_SETTINGS["name_of_paths_with_recurrence_column"]
NAME_OF_EXPRESSION_TRACES_COLUMN = DATAFRAME_SETTINGS["name_of_expression_traces_column"]

NAME_OF_EXPRESSION_COLUMN = DATAFRAME_SETTINGS["name_of_expression_column"]
NAME_OF_NORMALIZED_EXPRESSION_COLUMN = DATAFRAME_SETTINGS["name_of_normalized_expression_column"]
NAME_OF_PID_COLUMN = DATAFRAME_SETTINGS["name_of_pid_column"]

# Global layout with dcc.Store
app.layout = html.Div([
    dcc.Location(id='url', refresh=False),
    # Manifest of loaded filenames. Written only by handle_file_upload, and read
    # by update_uploaded_files to refresh the table -- this ordering is what
    # keeps a single callback in charge of parsing and validating uploads.
    dcc.Store(id='uploaded-files-store', storage_type='memory'),
    # Notes live in the global layout only. file_viewer_layout used to declare a
    # second dcc.Store with this same id, which put two components with one id in
    # the rendered tree and meant the viewer's empty store shadowed this one.
    dcc.Store(id='notes-store', storage_type='memory', data={}),
    html.Div(id='page-content')
])

# Global storage for uploaded files.
#
# NOTE: pSNV Hunter is a single-researcher, locally-run tool -- see "Scope and
# intended use" in README.md. This state is process-wide rather than per-session,
# so two people pointed at one instance would overwrite each other's uploads and
# file selection. That is an accepted limitation of the intended use, not an
# oversight: do not expose an instance to more than one user.
uploaded_files = {}

# Placeholder for the selected dataframe.
chosen_filename = None

# Values of the "interesting" column that mark a mutation as worth revisiting.
INTERESTING_VALUES = ("yes", "maybe")

# Sentinel filename for the aggregated view, rather than a real uploaded file.
INTERESTING_MUTATIONS_KEY = "interest-mutations-dataframe"
INTERESTING_MUTATIONS_LABEL = "Interesting Mutations"

# Column added to the aggregate to record which dataset each row came from.
SOURCE_FILE_COLUMN = "source_file"


def collect_interesting_mutations() -> pd.DataFrame:
    """Gather every mutation marked interesting, across all uploaded datasets.

    A mutation counts as interesting when its "interesting" column is one of
    INTERESTING_VALUES. That column only exists on a dataset once it has been
    saved with the "Save Interesting Column" button, so this reflects saved
    marks -- viewing a file no longer adds the column implicitly.

    Returns an empty frame when nothing is marked, so callers can treat the
    result uniformly.
    """
    collected = []
    for filename, df in uploaded_files.items():
        if filename == INTERESTING_MUTATIONS_KEY or "interesting" not in df.columns:
            continue
        marked = df[
            df["interesting"].astype(str).str.strip().str.lower().isin(INTERESTING_VALUES)
        ]
        if marked.empty:
            continue
        marked = marked.copy()
        marked.insert(0, SOURCE_FILE_COLUMN, filename)
        collected.append(marked)

    if not collected:
        return pd.DataFrame()
    # sort=False keeps each dataset's column order; datasets with differing
    # columns still combine, with missing values left as NaN.
    return pd.concat(collected, ignore_index=True, sort=False)

# Gene/TF name and description database.
# NOTE: Taken from https://github.com/nicholas-abad/ncbi_gene_names_and_descriptions
DESCRIPTIONS_DATABASE_URL = "https://media.githubusercontent.com/media/nicholas-abad/ncbi_gene_names_and_descriptions/refs/heads/main/outputs/gene_names_and_descriptions_2025-Feb-04_18%3A24%3A13.csv"

_descriptions_database = None


def get_descriptions_database():
    """Return the gene/TF description table, fetching it once on first use.

    Loaded lazily rather than at import time for two reasons: importing the
    module no longer requires network access (so it can be tested offline), and
    a transient failure or a rename of the date-stamped file upstream no longer
    stops the app from starting. On failure this degrades to an empty table,
    which makes _get_ncbi_definition_from_database report "<unknown>".
    """
    global _descriptions_database
    if _descriptions_database is None:
        try:
            _descriptions_database = pd.read_csv(DESCRIPTIONS_DATABASE_URL, delimiter="\t")
        except Exception as exc:  # noqa: BLE001 - any failure must not block startup
            print(f"WARNING: could not load gene/TF descriptions ({exc}); "
                  "descriptions will show as <unknown>.")
            _descriptions_database = pd.DataFrame(columns=["Symbol", "Summary"])
    return _descriptions_database

def homepage_layout():
    return dbc.Container([
        dbc.Row([
            dbc.Col(html.H1("pSNV Hunter: Upload Your Data Files", className="text-center mt-3 mb-3"), width=12)
        ]),
        dbc.Row([
            dbc.Col([
                dcc.Upload(
                    id='file-upload',
                    children=html.Div(['Drag and Drop or ', html.A('Select Files')], className="text-center"),
                    style={
                        'width': '100%',
                        'height': '60px',
                        'lineHeight': '60px',
                        'borderWidth': '1px',
                        'borderStyle': 'dashed',
                        'borderRadius': '5px',
                        'textAlign': 'center',
                        'marginBottom': '20px'
                    },
                    multiple=True
                ),
                html.Div(
                    "Or load the example files below:",
                    className="text-center mt-4 mb-2"
                ),
                dbc.Row([
                    dbc.Col(
                        dbc.Button(
                            "Load Example Files",
                            id="load-example",
                            color="secondary",
                            className="mb-2",
                            style={"width": "100%", "height": "50px", "fontSize": "16px"}
                        ),
                        width=4,
                        className="mx-auto"
                    )
                ], justify="center"),
                html.Div(id="upload-message", className="text-success text-center mt-3"),
                SEPARATION_LINE_FOR_TABS,
                html.H4("Uploaded Files", className="text-center mt-4"),
                dash_table.DataTable(
                    id='uploaded-files-table',
                    columns=[
                        {"name": "Filename", "id": "filename"},
                        {"name": "Rows", "id": "rows"},
                        {"name": "Columns", "id": "columns"},
                    ],
                    data=[],
                    editable=True,  # Allow editing of cells
                    style_table={'overflowX': 'auto'},
                    style_cell={
                        'textAlign': 'left',
                        'fontFamily': 'system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, "Noto Sans", sans-serif',
                        'fontSize': '14px',  # Adjust font size if needed
                        'padding': '10px',   # Add padding for better readability
                    },
                    style_header={
                        'backgroundColor': '#e9ecef',
                        'fontWeight': 'bold',
                        'fontFamily': 'system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, "Noto Sans", sans-serif',
                        'fontSize': '15px',  # Slightly larger font for headers
                        'textAlign': 'center'
                    },
                    style_data={
                        'color': 'black',
                        'backgroundColor': 'white',
                    },
                    row_deletable=True
                )
            ], width=12),
        ]),
        dbc.Row([
            dbc.Col(dbc.Button(
                "Go to File Viewer", 
                href="/viewer", 
                color="primary", 
                className="mt-3",
                style={"width": "100%", "height": "50px", "fontSize": "20px"}
            ), 
            width=4,
            className="mx-auto",
            align="center",
            style={"height": "100vh"}
            )
        ]),
        # Placeholder for data-table
        dbc.Row([
            dbc.Col([
                dash_table.DataTable(
                    id='data-table',
                    columns=[],  # Empty columns
                    data=[],  # Empty data
                    editable=True,
                    row_selectable='single',
                    dropdown={},
                    style_table={'overflowX': 'auto'},
                    style_cell={
                        'textAlign': 'left',
                        'fontFamily': 'system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, "Noto Sans", sans-serif',
                        'fontSize': '14px',
                        'padding': '5px',
                    },
                    style_header={
                        'backgroundColor': '#e9ecef',
                        'fontWeight': 'bold',
                        'fontSize': '15px',
                    },
                    page_size=5,
                )
            ], width=12)
        ]),
    ], fluid=True)
    

def file_viewer_layout():
    return dbc.Container([
        dbc.Row([
            dbc.Col(
                html.Div([
                    html.H1(
                        "pSNV Hunter",
                        className="text-center mt-3",
                        style={
                            "fontWeight": "bold",
                            "color": "#007bff",
                            "fontSize": "3rem"
                        }
                    ),
                    html.H5(
                        "Identifying, Prioritizing, and Visualizing Functional Promoter SNVs with the Recurrence-agnostic REMIND-Cancer Pipeline and pSNV Hunter",
                        className="text-center mt-3",
                        style={
                            "fontSize": "1.25rem",
                            "fontStyle": "italic",
                            "color": "#6c757d"
                        }
                    )
                ], style={"padding": "5px", "backgroundColor": "#f8f9fa", "borderRadius": "10px"})
            , width=12)
        ]),
        # Button to open the Offcanvas
        dbc.Row(
            [
                dbc.Col(
                    dbc.Button(
                        "View Uploaded Files",
                        id="open-offcanvas",
                        n_clicks=0,
                        color="primary",
                        style={"marginTop": "20px", "width": "100%"}
                    ),
                    width=2
                ),
                dbc.Col(
                    [
                        dbc.Button(
                            "Download Dataset",
                            id="download-dataset-button",
                            n_clicks=0,
                            color="primary",
                            style={"marginTop": "20px", "width": "100%"}
                        ),
                        dcc.Download(
                            id="download-dataset"
                        )
                    ],
                    width=2
                ),
            ],
            justify="between"  # Push buttons to opposite ends of the row
        ),
        
        # Offcanvas definition
        dbc.Offcanvas(
            [
                html.H4("Uploaded Files", className="text-center mb-4"),
                html.Div(id="selected-file-display", className="text-center mb-3"),  # Display the chosen file
                dbc.Nav(id="file-list", vertical=True, pills=True, className="mb-3"),
                dbc.Button(
                    "OK",
                    id="close-offcanvas-button",
                    color="primary",
                    className="mb-3",
                    style={"width": "100%"}
                ),
                html.Div(
                    dbc.Button(
                        "Return to File Uploader",
                        href="/",
                        color="danger",
                        outline=True,
                        className="me-1",
                        style={"width": "100%", "fontSize": "16px"}
                    ),
                    style={
                        "position": "absolute",
                        "bottom": "20px",  # Adjust for spacing from bottom
                        "width": "90%",  # Keep button width responsive
                        "left": "5%",  # Center button horizontally
                    }
                ),
            ],
            id="offcanvas",
            title=" ",
            is_open=True,
            style={"width": "300px"}  # Adjust the width of the Offcanvas
        ),
        dbc.Row([
            dbc.Col([
                dbc.Row([
                    dbc.Col(html.Div(id="error-message", className="text-danger text-center mb-3"), width=12)
                ]),
                dbc.Row([
                    dbc.Col([
                        dash_table.DataTable(
                            id='data-table',
                            columns=[],
                            data=[],
                            row_selectable='single',
                            filter_action="native",
                            sort_action="native",
                            sort_mode="multi",
                            page_action="native",
                            editable=True,
                            dropdown_conditional=[
                                {
                                    'if': {'column_id': 'interesting'},
                                    'options': [
                                        {"label": "Yes", "value": "yes"},
                                        {"label": "Maybe", "value": "maybe"},
                                        {"label": "No", "value": "no"},
                                        {"label": " ", "value": " "},
                                    ]
                                }
                            ],
                            css=[
                                {
                                    "selector": ".Select-menu-outer",
                                    "rule": "display: block !important",
                                },
                            ],
                            style_table={'overflowX': 'auto'},
                            style_cell={
                                'textAlign': 'left',
                                'fontFamily': 'system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, "Noto Sans", sans-serif',
                                'fontSize': '14px',  # Adjust font size if needed
                                'padding': '5px',   # Add padding for better readability
                            },
                            style_header={
                                'backgroundColor': '#e9ecef',
                                'fontWeight': 'bold',
                                'fontFamily': 'system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, "Noto Sans", sans-serif',
                                'fontSize': '15px',  # Slightly larger font for headers
                                'textAlign': 'center'
                            },
                            style_data={
                                'color': 'black',
                                'backgroundColor': 'white',
                            },
                            page_size=5
                        )
                    ], width=12, className="mb-4")
                ]),
                dbc.Row([
                    dbc.Col([
                        dbc.Button(
                            "Save Interesting Column",
                            id="save-interesting-button",
                            n_clicks=0,
                            color="primary",
                            style={"marginTop": "20px", "width": "100%"}
                        ),
                    ], width=2)
                ]),

                html.Div(id="save-interesting-message", className="text-success mt-2"),
                dbc.Row([
                    dbc.Col([
                        dbc.Tabs(
                        [
                            dbc.Tab(
                                label="Patient Info",
                                tab_id="tab-patient",
                                children=html.Div(id="patient-info-content", className="p-3")
                            ),
                            dbc.Tab(
                                label="Gene",
                                tab_id="tab-gene",
                                children=html.Div(id="gene-content", className="p-3")
                            ),
                            dbc.Tab(
                                label="Transcription Factors",
                                tab_id="tab-tfs",
                                children=html.Div(id="tfs-content", className="p-3")
                            ),
                            dbc.Tab(
                                label="IGV Genome Browser",
                                tab_id="tab-igv",
                                children=html.Div(id="igv-content", className="p-3")
                            ),
                            dbc.Tab(
                                label="Deep Pileup",
                                tab_id="tab-dp",
                                children=html.Div(id="dp-content", className="p-3")
                            ),
                            dbc.Tab(
                                label="Genome Tornado Plots",
                                tab_id="tab-gtp",
                                children=html.Div(id="gtp-content", className="p-3")
                            ),
                            dbc.Tab(
                                label="Notes",
                                tab_id="tab-notes",
                                children=html.Div(id="notes-content", className="p-3")
                            )
                        ],
                        id="graph-tabs",
                        active_tab="tab-patient",
                        className="mt-3"
                    ),
                        html.Div(id='row-graph')
                    ], width=12)
                ])
            ], width=12)
        ])
    ], fluid=True)

@app.callback(
    Output("download-dataset", "data"),
    Input("download-dataset-button", "n_clicks"),
    State("data-table", "data")
)
def download_current_dataset(n_clicks, data_table):
    # Check if the button has been clicked
    if not n_clicks or not data_table:
        return no_update

    # Get the current timestamp. Colons are not legal in filenames on Windows
    # and are awkward on macOS, so the time is dash-separated.
    current_time = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")

    # `chosen_filename` is None until a file is picked in the offcanvas.
    name_of_file = f"{chosen_filename or 'dataset'}_psnv_hunter_{current_time}.csv"

    # Export what is on screen. This used to export
    # uploaded_files[chosen_filename] -- the frame as it was last *saved* --
    # while accepting `data_table` and ignoring it, so any edit made since the
    # last "Save Interesting Column" click was silently missing from the
    # download (and an unset chosen_filename raised KeyError).
    return dcc.send_data_frame(
        pd.DataFrame(data_table).to_csv, name_of_file, index=False
    )



@app.callback(
    Output("save-interesting-message", "children"),
    [
        Input("save-interesting-button", "n_clicks"),
    ],
    [
        State('data-table', 'data')
    ],
    prevent_initial_call=True
)
def display_saving_interesting_message(n_clicks, data_table):
    # prevent_initial_call=True means n_clicks is always >= 1 here, so the old
    # `if not n_clicks` branch was unreachable -- and its message ("No file
    # selected to save changes.") described a different condition entirely.
    if chosen_filename is None:
        return "No file selected to save changes."
    if chosen_filename == INTERESTING_MUTATIONS_KEY:
        # The aggregate is derived, not a dataset. Saving it would store a
        # pseudo-file under the sentinel name, which would then be listed
        # alongside real uploads and re-aggregated from itself.
        return (
            f"'{INTERESTING_MUTATIONS_LABEL}' is a combined view and cannot be saved. "
            "Edit and save the individual datasets instead."
        )
    if not data_table:
        return "There is no data to save."

    uploaded_files[chosen_filename] = pd.DataFrame(data_table)

    # Get the current timestamp
    current_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    return f"{chosen_filename} was successfully saved at {current_time}"

@app.callback(
    [
        Output("offcanvas", "is_open"),  # Toggle off-canvas visibility
        Output("selected-file-display", "children"),  # Display the selected file
    ],
    [
        Input("open-offcanvas", "n_clicks"),  # Open off-canvas button
        Input("close-offcanvas-button", "n_clicks"),  # "OK" button to close off-canvas
        Input({'type': 'file-link', 'name': dash.ALL}, 'n_clicks'),  # File selection
    ],
    [
        State("offcanvas", "is_open"),  # Current state of the off-canvas
    ],
    prevent_initial_call=True
)
def toggle_offcanvas_and_display_file(open_click, close_click, file_clicks, is_open):
    ctx = dash.callback_context

    if not ctx.triggered:
        return is_open, dash.no_update

    triggered_id = ctx.triggered_id

    if triggered_id == "open-offcanvas":
        # Toggle off-canvas open
        return not is_open, dash.no_update

    if triggered_id == "close-offcanvas-button":
        # Close the off-canvas
        return False, dash.no_update

    if isinstance(triggered_id, dict) and triggered_id.get("type") == "file-link":
        # A file was selected
        selected_file_name = triggered_id.get("name")
        global chosen_filename
        chosen_filename = selected_file_name
        
        return is_open, f"Selected File: {selected_file_name}"

    return is_open, dash.no_update

# Update layout based on URL
@app.callback(
    Output('page-content', 'children'),
    Input('url', 'pathname')
)
def display_page(pathname):
    if pathname == '/viewer':
        return file_viewer_layout()
    return homepage_layout()

def _read_dataset(source) -> pd.DataFrame:
    """Read one tab-separated dataset and give it the columns the app adds."""
    df = pd.read_csv(source, delimiter="\t")
    if "notes" not in list(df.columns):
        df["notes"] = ""
        df["notes"] = df["notes"].astype("object")
    return df


def _decode_upload(content: str) -> io.StringIO:
    """Turn a dcc.Upload `contents` string into a file-like object."""
    _, content_string = content.split(',')
    return io.StringIO(io.BytesIO(base64.b64decode(content_string)).read().decode('utf-8'))


def _missing_required_columns(df: pd.DataFrame):
    return [col for col in REQUIRED_COLUMNS if col not in df.columns]


def _load_datasets(sources):
    """Validate and store each ``(name, opener)`` in ``sources``.

    Returns ``(loaded_names, error_message_or_None)``. A dataset that fails
    validation is *not* stored: previously a second callback parsed the same
    upload without validating and stored it anyway, so a file the UI had just
    rejected was still selectable in the viewer.
    """
    loaded = []
    for name, opener in sources:
        try:
            df = _read_dataset(opener())
        except Exception as e:
            return loaded, f"Error processing file {name}: {str(e)}"

        missing_columns = _missing_required_columns(df)
        if missing_columns:
            return loaded, f"Error: {name} is missing columns: {', '.join(missing_columns)}"

        uploaded_files[name] = df
        loaded.append(name)
    return loaded, None


@app.callback(
    [Output('upload-message', 'children'),
     Output('uploaded-files-store', 'data')],
    [Input('file-upload', 'contents'),
     Input('load-example', 'n_clicks')],
    [State('file-upload', 'filename')],
    prevent_initial_call=True
)
def handle_file_upload(contents, n_clicks, filenames):
    """Sole owner of reading, validating and storing datasets.

    Dropped the old Input('data-table', 'data'): editing a cell fired this
    callback, which fell through to "No valid action performed." and wiped the
    upload result message. Nothing was ever saved on that path despite the old
    name (handle_file_upload_save_edits) implying otherwise.
    """
    triggered_id = ctx.triggered_id

    if triggered_id == 'load-example':
        loaded, error = _load_datasets(
            [(name, lambda p=path: p) for name, path in EXAMPLE_FILES.items()]
        )
        if error:
            return error, no_update
        return (
            f"Successfully loaded {len(loaded)} example file(s): {', '.join(loaded)}.",
            list(uploaded_files),
        )

    if triggered_id == 'file-upload' and contents:
        if not isinstance(filenames, list):
            filenames = [filenames]
            contents = [contents]

        loaded, error = _load_datasets(
            [(filename, lambda c=content: _decode_upload(c))
             for content, filename in zip(contents, filenames)]
        )
        if error:
            # Surface the manifest anyway: files validated before the failure
            # were stored, and the table should reflect that.
            return error, list(uploaded_files)
        return f"Successfully uploaded {len(loaded)} file(s).", list(uploaded_files)

    return "No valid action performed.", no_update

# Callback to generate file list with shapes as Nav items on the file viewer page
@app.callback(
    Output('file-list', 'children'),
    Input('url', 'pathname')
)
def update_file_list(pathname):
    if pathname != '/viewer':
        return "No files uploaded yet."

    if not uploaded_files:
        return dbc.NavItem(dbc.NavLink("No files uploaded yet.", disabled=True))
    
    file_list = []
    for filename, df in uploaded_files.items():
        file_list.append(
            dbc.NavItem(
                dbc.NavLink(
                    [
                        html.Div(filename, style={"fontWeight": "bold"}),  # File name in bold
                        html.Div(f"{df.shape[0]} rows, {df.shape[1]} columns", style={"fontSize": "small", "color": "gray"})  # File shape
                    ],
                    href="#",
                    id={'type': 'file-link', 'name': filename}
                )
            )
        )
    # Aggregated view of everything marked interesting across all datasets.
    interesting_count = len(collect_interesting_mutations())
    file_list.append(
        dbc.NavItem(
            dbc.NavLink(
                [
                    html.Div(INTERESTING_MUTATIONS_LABEL, style={"fontWeight": "bold"}),
                    html.Div(
                        f"{interesting_count} mutation{'' if interesting_count == 1 else 's'} "
                        "marked yes/maybe",
                        style={"fontSize": "small", "color": "gray"},
                    ),
                ],
                href="#",
                id={'type': 'file-link', 'name': INTERESTING_MUTATIONS_KEY}
            )
        )
    )

    return file_list


def _dropdown_options_for_interesting():
    return {
        "interesting": {
            "options": [
                {"label": "Yes", "value": "yes"},
                {"label": "Maybe", "value": "maybe"},
                {"label": "No", "value": "no"},
                {"label": " ", "value": " "},
            ]
        }
    }


def _table_columns(df: pd.DataFrame):
    return [
        {
            "name": col,
            "id": col,
            "presentation": "dropdown" if col == "interesting" else "input",
        }
        for col in df.columns
    ]


# Callback to display selected file in the DataTable and reset selected rows
@app.callback(
    [Output('data-table', 'data'),
     Output('data-table', 'columns'),
     Output('data-table', 'dropdown'),  # Add dropdown configuration
     Output('data-table', 'selected_rows'),  # Reset selected rows
     Output('error-message', 'children')],
    Input({'type': 'file-link', 'name': dash.ALL}, 'n_clicks'),
    prevent_initial_call=True
)
def display_selected_file(n_clicks):
    if not ctx.triggered:
        return [], [], {}, [], ""

    triggered_id = ctx.triggered_id['name']

    # The aggregated view across all datasets, rather than one uploaded file.
    if triggered_id == INTERESTING_MUTATIONS_KEY:
        interesting = collect_interesting_mutations()
        if interesting.empty:
            return (
                [], [], {}, [],
                "No mutations have been marked as 'yes' or 'maybe' yet. Mark them in "
                "a dataset's 'interesting' column and press 'Save Interesting Column'.",
            )
        return (
            interesting.to_dict('records'),
            _table_columns(interesting),
            _dropdown_options_for_interesting(),
            [],
            "",
        )

    if triggered_id in uploaded_files:
        # Copy before adding the column: df.insert() used to mutate the frame
        # held in uploaded_files, so merely *viewing* a file altered what was
        # stored for it, and the change persisted whether or not it was saved.
        df = uploaded_files[triggered_id]
        if "interesting" not in df.columns:
            df = df.copy()
            df.insert(0, "interesting", " ")  # Add column at the first position

        columns = _table_columns(df)
        dropdown_options = _dropdown_options_for_interesting()

        return (
            df.to_dict('records'),  # Data for the DataTable
            columns,  # Columns for the DataTable
            dropdown_options,  # Dropdown options
            [],  # Clear selected rows
            ""  # No error message
        )

    return [], [], {}, [], "Error: File not found."

# Callback to update the graph based on the selected row and main tab
@app.callback(
    Output('row-graph', 'children'),
    [Input('data-table', 'selected_rows'),
     Input('graph-tabs', 'active_tab')],
    [State('data-table', 'data')]
)
def display_graph(selected_rows, active_tab, table_data):
    if not selected_rows or not table_data:
        # Display a default figure when no row is selected
        return [dcc.Graph(figure=px.scatter(title="Select a row to display a graph"))]

    # Get the selected row index
    selected_index = selected_rows[0]
    row = table_data[selected_index]
    
    row = row if type(row) == pd.Series else pd.Series(row)
    
    if active_tab == "tab-patient":
        return [_get_information_page(row)]

    elif active_tab == 'tab-gene':
        return [html.Div(
            children = [
                # 1. Plot
                dcc.Graph(
                    figure = gene_expression_violin_plot(
                        row = row,
                        name_of_gene_column = NAME_OF_GENE_COLUMN,
                        name_of_chromosome_column = NAME_OF_CHROMOSOME_COLUMN,
                        name_of_snv_position_column = NAME_OF_POSITION_COLUMN,
                        name_of_reference_nucleotide_column = NAME_OF_REFERENCE_NUCLEOTIDE_COLUMN,
                        name_of_alternative_nucleotide_column = NAME_OF_ALTERNATIVE_NUCLEOTIDE_COLUMN,
                        name_of_cohort_column = NAME_OF_COHORT_COLUMN,
                        name_of_paths_with_recurrence_column = NAME_OF_PATHS_WITH_RECURRENCE_COLUMN,
                        name_of_tfbs_column = NAME_OF_TFBS_COLUMN,
                        name_of_expression_traces_column = NAME_OF_EXPRESSION_TRACES_COLUMN,
                        name_of_expression_column = NAME_OF_EXPRESSION_COLUMN,
                        name_of_normalized_expression_column = NAME_OF_NORMALIZED_EXPRESSION_COLUMN
                    )
                ),
                SEPARATION_LINE_FOR_TABS,
                
                # 2. Gene definition
                html.H1("NCBI Gene Summary", style=PLOTLY_BOLDED_STYLE),
                html.Div(
                    f"{_get_ncbi_definition_from_database(name_of_gene_or_tf = row[NAME_OF_GENE_COLUMN], descriptions_database = get_descriptions_database())}"
                )
                
            ]
        )]

    elif active_tab == 'tab-tfs':
        tfs_created = []
        if NAME_OF_COLUMN_WITH_LIST_OF_CREATED_TFS in list(row.index):
            if row[NAME_OF_COLUMN_WITH_LIST_OF_CREATED_TFS]:
                for tf in row[NAME_OF_COLUMN_WITH_LIST_OF_CREATED_TFS].split(","):
                    tfs_created.append(
                        dbc.Tab(
                            label = tf,
                            tab_id = tf,
                            label_style = {"color": "green"}
                        )
                    )
                
        tfs_destroyed = []
        if NAME_OF_COLUMN_WITH_LIST_OF_DESTROYED_TFS in list(row.index):
            if row[NAME_OF_COLUMN_WITH_LIST_OF_DESTROYED_TFS]:
                for tf in row[NAME_OF_COLUMN_WITH_LIST_OF_DESTROYED_TFS].split(","):
                    tfs_destroyed.append(
                        dbc.Tab(
                            label = tf,
                            tab_id = tf,
                            label_style = {"color": "red"}
                        )
                    )
        
        created_and_destroyed_tf_tabs = dbc.Tabs(tfs_created + tfs_destroyed, id="subtab-tfs") if len(tfs_created + tfs_destroyed) > 0 \
            else dbc.Tabs(
                [
                    dbc.Tab(
                        label="No Created or Destroyed Transcription Factors", disabled=True
                    )
                ],
                id="tf-tabs",
            )
        

        return [
            dbc.Row(
                created_and_destroyed_tf_tabs
            ),
            html.Div(id="tf-plot-container")  # Placeholder for TF-specific plot
        ]
        
    elif active_tab == 'tab-igv':
        chromosome = str(row[NAME_OF_CHROMOSOME_COLUMN])
        pos = int(row[NAME_OF_POSITION_COLUMN])

        return [dashbio.Igv(
            id="default-igv",
            minimumBases=1000,
            genome="hg19",
            locus=f"chr{chromosome}:{pos-3000}-{pos+3000}",  # Focus on a 6kb region around the position
            tracks=[
                {
                    "name": "NCBI Reference",
                    "format": "refgene",
                    "url": "https://s3.amazonaws.com/igv.org.genomes/hg19/ncbiRefSeq.sorted.txt.gz",
                    "indexURL": "https://s3.amazonaws.com/igv.org.genomes/hg19/ncbiRefSeq.sorted.txt.gz.tbi",
                    "type": "annotation",
                    "color": "rgb(176,141,87)",
                    "order": 1000000,
                    "infoURL": "https://www.ncbi.nlm.nih.gov/gene/?term=$$",
                    "height": 100,
                },
                {
                    "name": 'ChromHMM',
                    "url": 'https://raw.githubusercontent.com/nicholas-abad/REMIND-Cancer/refs/heads/main/examples/data/annotations/chromhmm.bed',
                    "indexed": "false",
                    "color": "rgba(139, 0, 0, 1)"
                },
                
                
            ],
            style={"width": "100%", "height": "500px"},  # Adjust height
        )]
    
    elif active_tab == 'tab-dp':
        gene = row[NAME_OF_GENE_COLUMN]
        pos = row[NAME_OF_POSITION_COLUMN]
        ref = row[NAME_OF_REFERENCE_NUCLEOTIDE_COLUMN]
        alt = row[NAME_OF_ALTERNATIVE_NUCLEOTIDE_COLUMN]
        chromosome = str(row[NAME_OF_CHROMOSOME_COLUMN])
        if not chromosome.startswith("chr"):
            chromosome = f"chr{chromosome}"
        
        locus = f"{chromosome}:{pos}"
        path_to_potential_deep_pileup_folder = os.path.join(
            PATH_TO_DEEP_PILEUP_REPOSITORY, str(gene), locus
        )
        if os.path.exists(path_to_potential_deep_pileup_folder):
            path_to_overview_file = glob.glob(
                os.path.join(path_to_potential_deep_pileup_folder, "Overview.tsv")
            )[0]
            plot_one = deeppileup.af_greater_than_25_scatterplot(
                path_to_overview_file, True,
                gene_name=str(gene), position=locus
            )
            plot_two = (
                deeppileup.at_least_two_variant_alleles_scatterplot(
                    path_to_overview_file, True,
                    ref=ref, alt=alt,
                    gene_name=str(gene), position=locus
                )
            )

            plot_one_a = deeppileup.af_greater_than_25_scatterplot(
                path_to_overview_file, False,
                gene_name=str(gene), position=locus
            )
            plot_two_a = (
                deeppileup.at_least_two_variant_alleles_scatterplot(
                    path_to_overview_file, False,
                    ref=ref, alt=alt,
                    gene_name=str(gene), position=locus
                )
            )

            return [
                dcc.Graph(figure=plot_one),
                dcc.Graph(figure=plot_two),
                dcc.Graph(figure=plot_one_a),
                dcc.Graph(figure=plot_two_a),
                html.Br(),
                html.Div(
                    children = [
                        html.Div("Original publication of Deep Pileup: "),
                        html.Div('[1] Rheinbay, Esther, et al. "Analyses of non-coding somatic drivers in 2,658 cancer whole genomes." Nature 578.7793 (2020): 102-111."'),
                        html.Br(),
                    ],
                    style={"display": "inline-block"}
                ),
            ]

        return [html.Div("No Deep Pileup Graphs found")]
        
    elif active_tab == 'tab-gtp':
        gene = row[NAME_OF_GENE_COLUMN]
        chromosome = str(row[NAME_OF_CHROMOSOME_COLUMN])
        chromosome = f"chr{chromosome}" if not chromosome.startswith("chr") else chromosome

        path_to_potential_tornado_plot_folder = os.path.join(
            PATH_TO_GENOME_TORNADO_PLOTS_REPOSITORY, chromosome
        )
        
        if os.path.exists(path_to_potential_tornado_plot_folder):
            # glob for an exact filename only to tolerate the file being absent;
            # os.path.exists says the same thing without the [0] IndexError.
            path_to_zoomed = os.path.join(
                path_to_potential_tornado_plot_folder, f"{chromosome}_{gene}_zoomed.png"
            )
            path_to_not_zoomed = os.path.join(
                path_to_potential_tornado_plot_folder,
                f"{chromosome}_{gene}_not_zoomed.png",
            )

            if os.path.exists(path_to_zoomed) and os.path.exists(path_to_not_zoomed):
                try:
                    with open(path_to_zoomed, "rb") as handle:
                        zoomed_encoded = base64.b64encode(handle.read())
                    with open(path_to_not_zoomed, "rb") as handle:
                        not_zoomed_encoded = base64.b64encode(handle.read())
                except OSError:
                    # Unreadable file: fall through to the "not found" message
                    # below. The old bare `except:` built that message but never
                    # returned it, and swallowed every error including typos.
                    pass
                else:
                    return [
                        html.Img(
                            src="data:image/png;base64,{}".format(
                                zoomed_encoded.decode()
                            ),
                            style={"display": "inline-block", "width": "49%"},
                        ),
                        html.Img(
                            src="data:image/png;base64,{}".format(
                                not_zoomed_encoded.decode()
                            ),
                            style={"display": "inline-block", "width": "49%"},
                        ),
                        html.Br(),
                        html.Div(
                            children = [
                                html.Div("Original publication of Genome Tornado Plots: "),
                                dcc.Link('[2] Hong, Chen, Robin Thiele, and Lars Feuerbach. "GenomeTornadoPlot: a novel R package for CNV visualization and focality analysis." Bioinformatics 38.7 (2022): 2036-2038.', href="https://github.com/chenhong-dkfz/GenomeTornadoPlot"),
                                html.Br(),
                            ],
                            style={"display": "inline-block"}
                        ),
                    ]

        return [html.Div("No Tornado Plots of this gene")]
        
    elif active_tab == 'tab-notes':
        return [html.Div(
            children=[
                dbc.Textarea(
                    id="free-text", 
                    placeholder="Type your notes here...", 
                    style={"width": "100%", "height": "150px", "marginBottom": "15px"}
                ),
                dbc.Button(
                    "Save Comment",
                    id="free-text-preview-button",
                    n_clicks=0,
                    color="primary",
                ),
                html.Br(),
                SEPARATION_LINE_FOR_TABS,
                html.H1("Previously Submitted Notes", style=PLOTLY_BOLDED_STYLE),
                html.Div(id="notes-display", style={"marginTop": "20px"}),
                html.Br(),
                html.Br(),
                html.Br(),
            ]
        )]
    
    return [dcc.Graph(figure=px.scatter(title="Invalid tab selected"))]

@app.callback(
    Output("tf-plot-container", "children"),
    [Input("subtab-tfs", "active_tab")],
    [State("data-table", "selected_rows"),
     State("data-table", "data")]
)
def update_tf_plot(active_tf, selected_rows, table_data):
    # Validate before dereferencing anything. This guard used to sit below the
    # row lookup and TFBS parsing, so an empty selection raised IndexError.
    if not active_tf or not selected_rows or not table_data:
        return dcc.Graph(figure=px.scatter(title="Select a transcription factor to display its graph"))

    row = table_data[selected_rows[0]]
    row = row if type(row) == pd.Series else pd.Series(row)

    # Get the binding affinity / created or destroyed TFBS.
    _, created_or_destroyed = _get_tfbs_effect(
        row.get(NAME_OF_TFBS_COLUMN),
        active_tf,
        TFBS_BINDING_AFFINITY_CREATION_THRESHOLD,
        TFBS_BINDING_AFFINITY_DESTRUCTION_THRESHOLD,
    )

    fig = tf_expression_violin_plot(
        row = row,
        chosen_tf_name = active_tf,
        name_of_expression_traces_column = NAME_OF_EXPRESSION_TRACES_COLUMN,
        name_of_cohort_column = NAME_OF_COHORT_COLUMN,
        name_of_tfbs_column = NAME_OF_TFBS_COLUMN,
        name_of_pid_column = NAME_OF_PID_COLUMN,
    )
    
    # Logo plots.
    logo_plots = dbc.Row(
        [
            html.Br(),
            html.Br(),
            dbc.Col(
                html.H3("Transcription Factor Logo Plot Alignment"),
                width={"size": 6, "offset": 3},
            ),
            dbc.Col(
                [
                    dbc.Carousel(
                        controls=True,
                        variant="dark",
                        id="chosen-tf-carousel",
                        items=[],
                    ),
                ],
                width=6,
            ),
            dbc.Col(
                [
                    html.Br(),
                    html.Div(id="display-mutation"),
                    # Bounds and marks are replaced by
                    # display_original_sequence_slider as soon as a TF is
                    # selected, from the real sequence-context length. These
                    # placeholders were `0, 20, 5` with a single-element
                    # `value=[10]` -- a step of 5 against per-base marks, and one
                    # handle on a two-handle slider.
                    dcc.RangeSlider(
                        min=1,
                        max=1,
                        step=1,
                        value=[1, 1],
                        id="display-original-sequence-slider",
                    ),
                    html.Br(),
                    html.Div(id="display-original-sequence", style={"text-align": "center"}),
                ],
                style={"text-align": "center"},
            ),
        ],
    )
    
    return [
        dbc.Row(
                [
                    dbc.Col(
                        [
                            html.Br(),
                            html.H4(
                                f"The {active_tf} TFBS is predicted to be {created_or_destroyed}.",
                                style = {
                                    "color": "black",
                                    "fontWeight": "bold",
                                    "textAlign": "center"
                                }
                            ),
                            html.Div(f"{_get_ncbi_definition_from_database(name_of_gene_or_tf=active_tf, descriptions_database=get_descriptions_database())}"),
                        ],
                        width=4,
                    ),
                    dbc.Col(
                        [
                            dcc.Graph(figure=fig),
                        ],
                        width=8,
                    ),
                ]
        ),
        SEPARATION_LINE_FOR_TABS,
        logo_plots        
    ]
    
@app.callback(
    Output("display-original-sequence", "children"),
    [
        Input("display-original-sequence-slider", "value"),
        Input("display-original-sequence-slider", "marks"),
        Input("subtab-tfs", "active_tab"),
    ],
    [
        State("data-table", "selected_rows"),
        State("data-table", "data")
    ]
)
def display_original_sequence(values, marks, active_tab, selected_rows, table_data):
    # One Output, so exactly one return value. This used to return four
    # no_updates, which Dash rejects outright.
    # `marks` is populated by display_original_sequence_slider below; this
    # callback can fire on the tab change before that has happened.
    if not selected_rows or not table_data or not values or not marks:
        return no_update

    row = table_data[selected_rows[0]]
    if type(row) != pd.Series:
        row = pd.Series(row)
        
    sequence_context = row[NAME_OF_SEQUENCE_CONTEXT_COLUMN]
    
    index_of_mutation = sequence_context.index(",")

    starting_value = values[0] - 1
    ending_value = values[-1]

    color_scheme = NUCLEOTIDE_COLORS

    sequence = "".join([marks[letter]["label"] for letter in marks])
    output = []
    for idx, letter in enumerate(sequence[starting_value:ending_value]):
        if idx != index_of_mutation - starting_value:
            output.append(
                html.H1(
                    f"{letter}",
                    style={
                        "display": "inline-block",
                        "color": f"{color_scheme.get(letter, UNKNOWN_BASE_COLOR)}",
                        "width": "30px",
                        "text-align": "center",
                    },
                )
            )
        else:
            output.append(
                html.Div(
                    [
                        html.H1(
                            f"{letter}",
                            style={
                                "display": "inline-block",
                                "color": f"{color_scheme.get(letter, UNKNOWN_BASE_COLOR)}",
                                "border-width": "3px",
                                "border-style": "solid",
                                "border-color": "black",
                            },
                        )
                    ],
                    style={
                        "text-align": "center",
                        "display": "inline-block",
                        "width": "30px",
                    },
                )
            )

    return output
    
@app.callback(
    [
        Output("display-original-sequence-slider", "min"),
        Output("display-original-sequence-slider", "max"),
        Output("display-original-sequence-slider", "value"),
        Output("display-original-sequence-slider", "marks"),
    ],
    [
        Input("subtab-tfs", "active_tab")
    ],
    [
        State("data-table", "selected_rows"),
        State("data-table", "data")
    ]
)
def display_original_sequence_slider(active_tab, selected_rows, table_data):
    if not selected_rows or not table_data:
        return no_update, no_update, no_update, no_update
    
    row = table_data[selected_rows[0]]
    if type(row) != pd.Series:
        row = pd.Series(row)
        
    sequence_context = row[NAME_OF_SEQUENCE_CONTEXT_COLUMN]
    ref = row[NAME_OF_REFERENCE_NUCLEOTIDE_COLUMN]
    
    index_of_mutation = sequence_context.index(",")
    sequence_context = sequence_context.replace(",", ref)

    # Get the range slider.
    color_scheme = NUCLEOTIDE_COLORS

    marks_dictionary = {}

    for value in range(1, len(sequence_context) + 1):
        marks_dictionary[value] = {
            "label": str(sequence_context[value - 1]),
            "style": {
                "color": f"{color_scheme.get(str(sequence_context[value - 1]), UNKNOWN_BASE_COLOR)}",
                "font-size": "100%",
            },
        }
        if value == index_of_mutation + 1:
            marks_dictionary[value]["style"]["border-width"] = "3px"
            marks_dictionary[value]["style"]["border-style"] = "solid"
            marks_dictionary[value]["style"]["border-color"] = "black"

    minimum = 1
    maximum = len(sequence_context)

    # Span the whole sequence. This was [1, maximum + 1], i.e. one past `max`.
    value = [minimum, maximum]

    return minimum, maximum, value, marks_dictionary
    
def _note_key(row) -> str:
    """Stable identifier for the mutation a note belongs to.

    Must depend only on the mutation itself. This previously appended the
    `selected_rows` list, so the key embedded the row's *position* in the table
    -- and because the table has native sorting and filtering enabled, sorting
    it gave the same mutation a different key and its notes silently vanished.
    """
    return "_".join([
        f"chr{row.get(NAME_OF_CHROMOSOME_COLUMN)}",
        str(row.get(NAME_OF_POSITION_COLUMN)),
        str(row.get(NAME_OF_REFERENCE_NUCLEOTIDE_COLUMN)),
        str(row.get(NAME_OF_ALTERNATIVE_NUCLEOTIDE_COLUMN)),
        str(row.get(NAME_OF_PID_COLUMN)),
    ])


def _persist_notes_to_dataset(table_data, selected_index, notes):
    """Mirror a row's notes into the stored dataset, if a file is selected.

    Skipped when nothing is selected: writing unconditionally created a phantom
    `uploaded_files[None]` entry, which then showed up in the file list and in
    the download.
    """
    if chosen_filename is None or chosen_filename not in uploaded_files:
        return
    updated = pd.DataFrame(table_data)
    if "notes" not in updated.columns:
        updated["notes"] = ""
        updated["notes"] = updated["notes"].astype("object")
    updated.at[selected_index, "notes"] = notes
    uploaded_files[chosen_filename] = updated


@app.callback(
    [Output('notes-store', 'data'),
     Output('notes-display', 'children')],
    [Input('free-text-preview-button', 'n_clicks'),
     Input({'type': 'delete-note', 'row_id': ALL, 'index': ALL}, 'n_clicks')],
    [State('free-text', 'value'),
     State('data-table', 'selected_rows'),
     State('data-table', 'data'),
     State('notes-store', 'data')],
    prevent_initial_call=True
)
def manage_notes(submit_click, delete_clicks, new_note, selected_rows, table_data, notes_store):
    ctx = dash.callback_context

    # Ensure the notes store exists
    if notes_store is None:
        notes_store = {}

    if not selected_rows or not table_data:
        return notes_store, html.Div("No row selected.", style={"color": "gray"})

    # Identify the selected mutation.
    selected_index = selected_rows[0]
    row_id = _note_key(table_data[selected_index])

    # Handle note submission
    if ctx.triggered_id == 'free-text-preview-button' and new_note:
        timestamp = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        note_entry = {"note": new_note, "timestamp": timestamp}

        notes_store.setdefault(row_id, []).append(note_entry)
        _persist_notes_to_dataset(table_data, selected_index, notes_store[row_id])

    # Handle note deletion
    elif isinstance(ctx.triggered_id, dict) and ctx.triggered_id.get('type') == 'delete-note':
        # Delete from whichever row the button belongs to, but keep `row_id`
        # pointing at the selected mutation so the display below stays correct.
        target_id = ctx.triggered_id.get('row_id')
        index_to_delete = ctx.triggered_id.get('index')

        existing = notes_store.get(target_id)
        if existing and index_to_delete is not None and index_to_delete < len(existing):
            del existing[index_to_delete]
            # Drop the key entirely once its last note is gone, so the mutation
            # does not linger in the store with an empty list.
            if not existing:
                del notes_store[target_id]

        if target_id == row_id:
            _persist_notes_to_dataset(table_data, selected_index, notes_store.get(row_id, []))

    # Prepare notes display for the selected row
    row_notes = notes_store.get(row_id, [])
    notes_display = html.Div(
        [
            html.Div(
                [
                    dbc.Button(
                        "x",
                        id={'type': 'delete-note', 'row_id': row_id, 'index': i},
                        color="danger",
                        size="sm",
                        style={"marginRight": "10px", "float": "left"}  # Float left
                    ),
                    html.Span(
                        f"[{note['timestamp']}] {note['note']}",
                        style={"borderBottom": "1px solid #e9ecef", "padding": "5px", "display": "inline-block", "width": "85%"}
                    ),
                ],
                style={"marginBottom": "10px", "display": "flex", "alignItems": "center"}  # Align items horizontally
            )
            for i, note in enumerate(row_notes)
        ]
    )
    
    # Save the notes to the dataframe.
    # uploaded_files[filename]
    

    return notes_store, notes_display

@app.callback(
    Output("chosen-tf-carousel", "items"),
    [
        Input("subtab-tfs", "active_tab"),
    ],
    [
        State('data-table', 'selected_rows'),
        State('data-table', 'data'),
    ]
)
def display_carousel_for_chosen_tf(active_tf, selected_rows, table_data):
    if not selected_rows or not table_data:
        return []
    row = table_data[selected_rows[0]]
    if type(row) != pd.Series:
        row = pd.Series(row)
    
    transcription_factor_colname = [
        colname
        for colname in list(row.index)
        if NAME_OF_TFBS_COLUMN
        in colname
    ][0]
    transcription_factors = row[transcription_factor_colname]
    for transcription_factor in transcription_factors.split(";"):
        tf_name = transcription_factor.split(",")[0]
        tf_sequence_logo = transcription_factor.split(",")[-1]
        if tf_name == active_tf:
            reverse_complement_logo_seq = tf_sequence_logo.replace(
                ".png", ".rc.png"
            )
            carousel = [
                {
                    "key": "1",
                    "src": tf_sequence_logo,
                    "caption": "Original Logo Sequence",
                },
                {
                    "key": "2",
                    "src": reverse_complement_logo_seq,
                    "caption": "Reverse Complement",
                },
            ]
            return carousel
    return []

@app.callback(
    Output('uploaded-files-table', 'data'),
    [Input('uploaded-files-store', 'data'),
     Input('uploaded-files-table', 'data')],
    prevent_initial_call=True
)
def update_uploaded_files(loaded_manifest, current_data):
    """Render the uploaded-files table, and handle row deletion.

    This used to parse and store uploads itself, duplicating
    handle_file_upload's work but *without* its required-column validation --
    so a rejected file was stored here regardless. It now only reads
    `uploaded_files`, driven by the manifest that handle_file_upload writes.
    """
    triggered_id = ctx.triggered_id

    # Handle file deletion
    if triggered_id == 'uploaded-files-table' and current_data is not None:
        # Get the set of filenames currently displayed in the table
        displayed_filenames = {row['filename'] for row in current_data}
        # Drop anything no longer displayed. Done in place: rebinding the global
        # to a new dict left any reference captured elsewhere pointing at the old
        # one.
        for filename in [f for f in uploaded_files if f not in displayed_filenames]:
            del uploaded_files[filename]

    # Generate updated table data
    table_data = [
        {
            "filename": filename,
            "rows": df.shape[0],
            "columns": df.shape[1],
        }
        for filename, df in uploaded_files.items()
    ]

    return table_data

@app.callback(
    Output("display-mutation", "children"),    
    [
        Input("subtab-tfs", "active_tab"),
    ],
    [
        State('data-table', 'selected_rows'),
        State('data-table', 'data'),
    ]
)
def display_mutation(active_tf, selected_rows, table_data):
    if not active_tf or not selected_rows or not table_data:
        return []

    row = table_data[selected_rows[0]]

    if type(row) != pd.Series:
        row = pd.Series(row)

    ref = row[NAME_OF_REFERENCE_NUCLEOTIDE_COLUMN]
    alt = row[NAME_OF_ALTERNATIVE_NUCLEOTIDE_COLUMN]

    revcomp_ref = _get_reverse_complement(ref)
    revcomp_alt = _get_reverse_complement(alt)

    # Shares its classification with update_tf_plot. The inline version here
    # used a two-way created/destroyed split, so a TFBS sitting between the two
    # thresholds was reported as "destroyed" in this panel while the panel
    # beside it called the same TFBS "<unknown>".
    _, created_or_destroyed = _get_tfbs_effect(
        row.get(NAME_OF_TFBS_COLUMN),
        active_tf,
        TFBS_BINDING_AFFINITY_CREATION_THRESHOLD,
        TFBS_BINDING_AFFINITY_DESTRUCTION_THRESHOLD,
    )

    return [
        html.H3(f"{active_tf} was predicted to be {created_or_destroyed}."),
        html.H1(
            f"Mutation: {ref} > {alt} / Rev Comp: {revcomp_ref} > {revcomp_alt}"
        ),
        html.Br(),
    ]

# Run the app
if __name__ == '__main__':
    # Defaults bind to localhost only. The Docker image sets PSNV_HOST=0.0.0.0 so
    # that `docker run -p 8050:8050` still reaches the app. Leave PSNV_DEBUG unset
    # outside of local development: debug mode serves the Werkzeug console, which
    # allows arbitrary code execution to anyone who can reach the port.
    app.run(
        host=os.environ.get("PSNV_HOST", "127.0.0.1"),
        port=int(os.environ.get("PSNV_PORT", "8050")),
        debug=os.environ.get("PSNV_DEBUG", "") == "1",
        dev_tools_ui=False,
    )