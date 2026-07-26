"""Shared fixtures.

`src/` is not an installable package -- the app is run as a script and relies on
its own directory being on sys.path (see the "Getting Started" section of
README.md). The tests replicate that, so they exercise the same import layout the
app actually uses.

Tests must run from the repository root: _config.py resolves the example data
through relative paths.
"""
import json
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC = REPO_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

EXAMPLE_VCFS = sorted((REPO_ROOT / "example_data" / "vcf_files").glob("*.vcf"))


@pytest.fixture(scope="session")
def app_module():
    """The application module.

    Importing it is itself part of what is under test: it used to fetch the
    gene-description table over the network at import time, which made the
    module unimportable offline.
    """
    import run_visualization_tool

    return run_visualization_tool


@pytest.fixture
def clean_uploads(app_module):
    """Reset the module-level upload state around each test.

    `uploaded_files` and `chosen_filename` are module globals shared by every
    browser session (a known limitation, tracked separately), so tests have to
    isolate themselves explicitly.
    """
    app_module.uploaded_files.clear()
    app_module.chosen_filename = None
    yield app_module.uploaded_files
    app_module.uploaded_files.clear()
    app_module.chosen_filename = None


def read_example(path):
    import pandas as pd

    return pd.read_csv(path, delimiter="\t")


def as_table_data(df):
    """Round-trip a frame the way Dash does before it reaches a callback.

    This matters: NaN becomes None on the way through JSON, so callbacks never
    see pandas NaN and must handle None instead.
    """
    return json.loads(json.dumps(df.to_dict("records"), default=str).replace("NaN", "null"))


def tf_names_for(app_module, record):
    """Every TF that the Transcription Factors tab would render a sub-tab for."""
    names = []
    for column in (
        app_module.NAME_OF_COLUMN_WITH_LIST_OF_CREATED_TFS,
        app_module.NAME_OF_COLUMN_WITH_LIST_OF_DESTROYED_TFS,
    ):
        value = record.get(column)
        if isinstance(value, str) and value.strip():
            names += [name for name in value.split(",") if name]
    return names
