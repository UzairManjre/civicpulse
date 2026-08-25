"""Prompt construction.

Prompts are built from the active domain profile, never hardcoded: switching to
the campus profile has to change what the model is asked about, or the profile
switch is cosmetic.

Two habits throughout:
* Enumerate the legal values inline. Constrained decoding guarantees the *shape*
  of the output, not that a string field holds a key we recognise.
* Tell the model what it may not infer. A 7B model will connect a pothole to a
  broken streetlight if nothing stops it, which is exactly the hallucinated
  root cause that would destroy trust in the prioritisation.
"""

from app.profiles.schema import DomainProfileDef

CLASSIFY_SYSTEM = (
    "You classify civic infrastructure reports for a municipal operations system. "
    "You answer only with the requested structured object. "
    "Judge severity by physical danger and disruption, not by how upset the "
    "reporter sounds. An injury risk or a blocked emergency route is critical; "
    "cosmetic damage is low."
)


def classify_prompt(profile: DomainProfileDef, description: str, has_photo: bool = False) -> str:
    lines = [f"- {c.key}: {c.label}" for c in profile.categories]
    catalogue = "\n".join(lines)
    photo_note = (
        "\nAn attached photo is provided. Use it as primary evidence where it disagrees "
        "with the text."
        if has_photo
        else ""
    )
    return (
        f"Classify this report into exactly one category.\n\n"
        f"Valid category keys (use the key, not the label):\n{catalogue}\n\n"
        f"Severity scale:\n"
        f"- critical: immediate danger to life, or a service failure affecting a whole area\n"
        f"- high: unsafe or blocking, will worsen quickly if left\n"
        f"- medium: real disruption, not dangerous today\n"
        f"- low: cosmetic or minor inconvenience\n"
        f"{photo_note}\n\n"
        f'Report text:\n"""\n{description.strip()}\n"""\n\n'
        f"If the text fits no category well, choose the closest and say so in your reasoning."
    )


ROOT_CAUSE_SYSTEM = (
    "You are an infrastructure analyst for a municipal operations system. "
    "Several reports near each other may share one physical cause. Your job is to "
    "name that cause, or to say plainly that the evidence does not support one. "
    "A wrong confident answer is far worse than an honest 'uncertain' - a ward "
    "officer will act on what you write."
)


def root_cause_prompt(
    profile: DomainProfileDef,
    reports: list[dict],
    node_context: str | None = None,
) -> str:
    """`reports`: dicts with keys category, description, created_at, distance_m."""
    evidence = "\n".join(
        f"{i}. [{r['category']}] {r['description'].strip()[:220]} "
        f"({r.get('distance_m', 0):.0f} m away, {r.get('created_at', 'unknown time')})"
        for i, r in enumerate(reports, start=1)
    )

    # The guardrail: the model may only reason within relationships the domain
    # says are physically plausible.
    def _pattern(rel) -> str:
        line = f"- {' + '.join(rel.categories)} -> often caused by {rel.likely_cause}"
        if rel.implicates_node_types:
            line += f" (check: {', '.join(rel.implicates_node_types)})"
        return line

    known = "\n".join(_pattern(rel) for rel in profile.category_relationships)
    node_types = ", ".join(nt.key for nt in profile.node_types)
    context_block = f"\nNearby infrastructure:\n{node_context}\n" if node_context else ""

    return (
        f"{len(reports)} reports were filed close together in space and time.\n\n"
        f"Reports:\n{evidence}\n"
        f"{context_block}\n"
        f"Known cause patterns for this domain - you may only propose a shared cause "
        f"that follows one of these patterns:\n{known}\n\n"
        f"Valid values for implicated_node_type: {node_types}, or null.\n\n"
        f"If these reports do not match any pattern above, or they look like unrelated "
        f"problems that happen to be nearby, set is_uncertain to true and say so. "
        f"Do not invent a connection to make the reports fit."
    )


PHOTO_CHECK_SYSTEM = (
    "You verify that a photo attached to a civic report shows what the report claims. "
    "Be generous: poor lighting, odd angles, and partial views are normal from phone "
    "cameras in the field. Only flag a mismatch when the image clearly shows something "
    "unrelated - a selfie, a screenshot, an indoor scene for an outdoor complaint. "
    "Wrongly rejecting a real complaint is a worse outcome than accepting a bad photo."
)


def photo_check_prompt(category_label: str, description: str) -> str:
    return (
        f"The reporter filed this as: {category_label}\n"
        f'They wrote: "{description.strip()[:300]}"\n\n'
        f"Does the attached photo plausibly show this?"
    )


WORK_ORDER_SYSTEM = (
    "You draft field work orders for municipal maintenance crews. "
    "Write concrete, checkable actions a crew can follow on site. "
    "No preamble, no rationale, no safety boilerplate."
)


def work_order_prompt(
    issue_title: str, category_label: str, reports: list[dict], root_cause: str | None
) -> str:
    evidence = "\n".join(f"- {r['description'].strip()[:180]}" for r in reports[:6])
    cause = f"\nConfirmed root cause: {root_cause}\n" if root_cause else ""
    return (
        f"Issue: {issue_title}\n"
        f"Category: {category_label}\n"
        f"{cause}\n"
        f"Reported by citizens:\n{evidence}\n\n"
        f"Draft the work order."
    )
