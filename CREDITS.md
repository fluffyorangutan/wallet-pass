# credits

## people

| who | what | licence |
|---|---|---|
| Nevil Hitesh | direction, decisions, testing | MIT · [LICENSE](LICENSE) |

## ai

| who | what | licence |
|---|---|---|
| Claude (Anthropic) | wrote the code (`pass2wallet.py`, `airports.py`) and the docs | MIT, as part of this repo |

## libraries

| library | use | licence | link |
|---|---|---|---|
| OpenCV (`opencv-python`) | QR barcode reading | Apache-2.0 (OpenCV) · MIT (the `opencv-python` wheels) | https://github.com/opencv/opencv-python |
| NumPy | image bytes to arrays | BSD-3-Clause | https://numpy.org |
| Pillow | pass icon and logo images | MIT-CMU (HPND) | https://python-pillow.org |
| pypdf | PDF text and image reading | BSD-3-Clause | https://github.com/py-pdf/pypdf |
| cryptography | PKCS7 signing of the manifest | Apache-2.0 or BSD-3-Clause | https://github.com/pyca/cryptography |
| Python standard library | everything else | PSF-2.0 | https://www.python.org |

## fonts

| font | use | licence |
|---|---|---|
| Helvetica Neue / Helvetica (macOS system font) | logo text, loaded from the system at run time, not shipped | Apple system font · not redistributed |
| Aileron Regular (via Pillow 10.1 and newer, `ImageFont.load_default()`) · https://dotcolon.net/fonts/aileron | fallback when Helvetica is missing, not shipped in this repo | owed · licence of Aileron (Pillow's source names the font, not its licence) |
| Pillow bitmap default font | fallback on Pillow older than 10.1 or without FreeType · Pillow is not pinned | owed · licence · ships inside Pillow |

## assets

| asset | maker | licence |
|---|---|---|
| paper plane pass icon | drawn in code in `pass2wallet.py` | MIT, as part of this repo |
| airport table in `airports.py` (names, coordinates, timezones) | owed · source of the coordinates | owed · licence of the source |
| airline colours in `airports.py` | owed · source | owed · licence of the source · airline names belong to their owners |

## services and formats

| name | use | terms | link |
|---|---|---|---|
| walletwallet.dev | optional pass signing and live updates | owed · their terms | https://www.walletwallet.dev/ |
| FlightAware AeroAPI | optional flight status for `update --auto` | FlightAware terms | https://www.flightaware.com/aeroapi/portal |
| FlightAware · Planefinder | tracking links on the back of the pass | their own terms | https://www.flightaware.com · https://planefinder.net |
| Apple Wallet / PassKit | the `.pkpass` format | Apple developer terms | https://developer.apple.com/wallet/ |
| IATA BCBP | the boarding pass barcode format | IATA standard | https://www.iata.org |
