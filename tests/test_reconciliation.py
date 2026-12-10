import csv
import json

import pytest

from polisci_geoparser import Geoparser, Mention, Reference
from polisci_geoparser.extractors import Extraction, OfflineExtractor


def match(ref, text, **options):
    return Geoparser(ref, **options).reconcile(text, [Mention(text)])["mentions"][0]


def test_exact_codes_and_context(ref):
    result = match(ref, "Lahore")
    assert result["unit"]["unit_id"] == "PAK.2.1"
    assert result["unit"]["admin1_id"] == "PAK.2"
    assert result["evidence_verified"]
    assert result["mention"]["start"] == 0
    assert result["mention"]["end"] == 6


def test_excel_matches_csv(kb_path, tmp_path):
    from openpyxl import Workbook

    book = Workbook()
    with kb_path.open() as handle:
        for row in csv.reader(handle):
            book.active.append(row)
    path = tmp_path / "reference.xlsx"
    book.save(path)
    assert Reference.from_file(path).units == Reference.from_file(kb_path).units


def test_city_mapping_marks_containment(ref, tmp_path):
    path = tmp_path / "cities.json"
    path.write_text(
        json.dumps(
            {
                "admin2_city_map": {
                    "PAK": [
                        {"city": "Example settlement", "admin1": "Sindh", "admin2": "East Karachi"}
                    ]
                }
            }
        )
    )
    ref.load_city_map(path)
    result = match(ref, "Example settlement")
    assert result["unit"]["unit_id"] == "PAK.1.1"
    assert result["relation"] == "contained_in"


def test_bad_offset_is_not_repaired_silently(ref):
    result = Geoparser(ref).reconcile("Floods in Sindh", [Mention("Sindh", 0, 5)])
    assert result["mentions"][0]["status"] == "unsupported"


def test_persistently_unmapped_mentions_are_returned(ref):
    result = Geoparser(ref).reconcile("Unknownville was affected.", [Mention("Unknownville")])
    assert result["mentions"][0]["status"] == "unresolved"
    assert result["summary"]["review_mentions"] == 1


def test_country_ambiguity_and_explicit_constraint(ref):
    assert match(ref, "Punjab")["status"] == "unresolved"
    assert match(ref, "Punjab", country="IND")["unit"]["unit_id"] == "IND.1"


def test_no_city_to_district_promotion(ref):
    assert match(ref, "Karachi", country="PAK", fuzzy=True)["unit"] is None
    assert match(ref, "South Karachi", country="PAK", fuzzy=True)["unit"] is None


def test_broader_parent_from_ambiguous_districts(ref):
    result = match(ref, "Shared", country="PAK")
    assert result["status"] == "broader"
    assert result["unit"]["level"] == 1
    assert len(result["candidates"]) == 2


def test_country_scoped_alias_and_containing_unit(ref, tmp_path):
    path = tmp_path / "aliases.json"
    path.write_text(
        json.dumps(
            {
                "aliases": [
                    {
                        "alias": "Karachi",
                        "iso3": "PAK",
                        "level": 1,
                        "canonical": "Sindh",
                        "relation": "contained_in",
                    }
                ]
            }
        )
    )
    ref.load_aliases(path)
    result = match(ref, "Karachi")
    assert result["unit"]["level"] == 1
    assert result["relation"] == "contained_in"
    assert "aliases_sha256" in ref.provenance


def test_unsupported_model_addition_is_not_accepted(ref):
    result = Geoparser(ref).reconcile(
        "Karachi was flooded.", [Mention("East Karachi", source="gemini")]
    )
    assert result["mentions"][0]["status"] == "unsupported"
    assert result["units"] == []


def test_repeated_manual_mention_needs_offsets(ref):
    text = "Sindh, then Sindh again."
    result = Geoparser(ref).reconcile(text, [Mention("Sindh")])
    assert result["mentions"][0]["status"] == "unsupported"
    assert len(Geoparser(ref).parse(text)["mentions"]) == 2


def test_unicode_whole_names_and_offsets(ref):
    text = "🌊 Lahóre and Sindhi people in Sindh."
    result = OfflineExtractor(ref).extract(text)
    assert [m.text for m in result.mentions] == ["Lahóre", "Sindh"]
    assert all(text[m.start : m.end] == m.text for m in result.mentions)
    assert Geoparser(ref).parse(text)["units"][0]["name"] == "Lahore"


def test_labels_and_opt_in_fuzzy(ref):
    assert match(ref, "District of Lahore")["unit"]["level"] == 2
    assert match(ref, "Lahoree", country="PAK")["unit"] is None
    assert match(ref, "Lahoree", country="PAK", fuzzy=True)["unit"]["name"] == "Lahore"
    assert match(ref, "Lahoree", fuzzy=True)["unit"] is None


def test_conflicting_extractors_remain_visible(ref):
    class Engine:
        def __init__(self, source, iso):
            self.source, self.iso = source, iso

        def extract(self, text):
            return Extraction([Mention("Punjab", 0, 6, self.source, self.iso)])

    result = Geoparser(ref, extractors=[Engine("cliff", "PAK"), Engine("gemini", "IND")]).parse(
        "Punjab"
    )
    assert result["units"] == []
    assert {m["status"] for m in result["mentions"]} == {"conflict"}


def test_provider_country_conflict_is_not_overridden(ref):
    result = Geoparser(ref, country="PAK").reconcile(
        "Punjab", [Mention("Punjab", country_iso3="IND")]
    )
    assert result["units"] == []


def test_duplicate_parent_district_id_rolls_up(kb_path):
    rows = list(csv.DictReader(kb_path.open()))
    rows[0]["gid_admin2"] = rows[0]["gid_admin1"]
    with kb_path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    result = match(Reference.from_file(kb_path), "East Karachi")
    assert result["unit"]["level"] == 1
    assert result["relation"] == "contained_in"


def test_invalid_reference_fails_with_row(kb_path):
    kb_path.write_text("Admin0_ISO3,Admin0,Admin1,Admin2\nPK,Pakistan,Sindh,\n")
    with pytest.raises(ValueError, match="row 2"):
        Reference.from_file(kb_path)


def test_unknown_alias_target_fails(ref, tmp_path):
    p = tmp_path / "aliases.json"
    p.write_text('{"admin1":{"PAK":{"Sind":"Not in reference"}}}')
    with pytest.raises(ValueError, match="absent"):
        ref.load_aliases(p)


def test_missing_code_is_explicit(kb_path):
    kb_path.write_text("Admin0_ISO3,Admin0,Admin1,Admin2\nPAK,Pakistan,Sindh,\n")
    result = match(Reference.from_file(kb_path), "Sindh")
    assert result["status"] == "matched_name_only"
    assert result["unit"]["unit_id"] == ""


@pytest.mark.parametrize(
    "kwargs",
    [
        {"start": -1, "end": 3},
        {"start": True, "end": 3},
        {"start": 0},
        {"level": 3},
        {"start": 5, "end": 3},
    ],
)
def test_bad_mentions_rejected(kwargs):
    with pytest.raises(ValueError):
        Mention("Sindh", **kwargs)
