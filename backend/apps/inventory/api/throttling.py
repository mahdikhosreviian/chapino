"""Method-aware scoped throttle for endpoints that mix read and write scopes."""

from __future__ import annotations

from rest_framework.throttling import ScopedRateThrottle


class MethodScopedRateThrottle(ScopedRateThrottle):
    """Use the view's method_throttle_scopes mapping when present."""

    def allow_request(self, request, view):
        mapping = getattr(view, "method_throttle_scopes", None)
        if isinstance(mapping, dict):
            scope = mapping.get(request.method)
            if scope:
                view.throttle_scope = scope
        return super().allow_request(request, view)
