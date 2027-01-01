"""Shared API throttling helpers."""

from __future__ import annotations

from rest_framework.throttling import ScopedRateThrottle


class MethodScopedRateThrottle(ScopedRateThrottle):
    """Select throttle scope based on the request method when configured."""

    def allow_request(self, request, view):
        mapping = getattr(view, "method_throttle_scopes", None)
        if isinstance(mapping, dict):
            scope = mapping.get(request.method.upper())
            if scope:
                view.throttle_scope = scope
        return super().allow_request(request, view)
