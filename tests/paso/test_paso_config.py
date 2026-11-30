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
"""GRNET fork: the PaSO configuration (app.paso.config) against the PaSO
specification and the Payment rulebook."""

import copy
import json
import os

import pytest

from app.paso import config as paso_config
from app.paso.config import PasoConfigError, check_transaction_data_type, load
from app.paso.rulebooks import PAYMENT_1, RULEBOOKS

CREDENTIALS_DIR = os.path.join(paso_config.CONFIG_DIR, "..", "credentials_supported")
LOCALES = ["en", "el"]


def _issuer_credential_ids():
    ids = []
    for name in os.listdir(CREDENTIALS_DIR):
        with open(os.path.join(CREDENTIALS_DIR, name), encoding="utf-8") as f:
            ids.extend(json.load(f))
    return ids


@pytest.fixture
def payment():
    return copy.deepcopy(load().transaction_data_types[PAYMENT_1])


# --- The configuration as shipped -------------------------------------------


def test_shipped_configuration_is_valid():
    config = load(credential_ids=_issuer_credential_ids())

    # DECISIONS.md D1, D2, D4
    assert config.locales == ["en", "el"]
    assert config.default_locale == "en"  # D15
    assert config.credentials == {
        "eu.webuildconsortium.sca.iban_sd_jwt": [PAYMENT_1],
        "eu.webuildconsortium.sca.iban_mdoc": [PAYMENT_1],
        "eu.webuildconsortium.sca.card_dpc_sd_jwt": [PAYMENT_1],
    }
    assert list(config.transaction_data_types) == [PAYMENT_1]


def test_payment_claims_are_the_rulebook_ones(payment):
    """Payment.md section 1: the claims, in its order, as it defines them."""
    rulebook = RULEBOOKS[PAYMENT_1]
    assert [c["path"] for c in payment["claims"]] == [r["path"] for r in rulebook]
    for claim, rule in zip(payment["claims"], rulebook):
        assert claim.get("mandatory", False) == rule["mandatory"]
        assert claim.get("value_type") == rule["value_type"]
        assert ("display" in claim) == rule["display"]


def test_payment_ui_labels(payment):
    labels = payment["ui_labels"]
    assert set(labels) == {"transaction_title", "affirmative_action_label", "denial_action_label", "security_hint"}
    for values in labels.values():
        assert [v["locale"] for v in values] == LOCALES


# --- What the checks turn down ----------------------------------------------


@pytest.mark.parametrize(
    "urn",
    [
        "urn:paso:sca:global:payment:01",  # leading zero
        "urn:paso:sca:global:payment",  # no version
        "urn:paso:sca:example:payment:1",  # domain neither global nor reverse DNS
        "urn:eudi:sca:payment:1",  # not PaSO
    ],
)
def test_type_identifier(payment, urn):
    with pytest.raises(PasoConfigError, match="PaSO Core 5.2"):
        check_transaction_data_type(urn, payment, LOCALES)


def test_reverse_domain_and_subtypes_are_identifiers(payment):
    del payment["claims"][-1]  # no rulebook for these types: any claims
    check_transaction_data_type("urn:paso:sca:gr.grnet:transfer:sepa:2", payment, LOCALES)


def test_value_type_needs_display(payment):
    payment["claims"][0]["value_type"] = "url"
    with pytest.raises(PasoConfigError, match="without display"):
        check_transaction_data_type(PAYMENT_1, payment, LOCALES)


def test_unknown_value_type(payment):
    payment["claims"][1]["value_type"] = "money"
    with pytest.raises(PasoConfigError, match="unknown value_type"):
        check_transaction_data_type(PAYMENT_1, payment, LOCALES)


def test_template_value_types_are_known(payment):
    payment["claims"][2]["value_type"] = "template:mini_markdown"
    # Known to PaSO View, but not what the rulebook says for payee.name
    with pytest.raises(PasoConfigError, match="rulebook"):
        check_transaction_data_type(PAYMENT_1, payment, LOCALES)


def test_label_only_cannot_be_mandatory(payment):
    payment["claims"].append({"path": ["note"], "mandatory": True, "value_type": "label_only", "display": [{"locale": "en", "name": "x"}, {"locale": "el", "name": "x"}]})
    with pytest.raises(PasoConfigError, match="label_only"):
        check_transaction_data_type(PAYMENT_1, payment, LOCALES)


def test_every_locale_is_displayed(payment):
    payment["claims"][1]["display"] = payment["claims"][1]["display"][:1]
    with pytest.raises(PasoConfigError, match="no display entry for el"):
        check_transaction_data_type(PAYMENT_1, payment, LOCALES)


def test_ui_labels(payment):
    del payment["ui_labels"]["affirmative_action_label"]
    with pytest.raises(PasoConfigError, match="affirmative_action_label"):
        check_transaction_data_type(PAYMENT_1, payment, LOCALES)


def test_ui_labels_in_every_locale(payment):
    payment["ui_labels"]["security_hint"].pop()
    with pytest.raises(PasoConfigError, match="security_hint has no entry for el"):
        check_transaction_data_type(PAYMENT_1, payment, LOCALES)


def test_rulebook_order(payment):
    payment["claims"][1], payment["claims"][2] = payment["claims"][2], payment["claims"][1]
    with pytest.raises(PasoConfigError, match="order"):
        check_transaction_data_type(PAYMENT_1, payment, LOCALES)


def test_rulebook_claims_are_all_there(payment):
    del payment["claims"][3]
    with pytest.raises(PasoConfigError, match="missing"):
        check_transaction_data_type(PAYMENT_1, payment, LOCALES)


@pytest.mark.parametrize(
    "change, message",
    [
        (lambda c: c[1].update(mandatory=False), "mandatory must be true"),
        (lambda c: c[1].update(value_type="iso_currency"), "value_type must be 'iso_currency_amount'"),
        (lambda c: c[3].update(display=[{"locale": "en", "name": "Id"}, {"locale": "el", "name": "Id"}]), "is not displayed"),
    ],
)
def test_rulebook_definitions(payment, change, message):
    change(payment["claims"])
    with pytest.raises(PasoConfigError, match=message):
        check_transaction_data_type(PAYMENT_1, payment, LOCALES)


def test_more_claims_only_internal(payment):
    payment["claims"].append({"path": ["reference"]})
    check_transaction_data_type(PAYMENT_1, payment, LOCALES)

    payment["claims"][-1]["display"] = [{"locale": "en", "name": "Ref"}, {"locale": "el", "name": "Ref"}]
    with pytest.raises(PasoConfigError, match="only be internal"):
        check_transaction_data_type(PAYMENT_1, payment, LOCALES)


def _write(tmp_path, credentials, types):
    (tmp_path / "transaction_data_types").mkdir()
    (tmp_path / "credentials.json").write_text(json.dumps(credentials))
    (tmp_path / "transaction_data_types" / "t.json").write_text(json.dumps(types))
    return str(tmp_path)


def test_unknown_credential(tmp_path, payment):
    directory = _write(tmp_path, {"locales": LOCALES, "default_locale": "en", "credentials": {"nope": {"transaction_data_types": [PAYMENT_1]}}}, {PAYMENT_1: payment})
    with pytest.raises(PasoConfigError, match="not a credential configuration"):
        load(directory, credential_ids=["sca"])


def test_credential_type_without_entry(tmp_path, payment):
    directory = _write(tmp_path, {"locales": LOCALES, "default_locale": "en", "credentials": {"sca": {"transaction_data_types": ["urn:paso:sca:global:mandate:1"]}}}, {PAYMENT_1: payment})
    with pytest.raises(PasoConfigError, match="has no transaction_data_types entry"):
        load(directory, credential_ids=["sca"])


def test_default_locale_is_served(tmp_path, payment):
    directory = _write(tmp_path, {"locales": LOCALES, "default_locale": "fr", "credentials": {}}, {PAYMENT_1: payment})
    with pytest.raises(PasoConfigError, match="default_locale"):
        load(directory)


def test_locales_required(tmp_path, payment):
    directory = _write(tmp_path, {"credentials": {}}, {PAYMENT_1: payment})
    with pytest.raises(PasoConfigError, match="locales"):
        load(directory)
