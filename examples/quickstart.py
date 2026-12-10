"""Run with: python examples/quickstart.py. No credentials or network needed."""

from importlib.resources import files

from polisci_geoparser import Geoparser, Reference

data = files("polisci_geoparser") / "data"
reference = Reference.from_file(data / "example_kb.csv", aliases=data / "example_aliases.json")
result = Geoparser(reference).parse((data / "example.txt").read_text(encoding="utf-8"))
for unit in result["units"]:
    print(unit["iso3"], unit["level"], unit["name"], unit["unit_id"])
