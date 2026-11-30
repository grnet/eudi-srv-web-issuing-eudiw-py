# coding: latin-1
###############################################################################
# Copyright (c) 2026 European Commission
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#    http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#
###############################################################################
"""GRNET fork: locale selection for the PaSO credential metadata.

PaSO Core 7.2 and View section 4 select locales by the Lookup scheme of
RFC 4647 section 3.4; Proof Metadata section 2 has the Attestation Provider
serve "at least the first supported locale from the Accept-Language header".
"""

from __future__ import annotations

from typing import Iterable, List, Optional


def lookup(language_range: str, available: Iterable[str]) -> Optional[str]:
    """RFC 4647 3.4 Lookup: the available tag matching the language range,
    which is shortened subtag by subtag (dropping a single-character subtag
    left at the end with it) until it matches.

    Args:
        language_range: A language range, e.g. ``de-CH-1996``. ``*`` matches
            nothing here (the caller decides what it means).
        available: The available language tags.

    Returns:
        The matching available tag, as written there, or ``None``.
    """
    tags = {tag.lower(): tag for tag in available}
    subtags = [s for s in language_range.strip().lower().split("-") if s]
    if not subtags or subtags == ["*"]:
        return None
    while subtags:
        candidate = "-".join(subtags)
        if candidate in tags:
            return tags[candidate]
        subtags.pop()
        if subtags and len(subtags[-1]) == 1:
            subtags.pop()
    return None


def accept_language(header: Optional[str]) -> List[str]:
    """The language ranges of an ``Accept-Language`` header (RFC 9110
    12.5.4), by decreasing weight; ranges of weight 0 are left out.

    Args:
        header: The header value, or ``None``.

    Returns:
        The language ranges, highest weight first (header order on ties).
    """
    ranges = []
    for position, item in enumerate((header or "").split(",")):
        parts = [p.strip() for p in item.split(";")]
        if not parts[0]:
            continue
        weight = 1.0
        for parameter in parts[1:]:
            name, _, value = parameter.partition("=")
            if name.strip().lower() == "q":
                try:
                    weight = float(value)
                except ValueError:
                    weight = 0.0
        if weight > 0:
            ranges.append((-weight, position, parts[0]))
    return [language_range for _, _, language_range in sorted(ranges)]


def served_locales(header: Optional[str], available: List[str], default: str) -> List[str]:
    """The locales to serve for an ``Accept-Language`` header.

    Every available locale the header's ranges select by Lookup, in the order
    of the header; a ``*`` range adds the ones not selected yet.

    - No header (DECISIONS.md D5): every available locale, in configured order.
    - A header none of whose ranges matches (D15): the default locale alone.

    Args:
        header: The ``Accept-Language`` value, or ``None``.
        available: The locales served (configured order).
        default: The default locale, one of ``available``.

    Returns:
        A non-empty list of locales from ``available``.
    """
    ranges = accept_language(header)
    if not ranges:
        return list(available)
    chosen: List[str] = []
    for language_range in ranges:
        matches = available if language_range == "*" else [lookup(language_range, available)]
        for match in matches:
            if match and match not in chosen:
                chosen.append(match)
    return chosen or [default]
