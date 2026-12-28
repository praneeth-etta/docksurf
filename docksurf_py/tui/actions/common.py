"""Small helpers shared across more than one actions submodule."""

from typing import Any

from docksurf_py.core.models import Image

_PROJECT_HINT = "Select a Compose project (or one of its containers) first"
CONTAINER_TAB_HINT = "Switch to the Containers tab and select a container"


def _display_name(item: Any) -> str:
    """Human-readable name for an inspect-modal title/notification."""
    if isinstance(item, Image):
        return f"{item.repository}:{item.tag}"
    return getattr(item, "name", str(item))
