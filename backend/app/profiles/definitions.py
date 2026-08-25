"""The two shipped domain profiles.

`urban_ward` is the product. `campus` exists to prove the claim on deck slide 12
in four seconds of demo time rather than with a configuration engine: the same
engine, same schema, same code paths, different vocabulary and rules.
"""

from app.db.enums import IssueStatus, Severity
from app.profiles.schema import (
    CategoryDef,
    CategoryRelationship,
    DepartmentDef,
    DomainProfileDef,
    NodeTypeDef,
    StatusDef,
)

# --------------------------------------------------------------------------- #

_CIVIC_STATUSES = [
    StatusDef(key=IssueStatus.SUBMITTED, label="Submitted", is_open=True),
    StatusDef(key=IssueStatus.ACKNOWLEDGED, label="Acknowledged", is_open=True),
    StatusDef(key=IssueStatus.ASSIGNED, label="Assigned", is_open=True),
    StatusDef(key=IssueStatus.IN_PROGRESS, label="In progress", is_open=True),
    StatusDef(
        key=IssueStatus.RESOLVED, label="Resolved - awaiting your confirmation", is_open=False
    ),
    StatusDef(key=IssueStatus.VERIFIED, label="Verified & closed", is_open=False),
    StatusDef(key=IssueStatus.REOPENED, label="Reopened", is_open=True),
]


URBAN_WARD = DomainProfileDef(
    key="urban_ward",
    name="Urban Ward (Municipal)",
    terminology={
        "report": "Report",
        "report_plural": "Reports",
        "issue": "Issue",
        "issue_plural": "Issues",
        "reporter": "Citizen",
        "node": "Infrastructure",
        "node_plural": "Infrastructure",
        "area": "Ward",
        "area_plural": "Wards",
        "department": "Department",
        "worklist": "Ward Pulse",
        "field_task": "Work order",
        "field_worker": "Field crew",
        "project": "Civic project",
        "file_action": "Report an issue",
    },
    categories=[
        CategoryDef(
            key="pothole",
            label="Pothole / road damage",
            keywords=["pothole", "road", "crack", "broken road", "gadda", "tar", "surface"],
            default_severity=Severity.MEDIUM,
            department="ROADS",
            snaps_to=["road_segment", "junction"],
        ),
        CategoryDef(
            key="waterlogging",
            label="Waterlogging",
            keywords=[
                "waterlog",
                "flood",
                "stagnant",
                "standing water",
                "water standing",
                "water is standing",
                "knee deep",
                "water collects",
                "puddle",
                "bharai",
            ],
            default_severity=Severity.HIGH,
            department="WATER",
            snaps_to=["drain", "road_segment", "junction"],
        ),
        CategoryDef(
            key="drainage",
            label="Blocked drain / sewage",
            keywords=["drain", "sewage", "gutter", "manhole", "overflow", "stink", "sewer"],
            default_severity=Severity.HIGH,
            department="WATER",
            snaps_to=["drain"],
        ),
        CategoryDef(
            key="water_supply",
            label="Water supply",
            keywords=["water supply", "no water", "burst pipe", "leak", "pipeline", "tap"],
            default_severity=Severity.HIGH,
            department="WATER",
            snaps_to=["water_main"],
        ),
        CategoryDef(
            key="streetlight",
            label="Streetlight out",
            keywords=["streetlight", "street light", "lamp", "dark", "pole", "bulb"],
            default_severity=Severity.MEDIUM,
            department="ELECTRICAL",
            snaps_to=["streetlight", "power_feeder", "road_segment"],
        ),
        CategoryDef(
            key="power_outage",
            label="Power outage",
            keywords=["power", "electricity", "outage", "current", "transformer", "cable"],
            default_severity=Severity.CRITICAL,
            department="ELECTRICAL",
            snaps_to=["power_feeder"],
        ),
        CategoryDef(
            key="garbage",
            label="Garbage / cleanliness",
            keywords=["garbage", "trash", "waste", "dump", "kachra", "litter", "bin"],
            default_severity=Severity.MEDIUM,
            department="SANITATION",
            snaps_to=["road_segment", "junction"],
        ),
        CategoryDef(
            key="traffic_signal",
            label="Traffic signal fault",
            keywords=["signal", "traffic light", "junction light", "blinking"],
            default_severity=Severity.HIGH,
            department="ELECTRICAL",
            snaps_to=["junction", "power_feeder"],
        ),
        CategoryDef(
            key="public_transport",
            label="Bus stop / transit",
            keywords=["bus", "bus stop", "brts", "shelter", "transit", "route"],
            default_severity=Severity.LOW,
            department="ROADS",
            snaps_to=["transit_stop", "road_segment"],
        ),
        CategoryDef(
            key="encroachment",
            label="Encroachment / obstruction",
            keywords=["encroach", "obstruct", "illegal", "blocked footpath", "hawker"],
            default_severity=Severity.LOW,
            department="ROADS",
            snaps_to=["road_segment", "junction"],
        ),
    ],
    # The guardrail table. Root-cause reasoning is grounded in these groupings.
    category_relationships=[
        CategoryRelationship(
            categories=["pothole", "waterlogging", "drainage"],
            likely_cause="broken or blocked underground drainage saturating the road base",
            implicates_node_types=["drain", "road_segment"],
        ),
        CategoryRelationship(
            categories=["water_supply", "waterlogging", "pothole"],
            likely_cause="burst water main washing out the subgrade",
            implicates_node_types=["water_main"],
        ),
        CategoryRelationship(
            categories=["streetlight", "traffic_signal", "power_outage"],
            likely_cause="fault on the local power feeder serving this stretch",
            implicates_node_types=["power_feeder"],
        ),
        CategoryRelationship(
            categories=["drainage", "garbage", "waterlogging"],
            likely_cause="solid waste blocking the drain inlet",
            implicates_node_types=["drain"],
        ),
        CategoryRelationship(
            categories=["pothole", "public_transport"],
            likely_cause="road surface failure on a transit corridor forcing reroutes",
            implicates_node_types=["road_segment", "transit_stop"],
        ),
    ],
    statuses=_CIVIC_STATUSES,
    sla_hours={"critical": 24, "high": 72, "medium": 168, "low": 336},
    node_types=[
        NodeTypeDef(key="junction", label="Junction", criticality=0.8),
        NodeTypeDef(key="road_segment", label="Road segment", criticality=0.6),
        NodeTypeDef(key="drain", label="Storm drain", criticality=0.7),
        NodeTypeDef(key="water_main", label="Water main", criticality=0.85),
        NodeTypeDef(key="power_feeder", label="Power feeder", criticality=0.9),
        NodeTypeDef(key="transit_stop", label="Transit stop", criticality=0.5),
        NodeTypeDef(key="streetlight", label="Streetlight", criticality=0.2),
    ],
    departments=[
        DepartmentDef(
            code="ROADS",
            name="Roads & Infrastructure",
            categories=["pothole", "public_transport", "encroachment"],
        ),
        DepartmentDef(
            code="WATER",
            name="Water & Sewerage",
            categories=["waterlogging", "drainage", "water_supply"],
        ),
        DepartmentDef(code="SANITATION", name="Solid Waste & Sanitation", categories=["garbage"]),
        DepartmentDef(
            code="ELECTRICAL",
            name="Electrical & Street Lighting",
            categories=["streetlight", "power_outage", "traffic_signal"],
        ),
    ],
)


# --------------------------------------------------------------------------- #

CAMPUS = DomainProfileDef(
    key="campus",
    name="Campus Facilities",
    terminology={
        "report": "Ticket",
        "report_plural": "Tickets",
        "issue": "Problem",
        "issue_plural": "Problems",
        "reporter": "Student / Staff",
        "node": "Facility",
        "node_plural": "Facilities",
        "area": "Block",
        "area_plural": "Blocks",
        "department": "Facilities team",
        "worklist": "Campus Pulse",
        "field_task": "Job card",
        "field_worker": "Maintenance staff",
        "project": "Campus works",
        "file_action": "Raise a ticket",
    },
    categories=[
        CategoryDef(
            key="power_outage",
            label="Power / electrical",
            keywords=["power", "electric", "socket", "fan", "light", "mcb", "tripped"],
            default_severity=Severity.HIGH,
            department="ELEC",
            snaps_to=["power_feeder", "facility"],
        ),
        CategoryDef(
            key="plumbing",
            label="Plumbing / water",
            keywords=["tap", "leak", "water", "toilet", "flush", "cooler", "pipe"],
            default_severity=Severity.MEDIUM,
            department="CIVIL",
            snaps_to=["water_main", "facility"],
        ),
        CategoryDef(
            key="hvac",
            label="AC / ventilation",
            keywords=["ac", "air conditioner", "cooling", "hot", "vent", "hvac"],
            default_severity=Severity.MEDIUM,
            department="ELEC",
            snaps_to=["facility"],
        ),
        CategoryDef(
            key="network",
            label="Wi-Fi / network",
            keywords=["wifi", "wi-fi", "internet", "network", "lan", "slow"],
            default_severity=Severity.MEDIUM,
            department="IT",
            snaps_to=["facility"],
        ),
        CategoryDef(
            key="cleanliness",
            label="Cleanliness",
            keywords=["dirty", "clean", "dustbin", "garbage", "washroom", "smell"],
            default_severity=Severity.LOW,
            department="HK",
            snaps_to=["facility"],
        ),
        CategoryDef(
            key="furniture",
            label="Furniture / fittings",
            keywords=["bench", "chair", "desk", "door", "window", "board", "broken"],
            default_severity=Severity.LOW,
            department="CIVIL",
            snaps_to=["facility"],
        ),
    ],
    category_relationships=[
        CategoryRelationship(
            categories=["power_outage", "hvac", "network"],
            likely_cause="fault on the block's electrical feeder taking down dependent equipment",
            implicates_node_types=["power_feeder"],
        ),
        CategoryRelationship(
            categories=["plumbing", "cleanliness"],
            likely_cause="supply line or drainage fault in the block's wet area",
            implicates_node_types=["water_main"],
        ),
    ],
    statuses=[
        StatusDef(key=IssueStatus.SUBMITTED, label="Raised", is_open=True),
        StatusDef(key=IssueStatus.ACKNOWLEDGED, label="Acknowledged", is_open=True),
        StatusDef(key=IssueStatus.ASSIGNED, label="Assigned", is_open=True),
        StatusDef(key=IssueStatus.IN_PROGRESS, label="Work in progress", is_open=True),
        StatusDef(key=IssueStatus.RESOLVED, label="Done - please confirm", is_open=False),
        StatusDef(key=IssueStatus.VERIFIED, label="Confirmed & closed", is_open=False),
        StatusDef(key=IssueStatus.REOPENED, label="Reopened", is_open=True),
    ],
    sla_hours={"critical": 4, "high": 24, "medium": 72, "low": 168},
    node_types=[
        NodeTypeDef(key="facility", label="Room / facility", criticality=0.5),
        NodeTypeDef(key="power_feeder", label="Electrical panel", criticality=0.9),
        NodeTypeDef(key="water_main", label="Water line", criticality=0.7),
        NodeTypeDef(key="junction", label="Service riser", criticality=0.75),
    ],
    departments=[
        DepartmentDef(
            code="ELEC", name="Electrical Maintenance", categories=["power_outage", "hvac"]
        ),
        DepartmentDef(code="CIVIL", name="Civil Maintenance", categories=["plumbing", "furniture"]),
        DepartmentDef(code="IT", name="IT Services", categories=["network"]),
        DepartmentDef(code="HK", name="Housekeeping", categories=["cleanliness"]),
    ],
)


PROFILES: dict[str, DomainProfileDef] = {p.key: p for p in (URBAN_WARD, CAMPUS)}
