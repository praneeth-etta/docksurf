"""Key bindings stay coherent: no key bound twice, and every binding is described
(so `?` and `^p` list it) and resolves to a real action."""

import unittest
from collections import Counter

from docksurf_py.tui.app import DockSurfApp, binding_triples


def _keys(key: str) -> list[str]:
    """A binding's keys (`"a,b"` binds two)."""
    return [k.strip() for k in key.split(",")]


def _pairs(bindings) -> list[tuple[str, str]]:
    return [
        (k, action) for key, action, _ in binding_triples(bindings) for k in _keys(key)
    ]


class AppBindingTests(unittest.TestCase):
    def test_no_key_is_bound_twice(self) -> None:
        counts = Counter(k for k, _ in _pairs(DockSurfApp.BINDINGS))
        self.assertEqual({k: n for k, n in counts.items() if n > 1}, {})

    def test_no_action_is_bound_to_two_keys_with_different_descriptions(self) -> None:
        seen: dict[str, set[str]] = {}
        for _key, action, description in binding_triples(DockSurfApp.BINDINGS):
            seen.setdefault(action, set()).add(description)
        self.assertEqual({a: d for a, d in seen.items() if len(d) > 1}, {})

    def test_every_binding_is_described(self) -> None:
        """No description means it is missing from `?` and `^p`."""
        missing = [
            (key, action)
            for key, action, description in binding_triples(DockSurfApp.BINDINGS)
            if not description
        ]
        self.assertEqual(missing, [])

    def test_every_binding_resolves_to_an_action(self) -> None:
        """The palette skips an action with no `action_*` method, silently."""
        missing = [
            action
            for _key, action, _ in binding_triples(DockSurfApp.BINDINGS)
            if not callable(getattr(DockSurfApp, f"action_{action}", None))
        ]
        self.assertEqual(missing, [])


if __name__ == "__main__":
    unittest.main()
