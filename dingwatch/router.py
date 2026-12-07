#!/usr/bin/env python3
"""Declarative zero-dependency HTTP router with typed path parameters and automatic 405 handling."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Callable

_PARAM_RE = re.compile(r"\{([a-zA-Z_][a-zA-Z0-9_]*)\}")
RouteHandler = Callable[..., Any]


@dataclass(frozen=True)
class Route:
    method: str
    template: str
    pattern: re.Pattern[str]
    handler: RouteHandler


@dataclass(frozen=True)
class RouteMatch:
    handler: RouteHandler | None
    params: dict[str, str]
    allowed_methods: tuple[str, ...] = ()


def compile_route_template(template: str) -> re.Pattern[str]:
    """Compile a path template such as '/api/items/{item_id}/ocr' into an anchored regex."""
    norm = "/" + template.strip("/") if template != "/" else "/"
    parts: list[str] = []
    last = 0
    for m in _PARAM_RE.finditer(norm):
        parts.append(re.escape(norm[last : m.start()]))
        parts.append(f"(?P<{m.group(1)}>[^/]+)")
        last = m.end()
    parts.append(re.escape(norm[last:]))
    return re.compile("^" + "".join(parts) + "$")


class Router:
    """Lightweight declarative router supporting GET/POST/PUT/PATCH/DELETE and exact Allow headers."""

    def __init__(self) -> None:
        self._routes: list[Route] = []

    def add(self, method: str, template: str, handler: RouteHandler) -> Route:
        route = Route(
            method=method.upper(),
            template=template,
            pattern=compile_route_template(template),
            handler=handler,
        )
        self._routes.append(route)
        return route

    def get(self, template: str) -> Callable[[RouteHandler], RouteHandler]:
        def _wrap(fn: RouteHandler) -> RouteHandler:
            self.add("GET", template, fn)
            return fn

        return _wrap

    def post(self, template: str) -> Callable[[RouteHandler], RouteHandler]:
        def _wrap(fn: RouteHandler) -> RouteHandler:
            self.add("POST", template, fn)
            return fn

        return _wrap

    def put(self, template: str) -> Callable[[RouteHandler], RouteHandler]:
        def _wrap(fn: RouteHandler) -> RouteHandler:
            self.add("PUT", template, fn)
            return fn

        return _wrap

    def patch(self, template: str) -> Callable[[RouteHandler], RouteHandler]:
        def _wrap(fn: RouteHandler) -> RouteHandler:
            self.add("PATCH", template, fn)
            return fn

        return _wrap

    def delete(self, template: str) -> Callable[[RouteHandler], RouteHandler]:
        def _wrap(fn: RouteHandler) -> RouteHandler:
            self.add("DELETE", template, fn)
            return fn

        return _wrap

    def resolve(self, method: str, path: str) -> RouteMatch | None:
        """Resolve method + path.

        Returns:
            - ``RouteMatch(handler=fn, params={...})`` when method and path match.
            - ``RouteMatch(handler=None, params={}, allowed_methods=(...))`` when path matches another method (405).
            - ``None`` when no route matches the path.
        """
        norm = "/" + path.strip("/") if path != "/" else "/"
        want = method.upper()
        if want == "HEAD":
            want = "GET"
        allowed: list[str] = []
        for route in self._routes:
            m = route.pattern.match(norm)
            if not m:
                continue
            if route.method == want:
                return RouteMatch(handler=route.handler, params=m.groupdict())
            if route.method not in allowed:
                allowed.append(route.method)
        if allowed:
            return RouteMatch(handler=None, params={}, allowed_methods=tuple(sorted(allowed)))
        return None
