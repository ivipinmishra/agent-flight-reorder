# Security and privacy

V1 is a single-trust reference deployment. Do not expose it on the public internet without an auth layer you add yourself.

## Defaults

- Tool IO capture policy: `METADATA_ONLY`
- `FULL` capture is disabled unless `FLIGHT_RECORDER_ALLOW_FULL_CAPTURE=true` (unsafe)
- Authorization headers are dropped
- Keys matching password, token, authorization, api_key, secret, cookie, ssn, credit_card are redacted
- Strings truncated to `FLIGHT_RECORDER_MAX_STRING_LENGTH` (default 2048)
- Events truncated around `FLIGHT_RECORDER_MAX_EVENT_BYTES` (default 32KiB)

## Residual risk

Free-text `goal` and `reason` can still contain PII after key-based redaction. V1 does not run NER. Treat the database as sensitive.

If you put secrets in a decision reason, we will store a redacted reason — we cannot infer sensitivity of arbitrary English.

## Custom patterns

`FLIGHT_RECORDER_REDACT_PATTERNS` — `;;`-separated regexes applied to all strings.
