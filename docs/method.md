# Method and relationship to the manuscript

The package separates **finding names** from **matching administrative units**. CLIFF, Gemini, and a local dictionary can supply the names. A common reference file supplies administrative names, hierarchy, and codes.

## Matching decisions

1. Verify the exact source wording against the English input. A missing source span remains unsupported.
2. Normalize case, accents, punctuation, and whitespace for name lookup; retain the original text and offsets.
3. Apply an explicit country constraint or the extractor's country hint. Conflicting constraints remain unresolved.
4. Try reference names and country-scoped aliases. Administrative labels such as "district of" may be removed for lookup.
5. If enabled, try spelling similarity within the country. The similarity must be at least 0.90 and exceed the next eligible name by 0.05. Directional modifiers must agree. Similarity is a string score, not an accuracy probability.
6. Select a unique reference unit. If several candidate districts share a province, retain that province and the district candidates for review. Otherwise retain an unresolved record.
7. Keep explicit city-to-containing-unit mappings labeled `contained_in`; a containing province or district is not counted as another independent mention.
8. Check the selected code and its province code for distinct reference records sharing the same code. Keep these as `reference_conflict` for review and exclude them from accepted units. Then compare decisions across extractors for the same source span; retain their conflicting assignments in the same way.
9. Join accepted codes to GeoJSON by exact ID. Available country and administrative-level metadata must also agree. Missing polygons are reported separately.

The result contains both per-extractor mention records and deduplicated accepted administrative units. Counts in `mentions.csv` are not event counts. An accepted location is a geographic match supported by the supplied reference, not a classification of its relationship to an event.

## Relationship to the existing implementation

The design follows the project's April 2026 reconciliation notes and `reconcile_locations.remote.py`: country constraints, alternative names, administrative hierarchy, containing-unit retention, explicit codes, and a record of matching decisions. The public package is a portable implementation of those concepts with no MongoDB dependency, production scheduler, hardcoded workstation paths, or embedded credentials.

The following choices are explicit in this initial release:

| Component | Public package behavior |
|---|---|
| Input | Complete user-supplied English text; no automatic translation or truncation |
| Original reference schema | CSV and optional XLSX loader for administrative ladders and ID columns |
| Extraction | Offline dictionary, CLIFF HTTP service, Gemini generateContent, or both services |
| Aliases | Country-scoped admin1/admin2 maps, conditional aliases requiring province hints, city-to-containing-unit maps |
| Reference review | Missing-label recovery, unresolved-alias reports, and conflicting-code quarantine |
| Broad places | Reference containing-unit mappings, or common-province retention for district ambiguity |
| Textual support | Exact mention spans checked for every proposed name |
| Fuzzy matching | Opt-in conservative string comparison; no rare-token fallback |
| Country-specific production patches | Supply reviewed aliases/reference rows; the private patch history is not silently imported |
| Event role | Not classified by this release |
| Historical validation | Not rerun; the package's engineering tests are separate from the paper's empirical evaluation |

The public package therefore should not be presented as an output-identical reproduction of the historical server run. A parity study needs the complete frozen reference bundle, original extraction outputs, and expected reconciliation records. Its future results should identify which differences arise from corrected support checks, changed reference data, or matching rules.

## Recorded provenance

Every result records the package and output-schema versions, input-text SHA-256, reference-file SHA-256, alias/city-map checksums, enabled matching settings, extractor metadata, and each decision trace. Boundary output also records the exact geometry-file checksum and join property. Save the input and reference files alongside these records in your own controlled replication archive.

The current Gemini prompt and JSON schema are versioned in `extractors.py`. The service response's model version and token usage are retained. The API key, raw provider error body, and full input article are not written to results.
