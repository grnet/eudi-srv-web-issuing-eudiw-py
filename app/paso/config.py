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
"""GRNET fork: the PaSO credential metadata configuration, loaded and checked.

``app/metadata_config/paso``:

- ``credentials.json``: the PaSO Credentials (the credential configurations
  served with signed PaSO credential metadata), the transaction data types
  each supports, the locales served, and the default locale (served alone
  when a wallet asks for none of the locales, DECISIONS.md D15).
- ``transaction_data_types/*.json``: ``{type URN: {"claims", "ui_labels"}}``,
  the ``transaction_data_types`` entries of PaSO Proof Metadata section 3.

:func:`load` refuses a configuration that breaks the specification or a
rulebook (:class:`PasoConfigError`), so that the issuer never serves it.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Mapping, Optional

from app.paso.rulebooks import RULEBOOKS, UI_LABELS, VALUE_TYPES

CONFIG_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "metadata_config", "paso")

#: PaSO Core 5.2: urn:paso:sca:<domain>:<suffix>:<version>. The domain is
#: "global" or a reverse domain name; the suffix one or more segments; the
#: version a positive integer without leading zeros, the last segment.
_SEGMENT = r"[A-Za-z0-9_-]+"
TYPE_URN = re.compile(rf"^urn:paso:sca:(global|{_SEGMENT}(\.{_SEGMENT})+)(:{_SEGMENT})+:[1-9][0-9]*$")


class PasoConfigError(ValueError):
    """The PaSO configuration breaks the specification or a rulebook."""


@dataclass(frozen=True)
class PasoConfig:
    """The checked PaSO configuration.

    Attributes:
        locales: The locales served, in the order of preference of the issuer.
        default_locale: One of ``locales``.
        credentials: Credential configuration id -> the transaction data
            type URNs it supports.
        transaction_data_types: Type URN -> its ``transaction_data_types``
            entry (``claims``, ``ui_labels``).
    """

    locales: List[str]
    default_locale: str
    credentials: Dict[str, List[str]]
    transaction_data_types: Dict[str, Dict[str, Any]]


def load(config_dir: str = CONFIG_DIR, credential_ids: Optional[Iterable[str]] = None) -> PasoConfig:
    """Loads and checks the PaSO configuration.

    Args:
        config_dir: Directory of ``credentials.json`` and
            ``transaction_data_types/``.
        credential_ids: The issuer's credential configuration ids; when
            given, every PaSO Credential must be one of them.

    Returns:
        The configuration.

    Raises:
        PasoConfigError: What is wrong, for the first problem found.
    """
    with open(os.path.join(config_dir, "credentials.json"), encoding="utf-8") as f:
        credentials_file = json.load(f)

    types: Dict[str, Dict[str, Any]] = {}
    types_dir = os.path.join(config_dir, "transaction_data_types")
    for name in sorted(os.listdir(types_dir)):
        if name.endswith(".json"):
            with open(os.path.join(types_dir, name), encoding="utf-8") as f:
                for urn, entry in json.load(f).items():
                    if urn in types:
                        raise PasoConfigError(f"{urn} is defined twice ({name})")
                    types[urn] = entry

    locales = credentials_file.get("locales") or []
    if not locales or not all(isinstance(locale, str) and locale for locale in locales):
        raise PasoConfigError("credentials.json: locales must list at least one language tag")
    default_locale = credentials_file.get("default_locale")
    if default_locale not in locales:
        raise PasoConfigError("credentials.json: default_locale must be one of locales")

    for urn, entry in types.items():
        check_transaction_data_type(urn, entry, locales)

    credentials: Dict[str, List[str]] = {}
    known = set(credential_ids) if credential_ids is not None else None
    for credential_id, settings in (credentials_file.get("credentials") or {}).items():
        if known is not None and credential_id not in known:
            raise PasoConfigError(f"{credential_id} is not a credential configuration of this issuer")
        supported = settings.get("transaction_data_types") or []
        if not supported:
            raise PasoConfigError(f"{credential_id} supports no transaction data type")
        for urn in supported:
            if urn not in types:
                raise PasoConfigError(f"{credential_id}: {urn} has no transaction_data_types entry")
        credentials[credential_id] = list(supported)

    return PasoConfig(locales=list(locales), default_locale=default_locale, credentials=credentials, transaction_data_types=types)


def check_transaction_data_type(urn: str, entry: Mapping[str, Any], locales: List[str]) -> None:
    """Checks a ``transaction_data_types`` entry.

    - Its key follows PaSO Core 5.2.
    - Proof Metadata 3.1: ``value_type`` only on claims with a ``display``
      array, and one of PaSO View section 3; every displayed claim has a
      ``display`` entry for each locale served.
    - View section 3: a ``label_only`` claim is not mandatory.
    - Proof Metadata 3.2: ``ui_labels`` values have a ``value``, for each
      locale served; a confirmation label is there (needed by wallets
      without a dedicated UI, Proof Metadata section 3).
    - The type's rulebook (:data:`app.paso.rulebooks.RULEBOOKS`): its claims,
      in its order, as it defines them; more claims only without
      ``display``.

    Args:
        urn: The transaction data type identifier.
        entry: Its ``claims`` and ``ui_labels``.
        locales: The locales served.

    Raises:
        PasoConfigError: What is wrong.
    """
    if not TYPE_URN.match(urn):
        raise PasoConfigError(f"{urn} is not a PaSO transaction data type identifier (PaSO Core 5.2)")

    claims = entry.get("claims")
    if not isinstance(claims, list) or not claims:
        raise PasoConfigError(f"{urn}: claims must be a non-empty array")

    for claim in claims:
        _check_claim(urn, claim, locales)

    _check_ui_labels(urn, entry.get("ui_labels"), locales)

    rulebook = RULEBOOKS.get(urn)
    if rulebook is not None:
        _check_against_rulebook(urn, claims, rulebook)


def _check_claim(urn: str, claim: Mapping[str, Any], locales: List[str]) -> None:
    path = claim.get("path")
    if not isinstance(path, list) or not path or not all(isinstance(s, str) or s is None for s in path):
        raise PasoConfigError(f"{urn}: a claim has no valid path: {claim!r}")
    where = f"{urn} {path}"

    display = claim.get("display")
    value_type = claim.get("value_type")
    if value_type is not None:
        if display is None:
            raise PasoConfigError(f"{where}: value_type on a claim without display (Proof Metadata 3.1)")
        if not _known_value_type(value_type):
            raise PasoConfigError(f"{where}: unknown value_type {value_type!r} (PaSO View 3)")
        if value_type == "label_only" and claim.get("mandatory"):
            raise PasoConfigError(f"{where}: a label_only claim cannot be mandatory (PaSO View 3)")

    if display is not None:
        if not isinstance(display, list) or not display:
            raise PasoConfigError(f"{where}: display must be a non-empty array")
        for item in display:
            if not item.get("name"):
                raise PasoConfigError(f"{where}: a display entry has no name")
            display_type = item.get("display_type")
            if display_type is not None and not _known_value_type(display_type):
                raise PasoConfigError(f"{where}: unknown display_type {display_type!r} (Proof Metadata 3.1)")
        missing = [locale for locale in locales if locale not in {item.get("locale") for item in display}]
        if missing:
            raise PasoConfigError(f"{where}: no display entry for {', '.join(missing)}")


def _check_ui_labels(urn: str, ui_labels: Any, locales: List[str]) -> None:
    if not isinstance(ui_labels, dict) or "affirmative_action_label" not in ui_labels:
        raise PasoConfigError(f"{urn}: ui_labels needs an affirmative_action_label (Proof Metadata 3)")
    for name, values in ui_labels.items():
        if name not in UI_LABELS:
            # Rulebooks may define more; none of ours does yet
            raise PasoConfigError(f"{urn}: unknown UI label {name!r} (Proof Metadata 3.2)")
        if not isinstance(values, list) or not all(isinstance(v, dict) and v.get("value") for v in values):
            raise PasoConfigError(f"{urn}: ui_labels.{name} entries need a value")
        for v in values:
            if v.get("value_type") is not None and not _known_value_type(v["value_type"]):
                raise PasoConfigError(f"{urn}: ui_labels.{name}: unknown value_type {v['value_type']!r}")
        missing = [locale for locale in locales if locale not in {v.get("locale") for v in values}]
        if missing:
            raise PasoConfigError(f"{urn}: ui_labels.{name} has no entry for {', '.join(missing)}")


def _check_against_rulebook(urn: str, claims: List[Mapping[str, Any]], rulebook: List[Dict[str, Any]]) -> None:
    by_path = {tuple(rule["path"]): rule for rule in rulebook}
    order = [tuple(c["path"]) for c in claims if tuple(c["path"]) in by_path]

    missing = [list(p) for p in by_path if p not in order]
    if missing:
        raise PasoConfigError(f"{urn}: claims of the rulebook missing: {missing}")
    if order != [tuple(rule["path"]) for rule in rulebook]:
        raise PasoConfigError(f"{urn}: the claims are not in the order of the rulebook")

    for claim in claims:
        path = tuple(claim["path"])
        rule = by_path.get(path)
        if rule is None:
            if "display" in claim:
                raise PasoConfigError(f"{urn} {list(path)}: a claim the rulebook lacks can only be internal (no display)")
            continue
        if bool(claim.get("mandatory", False)) != rule["mandatory"]:
            raise PasoConfigError(f"{urn} {list(path)}: mandatory must be {str(rule['mandatory']).lower()} (rulebook)")
        if claim.get("value_type") != rule["value_type"]:
            raise PasoConfigError(f"{urn} {list(path)}: value_type must be {rule['value_type']!r} (rulebook)")
        if ("display" in claim) != rule["display"]:
            state = "is displayed" if rule["display"] else "is not displayed"
            raise PasoConfigError(f"{urn} {list(path)}: the claim {state} (rulebook)")


def _known_value_type(value_type: str) -> bool:
    if value_type.startswith("template:"):
        return value_type[len("template:") :] in VALUE_TYPES
    return value_type in VALUE_TYPES
