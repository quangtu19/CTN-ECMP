# Validation — 2026-11-16

Executed in the packaging workspace:

- 13 automated tests PASS: probability normalization/interval overlap, frozen schedule, four-method synthetic end-to-end, raw tcpdump parser and drop detection, posterior/tuple/route tampering rejection, mapping restoration, four OOD cases, masked observations, failure cleanup, balanced order, calibration/assessment and seed-overlap rejection.
- Nine-run synthetic pilot completed; strict audit passed. Same runner resumed and verified/skipped all 9 completed runs.
- Full synthetic pilot analysis produced CSV/JSON/plots. Synthetic data is NOT included as empirical results in this ZIP.
- All Python modules compiled; every Bash script passed bash -n.
- V5 enrichment checked the user's 90 actual fixed-budget runs, including raw capture sequence matching and known-state reference computation. V5 files were not modified.

NOT executed here: Docker/containerlab deployment, real namespace probes, real route restoration, image pull or Ubuntu apt installation. These must be validated by the real pilot on the user's VM. Simulator uses SHA-256 with interval routing, not Linux's actual hash. Passing these tests does not certify scientific superiority or external validity.

Changes relative to V5:

- New isolated container prefix clab-ctn-ecmp6v6-.
- Model/acquisition API is consistent (gain); no dependency on the broken information_gain import in the old detection entry point.
- Strict campaign identity, no silent incomplete-run reuse, packet journal, capture/route/replay checks.
- Four strategies, oracle reference, selected hash seeds, OOD calibration/test separation, actual epsilon/prior reselection and explicitly labeled observation masking.

See PROTOCOL.md for remaining statistical and scope limitations. Do not modify code/config after starting a campaign; copy the package and use a new output root for a revised design.
