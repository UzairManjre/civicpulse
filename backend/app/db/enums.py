"""Domain enumerations.

These are stored as VARCHAR + CHECK constraint rather than native PG enums:
altering a native enum requires a migration dance that buys us nothing at
prototype scale, and the domain profile can extend the *displayed* set without
touching the database.
"""

from enum import StrEnum


class UserRole(StrEnum):
    CITIZEN = "citizen"
    STAFF = "staff"  # department officer working the queue
    FIELD = "field"  # field crew: work orders only
    SUPERVISOR = "supervisor"  # receives escalations
    ADMIN = "admin"


class Channel(StrEnum):
    WEB = "web"
    APP = "app"
    WHATSAPP = "whatsapp"
    IVR = "ivr"
    FIELD = "field"


class IssueStatus(StrEnum):
    """Lifecycle of the staff unit of work.

    RESOLVED is a *claim* by the department, not a closure. Only the reporter
    can move an issue to VERIFIED - that transfer of closure authority is the
    difference between this and a generic CRM case.
    """

    SUBMITTED = "submitted"
    ACKNOWLEDGED = "acknowledged"
    ASSIGNED = "assigned"
    IN_PROGRESS = "in_progress"
    RESOLVED = "resolved"
    VERIFIED = "verified"
    REOPENED = "reopened"


#: Statuses where the SLA clock is still running.
OPEN_ISSUE_STATUSES = (
    IssueStatus.SUBMITTED,
    IssueStatus.ACKNOWLEDGED,
    IssueStatus.ASSIGNED,
    IssueStatus.IN_PROGRESS,
    IssueStatus.REOPENED,
)


class Severity(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


#: Severity is the *base* tier. Upvotes and blast radius reorder within a tier but
#: can never let a low-danger issue outrank a high-danger one.
SEVERITY_RANK = {
    Severity.LOW: 1,
    Severity.MEDIUM: 2,
    Severity.HIGH: 3,
    Severity.CRITICAL: 4,
}


class ClassifiedBy(StrEnum):
    LLM = "llm"
    RULES = "rules"  # deterministic fallback - Ollama unreachable or AI_ENABLED=false
    HUMAN = "human"  # staff corrected the classification


class NodeType(StrEnum):
    JUNCTION = "junction"
    ROAD_SEGMENT = "road_segment"
    DRAIN = "drain"
    WATER_MAIN = "water_main"
    POWER_FEEDER = "power_feeder"
    TRANSIT_STOP = "transit_stop"
    STREETLIGHT = "streetlight"
    FACILITY = "facility"  # used by the campus domain profile


class DependencyType(StrEnum):
    """Semantics of an edge: source failing degrades target."""

    DRAINS_TO = "drains_to"
    FEEDS = "feeds"
    CARRIES = "carries"  # a road carries a transit route
    SERVES = "serves"
    SUPPORTS = "supports"
    ADJACENT_TO = "adjacent_to"


class RootCauseVerdict(StrEnum):
    PENDING = "pending"
    CONFIRMED = "confirmed"
    REJECTED = "rejected"
    EDITED = "edited"


class WorkOrderStatus(StrEnum):
    OPEN = "open"
    IN_PROGRESS = "in_progress"
    DONE = "done"
    CANCELLED = "cancelled"


class ProjectStatus(StrEnum):
    ANNOUNCED = "announced"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class ActorType(StrEnum):
    USER = "user"
    SYSTEM = "system"
    AI = "ai"


class Visibility(StrEnum):
    PUBLIC = "public"
    INTERNAL = "internal"


class AITaskType(StrEnum):
    CLASSIFY = "classify"
    ROOT_CAUSE = "root_cause"
    PHOTO_CHECK = "photo_check"
    WORK_ORDER_DRAFT = "work_order_draft"
