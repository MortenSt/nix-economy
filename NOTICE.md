# Notices

## N.I.X. Economy

Copyright © 2026 the N.I.X. Economy contributors.
Distributed under the Star Citizen Developer Terms and Licence (see LICENSE).

This project is unofficial and independent. It is neither endorsed nor supported by Roberts Space Industries or Cloud Imperium Games.

## Star Citizen SDK protocol files

`proto/sc/game/telemetry/v1/api.proto` and `proto/sc/game/telemetry/v1/types.proto` are taken from the Star Citizen SDK, release `sc-5.0.4`.

- Copyright: Cloud Imperium Games
- Licence: Star Citizen Developer Terms and Licence (`LicenseRef-StarCitizen-Developer-Terms`, see LICENSE)
- Changes: none. The files are included unmodified.

The Python files generated from them on first start (in `gen/`) are derived from these files and are covered by the same licence.

Recipients take their licence to the SDK materials directly from RSI.

## Ship and quantum drive data

`gamedata.py` holds facts about ships and quantum drives (sizes, fuel use, speeds) from the Star Citizen Wiki's API, https://api.star-citizen.wiki.

## Bundled JavaScript (history page)

| File | Project | Licence |
|---|---|---|
| `vendor/chart.umd.min.js` | Chart.js 4.4.1 | MIT, see `vendor/LICENSE-chart.js.md` |
| `vendor/chartjs-adapter-date-fns.bundle.min.js` | chartjs-adapter-date-fns 3.0.0 (includes date-fns) | MIT, see `vendor/LICENSE-chartjs-adapter-date-fns.md` |

## Python packages

Installed on first start from PyPI, not included in this repository: `grpcio`, `grpcio-tools` and `protobuf` (Apache License 2.0 / BSD-3-Clause, see each package).
