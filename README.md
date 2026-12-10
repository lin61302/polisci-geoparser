# POLISCI Geoparser

Turn English text into inspectable province and district records. The package combines optional **CLIFF** and **Gemini** extraction with administrative reference files, records how each name was matched, and joins accepted place codes to boundary polygons.

This is the software companion to *From Place Names to Administrative Units: Geoparsing News for Subnational Political Research* (Zung-Ru Lin, Zafeer Lambe, and Erik Wibbels). Version **0.1.0** establishes the reusable package, reconciliation rules, service adapters, and reviewer examples.

## Try it without credentials

Python 3.10 or newer:

```bash
git clone https://github.com/lin61302/polisci-geoparser.git
cd polisci-geoparser
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
python -m pip install -e '.[plot]'
geoparse demo --plot
```

The example processes:

> Flooding affected Sindh and Punjab in Pakistan. Officials in Balochistan coordinated relief.

It identifies Pakistan and the three named provinces, joins the provinces to real geoBoundaries polygons, and writes:

| File | What it contains |
|---|---|
| `demo-output/results.json` | Mentions, decisions, unit codes, unresolved cases, reference checksums, and run settings |
| `demo-output/mentions.csv` | One row per extractor mention and its matching decision |
| `demo-output/boundaries.geojson` | Matched polygons with their administrative records |
| `demo-output/boundaries.png` | A boundary plot, when `--plot` is selected |

The example reference covers **Pakistan ADM1 only**. It is a small, openly available teaching example, separate from the paper's complete reference bundle. The source, license, retrieval date, and exact boundary snapshot are included in [data provenance](src/polisci_geoparser/data/provenance.json).

## Use your own English text and our reference-file format

Place your reference data outside the repository or in the ignored `data-private/` directory. The loader accepts the project's `KB_fresh_start_V3.csv`/`.xlsx` ladder format, `admin_aliases.json`, and `admin2_city_map.json`. See [reference-data.md](docs/reference-data.md) for required columns, supported alias formats, and boundary joins.

The loader has been checked against the project's 93,216-row CSV and both alias files. Use `geoparse validate-kb --kb YOUR_FILE --diagnostics reference-review.json` to inspect your copy. Conflicting code assignments and missing alias targets remain visible for review; accepted output excludes units affected by a code conflict.

```bash
python -m pip install -e '.[cliff,excel,plot]'
geoparse init
geoparse parse --config geoparser.json
```

`init` asks for your file paths and extraction choice. `parse` then asks for English text. If you select Gemini, it requests a hidden API key when one is not already in `GEMINI_API_KEY`. Press Enter at the key prompt to use the credential-free alternative: offline matching for Gemini mode, or CLIFF alone for hybrid mode. Keys are held in memory for that run and are never saved in the config or results.

Cloning and installing do not ask for credentials or contact either extraction service. Service selection happens when you run the package.

For scripts, specify the inputs directly:

```bash
geoparse parse \
  --input examples/article.txt \
  --kb data-private/KB_fresh_start_V3.csv \
  --aliases data-private/admin_aliases.json \
  --city-map data-private/admin2_city_map.json \
  --backend offline \
  --boundaries data-private/boundaries.geojson \
  --boundary-id unit_id --plot --out output
```

Omit optional files you do not use. `--country PAK` applies an explicit country constraint; leave it out for text that may discuss several countries. `--fuzzy` enables conservative spelling matching when a country constraint is available. It is off by default.

## Choose an extraction method

| Backend | What you need | Behavior |
|---|---|---|
| `offline` | Reference file | Finds complete names and supplied aliases in the text. No server or API key. |
| `cliff` | Your running CLIFF service | Sends the text to CLIFF and uses its source mentions. No Gemini key. |
| `gemini` | Your Gemini API key and model ID | Requests structured place mentions, then checks them against the text and reference file. |
| `hybrid` | CLIFF plus Gemini | Combines both sets of mentions and retains disagreements for review. |

Offline mode provides a reproducible reference-name baseline. Its coverage follows the names and aliases in your file. CLIFF and Gemini can propose additional names for reconciliation. All modes use the same matching stage.

### CLIFF

CLIFF runs as a separate Java service. Follow the [upstream installation guide](https://github.com/mediacloud/cliff-annotator#installing), then point the package at your installation's **full parse endpoint**:

```bash
geoparse parse --kb data-private/KB_fresh_start_V3.csv \
  --backend cliff \
  --cliff-url http://localhost:8080/cliff-2.6.1/parse/text \
  --input examples/article.txt --out output
```

The adapter submits a POST request with the article text. It uses CLIFF's `places.mentions`, including the original source string, rather than adding the inferred focus hierarchy as independently named places. CLIFF installation versions and GeoNames indexes are managed by the service operator.

### Gemini

Create your own key through [Google AI Studio](https://aistudio.google.com/api-keys). Choose a model ID available to your account using [Google's model documentation](https://ai.google.dev/gemini-api/docs/models). The package deliberately leaves model selection explicit so a saved run records the model used.

```bash
# Optional: set these through your shell or secret manager.
# Otherwise the interactive command asks for them.
export GEMINI_MODEL='YOUR_MODEL_ID'

geoparse parse --kb data-private/KB_fresh_start_V3.csv \
  --backend gemini --input examples/article.txt --out output
```

For unattended runs, provide `GEMINI_API_KEY` through the environment and use `--no-prompt`. A missing key produces an actionable error before any request. Gemini sends the supplied English text to Google and uses the operator's account and quota. No API calls run during installation, tests, or the offline demo. The client uses the documented [generateContent API](https://ai.google.dev/api/generate-content) with [structured output](https://ai.google.dev/gemini-api/docs/structured-output); token usage and returned model version are retained when supplied by the API.

## Reconcile saved names without calling a model

```bash
geoparse reconcile --kb data-private/KB_fresh_start_V3.csv \
  --input examples/article.txt --mentions examples/mentions.json --out output
```

Or use Python:

```python
from polisci_geoparser import Geoparser, Reference

reference = Reference.from_file("data-private/KB_fresh_start_V3.csv")
parser = Geoparser(reference)  # Offline by default
result = parser.parse("Flooding affected Sindh and Punjab in Pakistan.")
for unit in result["units"]:
    print(unit["level"], unit["name"], unit["unit_id"])
```

[examples/quickstart.py](examples/quickstart.py) runs a complete Python example with the bundled files.

## What reviewers can inspect

- [Method and connection to the paper](docs/method.md): matching order, explicit departures from the server implementation, and evidence checks.
- [Reference file guide](docs/reference-data.md): columns, aliases, containing units, and geometry IDs.
- [Reviewer walkthrough](docs/reviewer-guide.md): runnable checks and expected results.
- [Tests](tests): country ambiguity, broader-unit retention, text support, source disagreement, credentials, adapter responses, and boundary joins.
- [Citation](CITATION.cff): package version and associated manuscript.

This release packages the reusable method. Reproducing the paper's historical estimates additionally requires its frozen reference bundle, extraction outputs, and evaluation labels. The output describes **places mentioned in text**. Event roles, such as event site versus quoted official's location, require a separate coding step.

## Development

```bash
python -m pip install -e '.[dev,cliff,excel,plot]'
python -m pytest
python -m build
```

Code is MIT licensed. Reference data and external services retain their own terms. Please report reproducible issues with a short text example, reference-file version, backend, and result trace; exclude keys and private article collections.
