# Sandbox verification

`python scripts/sandbox_verify.py` exports the committed project, builds an image and runs eight layers. Each step runs with no network, a read-only filesystem, no capabilities, an unprivileged user, 2 GB of memory and 2 CPUs. The result is [`sandbox/proof_report.json`](../sandbox/proof_report.json).

`python scripts/sandbox_verify.py --check` repeats the run and fails if the code hash or any benchmark number differs from the committed receipt. CI runs this form.

| Layer | Checks |
|---|---|
| L1 | Clean build; probe confirms no network, no root, read-only disk |
| L2 | Lint, format, types, and a guard for placeholders, empty tests, secrets and use of the truth outside scoring |
| L3 | Committed export matches the working tree |
| L4 | Tests with no skips, dataset hashes, two identical runs |
| L5 | Eleven injected faults, all of which the tests must catch |
| L6 | Full command-line lifecycle with failure paths |
| L7 | Control against treatment |
| L8 | Receipt, results and README agree |

**Base image.** The committed receipt was made where Docker Hub was not reachable, so the base was a minimal image imported from that machine's own Python 3.13, with the pinned packages already on it. CI uses the official `python:3.12-slim`. The receipt names the base it used.

**Not covered.** In CI the image build has network access to install the pinned packages. Transitive dependencies are not pinned by hash. The receipt is a consistency check, not a signature: anyone who can edit the repository can regenerate it.
