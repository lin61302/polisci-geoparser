# Administrative reference files

## Project bundle status

The paper's workflow uses `KB_fresh_start_V3.csv` (or XLSX), `admin_aliases.json`, `admin2_city_map.json`, and boundary files. These remain **user-supplied inputs**. On 10 December 2026, the loader was run against the project's 93,216-row CSV covering 229 country codes and both JSON files. The checksums below identify that copy. This establishes file compatibility; reference coverage and software checks are separate from the paper's evaluation sample and accuracy estimates.

| File | SHA-256 |
|---|---|
| `KB_fresh_start_V3.csv` | `75b7c6537168d31a7dd6bbd628c4217d1157cc79be371c5e12309752ed685434` |
| `admin_aliases.json` | `1a31e791e4940c18ae1fe70da27c419d1685d485cafde5e2a5e4fbc2ec2de5ba` |
| `admin2_city_map.json` | `2d360776158f39591de1fefe3311960ca87822840211cbbdf1182fd1551735b8` |

That copy produced 59 filled country labels, six inconsistent province-level rollups, and three alias entries with missing targets. It also produced 26,667 code groups with distinct normalized names or parent codes. This last count is a **review queue**, including spelling/name variants and conflicting geographic assignments; it is not an estimate of incorrect locations. The package retains the original records and excludes a selected unit from accepted output when its own code or province code belongs to such a group. Review the detailed report before using this legacy bundle for analysis.

The public demo uses a separately sourced Pakistan ADM1 example. It is not a substitute for the multi-country project reference file.

## Required columns

Each CSV row describes one administrative ladder. Empty district cells are allowed.

| Column | Meaning |
|---|---|
| `Admin0_ISO3` | Three-letter country code |
| `Admin0` | Country name |
| `Admin1` | Province/state name, or empty for country-only rows |
| `Admin2` | District/county name, or empty for province-only rows |

Province codes are read, in order of preference, from `final_admin1_gid_best`, `manual_gid1`, `gid_admin1`, or `GID_1`. District codes use `final_admin2_gid_best`, `manual_gid2`, `gid_admin2`, or `GID_2`. The first nonempty value wins. CSV codes are read as strings so leading zeros remain intact.

`Admin1` and `Admin2` supply the primary names. The loader uses `admin1_matched_name` or `admin2_matched_name` only when the corresponding primary name is empty: these legacy fields can refer to a different source match. Differences are counted in diagnostics and are not automatically added as aliases. Missing country labels are filled from the most frequent nonempty label for the same ISO3 code; all supplied country labels remain lookup names. `boundary_source`/`boundary_version`, or the level-specific source fields, annotate the output. Missing codes produce `matched_name_only` records and cannot join a polygon.

If `final_admin2_level_used_best` or `admin2_level_used` is 1, or the district code equals its province code, the row contributes a containing-province mapping. When a level-1 district code disagrees with the province code, the loader reports the mismatch and omits that containing-unit alias.

```bash
geoparse validate-kb --kb data-private/KB_fresh_start_V3.csv \
  --aliases data-private/admin_aliases.json \
  --city-map data-private/admin2_city_map.json \
  --diagnostics output/reference-review.json
```

This prints coverage and diagnostic counts, and saves the records requiring review. Case, accent, and punctuation variants of the same hierarchy and code are consolidated. Other different names sharing a code remain visible for review. Geographic validation requires a comparison with the appropriate boundary release and supporting sources.

## Alias formats

The basic project format is supported:

```json
{
  "admin1": {"PAK": {"Baluchistan": "Balochistan"}},
  "admin2": {}
}
```

Contextual aliases and containing-unit mappings use explicit records:

```json
{
  "aliases": [
    {
      "alias": "Karachi",
      "iso3": "PAK",
      "level": 1,
      "canonical": "Sindh",
      "relation": "contained_in"
    }
  ]
}
```

That example maps the city to its containing province. Use `relation: "alias"` for alternative names of the same unit. Add `admin1` to select a district alias by its parent province. Missing alias targets are reported and omitted; `Reference.from_file(..., strict_aliases=True)` makes a missing target an error instead.

The project's conditional alias format is also supported:

```json
{
  "admin2_conditional": {
    "MEX": [
      {"admin1_any": ["quintana roo", "q roo", "q. roo"], "admin2": "cancun", "to": "Benito Juarez"}
    ]
  }
}
```

This alias requires a matching `admin1_hint` on the mention. The offline extractor can find the name but does not infer its province from nearby words, so a conditional-only name remains unresolved without that hint. Provider hints remain recorded in the mention for review.

The city-map file supports the project's structure:

```json
{
  "admin2_city_map": {
    "IND": [
      {"city": "Bhubaneswar", "admin1": "Odisha", "admin2": "Khordha"}
    ]
  }
}
```

Only add a city mapping when the geographic relationship is supported by your chosen boundaries. A city spanning several districts requires a broader mapping or an unresolved result. Legacy entries with the same `admin1` and `admin2` name intentionally map to that province-level unit.

## Boundary files

Use a GeoJSON `FeatureCollection` with Polygon/MultiPolygon features in WGS84 longitude/latitude. The chosen feature property must match the reference's code **exactly**:

```bash
geoparse parse --kb data-private/KB_fresh_start_V3.csv \
  --input examples/article.txt --boundaries data-private/adm2.geojson \
  --boundary-id GID_2 --plot
```

Typical properties are `shapeID` (geoBoundaries), `GID_1` or `GID_2` (GADM), the project's `KB_GID_1`/`KB_GID_2`, or a canonical `unit_id` in a combined export. Pass the property name without a `properties.` prefix. For a mixed-level file, put every canonical code in the same property and include `iso3` and `level`. The package checks `shapeGroup`/`shapeType` or `iso3`/`level` when available. Duplicate codes fail with an explanation; combine separate parts into one MultiPolygon first.

The initial release reads GeoJSON directly. Convert shapefiles or GeoPackage files to WGS84 GeoJSON with your GIS tool, preserving the original codes. A project boundary-cache directory or Parquet index must first be exported to this format. The loader does not invent crosswalks between GADM, geoBoundaries, OCHA, and custom codes.

`final_admin2_gid_mappable` is not silently substituted for `final_admin2_gid_best`. If a visualization crosswalk uses another code, create and document a reference/geometry export with a shared canonical ID. This prevents a plotting repair from silently changing the selected administrative unit.

## Licenses and provenance

The bundled geometry is the simplified Pakistan ADM1 snapshot identified in [provenance.json](../src/polisci_geoparser/data/provenance.json). Its upstream metadata lists **Public Domain** as the boundary license and **geoBoundaries, Wikipedia** as the source. The CSV is derived directly from that geometry's names and shape IDs. The small spelling alias is supplied for demonstration. No geometry has been redrawn.

For other files, retain the provider, release, source URL, and redistribution terms. GADM, OCHA, geoBoundaries, and national sources can have different terms. Keeping the full project bundle as an explicit input lets the software remain reusable while its constituent data are documented separately.
