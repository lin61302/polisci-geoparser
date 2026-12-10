"""Load the project's KB ladder format or a compact administrative CSV."""

import csv
import hashlib
import json
import re
import unicodedata
from collections import defaultdict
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
    def __init__(self, units, names, *, provenance=None):
        self.units = list(dict.fromkeys(units))
        self.index = defaultdict(list)
        for name, unit, relation in names:
            key = normalize(name)
            item = (unit, relation)
            if key and item not in self.index[key]:
                self.index[key].append(item)
        self.countries = {u.iso3 for u in self.units}
        self.country_codes = {normalize(u.admin0): u.iso3 for u in self.units}
        self.country_codes.update({normalize(u.iso3): u.iso3 for u in self.units})
        self.provenance = provenance or {}
        # Identical IDs must never silently identify different places.
        ids = {}
        for u in self.units:
            if not u.unit_id:
                continue
            key = (u.iso3, u.level, u.unit_id)
            if key in ids and ids[key] != u:
                raise ValueError(f"Conflicting reference records for {key}.")
            ids[key] = u

    @classmethod
    def from_file(cls, path, *, aliases=None, city_map=None):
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
            country = clean(row.get("Admin0"))
            if not re.fullmatch(r"[A-Z]{3}", iso) or not country:
                raise ValueError(
                    f"Reference row {line} needs a country name and three-letter ISO code."
                )
            a1 = first(row, "admin1_matched_name", "Admin1")
            a2 = first(row, "admin2_matched_name", "Admin2")
            gid1 = first(row, "final_admin1_gid_best", "manual_gid1", "gid_admin1", "GID_1")
            gid2 = first(row, "final_admin2_gid_best", "manual_gid2", "gid_admin2", "GID_2")
            source = first(row, "boundary_source", "source")
            version = first(row, "boundary_version", "version")
            add(Unit(iso, 0, country, iso, country))
            parent = None
            if a1:
                parent = Unit(iso, 1, a1, gid1, country, a1, "", gid1, source, version)
                add(parent, [row.get("Admin1", "")])
            level_used = first(row, "final_admin2_level_used_best", "admin2_level_used")
            broad = bool(re.fullmatch(r"(?:ADM(?:IN)?)?\s*1(?:\.0)?", level_used, re.I))
            if a2 and (broad or (gid2 and gid2 == gid1)):
                if parent:
                    names.append((a2, parent, "contained_in"))
            elif a2:
                if not parent:
                    raise ValueError(f"Reference row {line} has a district without a province.")
                unit = Unit(iso, 2, a2, gid2, country, a1, a2, gid1, source, version)
                add(unit, [row.get("Admin2", "")])
        if not units:
            raise ValueError("The reference file has no administrative records.")
        ref = cls(units, names, provenance={"kb_file": path.name, "kb_sha256": fingerprint(path)})
        if aliases:
            ref.load_aliases(aliases)
        if city_map:
            ref.load_city_map(city_map)
        return ref

    def add_alias(self, alias, iso, level, canonical, relation="alias", admin1=""):
        if relation not in {"alias", "contained_in"}:
            raise ValueError("Alias relation must be alias or contained_in.")
        candidates = [
            u
            for u in self.units
            if u.iso3 == iso.upper()
            and u.level == level
            and normalize(u.name) == normalize(canonical)
            and (not admin1 or normalize(u.admin1) == normalize(admin1))
        ]
        if not candidates:
            raise ValueError(f"Alias target is absent from the reference: {iso}/{canonical}.")
        for unit in candidates:
            item = (unit, relation)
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
        if raw.get("admin2_conditional"):
            raise ValueError(
                "Convert admin2_conditional entries to aliases records with admin1 context; see docs/reference-data.md."
            )
        self.provenance["aliases_sha256"] = fingerprint(path)

    def load_city_map(self, path):
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        if not isinstance(raw, dict) or not isinstance(raw.get("admin2_city_map"), dict):
            raise ValueError("City map needs an admin2_city_map object.")
        for iso, rows in raw["admin2_city_map"].items():
            for row in rows:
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
            **self.provenance,
        }
