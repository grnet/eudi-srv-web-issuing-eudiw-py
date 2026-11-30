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
"""GRNET fork: the PaSO credential_metadata_uri in each frontend's issuer
metadata (PaSO Proof Metadata section 2; DECISIONS.md D12, D13)."""

import json
from urllib.parse import urlsplit

import jwt
import pytest
from flask import Flask

from app.paso import routes as paso_routes
from app.services.frontend_metadata import build_frontend_metadata

# The fixtures of the endpoint tests: the SCA configurations, a FC signer,
# frontends fe1 and fe2, PaSO on.
from test_paso_endpoint import CARD, IBAN, IBAN_MDOC, PID, URL, paso_on, signer  # noqa: F401

PASO_CREDENTIALS = [IBAN, IBAN_MDOC, CARD]


@pytest.fixture
def frontends(paso_on):  # noqa: F811
    """The frontends with what build_frontend_metadata needs besides."""
    paso_on["authorization_server"] = {"base_url": "https://auth.test/oidc"}
    return paso_on


def _credentials(frontend_id):
    return build_frontend_metadata(frontend_id).openid_credential_issuer["credential_configurations_supported"]


def test_paso_credentials_name_their_metadata(frontends):
    credentials = _credentials("fe1")
    for credential_id in PASO_CREDENTIALS:
        assert credentials[credential_id]["credential_metadata_uri"] == f"https://issuer.test/issuer{URL}/fe1/{credential_id}"
    assert "credential_metadata_uri" not in credentials[PID]


def test_each_frontend_its_own(frontends):
    """D12: the JWT's iss is the frontend's, so is its URI."""
    assert _credentials("fe2")[IBAN]["credential_metadata_uri"].endswith(f"/fe2/{IBAN}")


def test_nothing_while_paso_is_off(frontends):
    """D13: with PaSO off, the issuer metadata is as without PaSO."""
    frontends["paso"]["enabled"] = False
    assert "credential_metadata_uri" not in json.dumps(build_frontend_metadata("fe1").openid_credential_issuer)


def test_only_what_the_frontend_publishes(frontends):
    frontends["frontend"]["frontends_config"]["fe2"]["credentials_supported"] = [IBAN]
    assert list(_credentials("fe2")) == [IBAN]

    app = Flask(__name__)
    app.register_blueprint(paso_routes.paso)
    client = app.test_client()
    assert client.get(f"{URL}/fe2/{IBAN}").status_code == 200
    assert client.get(f"{URL}/fe2/{CARD}").status_code == 404  # fe2 does not publish it
    assert client.get(f"{URL}/fe1/{CARD}").status_code == 200


def test_the_uri_serves_the_jwt_naming_it(frontends):
    """Proof Metadata 7: the wallet fetches the JWT from the URI the issuer
    metadata gives, and checks that its credential_metadata_uri is that URI."""
    app = Flask(__name__)
    app.register_blueprint(paso_routes.paso)
    client = app.test_client()

    for credential_id in PASO_CREDENTIALS:
        uri = _credentials("fe1")[credential_id]["credential_metadata_uri"]
        path = urlsplit(uri).path.removeprefix("/issuer")  # served under /issuer behind the proxy
        token = client.get(path, headers={"Accept": "application/jwt"}).get_data(as_text=True)
        assert jwt.decode(token, options={"verify_signature": False})["credential_metadata_uri"] == uri
