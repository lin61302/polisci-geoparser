"""Conservative name matching with an inspectable decision trail."""

import re
from dataclasses import replace
from difflib import SequenceMatcher

from .models import Match
from .reference import normalize

GENERIC = {
    "north",
    "south",
    "east",
    "west",
    "northern",
    "southern",
    "eastern",
    "western",
    "province",
    "district",
    "state",
    "country",
    "region",
    "county",
    "world",
    "global",
    "international",
    "pacific",
    "atlantic",
    "ocean",
    "nationwide",
}
LABEL = r"(?:province|district|county|state|region|governorate)"


def directions(name):
    tokens = set(normalize(name).split())
    out = set()
    for direction in ("north", "south", "east", "west"):
        if any(
            direction in t
            for t in tokens
            if t
            in {
                "north",
                "south",
                "east",
                "west",
                "northern",
                "southern",
                "eastern",
                "western",
                "northeast",
                "northwest",
                "southeast",
                "southwest",
            }
        ):
            out.add(direction)
    return out


def reconcile(mention, reference, *, text, country=None, fuzzy=False):
    trace = []
    result = Match(mention, "unresolved", trace=trace)
    if mention.start is None:
        # Resolve a missing offset only when there is a unique literal occurrence.
        occurrences = list(re.finditer(r"(?<!\w)" + re.escape(mention.text) + r"(?!\w)", text))
        supported = len(occurrences) == 1
        if supported:
            mention = replace(mention, start=occurrences[0].start(), end=occurrences[0].end())
            result.mention = mention
    else:
        supported = text[mention.start : mention.end] == mention.text
    if not supported:
        result.status = "unsupported"
        trace.append("Mention is not supported by a unique literal span or the supplied offsets.")
        return result
    result.evidence_verified = True
    trace.append("Literal mention verified in the input text.")
    query = normalize(mention.text)
    if not query or all(t in GENERIC for t in query.split()):
        trace.append("Generic or directional phrase retained for review.")
        return result
    iso = (country or mention.country_iso3 or "").upper()
    if country and mention.country_iso3 and country.upper() != mention.country_iso3.upper():
        trace.append("User country constraint conflicts with the extractor's country hint.")
        return result
    if iso and iso not in reference.countries:
        trace.append("Country is outside the supplied reference file.")
        return result
    if iso:
        trace.append(f"Country constraint: {iso}.")

    hint = normalize(mention.admin1_hint)
    hint_parents = {
        (u.iso3, normalize(u.admin1)) for u, _ in reference.index.get(hint, []) if u.level == 1
    }

    def select(items):
        items = [
            (u, r)
            for u, r in items
            if (not iso or u.iso3 == iso)
            and (mention.level is None or u.level == mention.level or r == "contained_in")
        ]
        if mention.admin1_hint:
            items = [
                (u, r)
                for u, r in items
                if u.level == 0
                or normalize(u.admin1) == hint
                or (u.iso3, normalize(u.admin1)) in hint_parents
            ]
        return list(dict.fromkeys(items))

    def lookup(name):
        items = list(reference.index.get(name, []))
        for unit, relation, contexts in reference.conditional_aliases.get(name, []):
            if hint and (
                hint in contexts
                or (unit.iso3, normalize(unit.admin1)) in hint_parents
                or hint == normalize(unit.admin1)
            ):
                items.append((unit, relation))
                hint_parents.add((unit.iso3, normalize(unit.admin1)))
        return select(items)

    matches = lookup(query)
    if matches:
        trace.append("Matched a normalized name or an explicit reference alias.")
    if not matches:
        core = re.sub(rf"^{LABEL}\s+(?:of\s+)?|\s+{LABEL}$", "", query).strip()
        if core and core != query:
            matches = lookup(core)
            if matches:
                trace.append("Removed a province/district label before matching.")
    if not matches and fuzzy and iso and len(query) >= 6:
        scored = []
        for name, items in reference.index.items():
            if directions(query) != directions(name):
                continue
            eligible = select(items)
            if not eligible:
                continue
            score = SequenceMatcher(None, query, name).ratio()
            if score >= 0.90:
                scored.append((score, name, eligible))
        scored.sort(key=lambda x: (-x[0], x[1]))
        if scored and (len(scored) == 1 or scored[0][0] - scored[1][0] >= 0.05):
            matches = scored[0][2]
            trace.append(
                f"Optional spelling match: {scored[0][1]} (similarity {scored[0][0]:.3f}; not a probability)."
            )
    unique = list(dict.fromkeys(u for u, _ in matches))
    if len(unique) == 1:
        result.unit = unique[0]
        result.relation = (
            "contained_in"
            if any(r == "contained_in" for _, r in matches)
            else ("named" if query == normalize(result.unit.name) else "alias")
        )
        result.status = "matched" if result.unit.unit_id else "matched_name_only"
        if result.relation == "contained_in":
            trace.append(
                "Reference mapping supplies a containing unit; it is not a separately named place."
            )
    elif len(unique) > 1:
        result.candidates = unique
        # Shared containing province is supported; district choice remains unresolved.
        parents = {(u.iso3, u.admin1, u.admin1_id) for u in unique if u.level == 2}
        if all(u.level == 2 for u in unique) and len(parents) == 1:
            iso_p, name_p, id_p = next(iter(parents))
            parent = [
                u
                for u in reference.units
                if u.level == 1 and u.iso3 == iso_p and u.name == name_p and u.unit_id == id_p
            ]
            if len(parent) == 1:
                result.unit = parent[0]
                result.status = "broader"
                result.relation = "contained_in"
                trace.append("Several districts share this name; retained their common province.")
        if result.unit is None:
            trace.append("Multiple administrative units remain possible; no unit selected.")
    else:
        trace.append("No supported administrative match in the supplied reference.")
    if result.unit:
        unit = result.unit
        own_key = (unit.iso3, unit.level, unit.unit_id)
        parent_key = (unit.iso3, 1, unit.admin1_id)
        conflicts = reference.conflicting_codes.get(own_key, [])
        parent_conflicts = (
            reference.conflicting_codes.get(parent_key, []) if unit.level == 2 else []
        )
        if conflicts or parent_conflicts:
            result.status = "reference_conflict"
            result.candidates = list(
                dict.fromkeys(result.candidates + conflicts + parent_conflicts)
            )
            trace.append(
                "The selected code or its province code has conflicting reference records; "
                "excluded from accepted units pending reference review."
            )
    return result
