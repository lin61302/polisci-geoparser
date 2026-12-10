import csv

import pytest

from polisci_geoparser import Reference


@pytest.fixture
def kb_path(tmp_path):
    path = tmp_path / "reference.csv"
    rows = [
        ["PAK", "Pakistan", "Sindh", "East Karachi", "PAK.1", "PAK.1.1"],
        ["PAK", "Pakistan", "Sindh", "West Karachi", "PAK.1", "PAK.1.2"],
        ["PAK", "Pakistan", "Punjab", "Lahore", "PAK.2", "PAK.2.1"],
        ["IND", "India", "Punjab", "Ludhiana", "IND.1", "IND.1.1"],
        ["PAK", "Pakistan", "Sindh", "Shared", "PAK.1", "PAK.1.3"],
        ["PAK", "Pakistan", "Sindh", "Shared", "PAK.1", "PAK.1.4"],
    ]
    with path.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Admin0_ISO3", "Admin0", "Admin1", "Admin2", "gid_admin1", "gid_admin2"])
        w.writerows(rows)
    return path


@pytest.fixture
def ref(kb_path):
    return Reference.from_file(kb_path)
