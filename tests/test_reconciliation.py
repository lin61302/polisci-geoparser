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
    ref.strict_aliases = True
    with pytest.raises(ValueError, match="absent"):
        ref.load_aliases(p)


def test_unresolved_alias_reported_without_creating_location(ref, tmp_path):
    path = tmp_path / "aliases.json"
    path.write_text('{"admin1":{"PAK":{"Sind":"Not in reference"}}}')
    ref.load_aliases(path)
    assert ref.describe()["diagnostics"]["unresolved_aliases"] == 1
    assert match(ref, "Sind")["unit"] is None


def test_conditional_alias_requires_parent_context(ref, tmp_path):
    path = tmp_path / "aliases.json"
    path.write_text(
        json.dumps(
            {
                "admin2_conditional": {
                    "PAK": [
                        {"admin1_any": ["Sindh", "Sind"], "admin2": "Harbour", "to": "East Karachi"}
                    ]
                }
            }
        )
    )
    ref.load_aliases(path)
    assert ref.describe()["diagnostics"].get("unresolved_aliases", 0) == 0
    assert Geoparser(ref).parse("Harbour")["mentions"][0]["status"] == "unresolved"
    for hint in ("Sindh", "Sind"):
        result = Geoparser(ref).reconcile("Harbour", [Mention("Harbour", admin1_hint=hint)])
        assert result["units"][0]["name"] == "East Karachi"
    result = Geoparser(ref).reconcile("Harbour", [Mention("Harbour", admin1_hint="Punjab")])
    assert result["units"] == []


def test_parent_hint_resolves_through_explicit_alias(ref):
    ref.add_alias("Sind", "PAK", 1, "Sindh")
    result = Geoparser(ref).reconcile("East Karachi", [Mention("East Karachi", admin1_hint="Sind")])
    assert result["units"][0]["name"] == "East Karachi"


def test_city_map_can_intentionally_retain_province(ref, tmp_path):
    path = tmp_path / "cities.json"
    path.write_text(
        json.dumps(
            {
                "admin2_city_map": {
                    "PAK": [{"city": "Harbour", "admin1": "Sindh", "admin2": "Sindh"}]
                }
            }
        )
    )
    ref.load_city_map(path)
    result = match(ref, "Harbour")
    assert result["unit"]["level"] == 1
    assert result["relation"] == "contained_in"


def test_legacy_matched_label_does_not_overwrite_primary_name(kb_path):
    kb_path.write_text(
        "Admin0_ISO3,Admin0,Admin1,Admin2,gid_admin1,admin1_matched_name\n"
        "PAK,Pakistan,Sindh,,PAK.1,Punjab\n"
    )
    ref = Reference.from_file(kb_path)
    assert match(ref, "Sindh")["unit"]["name"] == "Sindh"
    assert match(ref, "Punjab")["unit"] is None
    assert ref.describe()["diagnostics"]["different_matched_labels"] == 1


def test_missing_country_label_filled_by_matching_iso(kb_path):
    kb_path.write_text(
        "Admin0_ISO3,Admin0,Admin1,Admin2,gid_admin1\n"
        "PAK,,Sindh,,PAK.1\nPAK,Pakistan,Punjab,,PAK.2\n"
    )
    ref = Reference.from_file(kb_path)
    assert match(ref, "Sindh")["unit"]["admin0"] == "Pakistan"
    assert ref.describe()["diagnostics"]["missing_country_labels_filled"] == 1


def test_conflicting_codes_and_their_children_require_review(kb_path):
    kb_path.write_text(
        "Admin0_ISO3,Admin0,Admin1,Admin2,gid_admin1,gid_admin2\n"
        "PAK,Pakistan,Sindh,East Karachi,PAK.1,PAK.1.1\n"
        "PAK,Pakistan,Punjab,Lahore,PAK.1,PAK.1.2\n"
    )
    ref = Reference.from_file(kb_path)
    result = Geoparser(ref).parse("Sindh and Lahore")
    assert result["units"] == []
    assert result["summary"]["review_mentions"] == 2
    assert {m["status"] for m in result["mentions"]} == {"reference_conflict"}
    assert ref.describe()["conflicting_codes"] == 1
    assert len(ref.diagnostic_report()["code_conflicts"][0]["records"]) == 2


def test_shared_district_code_with_different_parents_requires_review(kb_path):
    kb_path.write_text(
        "Admin0_ISO3,Admin0,Admin1,Admin2,gid_admin1,gid_admin2\n"
        "PAK,Pakistan,Sindh,Shared,PAK.1,PAK.X\n"
        "PAK,Pakistan,Sindh,Shared,PAK.2,PAK.X\n"
    )
    ref = Reference.from_file(kb_path)
    assert ref.describe()["conflicting_codes"] == 1
    assert match(ref, "Shared")["status"] == "unresolved"


def test_case_and_accent_variants_do_not_create_code_conflicts(kb_path):
    kb_path.write_text(
        "Admin0_ISO3,Admin0,Admin1,Admin2,gid_admin1\n"
        "PAK,Pakistan,Sindh,,PAK.1\nPAK,Pakistan,SÍNDH,,PAK.1\n"
    )
    ref = Reference.from_file(kb_path)
    assert ref.describe()["conflicting_codes"] == 0
    assert match(ref, "Sindh")["status"] == "matched"


def test_inconsistent_broader_code_not_used_as_city_mapping(kb_path):
    kb_path.write_text(
        "Admin0_ISO3,Admin0,Admin1,Admin2,gid_admin1,gid_admin2,admin2_level_used\n"
        "PAK,Pakistan,Sindh,Harbour,PAK.1,PAK.2,1\n"
    )
    ref = Reference.from_file(kb_path)
    assert match(ref, "Harbour")["unit"] is None
    assert ref.describe()["diagnostics"]["broader_code_mismatches"] == 1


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
