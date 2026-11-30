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
"""GRNET fork: the PaSO Transaction Data Type Rulebooks this issuer implements.

Transcribed from the rulebooks of the PaSO repository (19c8bd9), so that the
configured metadata can be checked against them (:mod:`app.paso.config`).
For each type, the claims in their normative order, each with:

- path: the claim's path in the transaction data payload,
- mandatory: whether the payload must contain it,
- value_type: how it is rendered (None: plain text),
- display: whether the user must be shown it.
"""

from __future__ import annotations

from typing import Any, Dict, List

PAYMENT_1 = "urn:paso:sca:global:payment:1"

#: docs/rulebooks/transaction_data/Payment.md, section 1. "Attestation
#: Providers SHALL use the claims exactly as specified below [...] SHALL list
#: the claims in their claims arrays in this order", and "MAY add additional
#: claims without a display array for internal processing purposes".
RULEBOOKS: Dict[str, List[Dict[str, Any]]] = {
    PAYMENT_1: [
        {"path": ["transaction_id"], "mandatory": False, "value_type": None, "display": False},
        {"path": ["amount"], "mandatory": True, "value_type": "iso_currency_amount", "display": True},
        {"path": ["payee", "name"], "mandatory": True, "value_type": None, "display": True},
        {"path": ["payee", "id"], "mandatory": True, "value_type": None, "display": False},
        {"path": ["payee", "logo"], "mandatory": False, "value_type": "image", "display": True},
        {"path": ["payee", "logo#integrity"], "mandatory": False, "value_type": None, "display": False},
    ],
}

#: PaSO View section 3: the value types every wallet supports. Besides these,
#: "template:<value type>".
VALUE_TYPES = frozenset(
    {
        "boolean",
        "frequency",
        "image",
        "iso_date",
        "iso_time",
        "iso_date_time",
        "iso_currency",
        "iso_currency_amount",
        "label_only",
        "mini_markdown",
        "url",
    }
)

#: PaSO Proof Metadata section 3.2: the UI element identifiers it defines.
UI_LABELS = frozenset({"affirmative_action_label", "denial_action_label", "transaction_title", "security_hint"})
