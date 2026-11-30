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
"""GRNET fork: PaSO (Payments and SCA for OpenID, APTITUDE consortium) for the
Attestation Provider role.

Specification: https://github.com/APTITUDE-Consortium/payments-and-sca-for-openid
at commit 19c8bd9 (main). Decisions: DECISIONS.md of the PaSO lab (D1-D14).

- :mod:`app.paso.rulebooks`: the Transaction Data Type Rulebooks this issuer
  implements, as data.
- :mod:`app.paso.config`: loads and checks the PaSO credential metadata
  configuration (app/metadata_config/paso).
- :mod:`app.paso.locale`: locale selection (RFC 4647 Lookup).
"""
