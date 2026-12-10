# Reviewer walkthrough

## 1. Run without an account

After installation, run `geoparse demo --plot`. Expect four accepted administrative units: Pakistan, Sindh, Punjab, and Balochistan. The boundary file contains provinces only, so three polygons are written and Pakistan is listed as missing geometry. Inspect the `mentions` array in `results.json` for the original wording and matching trace.

This example is self-contained after installation. It does not require CLIFF, a Gemini key, or the project's database.

## 2. Inspect the matching rules

Read [reconcile.py](../src/polisci_geoparser/reconcile.py) alongside [method.md](method.md). Tests in `test_reconciliation.py` cover:

- Punjab in more than one country: unresolved until country evidence selects a unit.
- Karachi: no automatic promotion to East Karachi or West Karachi.
- District ambiguity within one province: retain the common province and candidates.
- A place proposed by a model but absent from the text: mark unsupported.
- An explicit containing-unit mapping: retain its different relation to the original mention.
- Different provider assignments for the same span: retain the conflict for review.
- Conflicting reference code assignments: retain the records and exclude affected units from accepted results.
- Conditional aliases: require the specified province hint; retain an unresolved name otherwise.

These small test references are constructed cases for software behavior, not empirical observations or benchmark scores.

## 3. Supply the project reference bundle

Use `geoparse validate-kb --kb YOUR_FILE --diagnostics reference-review.json` first, adding `--aliases` and `--city-map` for those files. Then run a short text with `--backend offline`. Inspect the selected codes before adding the boundary file. The [reference guide](reference-data.md) records the full-bundle compatibility check, checksums, and remaining data-review work.

## 4. Add an extractor

Run CLIFF on your own service or choose Gemini with your own key and explicit model ID. Keep the same text, reference files, and country constraint when comparing extraction modes. `--backend hybrid` retains both sets of proposals. The saved extraction metadata and file checksums identify each run.

## 5. Engineering checks

```bash
python -m pip install -e '.[dev,cliff,excel,plot]'
python -m pytest
python -m build
```

The tests use recorded response shapes and a local HTTP server; they do not call the paid Gemini API or a live CLIFF instance. This checks request construction, response handling, source-span checks, and reconciliation behavior. Live-service integration depends on the operator's CLIFF deployment, Gemini access, and chosen model.

## Reference for the manuscript

The software companion is at `https://github.com/lin61302/polisci-geoparser`. Cite version 0.1.0 and the commit used. The manuscript's replication archive should separately freeze the complete data bundle, original extraction outputs, validation labels, and scripts used for its reported estimates.
