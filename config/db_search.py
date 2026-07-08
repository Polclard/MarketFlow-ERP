# -*- coding: utf-8 -*-
"""
Unicode-aware, case-insensitive text search for SQLite.

Django implements case-insensitive lookups (``icontains``, ``istartswith``,
``iexact`` …) with SQLite's built-in ``LIKE`` operator. That operator only
folds case for the ASCII letters ``A``–``Z`` — it does **not** understand that
the Cyrillic ``ј`` and ``Ј`` are the same letter. As a result a search for the
lowercase ``јаб`` never matched the stored product name ``Јаболка``; the user
had to type the capital ``Ј`` to get a hit.

Rather than patch every individual view, we fix the problem once at the source:
we replace SQLite's ``like()`` implementation with a Python one that uses
Python's Unicode-aware case folding. Every case-insensitive filter in the
application — products, POS product lookup, customers, suppliers, users, the
audit log, invoices … — then matches regardless of letter case in any language.

PostgreSQL's ``ILIKE`` is already Unicode-aware, so this shim only applies to
SQLite connections and is a no-op elsewhere.
"""

from __future__ import annotations

import re
from functools import lru_cache

from django.db.backends.signals import connection_created
from django.dispatch import receiver


@lru_cache(maxsize=1024)
def _compile_like(pattern: str, escape: str) -> "re.Pattern[str]":
    """Translate a SQL ``LIKE`` pattern into a case-insensitive regex.

    ``%`` matches any run of characters, ``_`` matches a single character, and
    an ``escape`` character makes the following ``%``/``_``/escape literal —
    exactly the escaping Django emits via ``prep_for_like_query``.
    """
    parts = ["^"]
    i = 0
    length = len(pattern)
    while i < length:
        char = pattern[i]
        if escape and char == escape:
            # The next character is a literal, even if it is % or _.
            i += 1
            parts.append(re.escape(pattern[i]) if i < length else re.escape(char))
        elif char == "%":
            parts.append(".*")
        elif char == "_":
            parts.append(".")
        else:
            parts.append(re.escape(char))
        i += 1
    parts.append(r"\Z")
    # re.IGNORECASE on a str pattern performs full Unicode case folding;
    # re.DOTALL lets % and _ match newlines, matching SQLite's semantics.
    return re.compile("".join(parts), re.IGNORECASE | re.DOTALL)


def unicode_like(pattern, value, escape=None):
    """Unicode-aware replacement for SQLite's ``like(pattern, value[, escape])``.

    SQLite calls ``like(pattern, value)`` for ``value LIKE pattern`` and
    ``like(pattern, value, escape)`` for the ``ESCAPE`` variant. Returns SQL
    ``NULL`` when either operand is ``NULL``, mirroring the built-in.
    """
    if pattern is None or value is None:
        return None
    return 1 if _compile_like(pattern, escape or "").match(str(value)) else 0


def install(connection) -> None:
    """Install the Unicode ``like()`` override on a SQLite DB-API connection."""
    if connection.vendor != "sqlite":
        return
    raw = connection.connection
    raw.create_function(
        "like", 2, lambda p, v: unicode_like(p, v), deterministic=True
    )
    raw.create_function(
        "like", 3, lambda p, v, e: unicode_like(p, v, e), deterministic=True
    )


@receiver(connection_created, dispatch_uid="marketflow_unicode_like")
def _install_on_connect(sender, connection, **kwargs):
    install(connection)


def patch_existing_connections() -> None:
    """Apply the override to any connections opened before the signal was wired."""
    from django.db import connections

    for connection in connections.all():
        if connection.connection is not None:
            install(connection)
