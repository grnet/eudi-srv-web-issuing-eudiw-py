# PaSO: signed credential metadata for SCA credentials

GRNET fork. [PaSO](https://github.com/APTITUDE-Consortium/payments-and-sca-for-openid) (Payments and SCA for
OpenID, APTITUDE) is a specification for Strong Customer Authentication and payments with the wallet, an
alternative to TS12. This issuer implements its **Attestation Provider** side, against PaSO `main` at `19c8bd9`
(2026-11-05): it publishes and signs the credential metadata that PaSO wallets need before they will use a
credential for a transaction.

The code is in `app/paso/`, the configuration in `app/metadata_config/paso/`, and the tests in `tests/paso/`.
Outside these, the only changes are one blueprint line in `app/factory.py` and one call in
`app/services/frontend_metadata.py`.

**Off by default.** With `paso.enabled` unset or `false`, the issuer behaves exactly as without PaSO.

## What is published

PaSO Credentials (`app/metadata_config/paso/credentials.json`):

| Credential configuration | Format | `sub` of the metadata JWT |
|---|---|---|
| `eu.webuildconsortium.sca.iban_sd_jwt` | `dc+sd-jwt` | its `vct` |
| `eu.webuildconsortium.sca.iban_mdoc` | `mso_mdoc` | its `doctype` |
| `eu.webuildconsortium.sca.card_dpc_sd_jwt` | `dc+sd-jwt` | its `vct` |

All three support `urn:paso:sca:global:payment:1` (the Payment rulebook) with labels in `en` and `el`
(`app/metadata_config/paso/transaction_data_types/payment_1.json`).

1. In each frontend's issuer metadata, each PaSO Credential gets a `credential_metadata_uri`
   (Proof Metadata §2). It is added only for the credentials that frontend publishes.
2. `GET <service_url>/paso/credential-metadata/<frontend_id>/<credential_configuration_id>`:
   - `Accept: application/jwt`: a `credential-metadata+jwt` (Proof Metadata §4). It is signed with the
     **same key and certificate (`x5c`) as the credentials**, so that the wallet's binding check holds (same root
     CA and same leaf Subject, Proof Metadata §6 step 6). `iss` is the frontend's URL, as in the credentials.
     It is valid for `metadata_validity_hours`. The same JWT is served until half of that has passed, then a
     new one is signed (Proof Metadata §4: rotate before `exp`), so that an Authorizing Party can check a
     presentation's `metadata_integrity` against the current JWT (Verify §3). There is one JWT per frontend,
     credential and set of locales, kept in memory: a restart of the issuer signs new ones.
   - `Accept: application/json`, `*/*` or no `Accept`: the plain `credential_metadata` object.
   - Any other `Accept`: `406`. Unknown frontend, a credential that is not a PaSO Credential, a credential
     the frontend does not publish, or PaSO off: `404`.
   - `Accept-Language` chooses the locales, using RFC 4647 Lookup, in the order of the header. Without the
     header, every locale is returned. If the header matches none of them, `default_locale` (`en`) is returned.
   - The response is public (CORS `*`), with `Vary: Accept, Accept-Language` and `Content-Language`.
3. The `credential_metadata` object is the configuration's public one (OID4VCI §12.2.4: `display`, `claims`),
   cut to the locales asked for, plus `transaction_data_types`. If a credential lacks a locale, a `display` array
   that would end up empty keeps its `default_locale` entries. The SCA credentials have `en` and `el`, so this
   does not happen today.

The configuration is checked at startup against the Payment rulebook and the spec. This covers claim order,
`mandatory`, `value_type`, `display`, locales, `ui_labels` and the URN form. If the check fails, the issuer
does not start.

## Configuration

```yaml
paso:
  enabled: true
  signing_country: "FC"         # its countries.<code>.keys._default signs the metadata
  metadata_validity_hours: 24   # exp of the signed JWT
```

A wallet accepts the metadata only for credentials signed with the same certificate. So the PaSO Credentials
must be issued by `signing_country` (the form, `FC`). Today every country in `deploy/` has the same key, so this
always holds. Issuance from another country is not blocked.

## Try it

```sh
curl -s <frontend_url>/.well-known/openid-credential-issuer | jq '.credential_configurations_supported[] | .credential_metadata_uri // empty'
curl -s -H 'Accept: application/jwt' -H 'Accept-Language: el' \
  <service_url>/paso/credential-metadata/<frontend_id>/eu.webuildconsortium.sca.iban_sd_jwt
```

## Conformance

| # | Requirement | Spec | Code | Tests |
|---|---|---|---|---|
| A1 | `credential_metadata_uri` in each PaSO Credential configuration | Metadata §2 | `metadata.add_metadata_uris` | `test_paso_issuer_metadata.py` |
| A2 | JSON and signed JWT at that URI; JSON by default | Metadata §2 | `routes.credential_metadata` | `test_plain_metadata`, `test_jwt_preferred_by_weight`, `test_not_acceptable` |
| A3 | `transaction_data_types` with URN keys, `claims` and `ui_labels` | Metadata §3, Core §5.2 | `config.py`, `rulebooks.py` | `test_paso_config.py` |
| A4 | JWT header `typ`, `x5c`; payload `iss`, `sub`, `format`, `iat`, `exp`, `credential_metadata_uri`, `credential_metadata` | Metadata §4 | `metadata.signed_credential_metadata` | `test_signed_metadata` |
| A5 | Same root CA and leaf Subject as the credential | Metadata §6 step 6 | same key as the credentials | `test_signed_with_the_credential_certificate` |
| A6 | At least the first supported locale of `Accept-Language` | Metadata §2 | `locale.served_locales` | `test_paso_locale.py`, `test_locales` |
| A7 | JWT renewed before `exp` without re-issuing credentials | Metadata §4, §7 | signed per request | `test_configured_signing_country_and_lifetime`, `test_the_uri_serves_the_jwt_naming_it` |
| A8 | `payment:1` claims exactly as, and in the order of, the rulebook | Payment rulebook | `rulebooks.py` | `test_payment_claims_are_the_rulebook_ones`, `test_rulebook_order` |
| A9 | SD-JWT VC (`sub` = `vct`) and mdoc (`sub` = `doctype`) | Metadata §4 | `metadata.credential_type` | `test_mdoc` |

Beyond the unit tests, a wallet-side check was run against a local stack, with all checks passing (2026-11-26).
For each of the three credentials it issued a real credential, fetched the metadata and verified the JWT as a
wallet does (Metadata §6 steps 1–6 and §7). It then ran View §4 locale selection, and the Core §7.4.2 payload
compatibility checks on valid and invalid `transaction_data`. The invalid samples were `10.125 EUR`, duplicate
members, unknown members, and a logo without `#integrity`.

## Not implemented

- The issuer as Relying Party or Authorizing Party: OID4VP requests with PaSO `transaction_data`, the Verify
  module (`metadata_integrity`, `request_integrity`, the ingestion endpoint), Risk Signals, Log.
- Transaction data types other than `payment:1`.
- One metadata JWT per signing country: today only `signing_country` signs.

## Gaps in the GRNET wallet and verifier

Neither has any PaSO code. This was checked on 2026-11-26 in `grnet/eudi-app-android-wallet-ui` `ff8b0224`,
`grnet/eudi-lib-android-wallet-core` `046e6842` and `grnet/eudi-srv-verifier-endpoint` `0178be4`. Their TS12
`payment:1` support does not carry over, because PaSO uses other type identifiers, claims and proof structure.

| # | Missing in the wallet | PaSO |
|---|---|---|
| PW1 | Fetching `credential_metadata_uri` at issuance, verifying the JWT (`typ`, `x5c` trust, `iss`, `exp`, `sub`, same root and leaf Subject), storing it signed and renewing it | Metadata §3, §5–§7 |
| PW2 | Generic rendering from `claims` / `display` / `value_type` / `ui_labels`, including `security_hint` as given | View §2, §3 |
| PW3 | Locale selection (RFC 4647 Lookup across all arrays) | View §4 |
| PW4 | `transaction_data` with `urn:paso:sca:` types and `payload`: payload conformance, duplicate members, image `#integrity` | Core §7 |
| PW5 | SCA response claims: `jti`, `display_locale`, `transaction_data_hash(_alg)`, `metadata_integrity`, `request_integrity`, `wallet_instance_version`, in the KB-JWT. For mdoc, as `DeviceNameSpaces` `urn:paso:sca:1` | Core §6 |

| # | Missing in the verifier | PaSO |
|---|---|---|
| PV1 | Requests with PaSO `transaction_data` (`type`, `credential_ids`, `payload`) in a signed request (JAR) | Core §7 |
| PV2 | Checking the PaSO response claims and passing the proof package to the Authorizing Party | Verify §3, §4 |

## PaSO draft-3

`draft-3` is still a branch (last change 2026-11-25), not `main`. For this issuer it changes little:

- Already satisfied: `ui_labels` for every type, the same locales in every `display` / `ui_labels` array, no
  `default` locale value, at most 10 displayed claims, no `display_type` / `mini_markdown` / `template:*` and
  no SVG in the shipped configuration.
- To change: the startup check still accepts `display_type`, `mini_markdown` and `template:*`, which draft-3
  removes. The check should also enforce the new §3.3 rules (same locale set, defaults all or none, at most 10
  displayed claims).
- New and optional: `adhoc_metadata_clients` (Relying Parties allowed to send ad-hoc metadata), and an empty
  `transaction_data_types`.
- Everything else in draft-3 (`render_mode`, static rendering, the single PaSO slot, the signed proof package)
  is for wallets, Relying Parties and Authorizing Parties.
