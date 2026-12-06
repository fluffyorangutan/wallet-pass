# wallet-pass

A command-line tool. It turns a boarding pass PDF or image into Apple Wallet `.pkpass` files, one per flight leg. It also writes `flights.ics`, a calendar file with boarding alarms.

## what it needs

- Python 3.9 or newer (it uses `zoneinfo`).
- These packages: `opencv-python` · `numpy` · `pillow` · `pypdf` · `cryptography`.
- To sign passes, one of these:
  - your own Apple Developer Pass Type ID certificate (paid account), or
  - a free api key from [walletwallet.dev](https://www.walletwallet.dev/).
- Without either, the tool writes `UNSIGNED-*.pkpass` files. iPhone does not accept them. They are for inspection only.

## install

```
git clone https://github.com/fluffyorangutan/wallet-pass
cd wallet-pass
python3 -m venv .venv
./.venv/bin/pip install opencv-python numpy pillow pypdf cryptography
```

## run

```
./.venv/bin/python pass2wallet.py convert boarding-pass.pdf -o out
./.venv/bin/python pass2wallet.py convert boarding-pass.pdf -o out --via walletwallet
./.venv/bin/python pass2wallet.py update AI123 --gate 22 --status "Delayed 45 min"
./.venv/bin/python pass2wallet.py --help
```

`AI123` is a sample flight id.

## signing files

Put these in `certs/` (git-ignored):

| file | what |
|---|---|
| `pass_cert.pem` | Pass Type ID certificate |
| `pass_key.pem` | its private key |
| `wwdr.pem` | Apple WWDR G4 intermediate certificate |
| `config.json` | `{"passTypeIdentifier": "...", "teamIdentifier": "..."}` |
| `services.json` | `{"walletwallet_api_key": "...", "aeroapi_key": "..."}` · only for `--via walletwallet` and `update --auto` |

The walletwallet key can also come from the `WALLETWALLET_API_KEY` environment variable.

## your data

- The tool reads the barcode on your pass. The barcode holds your name, booking reference (PNR), route, flight, date, seat and sequence number.
- `--via local` keeps all of it on your computer.
- `--via walletwallet` and `update` send the barcode, name and PNR to the walletwallet.dev server, which signs the pass.
- `update --auto` sends the flight number to FlightAware AeroAPI.
- `out/` holds your passes and `out/issued.json`. `certs/` holds your keys. Both are git-ignored. Never commit them.

## how it works

1. Reads the QR barcode (IATA BCBP) from the PDF or image with OpenCV.
2. Reads the PDF text for boarding time, departure time, gate, zone and terminal.
3. Builds `pass.json` with `relevantDate` (boarding time) and `locations` (departure airport from [airports.py](airports.py)).
4. Adds FlightAware and Planefinder links on the back of the pass.
5. Signs and zips it to `.pkpass`.

Airports or airlines missing from [airports.py](airports.py) still work. The pass then shows the IATA code and default colours. Add rows as needed.

## version

The release stamp lives in [VERSION](VERSION). `--help` prints it as its last line. `--version` prints it alone.

## licence

MIT for everything in this repo (code and docs). See [LICENSE](LICENSE). Credits are in [CREDITS.md](CREDITS.md).
