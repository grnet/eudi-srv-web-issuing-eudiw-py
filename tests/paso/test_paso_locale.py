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
"""GRNET fork: PaSO locale selection (app.paso.locale)."""

import pytest

from app.paso.locale import accept_language, lookup, served_locales


@pytest.mark.parametrize(
    "language_range, expected",
    [
        ("el", "el"),
        ("EL", "el"),
        ("el-GR", "el"),
        ("de-CH-1996", "de"),
        ("zh-Hant-CN-x-private1", "zh-Hant"),  # RFC 4647 3.4: x is dropped with private1
        ("fr", None),
        ("*", None),
        ("", None),
    ],
)
def test_lookup(language_range, expected):
    assert lookup(language_range, ["en", "el", "de", "zh-Hant"]) == expected


def test_accept_language_orders_by_weight():
    assert accept_language("en;q=0.5, el, de;q=0, fr;q=0.5") == ["el", "en", "fr"]
    assert accept_language(None) == []
    assert accept_language("el;q=x") == []


@pytest.mark.parametrize(
    "header, expected",
    [
        (None, ["en", "el"]),  # DECISIONS.md D5: no header, every locale
        ("", ["en", "el"]),
        ("el-GR, en;q=0.8", ["el", "en"]),
        ("el", ["el"]),
        ("fr-FR, el;q=0.3", ["el"]),
        ("fr", ["en"]),  # D15: nothing matches, the default locale alone
        ("fr, de;q=0.5", ["en"]),
        ("el, *;q=0.1", ["el", "en"]),
    ],
)
def test_served_locales(header, expected):
    assert served_locales(header, ["en", "el"], "en") == expected


def test_default_is_configurable():
    assert served_locales("fr", ["en", "el"], "el") == ["el"]
