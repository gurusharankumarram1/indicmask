---
hide:
  - navigation
  - toc
---

<div class="im-hero" markdown>

# indicmask

Mask Indian personal data in English, Hindi and Hinglish with Python, TypeScript or the CLI.
{ .im-lead }

[Get started](getting-started.md){ .md-button .md-button--primary }
[Try the demo](demo.md){ .md-button }

</div>

## Quick start

=== "Python"

    ```bash
    pip install indicmask
    ```

    ```python
    from indicmask import Masker

    text = "Mera mobile 98765 43210 hai aur PAN ABCPE1234F"
    assert Masker(strategy="redact").mask(text).text == "Mera mobile [PHONE] hai aur PAN [PAN]"
    ```

=== "TypeScript"

    ```bash
    npm install indicmask
    ```

    ```ts
    import { Masker } from "indicmask";

    const text = "Mera mobile 98765 43210 hai aur PAN ABCPE1234F";
    const masked = new Masker({ strategy: "redact" }).mask(text).text;
    if (masked !== "Mera mobile [PHONE] hai aur PAN [PAN]") throw new Error("Unexpected mask");
    ```

=== "Command line"

    ```bash
    pip install indicmask
    echo "Mera mobile 98765 43210 hai aur PAN ABCPE1234F" | indicmask mask
    # Mera mobile [PHONE] hai aur PAN [PAN]
    ```

## What it does

<div class="grid cards" markdown>

-   __Finds 18 kinds of personal data__

    ---

    Aadhaar, PAN, GSTIN, mobile numbers, UPI IDs, bank details, names after a
    cue and more, validated with checksums and format rules.

    [Supported entities](entities.md)

-   __Reads text the way people write it__

    ---

    Hindi and Hinglish context words, Indic digits such as `४९८७`, zero-width
    characters, spaced digits and numbers written as words.

    [How it works](how-it-works.md) · [Transcript mode](transcript-mode.md)

-   __Masks five ways__

    ---

    `redact`, `partial`, `pseudonym`, `hash` and `fake`, chosen per entity,
    with exact offsets into your original text.

    [Masking strategies](masking.md)

-   __Keeps personal data out of AI prompts__

    ---

    Reversible placeholders that only the issuing session can resolve,
    including in streamed answers.

    [Sessions and the privacy proxy](sessions-and-proxy.md)

-   __Fits into your tools__

    ---

    A logging filter, a command-line tool with SARIF reports, a pre-commit
    hook and a TypeScript package with the same results as Python.

    [CLI](cli.md) · [Logging filter](logging-filter.md) · [TypeScript](typescript.md)

-   __Private by design__

    ---

    No runtime dependencies, no network requests and no telemetry. Findings
    never contain the value.

    [Security](security.md)

</div>

## Where it fits

![Logs, chats, AI prompts, records, repositories and browser apps pass through five steps in indicmask; each masking strategy then replaces the Aadhaar number 2345 6789 0124 with a label, a partial mask, a placeholder, a keyed hash or a fake value](assets/readme-use-cases-light.svg#only-light)
![Logs, chats, AI prompts, records, repositories and browser apps pass through five steps in indicmask; each masking strategy then replaces the Aadhaar number 2345 6789 0124 with a label, a partial mask, a placeholder, a keyed hash or a fake value](assets/readme-use-cases-dark.svg#only-dark)

Guides cover common cases: [AI apps](use-ai-apps.md),
[logs](use-logs.md), [data exports](use-data-exports.md),
[repositories](use-repositories.md),
[support transcripts](use-support-transcripts.md) and
[browser apps](use-browser-apps.md). See the [Benchmark](benchmark.md) for measured speed and accuracy.

## Status

The current version is 0.2.0. The API may change before 1.0; every change is
listed in the [changelog](changelog.md). [Limitations](limitations.md) lists
what indicmask does not find.

indicmask reduces the risk of exposing personal data. It is not legal advice
and is not a compliance product: using it does not by itself make any system
compliant with a law or regulation.
