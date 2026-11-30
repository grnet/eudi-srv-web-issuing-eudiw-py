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
"""GRNET fork: PaSO credential metadata, plain and signed (PaSO Proof
Metadata sections 2 to 4).

The ``credential_metadata`` object is the credential configuration's public
one (OID4VCI 12.2.4: ``display``, ``claims``), extended with the
``transaction_data_types`` of the credential, for the locales asked for.

The signed form is a ``credential-metadata+jwt`` signed with the key and the
certificate the credentials are signed with (DECISIONS.md D3), those of the
configured signing country (D11), so that the wallet's credential binding
check holds (Proof Metadata 6, step 6: same root CA, same leaf Subject).
Its ``iss`` is the Credential Issuer Identifier of the frontend, as in the
credentials (D12).

Each signed form is kept and served again until half its validity has passed,
then replaced (D24): Proof Metadata 4 has the Attestation Provider rotate the
JWTs before their ``exp``, and the Authorizing Party checks a presentation's
``metadata_integrity`` against the current one (Verify 3), which a JWT signed
anew on every request would never match. The issuer runs as one process, so
the JWTs are kept in memory; a restart signs new ones.
"""

from __future__ import annotations

import base64
import copy
import datetime
import threading
from typing import Any, Dict, Iterable, List, Optional, Tuple

import jwt

from app.core.config import CONFIGURATION
from app.core.state import oidc_metadata, oidc_metadata_clean
from app.paso import config as paso_config
from app.services.formatters import _country_key_entry, load_country_signing_key
from app.services.metadata import signing_algorithm
from app.utils.frontend import frontend_url

#: Proof Metadata section 4: the JOSE typ of the signed credential metadata.
JWT_TYP = "credential-metadata+jwt"
#: The route of the credential metadata, under the issuer's service URL.
ROUTE = "/paso/credential-metadata"

DEFAULT_SIGNING_COUNTRY = "FC"
DEFAULT_VALIDITY_HOURS = 24

_loaded: Optional[paso_config.PasoConfig] = None

#: The signed forms served (D24), by frontend, credential, locales, signing
#: country and validity: the JWT and its ``iat``.
_signed: Dict[Tuple[str, str, Tuple[str, ...], str, float], Tuple[str, int]] = {}
_signed_lock = threading.Lock()


def settings() -> Dict[str, Any]:
    """The ``paso`` section of the issuer configuration (may be empty)."""
    section = CONFIGURATION.get("paso") if isinstance(CONFIGURATION, dict) else None
    return section if isinstance(section, dict) else {}


def enabled() -> bool:
    """Whether PaSO is switched on (``paso.enabled: true``, DECISIONS.md D13)."""
    return settings().get("enabled") is True


def configuration() -> paso_config.PasoConfig:
    """The checked PaSO configuration, loaded once.

    Raises:
        app.paso.config.PasoConfigError: If it is not valid.
    """
    global _loaded
    if _loaded is None:
        _loaded = paso_config.load(credential_ids=oidc_metadata.get("credential_configurations_supported", {}))
    return _loaded


def metadata_uri(frontend_id: str, credential_configuration_id: str) -> str:
    """The ``credential_metadata_uri`` of a PaSO Credential (Proof Metadata 2)."""
    return f"{CONFIGURATION['service_url'].rstrip('/')}{ROUTE}/{frontend_id}/{credential_configuration_id}"


def add_metadata_uris(credentials: Dict[str, Any], frontend_id: str) -> None:
    """Gives the PaSO Credentials of a frontend's issuer metadata their
    ``credential_metadata_uri`` (Proof Metadata 2: "The Attestation Provider
    SHALL include a credential_metadata_uri in each PaSO Credential
    configuration"). Nothing while PaSO is off.

    Args:
        credentials: The frontend's ``credential_configurations_supported``
            (mutated).
        frontend_id: The frontend.
    """
    if not enabled():
        return
    for credential_configuration_id in configuration().credentials:
        if credential_configuration_id in credentials:
            credentials[credential_configuration_id]["credential_metadata_uri"] = metadata_uri(
                frontend_id, credential_configuration_id
            )


def _in_locales(entries: Any, locales: Iterable[str], fallback: Optional[str] = None) -> Any:
    """The entries of a ``display`` or ``ui_labels`` array for the locales;
    entries without a locale are defaults and kept. With a fallback locale,
    an array the cut would leave empty keeps that locale's entries instead
    (DECISIONS.md D19)."""
    wanted = set(locales)
    kept = [e for e in entries if not isinstance(e, dict) or e.get("locale") is None or e["locale"] in wanted]
    if not kept and fallback is not None:
        kept = [e for e in entries if isinstance(e, dict) and e.get("locale") == fallback]
    return kept


def _localised(value: Any, locales: List[str], fallback: Optional[str] = None) -> Any:
    """A copy of ``value`` with every ``display`` array (at any depth) cut
    to the locales (see :func:`_in_locales` for the fallback)."""
    if isinstance(value, dict):
        return {
            k: _in_locales(_localised(v, locales, fallback), locales, fallback)
            if k == "display" and isinstance(v, list)
            else _localised(v, locales, fallback)
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [_localised(v, locales, fallback) for v in value]
    return value


def credential_metadata(credential_configuration_id: str, locales: List[str]) -> Dict[str, Any]:
    """The ``credential_metadata`` object of a PaSO Credential, extended with
    ``transaction_data_types`` (Proof Metadata 3), for the locales.

    Args:
        credential_configuration_id: A PaSO Credential.
        locales: The locales to serve.

    Returns:
        The object.

    Raises:
        KeyError: If the credential is not a PaSO Credential.
    """
    config = configuration()
    supported = config.credentials[credential_configuration_id]
    public = oidc_metadata_clean.get("credential_configurations_supported", {}).get(credential_configuration_id, {})

    # The credential's own display and claim labels come from the issuer
    # metadata, which may lack some locale (the SCA credentials have English
    # only): the default locale's then (D19). The transaction data types have
    # every locale (app.paso.config).
    metadata = _localised(copy.deepcopy(public.get("credential_metadata", {})), locales, config.default_locale)
    types = {}
    for urn in supported:
        entry = _localised(copy.deepcopy(config.transaction_data_types[urn]), locales)
        if "ui_labels" in entry:
            entry["ui_labels"] = {name: _in_locales(values, locales) for name, values in entry["ui_labels"].items()}
        types[urn] = entry
    metadata["transaction_data_types"] = types
    return metadata


def credential_type(credential_configuration_id: str) -> tuple[str, str]:
    """The format and type identifier (``vct`` or ``doctype``) of a credential
    configuration (the JWT's ``format`` and ``sub``)."""
    config = oidc_metadata["credential_configurations_supported"][credential_configuration_id]
    return config["format"], config.get("vct") or config["doctype"]


def signed_credential_metadata(
    frontend_id: str,
    credential_configuration_id: str,
    locales: List[str],
    now: Optional[datetime.datetime] = None,
) -> str:
    """The signed credential metadata JWT (Proof Metadata 4): the current one,
    signed anew once half its validity has passed (D24).

    Args:
        frontend_id: The frontend, whose URL is the Credential Issuer
            Identifier (``iss``).
        credential_configuration_id: A PaSO Credential.
        locales: The locales to serve.
        now: The current time (tests).

    Returns:
        The compact JWT.
    """
    country = settings().get("signing_country") or DEFAULT_SIGNING_COUNTRY
    hours = settings().get("metadata_validity_hours") or DEFAULT_VALIDITY_HOURS
    current = now or datetime.datetime.now(datetime.timezone.utc)
    key = (frontend_id, credential_configuration_id, tuple(locales), country, float(hours))
    with _signed_lock:
        kept = _signed.get(key)
        if kept is not None and current.timestamp() < kept[1] + hours * 3600 / 2:
            return kept[0]
        token = _sign(frontend_id, credential_configuration_id, locales, country, hours, current)
        _signed[key] = (token, int(current.timestamp()))
        return token


def _sign(
    frontend_id: str,
    credential_configuration_id: str,
    locales: List[str],
    country: str,
    hours: float,
    issued: datetime.datetime,
) -> str:
    """Signs a new credential metadata JWT, issued at ``issued``."""
    format_, type_id = credential_type(credential_configuration_id)
    payload = {
        "iss": frontend_url(frontend_id),
        "sub": type_id,
        "format": format_,
        "iat": int(issued.timestamp()),
        "exp": int((issued + datetime.timedelta(hours=hours)).timestamp()),
        "credential_metadata_uri": metadata_uri(frontend_id, credential_configuration_id),
        "credential_metadata": credential_metadata(credential_configuration_id, locales),
    }
    private_key = load_country_signing_key(country)
    certificate = base64.b64encode(_country_key_entry(country)["certificate"]).decode("ascii")
    return jwt.encode(
        payload,
        private_key,
        algorithm=signing_algorithm(private_key),
        headers={"typ": JWT_TYP, "x5c": [certificate]},
    )
