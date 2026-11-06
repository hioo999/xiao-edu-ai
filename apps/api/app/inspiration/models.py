from dataclasses import dataclass, field


# Platform-level scope marker. A case that carries this scope is visible to every
# organization, which is how the built-in inspiration seeds are published.
PLATFORM_SCOPE = "*"


@dataclass(frozen=True)
class InspirationCase:
    case_id: str
    title: str
    grade_range: tuple[int, int]
    interests: set[str]
    difficulty: str
    duration_minutes: int
    approved_organization_ids: set[str] = field(default_factory=set)
    prompt: str = ""
    capability: str = "text"
    attachment_id: str = ""
    attachment_filename: str = ""


def is_visible_to(case: InspirationCase, organization_id: str) -> bool:
    """Returns whether ``case`` is approved for the given organization.

    Platform-scope cases (see :data:`PLATFORM_SCOPE`) are visible everywhere,
    otherwise the organization id must be explicitly approved on the case.
    """
    approved = case.approved_organization_ids
    return PLATFORM_SCOPE in approved or organization_id in approved
