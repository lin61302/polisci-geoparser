# Administrative reference files

## Project bundle status

The paper's workflow references `KB_fresh_start_V3.csv` (or XLSX), `admin_aliases.json`, `admin2_city_map.json`, and a boundary cache/index. These are **user-supplied inputs** in this release. The complete bundle was not present in the manuscript checkout when the package was prepared. The loader implements the documented file schema; compatibility with the full current bundle still needs a run against those actual files.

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

`admin1_matched_name` and `admin2_matched_name`, when present, supply display names; original `Admin1`/`Admin2` names remain available as aliases. `boundary_source` and `boundary_version` annotate the output. Missing codes produce `matched_name_only` records and cannot join a polygon.

If `final_admin2_level_used_best` or `admin2_level_used` is 1, or the district code equals its province code, the row contributes a containing-province mapping rather than a district record. This keeps the output's administrative level consistent with its code.

```bash
geoparse validate-kb --kb data-private/KB_fresh_start_V3.csv
```

This reports coverage and checks for malformed rows and conflicting code assignments. It does not validate the geography against an independent ground truth.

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

That example maps the city to its containing province; it does not identify a Karachi district. Use `relation: "alias"` for alternative names of the same unit. Add `admin1` to disambiguate a district alias by its parent province. Alias targets must exist in the loaded reference. Unsupported `admin2_conditional` production dictionaries produce a clear conversion error; convert them to these explicit records.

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

Only add a city mapping when the geographic relationship is supported by your chosen boundaries. A city spanning several districts requires a broader mapping or an unresolved result.

## Boundary files

Use a GeoJSON `FeatureCollection` with Polygon/MultiPolygon features in WGS84 longitude/latitude. The chosen feature property must match the reference's code **exactly**:

```bash
geoparse parse --kb data-private/KB_fresh_start_V3.csv \
  --input examples/article.txt --boundaries data-private/adm2.geojson \
  --boundary-id GID_2 --plot
```

Typical properties are `shapeID` (geoBoundaries), `GID_1` or `GID_2` (GADM), or a canonical `unit_id` in a combined export. For a mixed-level file, put every canonical code in the same property and include `iso3` and `level`. The package checks `shapeGroup`/`shapeType` or `iso3`/`level` when available. Duplicate codes fail with an explanation; combine separate parts into one MultiPolygon first.

The initial release reads GeoJSON directly. Convert shapefiles or GeoPackage files to WGS84 GeoJSON with your GIS tool, preserving the original codes. A project boundary-cache directory or Parquet index must first be exported to this format. The loader does not invent crosswalks between GADM, geoBoundaries, OCHA, and custom codes.

`final_admin2_gid_mappable` is not silently substituted for `final_admin2_gid_best`. If a visualization crosswalk uses another code, create and document a reference/geometry export with a shared canonical ID. This prevents a plotting repair from silently changing the selected administrative unit.

## Licenses and provenance

The bundled geometry is the simplified Pakistan ADM1 snapshot identified in [provenance.json](../src/polisci_geoparser/data/provenance.json). Its upstream metadata lists **Public Domain** as the boundary license and **geoBoundaries, Wikipedia** as the source. The CSV is derived directly from that geometry's names and shape IDs. The small spelling alias is supplied for demonstration. No geometry has been redrawn.

For other files, retain the provider, release, source URL, and redistribution terms. GADM, OCHA, geoBoundaries, and national sources can have different terms. Keeping the full project bundle as an explicit input lets the software remain reusable while its constituent data are documented separately.
