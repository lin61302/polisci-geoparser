import json

import pytest

from polisci_geoparser import Geoparser
from polisci_geoparser.boundaries import join_boundaries, polygon_rings
from polisci_geoparser.cli import main


def test_demo_end_to_end_no_credentials(tmp_path, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    assert main(["demo", "--out", str(tmp_path)]) == 0
    result = json.loads((tmp_path / "results.json").read_text())
    assert result["summary"]["accepted_units"] == 4
    assert result["boundaries"]["matched"] == 3
    assert result["extraction"][0]["backend"] == "offline"
    assert (tmp_path / "mentions.csv").exists()
    assert len(json.loads((tmp_path / "boundaries.geojson").read_text())["features"]) == 3


def test_missing_key_fails_before_network(kb_path, tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    assert (
        main(
            [
                "parse",
                "--kb",
                str(kb_path),
                "--text",
                "Sindh",
                "--backend",
                "gemini",
                "--gemini-model",
                "test",
                "--no-prompt",
                "--out",
                str(tmp_path / "out"),
            ]
        )
        == 2
    )
    assert "No request was sent" in capsys.readouterr().err
    assert not (tmp_path / "out").exists()


def test_interactive_blank_key_selects_offline(kb_path, tmp_path, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr("polisci_geoparser.cli.interactive", lambda args: True)
    monkeypatch.setattr("polisci_geoparser.cli.getpass.getpass", lambda prompt: "")
    assert (
        main(
            [
                "parse",
                "--kb",
                str(kb_path),
                "--text",
                "Sindh",
                "--backend",
                "gemini",
                "--out",
                str(tmp_path),
            ]
        )
        == 0
    )
    assert (
        json.loads((tmp_path / "results.json").read_text())["extraction"][0]["backend"] == "offline"
    )


def test_config_paths_relative_to_config(kb_path, tmp_path):
    cfg = tmp_path / "config.json"
    cfg.write_text(json.dumps({"kb": kb_path.name, "backend": "offline"}))
    assert main(["validate-kb", "--config", str(cfg)]) == 0


def test_reference_review_report_written(kb_path, tmp_path, capsys):
    report = tmp_path / "review" / "reference.json"
    assert main(["validate-kb", "--kb", str(kb_path), "--diagnostics", str(report)]) == 0
    summary = json.loads(capsys.readouterr().out)
    saved = json.loads(report.read_text())
    assert saved["kb_sha256"] == summary["kb_sha256"]
    assert saved["code_conflicts"] == []
    assert "unresolved_aliases" not in saved["details"]


def test_plot_requires_boundaries(kb_path, tmp_path):
    assert (
        main(
            [
                "parse",
                "--kb",
                str(kb_path),
                "--text",
                "Sindh",
                "--plot",
                "--out",
                str(tmp_path / "out"),
            ]
        )
        == 2
    )
    assert not (tmp_path / "out").exists()


def test_boundary_id_join_and_mismatch(ref, tmp_path):
    geometry = {"type": "Polygon", "coordinates": [[[0, 0], [1, 0], [1, 1], [0, 0]]]}
    feature = {
        "type": "Feature",
        "properties": {"code": "PAK.1", "iso3": "PAK", "level": 1},
        "geometry": geometry,
    }
    p = tmp_path / "boundaries.geojson"
    p.write_text(json.dumps({"type": "FeatureCollection", "features": [feature]}))
    result = Geoparser(ref).parse("Sindh")
    assert len(join_boundaries(result, p, id_property="code")["features"]) == 1
    feature["properties"]["level"] = 2
    p.write_text(json.dumps({"type": "FeatureCollection", "features": [feature]}))
    with pytest.raises(ValueError, match="conflicts"):
        join_boundaries(result, p, id_property="code")


def test_wrong_coordinate_system_rejected():
    with pytest.raises(ValueError, match="WGS84"):
        list(
            polygon_rings(
                {"type": "Polygon", "coordinates": [[[500000, 0], [1, 0], [1, 1], [500000, 0]]]}
            )
        )
