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
"""GRNET fork: the PaSO ``credential_metadata_uri`` endpoint (PaSO Proof
Metadata section 2).

``GET /paso/credential-metadata/<frontend_id>/<credential_configuration_id>``

- ``Accept: application/jwt``: the signed credential metadata JWT.
- ``Accept: application/json``, or no ``Accept``: the plain object.
- Anything else: ``406``.
- ``Accept-Language`` selects the locales (:func:`app.paso.locale.served_locales`).

Unknown frontends, credentials that are not PaSO Credentials and those the
frontend does not publish get ``404``,
as does everything while PaSO is switched off (DECISIONS.md D13). With PaSO
on, a configuration that is not valid stops the issuer at startup.
"""

from __future__ import annotations

import logging

from flask import Blueprint, Response, abort, jsonify, request

from app.core.config import CONFIGURATION
from app.paso import metadata as paso_metadata
from app.paso.locale import served_locales
from app.services.frontend_metadata import frontend_publishes

logger = logging.getLogger(__name__)

paso = Blueprint("paso", __name__)

JSON = "application/json"
JWT = "application/jwt"


@paso.record_once
def _check_configuration(state) -> None:
    """With PaSO on, the issuer starts only with a valid PaSO configuration."""
    if paso_metadata.enabled():
        config = paso_metadata.configuration()
        logger.info("PaSO on: credential metadata for %s", ", ".join(config.credentials))


@paso.after_request
def _public(response: Response) -> Response:
    """Wallets read the metadata from any origin (no credentials)."""
    response.headers.setdefault("Access-Control-Allow-Origin", "*")
    response.headers["Vary"] = "Accept, Accept-Language"
    return response


def _media_type() -> str:
    if not request.headers.get("Accept"):
        return JSON
    best = request.accept_mimetypes.best_match([JSON, JWT])
    if best is None:
        abort(406)
    # "*/*" alone says no preference: the default (Proof Metadata 2)
    if request.accept_mimetypes[JSON] == request.accept_mimetypes[JWT]:
        return JSON
    return best


@paso.route(f"{paso_metadata.ROUTE}/<frontend_id>/<credential_configuration_id>", methods=["GET"])
def credential_metadata(frontend_id: str, credential_configuration_id: str) -> Response:
    """The credential metadata of a PaSO Credential, plain or signed."""
    if not paso_metadata.enabled():
        abort(404)
    frontends = CONFIGURATION.get("frontend", {}).get("frontends_config") or {}
    config = paso_metadata.configuration()
    if frontend_id not in frontends or credential_configuration_id not in config.credentials:
        abort(404)
    # Only for the credentials the frontend publishes, as its issuer metadata
    # (app.paso.metadata.add_metadata_uris)
    if not frontend_publishes(frontend_id)(credential_configuration_id):
        abort(404)

    media_type = _media_type()
    locales = served_locales(request.headers.get("Accept-Language"), config.locales, config.default_locale)

    if media_type == JWT:
        body = paso_metadata.signed_credential_metadata(frontend_id, credential_configuration_id, locales)
        response = Response(body, mimetype=JWT)
    else:
        response = jsonify(paso_metadata.credential_metadata(credential_configuration_id, locales))
    response.headers["Content-Language"] = ", ".join(locales)
    return response
