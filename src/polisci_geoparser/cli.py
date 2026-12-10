"""Reviewer-friendly command line entry point."""

import argparse
import csv
import getpass
import json
import os
import sys
from pathlib import Path

from . import __version__
from .boundaries import join_boundaries, plot_boundaries
from .extractors import CliffExtractor, GeminiExtractor, OfflineExtractor
from .models import Mention
from .pipeline import Geoparser
from .reference import Reference

DATA = Path(__file__).parent / "data"
CONFIG_KEYS = {
    "kb",
    "aliases",
    "city_map",
    "backend",
    "country",
    "cliff_url",
    "gemini_model",
    "boundaries",
    "boundary_id",
    "fuzzy",
}


def parser():
    p = argparse.ArgumentParser(
        description="Find places in English text and match administrative reference records."
    )
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="command", required=True)
    demo = sub.add_parser("demo", help="Run the included offline example; no credentials needed.")
    demo.add_argument("--out", default="demo-output")
    demo.add_argument("--plot", action="store_true")
    setup = sub.add_parser(
        "init", help="Save your local paths and backend choice; no keys are stored."
    )
    setup.add_argument("--config", default="geoparser.json")
    for command in ("parse", "reconcile", "validate-kb"):
        q = sub.add_parser(command)
        q.add_argument("--config", help="Optional JSON file created by geoparse init.")
        q.add_argument("--kb", help="Our KB ladder CSV/XLSX or a compatible reference file.")
        q.add_argument("--aliases")
        q.add_argument("--city-map")
        if command == "validate-kb":
            q.add_argument("--diagnostics", help="Write a detailed JSON reference review report.")
            continue
        group = q.add_mutually_exclusive_group()
        group.add_argument("--text", help="English text to process.")
        group.add_argument("--input", help="UTF-8 text file, or - for stdin.")
        q.add_argument("--country", help="Optional explicit ISO3 constraint, e.g. PAK.")
        q.add_argument(
            "--fuzzy",
            action="store_true",
            default=None,
            help="Enable conservative spelling matching with a country constraint.",
        )
        q.add_argument("--out", default="output")
        q.add_argument("--boundaries", help="GeoJSON with codes matching the reference file.")
        q.add_argument("--boundary-id", help="Boundary ID property (default: shapeID).")
        q.add_argument("--plot", action="store_true")
        q.add_argument(
            "--no-prompt",
            action="store_true",
            help="Fail with instructions instead of asking for input.",
        )
        if command == "reconcile":
            q.add_argument("--mentions", required=True, help="JSON array of saved Mention records.")
        else:
            q.add_argument("--backend", choices=["offline", "cliff", "gemini", "hybrid"])
            q.add_argument("--cliff-url")
            q.add_argument("--gemini-model", help="Explicit model ID, or set GEMINI_MODEL.")
    return p


def interactive(args):
    return not getattr(args, "no_prompt", False) and sys.stdin.isatty()


def configuration(args):
    config = {}
    if args.config:
        path = Path(args.config).resolve()
        config = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(config, dict) or set(config) - CONFIG_KEYS:
            raise ValueError(
                "Config has unsupported fields. Store credentials in the environment, not the config."
            )
        for key in ("kb", "aliases", "city_map", "boundaries"):
            if config.get(key):
                value = Path(config[key]).expanduser()
                config[key] = str(value if value.is_absolute() else path.parent / value)
    for key in CONFIG_KEYS:
        value = getattr(args, key, None)
        if value is not None:
            config[key] = value
    return config


def init(args):
    if not sys.stdin.isatty():
        raise ValueError("geoparse init is interactive. Use explicit parse options in scripts.")
    path = Path(args.config)
    if path.exists():
        raise ValueError("Config already exists. Edit it directly or choose another --config path.")
    kb = input("Path to your administrative reference CSV/XLSX: ").strip()
    if not Path(kb).expanduser().is_file():
        raise ValueError(
            "Reference file does not exist. Try geoparse demo for the included example."
        )
    backend = (
        input("Extraction: offline, cliff, gemini, or hybrid [offline]: ").strip() or "offline"
    )
    if backend not in {"offline", "cliff", "gemini", "hybrid"}:
        raise ValueError("Choose offline, cliff, gemini, or hybrid.")
    config = {"kb": str(Path(kb).expanduser().resolve()), "backend": backend}
    for key, question in [
        ("aliases", "Alias JSON, optional"),
        ("city_map", "City mapping JSON, optional"),
        ("boundaries", "Boundary GeoJSON, optional"),
    ]:
        value = input(question + " [skip]: ").strip()
        if value:
            if not Path(value).expanduser().is_file():
                raise ValueError(f"File does not exist: {value}")
            config[key] = str(Path(value).expanduser().resolve())
    if config.get("boundaries"):
        config["boundary_id"] = input("Boundary ID property [shapeID]: ").strip() or "shapeID"
    if backend in {"cliff", "hybrid"}:
        config["cliff_url"] = (
            input("CLIFF parse endpoint [http://localhost:8080/cliff-2.6.1/parse/text]: ").strip()
            or "http://localhost:8080/cliff-2.6.1/parse/text"
        )
    if backend in {"gemini", "hybrid"}:
        config["gemini_model"] = input("Gemini model ID available to your account: ").strip()
        print(
            "The package will request your key when you parse text, or use GEMINI_API_KEY. Keys are never saved."
        )
    Reference.from_file(
        config["kb"], aliases=config.get("aliases"), city_map=config.get("city_map")
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as handle:
        json.dump(config, handle, indent=2)
        handle.write("\n")
    print(f"Saved {path}. Next: geoparse parse --config {path}")


def extractors(config, ref, args):
    backend = config.get("backend", "offline")
    if backend not in {"offline", "cliff", "gemini", "hybrid"}:
        raise ValueError("Choose offline, cliff, gemini, or hybrid.")
    key = None
    if backend in {"gemini", "hybrid"}:
        key = os.environ.get("GEMINI_API_KEY", "").strip()
        if not key and interactive(args):
            key = getpass.getpass(
                "Your Gemini API key (hidden; Enter to use the credential-free alternative): "
            ).strip()
            if not key:
                backend = "cliff" if backend == "hybrid" else "offline"
                print(f"Using {backend}; Gemini is disabled for this run.", file=sys.stderr)
        elif not key:
            raise ValueError(
                "Set GEMINI_API_KEY for Gemini, or choose --backend offline or cliff. No request was sent."
            )
    engines = []
    if backend == "offline":
        engines.append(OfflineExtractor(ref))
    if backend in {"cliff", "hybrid"}:
        engines.append(
            CliffExtractor(
                config.get("cliff_url")
                or os.environ.get("CLIFF_URL")
                or "http://localhost:8080/cliff-2.6.1/parse/text"
            )
        )
    if backend in {"gemini", "hybrid"}:
        model = config.get("gemini_model") or os.environ.get("GEMINI_MODEL")
        if not model and interactive(args):
            model = input("Gemini model ID available to your account: ").strip()
        engines.append(GeminiExtractor(api_key=key, model=model))
    return engines


def write_outputs(result, out, *, boundaries=None, boundary_id="shapeID", plot=False):
    collection = None
    if plot and not boundaries:
        raise ValueError("A map requires --boundaries with a matching GeoJSON file.")
    if boundaries:
        collection = join_boundaries(result, boundaries, id_property=boundary_id)
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    if plot:
        plot_boundaries(collection, out / "boundaries.png")
    (out / "results.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    fields = [
        "mention",
        "start",
        "end",
        "source",
        "status",
        "evidence_verified",
        "relation",
        "iso3",
        "level",
        "admin0",
        "admin1",
        "admin2",
        "unit_id",
        "trace",
    ]
    with (out / "mentions.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for match in result["mentions"]:
            mention, unit = match["mention"], match["unit"] or {}
            writer.writerow(
                {
                    "mention": mention["text"],
                    "start": mention["start"],
                    "end": mention["end"],
                    "source": mention["source"],
                    "status": match["status"],
                    "evidence_verified": match["evidence_verified"],
                    "relation": match["relation"],
                    **{
                        k: unit.get(k, "")
                        for k in ["iso3", "level", "admin0", "admin1", "admin2", "unit_id"]
                    },
                    "trace": " | ".join(match["trace"]),
                }
            )
    if collection:
        (out / "boundaries.geojson").write_text(
            json.dumps(collection, ensure_ascii=False) + "\n", encoding="utf-8"
        )
    print(
        f"{result['summary']['proposed_mentions']} mentions; {result['summary']['accepted_units']} administrative units; {result['summary']['review_mentions']} mentions for review."
    )
    for unit in result["units"]:
        print(
            f"  {unit['iso3']} ADM{unit['level']}: {unit['name']} [{unit['unit_id'] or 'no code'}]"
        )
    if result.get("boundaries", {}).get("missing"):
        print(
            f"{len(result['boundaries']['missing'])} units have no geometry in this boundary file; listed in results.json."
        )
    print(f"Saved results to {out.resolve()}")


def run(args):
    if args.command == "init":
        return init(args)
    if args.command == "demo":
        ref = Reference.from_file(DATA / "example_kb.csv", aliases=DATA / "example_aliases.json")
        result = Geoparser(ref).parse((DATA / "example.txt").read_text(encoding="utf-8"))
        print(
            "Offline reviewer example: Pakistan ADM1. This is separate from the full paper reference bundle."
        )
        return write_outputs(
            result, args.out, boundaries=DATA / "pakistan_adm1.geojson", plot=args.plot
        )
    config = configuration(args)
    kb = config.get("kb")
    if not kb:
        raise ValueError("Supply --kb or --config. For the included example, run geoparse demo.")
    ref = Reference.from_file(
        Path(kb).expanduser(), aliases=config.get("aliases"), city_map=config.get("city_map")
    )
    if args.command == "validate-kb":
        if args.diagnostics:
            path = Path(args.diagnostics)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(
                json.dumps(ref.diagnostic_report(), ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
        print(json.dumps(ref.describe(), indent=2))
        return
    text = args.text
    if args.input:
        text = (
            sys.stdin.read() if args.input == "-" else Path(args.input).read_text(encoding="utf-8")
        )
    if text is None and interactive(args):
        text = input("English text: ")
    if not text or not text.strip():
        raise ValueError("Supply English text with --text or --input.")
    if args.command == "reconcile":
        rows = json.loads(Path(args.mentions).read_text(encoding="utf-8"))
        if not isinstance(rows, list):
            raise ValueError("Saved mentions must be a JSON array.")
        mentions = [Mention(**row) for row in rows]
        engine = Geoparser(
            ref, extractors=[], country=config.get("country"), fuzzy=config.get("fuzzy", False)
        )
        result = engine.reconcile(text, mentions)
    else:
        engine = Geoparser(
            ref,
            extractors=extractors(config, ref, args),
            country=config.get("country"),
            fuzzy=config.get("fuzzy", False),
        )
        result = engine.parse(text)
    return write_outputs(
        result,
        args.out,
        boundaries=config.get("boundaries"),
        boundary_id=config.get("boundary_id", "shapeID"),
        plot=args.plot,
    )


def main(argv=None):
    p = parser()
    args = p.parse_args(argv)
    try:
        run(args)
    except (ValueError, OSError, TypeError, KeyError, EOFError) as exc:
        print(f"geoparse: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("Cancelled.", file=sys.stderr)
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
