# Security policy

## Supported versions

| Version | Supported |
| --- | --- |
| 0.1.x | Yes |
| < 0.1 | No |

Security fixes are released for the latest 0.1.x version.

## Reporting a vulnerability

Please do not report security vulnerabilities through public issues, pull
requests or discussions.

Report them privately through GitHub's private vulnerability reporting: open
the repository's **Security** tab and choose **Report a vulnerability**, or go
directly to
<https://github.com/gurusharankumarram1/indicmask/security/advisories/new>.

Please include:

- the affected package (Python or TypeScript) and version, or the commit;
- a description of the problem and its impact;
- the steps or a minimal example that reproduces it;
- any known workaround.

Use synthetic data only. Never include real personal data in a report, even to
demonstrate a leak.

Maintainers will review reports and respond as soon as possible.

## Coordinated disclosure

Please keep the details private until a fix is released. Maintainers will work
with you on a fix and a disclosure date, publish a security advisory with the
release that contains the fix, and credit you in the advisory unless you prefer
not to be named.

## Scope

In scope:

- raw values leaking through findings, representations, errors, logs or
  command-line output;
- ways to bypass detection that the documentation says are handled;
- unmasking placeholders outside the session that issued them;
- regular-expression denial of service;
- weaknesses in keyed hashing or fake-value generation.

Out of scope:

- issues that require running modified code;
- missed detections that are listed as known limitations in the
  documentation. Please report these as a regular issue instead.
