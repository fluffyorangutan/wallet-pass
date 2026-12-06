# wallet-pass · anchor

**what** · a CLI that converts PDF or image boarding passes into Apple Wallet `.pkpass` files.

**run**
```
./.venv/bin/python pass2wallet.py convert <boarding-pass.pdf> -o out --via walletwallet
```
One `.pkpass` per flight leg plus `flights.ics` (boarding alarms). Output goes to `out/`.
`--via walletwallet` = free signing service (needs api key in `certs/services.json`).
`--via local` (default) = sign with own Apple certs in `certs/` · unsigned output without them.

**live updates** · issued passes are remembered in `out/issued.json` and can be pushed to phones:
```
./.venv/bin/python pass2wallet.py update AI123 --gate 22 --status "Delayed 45 min"
./.venv/bin/python pass2wallet.py update AI123 --auto
```
`AI123` is a sample id. Manual flags: `--gate` `--boarding HH:MM` `--departs HH:MM` `--status "..."`.
`--auto` pulls gate/delay/times from FlightAware AeroAPI · needs `aeroapi_key` in `certs/services.json`. Changed fields with a changeMessage show a lock screen banner within seconds. An unchanged update sends nothing.

**how it works**
1. Reads the QR barcode from the PDF or image (opencv). The barcode is the IATA BCBP string · it holds name, PNR, route, flight, date, seat, seq.
2. Reads the PDF text for boarding time, departure time, gate, zone, terminal.
3. Builds `pass.json` with lock screen triggers · `relevantDate` (boarding time) and `locations` (departure airport lat/lon from [airports.py](airports.py)).
4. Adds back-of-pass links to FlightAware and Planefinder.
5. Signs with the certs in `certs/` and zips to `.pkpass`.

**signing · the hard rule**
Apple Wallet rejects unsigned passes. `certs/` must hold:
- `pass_cert.pem` · Pass Type ID certificate
- `pass_key.pem` · its private key
- `wwdr.pem` · Apple WWDR G4 intermediate
- `config.json` · `{"passTypeIdentifier": "...", "teamIdentifier": "..."}`
These come from an Apple Developer account (paid). Without them the tool writes `UNSIGNED-*.pkpass` for inspection only.
`certs/` and `out/` are git-ignored · never commit keys, passes or `issued.json`.

**release stamp** · [VERSION](VERSION) is the one source. `--help` prints it as its last line · `--version` prints it alone.

**files**
- [pass2wallet.py](pass2wallet.py) · the whole tool
- [airports.py](airports.py) · airport + airline lookup tables · add rows as needed
- [README.md](README.md) · [CREDITS.md](CREDITS.md) · [LICENSE](LICENSE)
