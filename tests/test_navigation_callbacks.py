"""Routing, the file list and the offcanvas file picker.

These three callbacks are thin, but they own the `chosen_filename` global that
almost every other callback reads, so their behaviour matters more than their
size suggests.
"""
import pytest

from conftest import EXAMPLE_VCFS, read_example


class FakeCallbackContext:
    def __init__(self, triggered_id, triggered=True):
        self.triggered = triggered
        self.triggered_id = triggered_id


class TestRouting:
    def test_viewer_path_renders_the_viewer(self, app_module):
        layout = str(app_module.display_page("/viewer"))
        assert "pSNV Hunter" in layout
        assert "graph-tabs" in layout

    @pytest.mark.parametrize("pathname", ["/", "", None, "/unknown-page"])
    def test_every_other_path_renders_the_uploader(self, app_module, pathname):
        """Unknown paths fall back to the homepage rather than erroring."""
        layout = str(app_module.display_page(pathname))
        assert "Upload Your Data Files" in layout

    def test_the_two_pages_are_different(self, app_module):
        assert str(app_module.display_page("/viewer")) != str(app_module.display_page("/"))


class TestFileList:
    def test_only_populated_on_the_viewer_page(self, app_module, clean_uploads):
        clean_uploads["f.vcf"] = read_example(EXAMPLE_VCFS[0])
        assert app_module.update_file_list("/") == "No files uploaded yet."

    def test_lists_each_file_with_its_shape(self, app_module, clean_uploads):
        df = read_example(EXAMPLE_VCFS[0])
        clean_uploads["f.vcf"] = df
        rendered = str(app_module.update_file_list("/viewer"))
        assert "f.vcf" in rendered
        assert f"{df.shape[0]} rows, {df.shape[1]} columns" in rendered

    def test_lists_every_file(self, app_module, clean_uploads):
        for i, path in enumerate(EXAMPLE_VCFS[:3]):
            clean_uploads[f"file{i}.vcf"] = read_example(path)
        rendered = str(app_module.update_file_list("/viewer"))
        for i in range(3):
            assert f"file{i}.vcf" in rendered

    def test_no_files_yet(self, app_module, clean_uploads):
        rendered = str(app_module.update_file_list("/viewer"))
        assert "No files uploaded yet." in rendered

    def test_aggregate_entry_is_always_offered(self, app_module, clean_uploads):
        clean_uploads["f.vcf"] = read_example(EXAMPLE_VCFS[0])
        rendered = str(app_module.update_file_list("/viewer"))
        assert app_module.INTERESTING_MUTATIONS_KEY in rendered


class TestOffcanvas:
    def _toggle(self, app_module, monkeypatch, triggered_id, is_open, triggered=True):
        monkeypatch.setattr(
            app_module.dash, "callback_context",
            FakeCallbackContext(triggered_id, triggered),
        )
        return app_module.toggle_offcanvas_and_display_file(1, 1, [1], is_open)

    def test_open_button_toggles(self, app_module, monkeypatch):
        assert self._toggle(app_module, monkeypatch, "open-offcanvas", False)[0] is True
        assert self._toggle(app_module, monkeypatch, "open-offcanvas", True)[0] is False

    def test_ok_button_closes(self, app_module, monkeypatch):
        assert self._toggle(app_module, monkeypatch, "close-offcanvas-button", True)[0] is False

    def test_selecting_a_file_sets_chosen_filename(self, app_module, monkeypatch, clean_uploads):
        """This is the only writer of `chosen_filename`, which save, download and
        the notes mirror all read."""
        is_open, label = self._toggle(
            app_module, monkeypatch,
            {"type": "file-link", "name": "chosen.vcf"}, True,
        )
        assert app_module.chosen_filename == "chosen.vcf"
        assert "chosen.vcf" in label

    def test_selecting_the_aggregate_sets_the_sentinel(
        self, app_module, monkeypatch, clean_uploads
    ):
        self._toggle(
            app_module, monkeypatch,
            {"type": "file-link", "name": app_module.INTERESTING_MUTATIONS_KEY}, True,
        )
        assert app_module.chosen_filename == app_module.INTERESTING_MUTATIONS_KEY

    def test_selecting_a_file_leaves_the_panel_open(self, app_module, monkeypatch, clean_uploads):
        """So a different file can be picked without reopening the panel."""
        is_open, _ = self._toggle(
            app_module, monkeypatch, {"type": "file-link", "name": "a.vcf"}, True
        )
        assert is_open is True

    def test_nothing_triggered_is_a_no_op(self, app_module, monkeypatch):
        is_open, label = self._toggle(app_module, monkeypatch, None, True, triggered=False)
        assert is_open is True

    def test_unrecognised_trigger_leaves_state_alone(self, app_module, monkeypatch):
        is_open, _ = self._toggle(app_module, monkeypatch, "some-other-button", True)
        assert is_open is True
