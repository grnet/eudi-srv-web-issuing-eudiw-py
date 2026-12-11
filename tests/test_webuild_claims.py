# coding: latin-1
###############################################################################
# Copyright (c) 2023 European Commission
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
"""GRNET fork: the WE BUILD rulebooks' claims (app.services.webuild_claims) and
the form data check (app.services.dynamic_formatter.check_form_data)."""

import datetime
import uuid
from unittest.mock import patch

import pytest

from app.services.dynamic_formatter import check_form_data, update_dates_and_special_claims
from app.services.webuild_claims import (
    check_presence_conditions,
    checked_iban,
    mask_iban,
    national_bank_code,
    shape_claims,
)

MOCK_TODAY = datetime.date(2026, 1, 1)


# --- issuer claims, through update_dates_and_special_claims ---


class TestIssuerClaims:
    def test_we_build_issuer_data(self):
        """sub is generated; account provider and issuing country come from
        the issuer configuration."""
        provider = {"provider_name": "Bank", "bic_swift": "TESTGRAA"}
        config = {"account_provider": provider, "issuing_country": "GR"}
        data = {"issuing_country": "FC"}

        update_dates_and_special_claims(
            data,
            {"sub", "account_provider", "issuing_country"},
            "",
            MOCK_TODAY,
            MOCK_TODAY,
            {"scope": "test_scope", "issuer_config": config},
            config,
        )

        assert data["sub"].startswith("urn:uuid:")
        uuid.UUID(data["sub"][len("urn:uuid:"):])
        assert data["account_provider"] == provider
        assert data["issuing_country"] == "GR"

    def test_issuing_country_without_config_is_kept(self):
        data = {"issuing_country": "FC"}

        update_dates_and_special_claims(
            data,
            {"issuing_country"},
            "",
            MOCK_TODAY,
            MOCK_TODAY,
            {"scope": "test_scope"},
            {},
        )

        assert data["issuing_country"] == "FC"


# --- Test `shape_claims` ---


class TestShapeClaims:

    def test_group_occurring_once_is_an_object(self):
        claims = [
            {"path": ["merchant"], "value_type": "merchant_attributes",
             "issuer_conditions": {"cardinality": {"min": 1, "max": 1}}},
            {"path": ["merchant", "address"], "value_type": "address_attributes",
             "issuer_conditions": {"cardinality": {"min": 1, "max": 1}}},
            {"path": ["products"], "value_type": "products_attributes",
             "issuer_conditions": {"cardinality": {"min": 1, "max": "n"}}},
        ]
        data = {
            "merchant": [{"name": "Shop", "address": [{"city": "Athens"}]}],
            "products": [{"name": "Coffee"}],
        }

        shape_claims(data, claims)

        assert data["merchant"] == {"name": "Shop", "address": {"city": "Athens"}}
        assert data["products"] == [{"name": "Coffee"}]

    def test_value_types(self):
        claims = [
            {"path": ["total"], "value_type": "int"},
            {"path": ["products", "price"], "value_type": "int"},
            {"path": ["latitude"], "value_type": "number"},
            {"path": ["at"], "value_type": "date-time"},
            {"path": ["currencies"], "value_type": "list_string"},
            {"path": ["name"], "value_type": "string"},
        ]
        data = {
            "total": "-250",
            "products": [{"price": "120"}, {"price": "80"}],
            "latitude": "37.98",
            "at": "2026-10-22T10:30",
            "currencies": "EUR",
            "name": "42",
        }

        shape_claims(data, claims)

        assert data == {
            "total": -250,
            "products": [{"price": 120}, {"price": 80}],
            "latitude": 37.98,
            "at": "2026-10-22T10:30:00Z",
            "currencies": ["EUR"],
            "name": "42",
        }

    def test_single_groups_kept_as_lists_when_asked(self):
        claims = [
            {"path": ["authentic_source"], "value_type": "authentic_source_attributes",
             "issuer_conditions": {"cardinality": {"min": 1, "max": 1}}},
            {"path": ["total"], "value_type": "int"},
        ]
        data = {"authentic_source": [{"id": "A", "name": "B"}], "total": "5"}

        shape_claims(data, claims, single_groups_as_objects=False)

        assert data == {"authentic_source": [{"id": "A", "name": "B"}], "total": 5}

    def test_values_that_do_not_parse_are_kept(self):
        claims = [
            {"path": ["total"], "value_type": "int"},
            {"path": ["at"], "value_type": "date-time"},
        ]
        data = {"total": "twelve", "at": "2026-10-22T10:30:00Z"}

        shape_claims(data, claims)

        assert data == {"total": "twelve", "at": "2026-10-22T10:30:00Z"}


# --- Test `check_presence_conditions` ---


class TestPresenceConditions:
    """rb-iban-ov 3.4 (used_if) and rb-eucc (not_used_if)."""

    OWNERSHIP = [
        {"path": ["account_ownership", "owner_name"],
         "issuer_conditions": {"used_if": {"attribute": "owner_type", "values": ["entity"]}}},
        {"path": ["account_ownership", "legal_person_identifiers"],
         "issuer_conditions": {"used_if": {"attribute": "owner_type", "values": ["entity"]}}},
        {"path": ["account_ownership", "given_name"],
         "issuer_conditions": {"used_if": {"attribute": "owner_type", "values": ["person"]}}},
        {"path": ["account_ownership", "surname"],
         "issuer_conditions": {"used_if": {"attribute": "owner_type", "values": ["person"]}}},
    ]

    REPRESENTATIVES = [
        {"path": ["legal_representative", None, "natural_person"],
         "issuer_conditions": {"not_used_if": {"logic": "any", "attributes": ["legal_person"]}}},
        {"path": ["legal_representative", None, "legal_person"],
         "issuer_conditions": {"not_used_if": {"logic": "any", "attributes": ["natural_person"]}}},
    ]

    def test_claims_of_the_other_owner_type_are_dropped(self):
        data = {"account_ownership": {
            "owner_type": "person", "given_name": "Maria", "surname": "K",
            "owner_name": "ACME", "legal_person_identifiers": [{"type": "LEI", "value": "x"}],
        }}
        check_presence_conditions(data, self.OWNERSHIP)
        assert data["account_ownership"] == {
            "owner_type": "person", "given_name": "Maria", "surname": "K",
        }

    def test_missing_claim_of_the_owner_type_fails(self):
        data = {"account_ownership": {"owner_type": "entity", "owner_name": "ACME"}}
        with pytest.raises(ValueError, match="legal_person_identifiers is required"):
            check_presence_conditions(data, self.OWNERSHIP)

    def test_representative_is_one_kind_of_person(self):
        data = {"legal_representative": [
            {"natural_person": {"full_name": "A"}},
            {"legal_person": {"name": "B"}},
        ]}
        check_presence_conditions(data, self.REPRESENTATIVES)

        data["legal_representative"][1]["natural_person"] = {"full_name": "C"}
        with pytest.raises(ValueError, match="cannot be combined"):
            check_presence_conditions(data, self.REPRESENTATIVES)

    POWERS = [
        {"path": ["powers"], "value_type": "list_string",
         "issuer_conditions": {
             "options": ["A", "B"],
             "other_values": {"label": "Limitation details",
                              "used_if": {"attribute": "substitution", "values": ["limited"]}}}},
    ]

    def test_limited_substitution_needs_limitation_details(self):
        """rb-eu-poa IR-04."""
        check_presence_conditions(
            {"powers": ["A", "Only up to EUR 10000"], "substitution": "limited"}, self.POWERS)
        check_presence_conditions({"powers": ["A", "B"], "substitution": "allowed"}, self.POWERS)
        check_presence_conditions({"powers": ["A"]}, self.POWERS)

        with pytest.raises(ValueError, match="needs Limitation details"):
            check_presence_conditions({"powers": ["A"], "substitution": "limited"}, self.POWERS)
        with pytest.raises(ValueError, match="only takes the listed values"):
            check_presence_conditions({"powers": ["A", "x"], "substitution": "allowed"}, self.POWERS)

    def test_empty_list_values_are_dropped(self):
        data = {"powers": ["A", ""]}
        shape_claims(data, self.POWERS)
        assert data == {"powers": ["A"]}


# --- SCA-IBAN: masked IBAN and national bank code (rb-sca-iban IR-01, IR-02) ---


class TestScaIban:

    def test_checked_iban(self):
        assert checked_iban("gr16 0110 1250 0000 0001 2300 695") == "GR1601101250000000012300695"
        with pytest.raises(ValueError, match="check digits"):
            checked_iban("GR1701101250000000012300695")
        with pytest.raises(ValueError, match="not well-formed"):
            checked_iban("")

    def test_mask_and_bank_code(self):
        iban = "CZ5508000000001234567899"  # the rulebook's example
        assert mask_iban(iban) == "CZ55***********7899"  # as the rulebook shows it
        assert national_bank_code(iban) == "0800"
        assert national_bank_code("DE89370400440532013000") == "37040044"
        assert national_bank_code("GR1601101250000000012300695") == "011"
        assert national_bank_code("PL61109010140000071219812874") is None

    def _issue(self, data):
        update_dates_and_special_claims(
            data, {"masked_iban", "national_bank_code"}, "", MOCK_TODAY, MOCK_TODAY, {}, {})
        return data

    def test_derived_from_the_iban(self):
        data = self._issue({
            "iban": "DE89 3704 0044 0532 0130 00",
            "masked_iban": "GR16***********0695",  # typed: ignored
            "national_bank_code": "999",           # typed: ignored
        })
        assert data == {
            "iban": "DE89370400440532013000",
            "masked_iban": "DE89***********3000",
            "national_bank_code": "37040044",
        }

    def test_unknown_bank_code_position_is_left_out(self):
        data = self._issue({"iban": "PL61109010140000071219812874", "national_bank_code": "1"})
        assert "national_bank_code" not in data

    def test_bad_iban_fails_issuance(self):
        with pytest.raises(ValueError):
            self._issue({"iban": "DE00370400440532013000"})


# --- Test `check_form_data` ---


class TestCheckFormData:
    """Data the credential endpoint would reject is turned down at the form."""

    CONFIGS = {"sca_iban": {"format": "dc+sd-jwt"}, "pid": {"format": "mso_mdoc"}}

    def test_reason_of_a_failing_check(self):
        with patch.dict("app.services.dynamic_formatter.oidc_metadata",
                        {"credential_configurations_supported": self.CONFIGS}), \
             patch("app.services.dynamic_formatter.formatter",
                   side_effect=ValueError("The IBAN check digits are wrong")) as formatter:
            data = {"iban": "DE00"}
            assert check_form_data(data, ["sca_iban"]) == "The IBAN check digits are wrong"
            # On a copy: the form data itself is left as it is
            assert formatter.call_args.args[0] is not data
            assert formatter.call_args.args[2:] == ("sca_iban", "dc+sd-jwt")

    def test_other_errors_are_left_to_the_credential_endpoint(self):
        with patch.dict("app.services.dynamic_formatter.oidc_metadata",
                        {"credential_configurations_supported": self.CONFIGS}), \
             patch("app.services.dynamic_formatter.formatter", side_effect=KeyError("x")):
            assert check_form_data({}, ["sca_iban", "unknown"]) is None

    def test_valid_data(self):
        with patch.dict("app.services.dynamic_formatter.oidc_metadata",
                        {"credential_configurations_supported": self.CONFIGS}), \
             patch("app.services.dynamic_formatter.formatter", return_value=({}, {})):
            assert check_form_data({}, ["sca_iban", "pid"]) is None
