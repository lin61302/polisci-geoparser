"""Join administrative IDs to GeoJSON and optionally draw a static boundary map."""

import json
import math
from pathlib import Path

from .reference import fingerprint


def polygon_rings(geometry):
    if not isinstance(geometry, dict) or geometry.get("type") not in {"Polygon", "MultiPolygon"}:
        raise ValueError("Boundary features must use Polygon or MultiPolygon geometry.")
    polygons = (
        [geometry["coordinates"]] if geometry["type"] == "Polygon" else geometry["coordinates"]
    )
    if not polygons:
        raise ValueError("Empty boundary geometry.")
    for polygon in polygons:
        if not polygon:
            raise ValueError("Empty boundary polygon.")
        for ring in polygon:
            if len(ring) < 4 or ring[0] != ring[-1]:
                raise ValueError("Boundary rings must be closed with at least four coordinates.")
            for point in ring:
                if len(point) < 2 or not all(
                    type(v) in (float, int) and math.isfinite(v) for v in point[:2]
                ):
                    raise ValueError("Boundary coordinates must be finite numbers.")
                if not -180 <= point[0] <= 180 or not -90 <= point[1] <= 90:
                    raise ValueError("Supply GeoJSON in WGS84 longitude/latitude (EPSG:4326).")
        yield polygon


def join_boundaries(result, path, *, id_property="shapeID"):
    path = Path(path)
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("type") != "FeatureCollection" or not isinstance(data.get("features"), list):
        raise ValueError("Boundary file must be a GeoJSON FeatureCollection.")
    crs = data.get("crs", {}).get("properties", {}).get("name", "")
    if crs and not (crs.endswith("4326") or crs.endswith("CRS84")):
        raise ValueError("Reproject the boundary file to WGS84 (EPSG:4326) before using it.")
    index = {}
    for feature in data["features"]:
        if feature.get("type") != "Feature":
            raise ValueError("Boundary collection contains a non-feature entry.")
        props = feature.get("properties") or {}
        code = str(props.get(id_property, "")).strip()
        if not code:
            raise ValueError(f"A boundary feature is missing the {id_property!r} ID property.")
        if code in index:
            raise ValueError(
                f"Duplicate boundary ID: {code}. Merge polygon parts into a MultiPolygon first."
            )
        list(polygon_rings(feature.get("geometry")))
        index[code] = feature
    features, missing = [], []
    for unit in result["units"]:
        code = unit["unit_id"]
        if not code or code not in index:
            missing.append(
                {
                    "unit_id": code,
                    "name": unit["name"],
                    "level": unit["level"],
                    "reason": "id_not_in_boundary_file",
                }
            )
            continue
        feature = index[code]
        props = feature.get("properties") or {}
        boundary_iso = str(props.get("shapeGroup", props.get("iso3", ""))).upper()
        boundary_level = (
            str(props.get("shapeType", props.get("level", ""))).upper().replace("ADM", "")
        )
        if (boundary_iso and boundary_iso != unit["iso3"]) or (
            boundary_level and boundary_level != str(unit["level"])
        ):
            raise ValueError(
                f"Boundary country/level conflicts with the matched reference for {code}."
            )
        features.append(
            {
                "type": "Feature",
                "geometry": feature["geometry"],
                "properties": {**props, "geoparser_unit": unit},
            }
        )
    info = {
        "file": path.name,
        "sha256": fingerprint(path),
        "id_property": id_property,
        "matched": len(features),
        "missing": missing,
    }
    result["boundaries"] = info
    return {"type": "FeatureCollection", "features": features, "geoparser": info}


def plot_boundaries(collection, path):
    if not collection["features"]:
        raise ValueError(
            "No matched boundary features to plot; check the reference codes and ID property."
        )
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from matplotlib.patches import PathPatch
        from matplotlib.path import Path as PlotPath
    except ImportError:
        raise ValueError("For maps, install polisci-geoparser[plot].") from None
    fig, ax = plt.subplots(figsize=(8, 7))
    for feature in collection["features"]:
        for polygon in polygon_rings(feature["geometry"]):
            vertices, codes = [], []
            for number, ring in enumerate(polygon):
                ring = [point[:2] for point in ring]
                signed_area = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(ring, ring[1:]))
                # Opposite ring winding makes holes render as holes.
                if (signed_area > 0) != (number == 0):
                    ring = ring[::-1]
                vertices.extend(ring)
                codes.extend(
                    [PlotPath.MOVETO] + [PlotPath.LINETO] * (len(ring) - 2) + [PlotPath.CLOSEPOLY]
                )
            ax.add_patch(
                PathPatch(
                    PlotPath(vertices, codes), facecolor="#c5dce8", edgecolor="#264b60", lw=0.7
                )
            )
    ax.autoscale_view()
    mean_lat = sum(ax.get_ylim()) / 2
    ax.set_aspect(1 / max(math.cos(math.radians(mean_lat)), 0.1))
    ax.set_xlabel("Longitude (WGS84)")
    ax.set_ylabel("Latitude (WGS84)")
    fig.suptitle("Administrative units matched from the text", y=0.97, fontsize=14, weight="bold")
    names = ", ".join(f["properties"]["geoparser_unit"]["name"] for f in collection["features"])
    import textwrap

    sources = sorted(
        {
            f["properties"]["geoparser_unit"]["boundary_source"]
            for f in collection["features"]
            if f["properties"]["geoparser_unit"]["boundary_source"]
        }
    )
    footer = textwrap.fill(names, 85)
    if sources:
        footer += "\nBoundaries: " + "; ".join(sources)
    footer += "\nGeographic mentions; event roles require separate review."
    fig.text(
        0.11,
        0.025,
        footer,
        fontsize=8,
    )
    fig.tight_layout(rect=(0.02, 0.13, 0.98, 0.93))
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=180, bbox_inches="tight", pad_inches=0.2)
    plt.close(fig)
