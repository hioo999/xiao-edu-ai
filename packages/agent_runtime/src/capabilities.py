"""Shared capability vocabulary for Starbud agent and media routing.

Keep this small package independent from HTTP, database, and provider code so
the runtime can be reused by the API, worker, and future Mandaoshe adapters.
"""

from enum import StrEnum


class Capability(StrEnum):
    TEXT = "text"
    IMAGE = "image"
    MUSIC = "music"
    VIDEO = "video"
    VOICE = "voice"
    HTML = "html"


MEDIA_CAPABILITIES = frozenset({Capability.IMAGE, Capability.MUSIC, Capability.VIDEO})
CREATIVE_CAPABILITIES = frozenset({Capability.TEXT, Capability.HTML, Capability.VOICE, *MEDIA_CAPABILITIES})


def is_creative_capability(value: str) -> bool:
    """Return whether a requested capability is supported by the shared runtime."""

    return value in CREATIVE_CAPABILITIES
