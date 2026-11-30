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
"""GRNET fork: claim paths, JSON shape and selective disclosure of SD-JWT VC claims.

One place for the rules the issued credential
(:func:`app.services.formatters.sdjwtNestedClaims`,
:func:`app.services.dynamic_formatter.shape_claims`) and its published type
metadata (:mod:`app.routes.type_metadata`) both follow, so the two cannot
disagree.
"""

from __future__ import annotations

from typing import Any, Dict, Iterable, List, Sequence, Set, Tuple

Claim = Dict[str, Any]
ClaimPath = Tuple[str, ...]

#: Credentials already live that issue their single-occurrence groups as
#: one-element lists (EHIC: authentic_source). Holders and verifiers may rely
#: on that shape, so it is kept.
KEEP_SINGLE_GROUPS_AS_LISTS = {"eu.europa.ec.eudi.ehic_sd_jwt_vc"}


def claim_path(claim: Claim) -> ClaimPath:
    """A claim's path without its null (array element) segments. The
    metadata paths are claims path pointers, with a null segment after every
    array; the form and the issued data are walked by name only."""
    return tuple(s for s in claim["path"] if s is not None)


def is_array_group(claim: Claim, single_groups_as_objects: bool = True) -> bool:
    """The form sends every group as a list. It is issued as one unless it
    occurs at most once and is shaped into an object (shape_claims)."""
    if not (claim.get("value_type") or "").endswith("_attributes"):
        return False
    max_count = claim.get("issuer_conditions", {}).get("cardinality", {}).get("max")
    return max_count != 1 or not single_groups_as_objects


def array_claims(claims: Iterable[Claim], single_groups_as_objects: bool = True) -> Set[ClaimPath]:
    """The claims (as claim_path gives them) issued as JSON arrays: the groups
    is_array_group says stay lists, and any claim whose metadata path already
    has a null segment after it (lists the issuer fills in itself)."""
    arrays: Set[ClaimPath] = set()
    for claim in claims:
        if "path" not in claim:
            continue
        if is_array_group(claim, single_groups_as_objects):
            arrays.add(claim_path(claim))
        names: List[str] = []
        for segment in claim["path"]:
            if segment is None:
                arrays.add(tuple(names))
            else:
                names.append(segment)
    return arrays


def with_array_segments(path: Sequence[str], arrays: Set[ClaimPath]) -> List[Any]:
    """The claims path pointer for a claim_path: a null segment after every
    array on the way to the claim."""
    pointer: List[Any] = []
    for i, segment in enumerate(path):
        pointer.append(segment)
        if tuple(path[: i + 1]) in arrays and i + 1 < len(path):
            pointer.append(None)
    return pointer


def sd_flags(claims: Iterable[Claim]) -> Dict[ClaimPath, bool]:
    """The explicit selective_disclosure flags of the claims, keyed by
    claim_path, so a flag applies to the claim in every array element."""
    return {
        claim_path(claim): claim["selective_disclosure"]
        for claim in claims
        if "path" in claim and "overall_issuer_conditions" not in claim and "selective_disclosure" in claim
    }


def is_disclosable(path: Sequence[str], flags: Dict[ClaimPath, bool]) -> bool:
    """Whether the issuer makes the claim at path (a claim_path) selectively
    disclosable. A claim's own selective_disclosure flag decides; without
    one, a top-level claim is disclosable, a second-level claim is if its
    parent is, and a deeper claim is not. The one rule for both the issued
    credential (formatters.sdjwtNestedClaims) and its published type
    metadata (routes.type_metadata), so the two cannot disagree."""
    path = tuple(path)
    if path in flags:
        return flags[path]
    if len(path) == 1:
        return True
    if len(path) == 2:
        return is_disclosable(path[:1], flags)
    return False


def by_name(claims: Iterable[Claim]) -> List[Claim]:
    """The claims with claim_path paths, for the form builders
    (app.services.attributes)."""
    return [dict(claim, path=list(claim_path(claim))) if "path" in claim else claim for claim in claims]


def form_hints(claim: Claim) -> Dict[str, Any]:
    """Input hints a claim gives the form: a closed list of values (options),
    free values besides them (other_values: {"label", "used_if"}), an input
    pattern, and a condition on a sibling for the claim to be used
    (used_if: {"attribute": ..., "values": [...]}; the form shows and
    requires the claim only then). They live in issuer_conditions, which is
    not published in the issuer metadata."""
    conditions = claim.get("issuer_conditions", {})
    return {k: conditions[k] for k in ("options", "other_values", "pattern", "used_if") if k in conditions}
