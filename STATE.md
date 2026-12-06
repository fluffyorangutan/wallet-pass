# state

**now**
- Tool works end to end: PDF in, one signed pass per leg via walletwallet, plus `flights.ics`.
- `update` command works · a no-change PUT sends nothing. Manual flags are the supported path.
- `--auto` code stays dormant · no AeroAPI key set up.
- Repo cut fresh for a public first commit, 7 dec 2026. Old commit ids are not carried over.

**blocked on nevil**
- Nothing for the tool itself.
- Parked alternative: own Apple Developer certificate unlocks the full boarding pass layout + location trigger. Steps once enrolled:
  1. developer.apple.com > Certificates > Identifiers > new Pass Type ID (e.g. `pass.example.boarding`).
  2. Create a certificate for it, download, export cert + key as PEM into `certs/`.
  3. Download Apple WWDR G4 cert, convert to PEM, save as `certs/wwdr.pem`.
  4. Fill `certs/config.json` with the pass type id and team id.

**handoff notes**
- Pass format was studied from official airline pkpass files (their `pass.json`). The files are not in the repo.
- BCBP year is derived by nearest-to-today heuristic since the barcode stores only day-of-year.
- walletwallet blocks Python's default user agent · the tool sends `User-Agent: pass2wallet/1.0`.
- Flighty has no public URL scheme · pass links use FlightAware + Planefinder https links, which open the apps if installed.
- PNG input works (barcode only) · times/gate then stay empty since there is no OCR yet.
