"""Shape of a domain profile.

A profile holds every piece of domain vocabulary and rule the app needs, so
switching profiles reconfigures the running system without a redeploy. This is
the seam that makes "domain-independent" real without building a configuration
engine - a builder UI would have cost weeks and demoed as an empty form.

Note that the rule-fallback classifier reads its keywords from here too, so the
offline path reconfigures with the profile rather than being hardcoded to civic
vocabulary.
"""

from pydantic import BaseModel, Field

from app.db.enums import IssueStatus, Severity


class CategoryDef(BaseModel):
    key: str
    label: str
    #: Keywords for the deterministic classifier used when Ollama is unavailable.
    keywords: list[str] = Field(default_factory=list)
    default_severity: Severity = Severity.MEDIUM
    #: Department code that owns this category. Drives auto-routing.
    department: str
    #: Node types a report in this category should snap to, most specific first.
    snaps_to: list[str] = Field(default_factory=list)


class CategoryRelationship(BaseModel):
    """Which categories plausibly share one physical cause.

    This is the guardrail on root-cause reasoning: the model is given these
    groupings as grounding and told not to invent relationships outside them.
    Without it, a 7B model will happily connect a pothole to a broken streetlight.
    """

    categories: list[str]
    likely_cause: str
    #: Node types that would explain the group if faulted.
    implicates_node_types: list[str] = Field(default_factory=list)


class StatusDef(BaseModel):
    key: IssueStatus
    label: str
    #: Whether the SLA clock runs in this status.
    is_open: bool = True


class DepartmentDef(BaseModel):
    code: str
    name: str
    categories: list[str] = Field(default_factory=list)


class NodeTypeDef(BaseModel):
    key: str
    label: str
    #: Default criticality for nodes of this type when seeded (0-1).
    criticality: float = 0.5


class DomainProfileDef(BaseModel):
    key: str
    name: str
    #: UI labels. The words "CRM", "case", "contact", "pipeline" and "record"
    #: must never reach the interface - this is where they get replaced.
    terminology: dict[str, str]
    categories: list[CategoryDef]
    category_relationships: list[CategoryRelationship] = Field(default_factory=list)
    statuses: list[StatusDef]
    #: Hours to resolve, keyed by severity.
    sla_hours: dict[str, int]
    node_types: list[NodeTypeDef]
    departments: list[DepartmentDef]

    def category(self, key: str) -> CategoryDef | None:
        return next((c for c in self.categories if c.key == key), None)

    def department_for(self, category_key: str) -> str | None:
        cat = self.category(category_key)
        return cat.department if cat else None

    def related_categories(self, key: str) -> set[str]:
        """Categories that may cluster with `key` because they can share a cause."""
        out: set[str] = {key}
        for rel in self.category_relationships:
            if key in rel.categories:
                out.update(rel.categories)
        return out
