"""Upload validation, the uploaded-files table, and dataset export.

Each test here corresponds to a defect that shipped, and is written so that it
fails again if the defect returns.
"""
import base64
import io

import pandas as pd
import pytest

from conftest import EXAMPLE_VCFS, read_example


class FakeCtx:
    """Stand-in for dash.ctx, which is only populated during a real request."""

    def __init__(self, triggered_id):
        self.triggered_id = triggered_id


@pytest.fixture
def fake_ctx(app_module, monkeypatch):
    def _set(triggered_id):
        monkeypatch.setattr(app_module, "ctx", FakeCtx(triggered_id))

    return _set


def as_upload_contents(df):
    """Encode a frame the way dcc.Upload delivers it."""
    tsv = df.to_csv(sep="\t", index=False)
    return "data:text/tab-separated-values;base64," + base64.b64encode(tsv.encode()).decode()


@pytest.fixture
def valid_df():
    return read_example(EXAMPLE_VCFS[0])


def test_valid_upload_is_stored_and_listed(app_module, clean_uploads, fake_ctx, valid_df):
    fake_ctx("file-upload")
    message, manifest = app_module.handle_file_upload(
        [as_upload_contents(valid_df)], None, ["good.vcf"]
    )

    assert "Successfully uploaded" in message
    assert "good.vcf" in clean_uploads

    fake_ctx("uploaded-files-store")
    table = app_module.update_uploaded_files(manifest, None)
    assert [row["filename"] for row in table] == ["good.vcf"]


def test_upload_gains_notes_column(app_module, clean_uploads, fake_ctx, valid_df):
    """The notes column used to be added by only one of two upload paths."""
    assert "notes" not in valid_df.columns
    fake_ctx("file-upload")
    app_module.handle_file_upload([as_upload_contents(valid_df)], None, ["good.vcf"])
    assert "notes" in clean_uploads["good.vcf"].columns


def test_rejected_upload_is_not_stored(app_module, clean_uploads, fake_ctx, valid_df):
    """A file the UI rejects must not be reachable in the viewer.

    Regression test for the validation bypass: two callbacks both parsed the
    upload, and the one without validation stored the file anyway, so a rejected
    dataset was still selectable.
    """
    incomplete = valid_df.drop(columns=["FPKM", "CpGislands"])

    fake_ctx("file-upload")
    message, manifest = app_module.handle_file_upload(
        [as_upload_contents(incomplete)], None, ["bad.vcf"]
    )

    assert message.startswith("Error:")
    assert "FPKM" in message and "CpGislands" in message
    assert "bad.vcf" not in clean_uploads

    # ...and the table callback must not resurrect it either.
    fake_ctx("uploaded-files-store")
    assert app_module.update_uploaded_files(manifest, None) == []


def test_every_required_column_is_actually_enforced(app_module, clean_uploads, fake_ctx, valid_df):
    """Dropping any single required column must be rejected."""
    from _config import REQUIRED_COLUMNS

    for column in REQUIRED_COLUMNS:
        if column not in valid_df.columns:
            pytest.fail(f"example data lacks required column {column}")
        fake_ctx("file-upload")
        clean_uploads.clear()
        message, _ = app_module.handle_file_upload(
            [as_upload_contents(valid_df.drop(columns=[column]))], None, ["x.vcf"]
        )
        assert message.startswith("Error:"), f"{column} is not enforced"
        assert column in message
        assert "x.vcf" not in clean_uploads


def test_example_files_load(app_module, clean_uploads, fake_ctx):
    fake_ctx("load-example")
    message, manifest = app_module.handle_file_upload(None, 1, None)
    assert "Successfully loaded" in message
    assert clean_uploads, "no example files were stored"
    # The message used to name example_1.vcf / example_2.vcf, which match no key.
    for name in clean_uploads:
        assert name in message


def test_deleting_a_row_prunes_stored_files(app_module, clean_uploads, fake_ctx):
    fake_ctx("load-example")
    _, manifest = app_module.handle_file_upload(None, 1, None)
    keep = sorted(clean_uploads)[0]

    fake_ctx("uploaded-files-table")
    table = app_module.update_uploaded_files(manifest, [{"filename": keep}])

    assert list(clean_uploads) == [keep]
    assert [row["filename"] for row in table] == [keep]


def test_download_exports_on_screen_data(app_module, clean_uploads, valid_df):
    """Export must reflect unsaved edits.

    The callback accepted the table's data as State and then ignored it,
    exporting the last *saved* frame instead.
    """
    clean_uploads["f.vcf"] = valid_df.copy()
    app_module.chosen_filename = "f.vcf"

    edited = valid_df.to_dict("records")
    edited[0]["interesting"] = "yes"

    result = app_module.download_current_dataset(1, edited)
    exported = pd.read_csv(io.StringIO(result["content"]))

    assert exported["interesting"].iloc[0] == "yes"
    # exporting must not mutate what is stored
    assert "interesting" not in clean_uploads["f.vcf"].columns


def test_download_filename_is_filesystem_safe(app_module, clean_uploads, valid_df):
    """Colons are not legal in Windows filenames."""
    clean_uploads["f.vcf"] = valid_df.copy()
    app_module.chosen_filename = "f.vcf"
    result = app_module.download_current_dataset(1, valid_df.to_dict("records"))
    assert ":" not in result["filename"]
    assert result["filename"].endswith(".csv")


def test_download_without_a_selected_file(app_module, clean_uploads, valid_df):
    """Used to raise KeyError on uploaded_files[None]."""
    result = app_module.download_current_dataset(1, valid_df.to_dict("records"))
    assert result["filename"].startswith("dataset_psnv_hunter_")


def test_download_noops_when_there_is_nothing_to_send(app_module, clean_uploads, valid_df):
    records = valid_df.to_dict("records")
    assert app_module.download_current_dataset(0, records) is not None  # no_update
    assert app_module.download_current_dataset(1, []) is not None
    assert app_module.download_current_dataset(1, None) is not None


def test_save_interesting_requires_a_selected_file(app_module, clean_uploads, valid_df):
    records = valid_df.to_dict("records")
    assert "No file selected" in app_module.display_saving_interesting_message(1, records)

    app_module.chosen_filename = "f.vcf"
    message = app_module.display_saving_interesting_message(1, records)
    assert "successfully saved" in message
    assert "f.vcf" in clean_uploads
