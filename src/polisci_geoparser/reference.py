"""Load the project's KB ladder format or a compact administrative CSV."""

import csv
import hashlib
import json
import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

from .models import Unit


def normalize(value: str) -> str:
    value = unicodedata.normalize("NFKD", str(value).casefold())
    value = "".join(c for c in value if not unicodedata.combining(c))
    return " ".join(re.findall(r"[^\W_]+", value, re.UNICODE))


def clean(value) -> str:
    value = "" if value is None else str(value).strip()
    return "" if value.casefold() in {"unknown", "nan", "none", "null", "n/a", "-999"} else value


def first(row, *keys):
    return next((clean(row.get(k)) for k in keys if clean(row.get(k))), "")


def fingerprint(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class Reference:
    def __init__(self, units, names, *, provenance=None, diagnostics=None, strict_aliases=False):
        def identity(u):
            return (
                u.iso3,
                u.level,
                u.unit_id,
                normalize(u.admin1),
                normalize(u.admin2),
                u.admin1_id,
            )

        representatives = {}
        for unit in units:
            representatives.setdefault(identity(unit), unit)
        self.units = list(representatives.values())
        self.index = defaultdict(list)
        for name, unit, relation in names:
            unit = representatives[identity(unit)]
            key = normalize(name)
            item = (unit, relation)
            if key and item not in self.index[key]:
                self.index[key].append(item)
        self.countries = {u.iso3 for u in self.units}
        self.country_codes = {normalize(u.admin0): u.iso3 for u in self.units}
        self.country_codes.update({normalize(u.iso3): u.iso3 for u in self.units})
        self.provenance = provenance or {}
        self.diagnostics = diagnostics or {}
        self.strict_aliases = strict_aliases
        self.conditional_aliases = defaultdict(list)
        # Preserve conflicting rows for review, but never use their IDs in accepted output.
        ids = defaultdict(list)
        for u in self.units:
            if not u.unit_id:
                continue
            key = (u.iso3, u.level, u.unit_id)
            ids[key].append(u)
        self.conflicting_codes = {k: v for k, v in ids.items() if len(v) > 1}

    @classmethod
    def from_file(cls, path, *, aliases=None, city_map=None, strict_aliases=False):
        path = Path(path)
        if path.suffix.lower() == ".xlsx":
            try:
                from openpyxl import load_workbook
            except ImportError:
                raise ValueError("For XLSX files, install polisci-geoparser[excel].") from None
            book = load_workbook(path, read_only=True, data_only=True)
            try:
                values = iter(book.active.values)
                header = [str(v).strip() if v is not None else "" for v in next(values, ())]
                rows = [dict(zip(header, row)) for row in values]
            finally:
                book.close()
        else:
            with path.open(encoding="utf-8-sig", newline="") as handle:
                reader = csv.DictReader(handle)
                header = reader.fieldnames or []
                rows = list(reader)
        if not {"Admin0_ISO3", "Admin0", "Admin1", "Admin2"} <= set(header):
            raise ValueError("Reference needs Admin0_ISO3, Admin0, Admin1, and Admin2 columns.")
        units, names = [], []
        country_labels = defaultdict(Counter)
        for row in rows:
            if clean(row.get("Admin0")):
                country_labels[clean(row.get("Admin0_ISO3")).upper()][clean(row["Admin0"])] += 1
        country_names = {iso: counts.most_common(1)[0][0] for iso, counts in country_labels.items()}
        diagnostics = {
            "missing_country_labels_filled": 0,
            "invalid_hierarchies": [],
            "broader_code_mismatches": [],
            "different_matched_labels": 0,
        }

        def add(unit, alternatives=()):
            units.append(unit)
            names.append((unit.name, unit, "named"))
            for name in alternatives:
                if clean(name):
                    names.append((name, unit, "alias"))

        for line, row in enumerate(rows, 2):
            if not any(clean(v) for v in row.values()):
                continue
            iso = clean(row.get("Admin0_ISO3")).upper()
            country = country_names.get(iso, "")
            if not re.fullmatch(r"[A-Z]{3}", iso) or not country:
                raise ValueError(
                    f"Reference row {line} needs a country name and three-letter ISO code."
                )
            if not clean(row.get("Admin0")):
                diagnostics["missing_country_labels_filled"] += 1
            # Keep the reference ladder's names; legacy matched labels may come from an older source.
            a1 = first(row, "Admin1", "admin1_matched_name")
            a2 = first(row, "Admin2", "admin2_matched_name")
            gid1 = first(row, "final_admin1_gid_best", "manual_gid1", "gid_admin1", "GID_1")
            gid2 = first(row, "final_admin2_gid_best", "manual_gid2", "gid_admin2", "GID_2")
            source1 = first(
                row, "boundary_source", "final_admin1_source_full_best", "admin1_source", "source"
            )
            source2 = first(
                row, "boundary_source", "final_admin2_source_full_best", "admin2_source", "source"
            )
            version = first(row, "boundary_version", "version")
            add(Unit(iso, 0, country, iso, country), [row.get("Admin0", "")])
            parent = None
            if a1:
                parent = Unit(iso, 1, a1, gid1, country, a1, "", gid1, source1, version)
                add(parent)
            for level, name in [(1, a1), (2, a2)]:
                alternative = clean(row.get(f"admin{level}_matched_name"))
                if alternative and normalize(alternative) != normalize(name):
                    diagnostics["different_matched_labels"] += 1
            level_used = first(row, "final_admin2_level_used_best", "admin2_level_used")
            broad = bool(re.fullmatch(r"(?:ADM(?:IN)?)?\s*1(?:\.0)?", level_used, re.I))
            if a2 and (broad or (gid2 and gid2 == gid1)):
                if parent:
                    if gid2 and gid1 and gid2 != gid1:
                        diagnostics["broader_code_mismatches"].append(
                            {
                                "row": line,
                                "iso3": iso,
                                "name": a2,
                                "parent_id": gid1,
                                "broader_id": gid2,
                            }
                        )
                    else:
                        names.append((a2, parent, "contained_in"))
            elif a2:
                if not parent:
                    diagnostics["invalid_hierarchies"].append(
                        {"row": line, "name": a2, "reason": "district_without_province"}
                    )
                    continue
                unit = Unit(iso, 2, a2, gid2, country, a1, a2, gid1, source2, version)
                add(unit)
        if not units:
            raise ValueError("The reference file has no administrative records.")
        ref = cls(
            units,
            names,
            provenance={"kb_file": path.name, "kb_sha256": fingerprint(path)},
            diagnostics=diagnostics,
            strict_aliases=strict_aliases,
        )
        if aliases:
            ref.load_aliases(aliases)
        if city_map:
            ref.load_city_map(city_map)
        return ref

    def alias_targets(self, iso, level, canonical, admin1=""):
        candidates = [
            u
            for u, _ in self.index.get(normalize(canonical), [])
            if u.iso3 == iso.upper() and u.level == level
        ]
        if admin1:
            parents = {
                u.admin1
                for u, _ in self.index.get(normalize(admin1), [])
                if u.iso3 == iso.upper() and u.level == 1
            }
            candidates = [
                u
                for u in candidates
                if normalize(u.admin1) == normalize(admin1) or u.admin1 in parents
            ]
        return list(dict.fromkeys(candidates))

    def add_alias(self, alias, iso, level, canonical, relation="alias", admin1="", conditions=()):
        if relation not in {"alias", "contained_in"}:
            raise ValueError("Alias relation must be alias or contained_in.")
        candidates = self.alias_targets(iso, level, canonical, admin1)
        if not candidates:
            if self.strict_aliases:
                raise ValueError(f"Alias target is absent from the reference: {iso}/{canonical}.")
            self.diagnostics.setdefault("unresolved_aliases", []).append(
                {"iso3": iso, "alias": alias, "target": canonical, "level": level, "admin1": admin1}
            )
            return
        for unit in candidates:
            item = (unit, relation)
            if conditions:
                entry = (unit, relation, tuple(normalize(c) for c in conditions))
                if entry not in self.conditional_aliases[normalize(alias)]:
                    self.conditional_aliases[normalize(alias)].append(entry)
                continue
            if item not in self.index[normalize(alias)]:
                self.index[normalize(alias)].append(item)

    def load_aliases(self, path):
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError("Aliases must be a JSON object.")
        for level in (1, 2):
            by_country = raw.get(f"admin{level}", {})
            if not isinstance(by_country, dict):
                raise ValueError("Each alias level must map country codes to name mappings.")
            for iso, mappings in by_country.items():
                if not isinstance(mappings, dict):
                    raise ValueError("Each country alias entry must be a name-to-name object.")
                for alias, canonical in mappings.items():
                    if not isinstance(canonical, str):
                        raise ValueError("Alias targets must be strings.")
                    self.add_alias(alias, iso, level, canonical)
        for row in raw.get("aliases", []):
            self.add_alias(
                row["alias"],
                row["iso3"],
                row["level"],
                row["canonical"],
                row.get("relation", "alias"),
                row.get("admin1", ""),
            )
        for iso, records in raw.get("admin2_conditional", {}).items():
            for row in records:
                conditions = row["admin1_any"]
                if not isinstance(conditions, list) or not conditions:
                    raise ValueError("A conditional alias requires a nonempty admin1_any list.")
                contexts = [
                    context
                    for context in conditions
                    if self.alias_targets(iso, 2, row["to"], context)
                ]
                # Alternate spellings of the context need not all be independent reference entries.
                for context in contexts or conditions[:1]:
                    self.add_alias(row["admin2"], iso, 2, row["to"], "alias", context, conditions)
        self.provenance["aliases_sha256"] = fingerprint(path)

    def load_city_map(self, path):
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        if not isinstance(raw, dict) or not isinstance(raw.get("admin2_city_map"), dict):
            raise ValueError("City map needs an admin2_city_map object.")
        for iso, rows in raw["admin2_city_map"].items():
            for row in rows:
                # Historical Metro Manila/DC entries intentionally collapse to a province-level unit.
                if normalize(row.get("admin1", "")) == normalize(row["admin2"]):
                    self.add_alias(row["city"], iso, 1, row["admin1"], "contained_in")
                    continue
                self.add_alias(
                    row["city"], iso, 2, row["admin2"], "contained_in", row.get("admin1", "")
                )
        self.provenance["city_map_sha256"] = fingerprint(path)

    def describe(self):
        return {
            "countries": sorted(self.countries),
            "units": len(self.units),
            "names": len(self.index),
            "units_without_codes": sum(not u.unit_id for u in self.units),
            "conflicting_codes": len(self.conflicting_codes),
            "diagnostics": {
                k: len(v) if isinstance(v, list) else v for k, v in self.diagnostics.items()
            },
            **self.provenance,
        }

    def diagnostic_report(self):
        return {
            **self.describe(),
            "details": self.diagnostics,
            "code_conflicts": [
                {
                    "iso3": k[0],
                    "level": k[1],
                    "unit_id": k[2],
                    "records": [u.to_dict() for u in values],
                }
                for k, values in self.conflicting_codes.items()
            ],
        }
