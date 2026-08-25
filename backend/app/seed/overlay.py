"""The hand-authored utility layer of the dependency graph.

This is the honest half. No public source publishes municipal drainage, water
main or electrical feeder topology, so this layer is authored - but it is
*anchored* to the OSM road geometry rather than invented from coordinates: a
drain is placed along the road it runs under, a feeder at the midpoint of the
stretch it serves. That keeps the graph plausible and keeps the demo answer
straightforward: the road network is real and machine-derived, the utility
overlay is authored, and a municipality supplying its own asset register would
replace exactly this file.

The overlay is what makes cross-domain reasoning possible. Without it, a
"dependency graph" of roads and junctions can only say that traffic reroutes.
With it, the system can say that one blocked drain is causing three different
departments' complaints on the same stretch.
"""

from __future__ import annotations

from dataclasses import dataclass

from shapely import wkt as shapely_wkt
from shapely.geometry import Point

from app.seed.osm_import import EdgeSpec, NodeSpec


@dataclass(frozen=True)
class UtilitySpec:
    ref: str
    name: str
    type: str
    #: Road (by OSM name) whose geometry anchors this asset.
    along_road: str
    criticality: float
    population_served: int
    #: Fraction along the road where a point asset sits. Ignored for line assets.
    at: float = 0.5
    #: True to reuse the road's full geometry (drains, mains run the length).
    linear: bool = False
    attributes: dict | None = None


#: Authored to make one coherent demo story: the Alkapuri storm drain (D-12)
#: under RC Dutt Road is the shared cause behind pothole, waterlogging and
#: drainage complaints on that stretch, and it feeds a junction that carries a
#: school route.
UTILITIES: tuple[UtilitySpec, ...] = (
    UtilitySpec(
        ref="drain-d12",
        name="Storm drain D-12 (Alkapuri)",
        type="drain",
        along_road="RC Dutt Road",
        criticality=0.75,
        population_served=6000,
        linear=True,
        attributes={"installed": 1998, "material": "brick", "last_desilted": "2024-05"},
    ),
    UtilitySpec(
        ref="drain-d18",
        name="Storm drain D-18 (Race Course)",
        type="drain",
        along_road="Race Course Road",
        criticality=0.7,
        population_served=7000,
        linear=True,
        attributes={"installed": 2005, "material": "rcc"},
    ),
    UtilitySpec(
        ref="drain-d22",
        name="Storm drain D-22 (Vasna)",
        type="drain",
        along_road="Vasna Road",
        criticality=0.6,
        population_served=4000,
        linear=True,
    ),
    UtilitySpec(
        ref="main-wm3",
        name="Water main WM-3 (Alkapuri trunk)",
        type="water_main",
        along_road="RC Dutt Road",
        criticality=0.9,
        population_served=12000,
        linear=True,
        attributes={"diameter_mm": 600, "installed": 1992},
    ),
    UtilitySpec(
        ref="main-wm7",
        name="Water main WM-7 (Jetalpur)",
        type="water_main",
        along_road="Jetalpur Road",
        criticality=0.85,
        population_served=9000,
        linear=True,
        attributes={"diameter_mm": 450},
    ),
    UtilitySpec(
        ref="feeder-pf7",
        name="Power feeder PF-7 (Alkapuri)",
        type="power_feeder",
        along_road="RC Dutt Road",
        criticality=0.9,
        population_served=11000,
        at=0.4,
        attributes={"substation": "Alkapuri 66kV", "circuits": 4},
    ),
    UtilitySpec(
        ref="feeder-pf12",
        name="Power feeder PF-12 (Race Course)",
        type="power_feeder",
        along_road="Race Course Road",
        criticality=0.85,
        population_served=8000,
        at=0.6,
    ),
    UtilitySpec(
        ref="stop-brts-rcdutt",
        name="BRTS stop - RC Dutt Road",
        type="transit_stop",
        along_road="RC Dutt Road",
        criticality=0.5,
        population_served=3500,
        at=0.65,
        attributes={"routes": ["BRTS-1", "City-14"]},
    ),
    UtilitySpec(
        ref="stop-brts-racecourse",
        name="BRTS stop - Race Course",
        type="transit_stop",
        along_road="Race Course Road",
        criticality=0.55,
        population_served=4200,
        at=0.5,
        attributes={"routes": ["BRTS-1", "BRTS-3"]},
    ),
    UtilitySpec(
        ref="stop-jetalpur",
        name="Bus stop - Jetalpur Road",
        type="transit_stop",
        along_road="Jetalpur Road",
        criticality=0.45,
        population_served=2600,
        at=0.45,
    ),
    UtilitySpec(
        ref="light-rcdutt-n",
        name="Streetlight run - RC Dutt Road (north)",
        type="streetlight",
        along_road="RC Dutt Road",
        criticality=0.2,
        population_served=1500,
        at=0.3,
    ),
    UtilitySpec(
        ref="light-racecourse",
        name="Streetlight run - Race Course Road",
        type="streetlight",
        along_road="Race Course Road",
        criticality=0.2,
        population_served=1800,
        at=0.7,
    ),
)


#: (utility ref, road name or junction-name fragment, dependency type, weight, note)
#:
#: Direction is always "source failing degrades target". A blocked drain floods
#: the road above it; a burst main undermines it; a dead feeder takes the
#: signals and lights with it.
UTILITY_EDGES: tuple[tuple[str, str, str, float, str], ...] = (
    (
        "drain-d12",
        "RC Dutt Road",
        "drains_to",
        0.85,
        "blocked drain floods and undermines this carriageway",
    ),
    (
        "drain-d12",
        "RC Dutt Road x Underpass",
        "drains_to",
        0.7,
        "underpass is the low point on this drain run",
    ),
    ("drain-d18", "Race Course Road", "drains_to", 0.8, "surface water backs up onto the road"),
    ("drain-d18", "Chakli Circle", "drains_to", 0.6, ""),
    ("drain-d22", "Vasna Road", "drains_to", 0.8, ""),
    (
        "main-wm3",
        "RC Dutt Road",
        "supports",
        0.85,
        "a burst on this trunk washes out the road subgrade",
    ),
    ("main-wm7", "Jetalpur Road", "supports", 0.8, ""),
    ("feeder-pf7", "Natubhai Circle", "feeds", 0.75, "signal head supply"),
    ("feeder-pf7", "light-rcdutt-n", "feeds", 0.9, ""),
    ("feeder-pf7", "RC Dutt Road x Underpass", "feeds", 0.6, "underpass lighting"),
    ("feeder-pf12", "Chakli Circle", "feeds", 0.7, ""),
    ("feeder-pf12", "light-racecourse", "feeds", 0.9, ""),
    (
        "RC Dutt Road",
        "stop-brts-rcdutt",
        "serves",
        0.65,
        "surface failure here forces the BRTS route to divert",
    ),
    ("Race Course Road", "stop-brts-racecourse", "serves", 0.65, ""),
    ("Jetalpur Road", "stop-jetalpur", "serves", 0.55, ""),
)


def build_overlay(road_nodes: list[NodeSpec]) -> tuple[list[NodeSpec], list[EdgeSpec]]:
    """Place utilities against real road geometry and wire them into the graph."""
    by_name = {n.name: n for n in road_nodes}
    nodes: list[NodeSpec] = []

    for spec in UTILITIES:
        anchor = by_name.get(spec.along_road)
        if anchor is None:
            continue
        geom = shapely_wkt.loads(anchor.wkt)

        if spec.linear:
            placed = geom
        else:
            # interpolate needs a single line; a merged road can be multi-part.
            line = (
                geom if geom.geom_type == "LineString" else max(geom.geoms, key=lambda g: g.length)
            )
            point = line.interpolate(spec.at, normalized=True)
            placed = Point(point.x, point.y)

        nodes.append(
            NodeSpec(
                external_ref=f"overlay:{spec.ref}",
                name=spec.name,
                type=spec.type,
                wkt=placed.wkt,
                criticality=spec.criticality,
                population_served=spec.population_served,
                attributes={
                    "source": "authored",
                    "anchored_to": spec.along_road,
                    **(spec.attributes or {}),
                },
            )
        )

    # Resolve edge endpoints by overlay ref first, then by node name.
    all_nodes = road_nodes + nodes
    ref_index = {n.external_ref.split(":")[-1]: n for n in all_nodes}
    name_index = {n.name: n for n in all_nodes}

    def resolve(token: str) -> NodeSpec | None:
        if token in ref_index:
            return ref_index[token]
        if token in name_index:
            return name_index[token]
        return next((n for n in all_nodes if token in n.name), None)

    edges: list[EdgeSpec] = []
    for source_token, target_token, dep_type, weight, note in UTILITY_EDGES:
        source, target = resolve(source_token), resolve(target_token)
        if source is None or target is None or source is target:
            continue
        edges.append(
            EdgeSpec(
                source_ref=source.external_ref,
                target_ref=target.external_ref,
                dependency_type=dep_type,
                weight=weight,
                note=note or None,
            )
        )

    return nodes, edges
