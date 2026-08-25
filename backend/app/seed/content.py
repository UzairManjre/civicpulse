"""Authored demo content: reports, projects, and resolved history.

Everything here is positioned against real OSM road geometry rather than
invented coordinates - a spec says "60% of the way along RC Dutt Road, 15 m off
the centreline" and the seeder resolves that to a real point.

The content is written to make four things true at once, because a demo that
has to be explained is a demo that failed:

  * A cluster on RC Dutt Road where a pothole, waterlogging and a blocked drain
    are three departments' complaints about one broken storm drain.
  * A recurrence: the same stretch resolved three times in nine months, which is
    the "stop patching, redesign" story.
  * A project on Jetalpur Road that should intercept a new pothole report before
    the citizen wastes their time filing it.
  * Two projects overlapping on Race Course Road in geometry and in date, three
    weeks apart, which is the multi-agency conflict.

Reports are written in the register people actually use, including
Gujarati-inflected English. Reports sharing a `group` describe one physical
problem in different words - that is precisely what clustering has to survive,
and phrasing them all the same way would make the demo prove nothing.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class ReportSpec:
    text: str
    category: str
    along_road: str
    at: float
    days_ago: float
    #: Reports with the same group are the same real-world problem. Used to
    #: check clustering, not to bypass it.
    group: str | None = None
    offset_m: float = 12.0
    channel: str = "web"
    anonymous: bool = True
    verified_reporter: bool = False
    upvotes: int = 0


# --------------------------------------------------------------------------- #
# The hero cluster: one blocked drain, three departments' complaints.
# --------------------------------------------------------------------------- #

HERO = [
    ReportSpec(
        text=(
            "Big gadda has opened up on RC Dutt Road just before the underpass. "
            "My scooter almost went in yesterday evening. It has been getting "
            "worse for two weeks now."
        ),
        category="pothole",
        along_road="RC Dutt Road",
        at=0.58,
        days_ago=6,
        group="rcdutt-drain",
        verified_reporter=True,
        upvotes=7,
    ),
    ReportSpec(
        text=(
            "Water is always standing on this stretch near the underpass even "
            "when there is no rain for many days. It smells also."
        ),
        category="waterlogging",
        along_road="RC Dutt Road",
        at=0.60,
        days_ago=5,
        group="rcdutt-drain",
        upvotes=4,
    ),
    ReportSpec(
        text=(
            "Drain is choked near RC Dutt Road underpass. Dirty water coming out "
            "on the road side. Please clean urgently, mosquito problem."
        ),
        category="drainage",
        along_road="RC Dutt Road",
        at=0.62,
        days_ago=4,
        group="rcdutt-drain",
        verified_reporter=True,
        upvotes=11,
    ),
    ReportSpec(
        text="Road surface broken again near underpass, second time this year.",
        category="pothole",
        along_road="RC Dutt Road",
        at=0.57,
        days_ago=2,
        group="rcdutt-drain",
        channel="whatsapp",
        upvotes=2,
    ),
]

# --------------------------------------------------------------------------- #
# A second, genuinely different cluster - power feeder, not drainage. Proves
# clustering separates by cause rather than merging everything that is close.
# --------------------------------------------------------------------------- #

FEEDER = [
    ReportSpec(
        text="Street lights not working on Race Course Road since three nights. Very dark.",
        category="streetlight",
        along_road="Race Course Road",
        at=0.68,
        days_ago=3,
        group="racecourse-feeder",
        upvotes=6,
    ),
    ReportSpec(
        text="Signal at Chakli Circle is dead, no lights at all. Traffic is a mess in morning.",
        category="traffic_signal",
        along_road="Race Course Road",
        at=0.72,
        days_ago=3,
        group="racecourse-feeder",
        verified_reporter=True,
        upvotes=9,
    ),
    ReportSpec(
        text="Power going again and again in our building near race course since Tuesday.",
        category="power_outage",
        along_road="Race Course Road",
        at=0.65,
        days_ago=3,
        group="racecourse-feeder",
        channel="ivr",
        upvotes=3,
    ),
]

# --------------------------------------------------------------------------- #
# Background noise: unrelated singles across the ward. Without these the
# worklist has nothing to rank against and the ranking proves nothing.
# --------------------------------------------------------------------------- #

BACKGROUND = [
    ReportSpec(
        "Kachra not collected from our lane for 4 days, smell is terrible.",
        "garbage",
        "Vinoba Bhave Road",
        0.4,
        3,
        upvotes=2,
    ),
    ReportSpec(
        "Garbage bin overflowing near the market side.", "garbage", "Dandia Bazaar Road", 0.55, 2
    ),
    ReportSpec(
        "Streetlight pole no 44 not glowing since last week.", "streetlight", "Vasna Road", 0.3, 7
    ),
    ReportSpec(
        "No water supply in whole building since yesterday morning.",
        "water_supply",
        "Jetalpur Road",
        0.35,
        1,
        group="jetalpur-main",
        verified_reporter=True,
        upvotes=8,
    ),
    ReportSpec(
        "Tap water coming very slow and muddy colour last two days.",
        "water_supply",
        "Jetalpur Road",
        0.38,
        1,
        group="jetalpur-main",
        upvotes=3,
    ),
    ReportSpec(
        "Footpath fully blocked by hawkers, have to walk on the road.",
        "encroachment",
        "Dandia Bazaar Road",
        0.3,
        9,
    ),
    ReportSpec(
        "Bus shelter roof is broken and leaking, no place to stand in rain.",
        "public_transport",
        "Jetalpur Road",
        0.45,
        12,
        group="jetalpur-busstop",
    ),
    ReportSpec(
        "Small pothole coming up near Dinesh Mill turning.", "pothole", "Dinesh Mill Road", 0.5, 4
    ),
    ReportSpec(
        "Manhole cover is missing near Vasna Road corner. Someone will fall in it.",
        "drainage",
        "Vasna Road",
        0.55,
        1,
        group="vasna-drain",
        verified_reporter=True,
        upvotes=14,
    ),
    ReportSpec(
        "Drain water overflowing on Vasna road side after rain.",
        "drainage",
        "Vasna Road",
        0.58,
        2,
        group="vasna-drain",
        upvotes=4,
    ),
    ReportSpec(
        "Street light not working near Kothi road crossing.", "streetlight", "Kothi Road", 0.4, 6
    ),
    ReportSpec(
        "Road is very rough near High Tension Road, full of small gaddas.",
        "pothole",
        "High Tension Road",
        0.5,
        8,
        upvotes=5,
    ),
    ReportSpec(
        "Garbage dumped on empty plot side, nobody is picking it up.",
        "garbage",
        "Vasna-Tandalja Road",
        0.45,
        5,
    ),
    ReportSpec(
        "Water logging near Akota bridge underside every time it rains.",
        "waterlogging",
        "Akota Bridge",
        0.5,
        4,
        upvotes=6,
    ),
    ReportSpec(
        "Signal timing at Natubhai Circle is too short, jam every evening.",
        "traffic_signal",
        "Race Course Road",
        0.2,
        10,
    ),
    ReportSpec(
        "Bus stop board is missing at Jetalpur road stop.",
        "public_transport",
        "Jetalpur Road",
        0.46,
        15,
        group="jetalpur-busstop",
    ),
]

ALL_REPORTS = HERO + FEEDER + BACKGROUND


# --------------------------------------------------------------------------- #
# Resolved history - gives recurrence flagging something genuine to find.
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class HistorySpec:
    title: str
    category: str
    along_road: str
    at: float
    opened_days_ago: int
    resolved_days_ago: int
    department: str


HISTORY = [
    # The same stretch of RC Dutt Road, patched three times in nine months.
    # This is the evidence behind "this is a systemic fault, not a pothole".
    HistorySpec(
        "Pothole near RC Dutt underpass", "pothole", "RC Dutt Road", 0.58, 260, 250, "ROADS"
    ),
    HistorySpec(
        "Road surface repair, RC Dutt Road", "pothole", "RC Dutt Road", 0.59, 170, 158, "ROADS"
    ),
    HistorySpec(
        "Pothole reopened near underpass", "pothole", "RC Dutt Road", 0.57, 95, 80, "ROADS"
    ),
    HistorySpec(
        "Waterlogging cleared, RC Dutt Road",
        "waterlogging",
        "RC Dutt Road",
        0.61,
        120,
        112,
        "WATER",
    ),
    # A genuinely resolved, non-recurring issue elsewhere, for contrast.
    HistorySpec(
        "Streetlight restored, Kothi Road", "streetlight", "Kothi Road", 0.42, 60, 52, "ELECTRICAL"
    ),
    HistorySpec(
        "Garbage blackspot cleared", "garbage", "Vinoba Bhave Road", 0.5, 45, 41, "SANITATION"
    ),
]


# --------------------------------------------------------------------------- #
# Projects
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class ProjectSpec:
    name: str
    type: str
    description: str
    department: str
    along_road: str
    #: Buffer around the road centreline, in metres, forming the impact area.
    buffer_m: float
    status: str
    starts_in_days: int
    completes_in_days: int
    addresses_categories: list[str] = field(default_factory=list)
    budget_inr: float | None = None


PROJECTS = [
    # Intercept: a new pothole report on Jetalpur Road should be told this is
    # already scheduled rather than becoming a ticket nobody needed.
    ProjectSpec(
        name="Jetalpur Road resurfacing and widening",
        type="road_works",
        description=(
            "Full-depth resurfacing and widening to six lanes between Jetalpur "
            "Flyover and the Vadodara city limit, including footpath renewal."
        ),
        department="ROADS",
        along_road="Jetalpur Road",
        buffer_m=45,
        status="in_progress",
        starts_in_days=-40,
        completes_in_days=75,
        addresses_categories=["pothole", "encroachment", "public_transport"],
        budget_inr=48_500_000,
    ),
    # Conflict pair A: water department digs Race Course Road...
    ProjectSpec(
        name="Race Course Road trunk main replacement",
        type="water_works",
        description="Replacement of the 1992 trunk water main along Race Course Road.",
        department="WATER",
        along_road="Race Course Road",
        buffer_m=35,
        status="announced",
        starts_in_days=20,
        completes_in_days=110,
        addresses_categories=["water_supply"],
        budget_inr=31_000_000,
    ),
    # Conflict pair B: ...and electrical plans to dig the same road 3 weeks later.
    ProjectSpec(
        name="Race Course Road LED streetlight conversion",
        type="electrical_works",
        description=(
            "Conversion of sodium-vapour street lighting to LED with new "
            "underground cabling along Race Course Road."
        ),
        department="ELECTRICAL",
        along_road="Race Course Road",
        buffer_m=30,
        status="announced",
        starts_in_days=41,
        completes_in_days=95,
        addresses_categories=["streetlight"],
        budget_inr=12_400_000,
    ),
    ProjectSpec(
        name="Vasna Road storm drain desilting",
        type="drainage_works",
        description="Pre-monsoon desilting and repair of the Vasna Road storm drain network.",
        department="WATER",
        along_road="Vasna Road",
        buffer_m=30,
        status="completed",
        starts_in_days=-150,
        completes_in_days=-30,
        addresses_categories=["drainage", "waterlogging"],
        budget_inr=7_800_000,
    ),
]


# --------------------------------------------------------------------------- #
# People
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class UserSpec:
    name: str
    email: str
    role: str
    department: str | None = None
    is_verified: bool = False


#: Password for every seeded account is "civicpulse". Demo only, and the seeder
#: prints a warning saying so.
USERS = [
    UserSpec("Priya Mehta", "admin@vmc.gov.in", "admin"),
    UserSpec("R. K. Shah", "commissioner@vmc.gov.in", "supervisor"),
    UserSpec("Anjali Desai", "roads@vmc.gov.in", "staff", "ROADS"),
    UserSpec("Nikhil Patel", "water@vmc.gov.in", "staff", "WATER"),
    UserSpec("Farida Sheikh", "sanitation@vmc.gov.in", "staff", "SANITATION"),
    UserSpec("Vikram Joshi", "electrical@vmc.gov.in", "staff", "ELECTRICAL"),
    UserSpec("Ramesh Solanki", "field1@vmc.gov.in", "field", "ROADS"),
    UserSpec("Suresh Chauhan", "field2@vmc.gov.in", "field", "WATER"),
]

CITIZENS = [
    UserSpec("Meera Trivedi", "meera@example.com", "citizen", is_verified=True),
    UserSpec("Arjun Rana", "arjun@example.com", "citizen", is_verified=True),
    UserSpec("Sunita Bhatt", "sunita@example.com", "citizen"),
    UserSpec("Kunal Vyas", "kunal@example.com", "citizen"),
    UserSpec("Zeenat Ali", "zeenat@example.com", "citizen", is_verified=True),
    UserSpec("Harsh Modi", "harsh@example.com", "citizen"),
    UserSpec("Deepa Nair", "deepa@example.com", "citizen"),
    UserSpec("Imran Qureshi", "imran@example.com", "citizen"),
    UserSpec("Rekha Pandya", "rekha@example.com", "citizen", is_verified=True),
    UserSpec("Tarun Gohil", "tarun@example.com", "citizen"),
]


# --------------------------------------------------------------------------- #
# Root causes
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class RootCauseSpec:
    """A hypothesis attached to a cluster, and whether a human has signed it off.

    The hero cluster ships CONFIRMED so the graph already reflects the real
    fault - complaints sit on the road surface, but the drain beneath it is what
    is broken, and only a confirmed cause moves that drain into the fault set.

    The second ships PENDING on purpose: the confirm/reject gate is a live step
    in the demo, and there has to be something left to confirm.
    """

    group: str
    node_name: str
    summary: str
    explanation: str
    confidence: float
    verdict: str


ROOT_CAUSES = [
    RootCauseSpec(
        group="rcdutt-drain",
        node_name="Storm drain D-12 (Alkapuri)",
        summary="Blocked storm drain D-12 saturating the road base",
        explanation=(
            "A pothole, standing water and a choked drain within 65 m of each other "
            "on the same stretch match the drainage-failure pattern: water that "
            "cannot leave undermines the road base until the surface fails. "
            "Resurfacing alone will not hold - this stretch has already been "
            "repaired three times in nine months."
        ),
        confidence=0.88,
        verdict="confirmed",
    ),
    RootCauseSpec(
        group="racecourse-feeder",
        node_name="Power feeder PF-12 (Race Course)",
        summary="Fault on power feeder PF-12 serving this stretch",
        explanation=(
            "Dead street lighting, a dark signal head at Chakli Circle and repeated "
            "supply loss in adjacent buildings all began on the same night and all "
            "depend on the same local feeder."
        ),
        confidence=0.74,
        verdict="pending",
    ),
]
