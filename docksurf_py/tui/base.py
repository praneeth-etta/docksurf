"""The mixins' base class.

Every mixin composed into `DockSurfApp` reaches for state and methods that only
exist on the composed app. Under mypy its base is `AppContext` (tui/app.py), so
those are type-checked; at runtime it is plain `object`.
"""

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from docksurf_py.tui.app import AppContext

    MixinBase = AppContext
else:
    MixinBase = object
