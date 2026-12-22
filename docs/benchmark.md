# Benchmark

Run `python scripts/tasks.py benchmark` after [development setup](https://github.com/gurusharankumarram1/indicmask/blob/main/CONTRIBUTING.md#development-setup).
The task builds the TypeScript package and prints aggregate results.
The full benchmark runs separately from `check`, which tests the harness
on smaller inputs.

## Accuracy

We ran the default Python analyzer on 31,504 synthetic samples with seed
`20261125`. A match must have the expected entity and both exact character
offsets. A wrong span counts as a false positive and a missed label.
Precision is the share of predictions that match. Recall is the share of
labels found. Each row pools counts across its samples.

| Group | Samples | Matches | Extra | Missed | Precision | Recall |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Aadhaar, PAN, GSTIN, cards | 6,000 | 5,128 | 1 | 0 | 0.9998 | 1.0000 |
| Phone, email, UPI, IFSC, vehicle, driving licence | 7,200 | 6,109 | 7 | 7 | 0.9989 | 0.9989 |
| VID, bank account, voter ID, passport, ABHA, PIN code, date of birth | 6,304 | 5,065 | 35 | 0 | 0.9931 | 1.0000 |
| Spoken numbers | 3,000 | 2,085 | 3 | 0 | 0.9986 | 1.0000 |
| Digit scripts, spacing and separators | 3,000 | 3,000 | 0 | 0 | 1.0000 | 1.0000 |
| Names | 3,000 | 2,414 | 0 | 0 | 1.0000 | 1.0000 |

The remaining 3,000 clean samples had 53,732 whitespace-separated words
and zero findings. The context group includes two account numbers that
pass other checksums and two voter IDs introduced by EPIC cues.

The corpus comes from our own generator. It mixes English, Hindi and
Hinglish templates, records, logs, near misses and text without personal
data. Some generated numbers use the package's validators. Repeated
templates and selected formats limit how well these results predict
accuracy on real input. A perfect score on one group can still miss
formats outside the generator.

## Speed

Measured on 22 December 2026 with indicmask 0.2.0 on Windows 11, AMD Ryzen
3 3200U, four logical CPUs, Python 3.12.8 and Node.js 22.23.5.
Each row uses 200 warm-up calls followed by 2,000 timed calls on the
same input. The two notes are each 956 bytes. The support note yields ten
findings and the clean note yields none. The proxy sends both notes to a
local echo function, with no network or model inference time.

| Operation | Median | 95th percentile |
| --- | ---: | ---: |
| Python analyze, support note | 0.88 ms | 1.31 ms |
| Python analyze, clean note | 0.28 ms | 0.44 ms |
| Python proxy, both notes | 1.50 ms | 2.37 ms |
| Node.js analyze, support note | 0.22 ms | 0.45 ms |
| Node.js analyze, clean note | 0.07 ms | 0.15 ms |

In one run, the CLI masked 20,971,556 bytes of generated logs at
**1.19 MiB/s**. The child process peaked at **25.6 MiB** of working set.
The parent generated the input before timing. The child read from a pipe
and discarded masked output. Timing excludes interpreter startup. The
memory figure excludes the parent process. Machine load, input mix and
file I/O can change these results.
