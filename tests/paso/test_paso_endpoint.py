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
"""GRNET fork: the PaSO credential_metadata_uri endpoint (app.paso.routes),
against PaSO Proof Metadata sections 2 to 4 and DECISIONS.md D3-D15."""

import base64
import copy
import json
import os

import jwt
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from flask import Flask

from app.core import state
from app.paso import config as paso_config
from app.paso import metadata as paso_metadata
from app.paso import routes as paso_routes
from app.paso.config import PasoConfigError
from app.paso.rulebooks import PAYMENT_1
from app.services.formatters import _country_key_entry
from app.services.metadata import INTERNAL_METADATA_KEYS, remove_keys
from config_helpers import set_configuration
from pki_helpers import make_cert

IBAN = "eu.webuildconsortium.sca.iban_sd_jwt"
IBAN_MDOC = "eu.webuildconsortium.sca.iban_mdoc"
CARD = "eu.webuildconsortium.sca.card_dpc_sd_jwt"
PID = "eu.europa.ec.eudi.pid_mdoc"
URL = "/paso/credential-metadata"
CREDENTIALS_DIR = os.path.join(paso_config.CONFIG_DIR, "..", "credentials_supported")


def _configurations():
    configs = {}
    for name in ("sca_iban_jwt_vc.json", "sca_iban_mdoc.json", "sca_card_dpc.json"):
        with open(os.path.join(CREDENTIALS_DIR, name), encoding="utf-8") as f:
            configs.update(json.load(f))
    configs[PID] = {"format": "mso_mdoc", "doctype": "eu.europa.ec.eudi.pid.1", "credential_metadata": {}}
    return configs


@pytest.fixture
def signer():
    """The FC document signer: a key, its certificate, and the CA's."""
    ca_key = ec.generate_private_key(ec.SECP256R1())
    ca = make_cert("Test IACA", "Test IACA", ca_key.public_key(), ca_key, ca=True)
    key = ec.generate_private_key(ec.SECP256R1())
    cert = make_cert("Test DS", "Test IACA", key.public_key(), ca_key, ca=False)
    return key, cert


@pytest.fixture
def paso_on(monkeypatch, signer):
    key, cert = signer
    config = {
        "service_url": "https://issuer.test/issuer",
        "frontend": {"default": "fe1", "frontends_config": {"fe1": {"url": "https://fe1.test"}, "fe2": {"url": "https://fe2.test"}}},
        "countries": {
            "FC": {
                "keys": {
                    "_default": {
                        "private_key": key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()),
                        "private_key_password": None,
                        "certificate": cert.public_bytes(serialization.Encoding.DER),
                    }
                }
            }
        },
        "paso": {"enabled": True},
    }
    set_configuration(monkeypatch, config)
    configs = _configurations()
    monkeypatch.setitem(state.oidc_metadata, "credential_configurations_supported", configs)
    monkeypatch.setitem(
        state.oidc_metadata_clean,
        "credential_configurations_supported",
        remove_keys(copy.deepcopy(configs), INTERNAL_METADATA_KEYS),
    )
    monkeypatch.setattr(paso_metadata, "_loaded", None)
    monkeypatch.setattr(paso_metadata, "_signed", {})
    return config


def _client():
    app = Flask(__name__)
    app.register_blueprint(paso_routes.paso)
    return app.test_client()


@pytest.fixture
def client(paso_on):
    return _client()


def _decode(token, cert):
    return jwt.decode(token, cert.public_key(), algorithms=["ES256"], options={"verify_aud": False})


# --- Signed form (Proof Metadata 4) ------------------------------------------


def test_signed_metadata(client, signer):
    _, cert = signer
    response = client.get(f"{URL}/fe1/{IBAN}", headers={"Accept": "application/jwt"})

    assert response.status_code == 200
    assert response.mimetype == "application/jwt"
    token = response.get_data(as_text=True)

    header = jwt.get_unverified_header(token)
    assert header["typ"] == "credential-metadata+jwt"
    assert header["alg"] == "ES256"
    assert "kid" not in header  # x5c-based keys: no kid
    assert header["x5c"] == [base64.b64encode(cert.public_bytes(serialization.Encoding.DER)).decode()]

    payload = _decode(token, cert)
    assert payload["iss"] == "https://fe1.test"  # D12: the frontend, as in the credentials
    assert payload["sub"] == "https://demo.eudiw.grnet.gr/issuer/credentials/sca/iban/1.0"
    assert payload["format"] == "dc+sd-jwt"
    assert payload["exp"] - payload["iat"] == 24 * 3600  # D6
    assert payload["credential_metadata_uri"] == f"https://issuer.test/issuer{URL}/fe1/{IBAN}"
    metadata = payload["credential_metadata"]
    assert list(metadata["transaction_data_types"]) == [PAYMENT_1]
    assert "display" in metadata and "claims" in metadata


def test_signed_with_the_credential_certificate(paso_on, client, signer):
    """D3, D11: the metadata JWT carries the very certificate the FC
    credentials are signed with, so Proof Metadata 6 step 6 holds (same root
    CA, same leaf Subject)."""
    token = client.get(f"{URL}/fe1/{CARD}", headers={"Accept": "application/jwt"}).get_data(as_text=True)
    leaf = base64.b64decode(jwt.get_unverified_header(token)["x5c"][0])
    assert leaf == _country_key_entry("FC")["certificate"]
    assert x509.load_der_x509_certificate(leaf).subject == signer[1].subject


def test_iss_follows_the_frontend(client, signer):
    token = client.get(f"{URL}/fe2/{IBAN}", headers={"Accept": "application/jwt"}).get_data(as_text=True)
    payload = _decode(token, signer[1])
    assert payload["iss"] == "https://fe2.test"
    assert payload["credential_metadata_uri"].endswith(f"/fe2/{IBAN}")


def test_mdoc(client, signer):
    token = client.get(f"{URL}/fe1/{IBAN_MDOC}", headers={"Accept": "application/jwt"}).get_data(as_text=True)
    payload = _decode(token, signer[1])
    assert payload["sub"] == "eu.webuildconsortium.sca.iban.1"
    assert payload["format"] == "mso_mdoc"


def test_configured_signing_country_and_lifetime(paso_on, client, signer):
    paso_on["paso"].update(metadata_validity_hours=2)
    paso_on["countries"]["XX"] = paso_on["countries"].pop("FC")
    paso_on["paso"]["signing_country"] = "XX"
    payload = _decode(client.get(f"{URL}/fe1/{IBAN}", headers={"Accept": "application/jwt"}).get_data(as_text=True), signer[1])
    assert payload["exp"] - payload["iat"] == 2 * 3600


# --- Rotation (Proof Metadata 4, Verify 3; DECISIONS.md D24) ----------------


def _at(hours):
    import datetime

    return datetime.datetime(2026, 12, 1, tzinfo=datetime.timezone.utc) + datetime.timedelta(hours=hours)


def test_same_jwt_until_half_its_validity(paso_on):
    first = paso_metadata.signed_credential_metadata("fe1", IBAN, ["en", "el"], now=_at(0))
    assert paso_metadata.signed_credential_metadata("fe1", IBAN, ["en", "el"], now=_at(11.9)) == first
    renewed = paso_metadata.signed_credential_metadata("fe1", IBAN, ["en", "el"], now=_at(12))
    assert renewed != first
    assert jwt.decode(renewed, options={"verify_signature": False})["iat"] == int(_at(12).timestamp())
    assert paso_metadata.signed_credential_metadata("fe1", IBAN, ["en", "el"], now=_at(23)) == renewed


def test_one_jwt_per_frontend_credential_and_locales(paso_on):
    base = paso_metadata.signed_credential_metadata("fe1", IBAN, ["en", "el"], now=_at(0))
    others = [
        paso_metadata.signed_credential_metadata("fe2", IBAN, ["en", "el"], now=_at(0)),
        paso_metadata.signed_credential_metadata("fe1", CARD, ["en", "el"], now=_at(0)),
        paso_metadata.signed_credential_metadata("fe1", IBAN, ["el"], now=_at(0)),
    ]
    assert len({base, *others}) == 4


def test_new_jwt_when_the_signing_settings_change(paso_on):
    first = paso_metadata.signed_credential_metadata("fe1", IBAN, ["en"], now=_at(0))
    paso_on["paso"]["metadata_validity_hours"] = 2
    second = paso_metadata.signed_credential_metadata("fe1", IBAN, ["en"], now=_at(0.5))
    assert second != first
    assert paso_metadata.signed_credential_metadata("fe1", IBAN, ["en"], now=_at(1.5)) != second  # 2 h: new after 1 h


def test_endpoint_serves_the_current_jwt(client):
    headers = {"Accept": "application/jwt", "Accept-Language": "el"}
    first = client.get(f"{URL}/fe1/{IBAN}", headers=headers).get_data(as_text=True)
    assert client.get(f"{URL}/fe1/{IBAN}", headers=headers).get_data(as_text=True) == first


# --- Plain form and content negotiation (Proof Metadata 2) ------------------


@pytest.mark.parametrize("accept", [None, "*/*", "application/json", "application/json, application/jwt"])
def test_plain_metadata(client, accept):
    headers = {"Accept": accept} if accept else {}
    response = client.get(f"{URL}/fe1/{IBAN}", headers=headers)
    assert response.status_code == 200
    assert response.mimetype == "application/json"
    body = response.json
    assert "iss" not in body  # the credential_metadata object only
    assert list(body["transaction_data_types"]) == [PAYMENT_1]


def test_jwt_preferred_by_weight(client):
    response = client.get(f"{URL}/fe1/{IBAN}", headers={"Accept": "application/json;q=0.5, application/jwt"})
    assert response.mimetype == "application/jwt"


def test_not_acceptable(client):
    assert client.get(f"{URL}/fe1/{IBAN}", headers={"Accept": "text/html"}).status_code == 406


def test_public_and_varies(client):
    response = client.get(f"{URL}/fe1/{IBAN}")
    assert response.headers["Access-Control-Allow-Origin"] == "*"
    assert response.headers["Vary"] == "Accept, Accept-Language"


# --- Locales (Proof Metadata 2, DECISIONS.md D4, D5, D15) --------------------


def _locales(body):
    """Every locale in the display arrays and ui_labels of the body."""
    found = set()

    def walk(value, key=None):
        if isinstance(value, dict):
            if "locale" in value and key in ("display", "ui_label"):
                found.add(value["locale"])
            for k, v in value.items():
                walk(v, "ui_label" if key == "ui_labels" else k)
        elif isinstance(value, list):
            for v in value:
                walk(v, key)

    walk(body)
    return found


@pytest.mark.parametrize(
    "accept_language, locales",
    [
        (None, {"en", "el"}),  # D5
        ("el-GR", {"el"}),
        ("el, en;q=0.5", {"el", "en"}),
        ("fr", {"en"}),  # D15
    ],
)
def test_locales(client, accept_language, locales):
    headers = {"Accept-Language": accept_language} if accept_language else {}
    response = client.get(f"{URL}/fe1/{IBAN}", headers=headers)
    payment = response.json["transaction_data_types"][PAYMENT_1]
    assert _locales(payment) == locales
    assert set(response.headers["Content-Language"].split(", ")) == locales


def test_greek_labels(client):
    payment = client.get(f"{URL}/fe1/{IBAN}", headers={"Accept-Language": "el"}).json["transaction_data_types"][PAYMENT_1]
    amount = next(c for c in payment["claims"] if c["path"] == ["amount"])
    assert amount["display"] == [{"locale": "el", "name": "Ποσό"}]
    assert payment["ui_labels"]["affirmative_action_label"] == [{"locale": "el", "value": "Επιβεβαίωση πληρωμής"}]


def _without_greek(value):
    """A copy of a configuration with its el display entries removed."""
    if isinstance(value, dict):
        return {
            k: [e for e in _without_greek(v) if e.get("locale") != "el"] if k == "display" else _without_greek(v)
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [_without_greek(v) for v in value]
    return value


def test_credential_labels_fall_back_to_the_default_locale(client, paso_on):
    """D19: a PaSO Credential without Greek labels, asked for Greek, keeps
    its English display and claim labels, not empty ones, while the payment
    labels are Greek."""
    configs = state.oidc_metadata_clean["credential_configurations_supported"]
    configs[IBAN] = _without_greek(configs[IBAN])
    body = client.get(f"{URL}/fe1/{IBAN}", headers={"Accept-Language": "el"}).json
    assert body["display"] and {d["locale"] for d in body["display"]} == {"en"}
    labelled = [c for c in body["claims"] if "display" in c]
    assert labelled and all(c["display"] and c["display"][0]["locale"] == "en" for c in labelled)
    amount = body["transaction_data_types"][PAYMENT_1]["claims"][1]
    assert amount["display"] == [{"locale": "el", "name": "Ποσό"}]


def test_credential_labels_in_the_locale_when_there(client):
    """The SCA credentials have Greek labels (D19/B1): asked for Greek, only
    those are served."""
    body = client.get(f"{URL}/fe1/{IBAN}", headers={"Accept-Language": "el"}).json
    assert [(d["locale"], d["name"]) for d in body["display"]] == [("el", "Βεβαίωση SCA για IBAN")]
    labelled = [c for c in body["claims"] if "display" in c]
    assert labelled and all([d["locale"] for d in c["display"]] == ["el"] for c in labelled)


def test_configuration_is_not_changed_by_a_request(client):
    client.get(f"{URL}/fe1/{IBAN}", headers={"Accept-Language": "el"})
    payment = paso_metadata.configuration().transaction_data_types[PAYMENT_1]
    assert {d["locale"] for d in payment["claims"][1]["display"]} == {"en", "el"}


# --- Not found, off, startup (DECISIONS.md D13) ------------------------------


@pytest.mark.parametrize("path", [f"/fe9/{IBAN}", f"/fe1/{PID}", "/fe1/unknown"])
def test_not_found(client, path):
    assert client.get(URL + path).status_code == 404


def test_off_by_default(paso_on):
    del paso_on["paso"]
    assert _client().get(f"{URL}/fe1/{IBAN}").status_code == 404


def test_invalid_configuration_stops_startup(paso_on, monkeypatch):
    monkeypatch.setitem(state.oidc_metadata, "credential_configurations_supported", {PID: {}})
    with pytest.raises(PasoConfigError, match="not a credential configuration"):
        _client()


def test_configuration_not_loaded_when_off(paso_on, monkeypatch):
    paso_on["paso"]["enabled"] = False
    monkeypatch.setitem(state.oidc_metadata, "credential_configurations_supported", {})
    _client()  # no error: nothing is checked while PaSO is off
    assert paso_metadata._loaded is None
