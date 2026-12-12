"""Which build this is: shown in `kaos --version`, the app and the terminal client."""
import json

from click.testing import CliRunner

from kaos import __version__, buildinfo


def _fresh(monkeypatch, tmp_path, checkout: dict, build_file: dict | None = None):
    path = tmp_path / "_build.json"
    if build_file is not None:
        path.write_text(json.dumps(build_file))
    monkeypatch.setattr(buildinfo, "BUILD_FILE", path)
    monkeypatch.setattr(buildinfo, "from_checkout", lambda: checkout)
    buildinfo.info.cache_clear()


def test_a_checkout_says_its_commit_and_whether_it_has_local_changes(monkeypatch, tmp_path):
    _fresh(monkeypatch, tmp_path, {"commit": "abc1234", "date": "2026-12-11", "changed": True})
    assert buildinfo.stamp() == f"{__version__} · abc1234 + local changes · 2026-12-11"
    assert buildinfo.info()["packaged"] is False
    buildinfo.info.cache_clear()


def test_a_packaged_program_reads_the_commit_it_was_built_from(monkeypatch, tmp_path):
    _fresh(monkeypatch, tmp_path, {"commit": "ffff000"},
           build_file={"commit": "1318489", "date": "2026-12-11", "changed": False})
    assert buildinfo.stamp() == f"{__version__} · 1318489 · 2026-12-11"
    assert buildinfo.info()["packaged"] is True
    buildinfo.info.cache_clear()


def test_without_git_or_a_build_file_it_is_the_version_alone(monkeypatch, tmp_path):
    _fresh(monkeypatch, tmp_path, {})
    assert buildinfo.stamp() == __version__
    buildinfo.info.cache_clear()


def test_this_checkout_reports_a_commit():
    buildinfo.info.cache_clear()
    found = buildinfo.from_checkout()
    assert found == {} or (len(found["commit"]) >= 7 and len(found["date"]) == 10)


def test_kaos_version_prints_the_stamp():
    from kaos.cli.main import cli
    out = CliRunner().invoke(cli, ["--version"]).output
    assert out.startswith("kaos, version " + __version__)


def test_the_app_page_shows_the_build_as_text_only():
    from pathlib import Path
    page = (Path(buildinfo.__file__).parent / "ui" / "static" / "desk.html").read_text(encoding="utf-8")
    assert 'id="build"' in page and "$('build').textContent" in page
