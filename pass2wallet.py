#!/usr/bin/env python3
"""pass2wallet · convert a PDF or PNG boarding pass into an Apple Wallet .pkpass

usage:
  python pass2wallet.py convert INPUT [-o OUTDIR] [--certs CERTDIR]
  python pass2wallet.py update FLIGHT [--gate G] [--boarding HH:MM] [--departs HH:MM] [--status TEXT]

INPUT is a boarding pass PDF or an image (png/jpg) that contains the barcode.
One .pkpass is written per flight leg found in the file.

signing: put these files in CERTDIR (default ./certs):
  pass_cert.pem   the Pass Type ID certificate (PEM)
  pass_key.pem    its private key (PEM)
  wwdr.pem        Apple WWDR G4 intermediate certificate (PEM)
  config.json     {"passTypeIdentifier": "pass.xx.yy", "teamIdentifier": "XXXXXXXXXX"}
Without them the tool still writes UNSIGNED-*.pkpass for inspection,
but iPhone will not accept an unsigned pass.
"""

import argparse
import hashlib
import io
import json
import re
import sys
import zipfile
from datetime import datetime, timedelta, date
from pathlib import Path
from zoneinfo import ZoneInfo

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfReader

from airports import AIRPORTS, AIRLINES

HERE = Path(__file__).parent


def version_stamp():
    """the one source of the release stamp is the VERSION file at the repo root"""
    f = HERE / "VERSION"
    return f.read_text(encoding="utf-8").strip() if f.exists() else ""


# ---------------- input extraction ----------------

def extract_from_pdf(path):
    """return (full_text, [barcode payload strings])"""
    reader = PdfReader(str(path))
    text = "\n".join((p.extract_text() or "") for p in reader.pages)
    payloads = []
    for page in reader.pages:
        for img in page.images:
            data = decode_barcode_bytes(img.data)
            for d in data:
                if d not in payloads:
                    payloads.append(d)
    return text, payloads


def extract_from_image(path):
    img = cv2.imread(str(path))
    if img is None:
        sys.exit(f"cannot read image: {path}")
    return "", decode_barcode_cv(img)


def decode_barcode_bytes(raw):
    arr = np.frombuffer(raw, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        return []
    return decode_barcode_cv(img)


def decode_barcode_cv(img):
    det = cv2.QRCodeDetector()
    found = []
    for scale in (1, 2, 4):
        big = cv2.resize(img, None, fx=scale, fy=scale,
                         interpolation=cv2.INTER_NEAREST) if scale > 1 else img
        try:
            ok, texts, _, _ = det.detectAndDecodeMulti(big)
        except cv2.error:
            ok, texts = False, []
        if ok:
            for t in texts:
                if t and t not in found:
                    found.append(t)
        if found:
            break
    return found


# ---------------- BCBP barcode parsing ----------------

def parse_bcbp(payload):
    """parse the mandatory block of an IATA bar-coded boarding pass"""
    if not payload.startswith("M") or len(payload) < 58:
        return None
    leg = {
        "raw": payload,
        "name": payload[2:22].strip(),
        "pnr": payload[23:30].strip(),
        "origin": payload[30:33].strip(),
        "dest": payload[33:36].strip(),
        "carrier": payload[36:39].strip(),
        "flight_num": payload[39:44].strip().lstrip("0") or payload[39:44].strip(),
        "julian_day": int(payload[44:47]),
        "cabin": payload[47].strip(),
        "seat": payload[48:52].lstrip("0").strip(),
        "seq": payload[52:57].strip().lstrip("0") or "0",
    }
    last, first = (leg["name"].split("/") + [""])[:2]
    first = re.sub(r"(MR|MRS|MS|MSTR|MISS)$", "", first.strip()).strip()
    leg["passenger"] = f"{first.title()} {last.strip().title()}".strip()
    return leg


def julian_to_date(day_of_year, hint_year=None):
    """BCBP stores only day-of-year; pick the year that puts the flight nearest today"""
    today = date.today()
    years = [hint_year] if hint_year else [today.year - 1, today.year, today.year + 1]
    best, best_gap = None, None
    for y in years:
        try:
            d = date(y, 1, 1) + timedelta(days=day_of_year - 1)
        except ValueError:
            continue
        gap = abs((d - today).days)
        if best is None or gap < best_gap:
            best, best_gap = d, gap
    return best


# ---------------- text parsing (times, gate, terminal) ----------------

def parse_text_details(text, legs):
    """pull boarding time, departure time, gate, date from the PDF text.
    chunks are matched to legs by flight number."""
    if not text:
        return
    chunks = re.split(r"Boarding Pass", text)
    for leg in legs:
        fl = leg["flight_num"]
        pat_flight = re.compile(re.escape(leg["carrier"]) + r"\s*0*" + re.escape(fl) + r"\b")
        chunk = next((c for c in chunks if pat_flight.search(c)), None)
        if chunk is None:
            chunk = text if pat_flight.search(text) else ""
        m = re.search(r"(\d{1,2}\s+[A-Za-z]{3}\s+\d{4})", chunk)
        if m:
            try:
                leg["date"] = datetime.strptime(m.group(1), "%d %b %Y").date()
            except ValueError:
                pass
        m = re.search(r"Boarding\s*Time\s*:?\s*(\d{1,2}):?(\d{2})\s*(?:Hrs)?", chunk, re.I)
        if m:
            leg["board_time"] = (int(m.group(1)), int(m.group(2)))
        m = re.search(r"Departure\s*(?:Time)?\s*:?[\s\S]{0,30}?(\d{1,2}):(\d{2})", chunk, re.I)
        if m:
            leg["depart_time"] = (int(m.group(1)), int(m.group(2)))
        m = re.search(r"Gate\s*:?\s*\n?\s*([A-Z0-9-]{1,4})\b", chunk, re.I)
        if m and m.group(1).upper() not in ("IS",):
            leg["gate"] = m.group(1)
        m = re.search(r"Terminal\s*(?:is)?\s*:?\s*\n?\s*(T?\s?\d\w?)\b", chunk, re.I)
        if m:
            leg["terminal"] = m.group(1).replace(" ", "")
        m = re.search(r"Zone\s*:?\s*(\w+)", chunk, re.I)
        if m:
            leg["zone"] = m.group(1)


# ---------------- pass.json ----------------

def iso_local(d, hm, tzname):
    tz = ZoneInfo(tzname)
    dt = datetime(d.year, d.month, d.day, hm[0], hm[1], tzinfo=tz)
    return dt.isoformat(timespec="seconds")


def build_pass_json(leg, config):
    carrier = leg["carrier"]
    airline_name, icao, bg, fg, label = AIRLINES.get(
        carrier, (carrier, carrier, "rgb(30,30,40)", "rgb(255,255,255)", "rgb(180,180,180)"))
    o = AIRPORTS.get(leg["origin"])
    d = AIRPORTS.get(leg["dest"])
    o_city = o[0] if o else leg["origin"]
    d_city = d[0] if d else leg["dest"]
    tzname = o[4] if o else "Asia/Kolkata"
    fdate = leg.get("date") or julian_to_date(leg["julian_day"])
    flight_disp = f"{carrier} {leg['flight_num']}"
    flight_compact = f"{carrier}{leg['flight_num']}"

    relevant = iso_local(fdate, leg.get("board_time") or leg.get("depart_time") or (0, 0), tzname)
    depart_iso = iso_local(fdate, leg.get("depart_time") or leg.get("board_time") or (23, 59), tzname)
    expire = (datetime.fromisoformat(depart_iso) + timedelta(hours=3)).isoformat(timespec="seconds")

    pf = f"https://planefinder.net/flight/{flight_compact}"
    fa = f"https://www.flightaware.com/live/flight/{icao}{leg['flight_num']}"

    p = {
        "formatVersion": 1,
        "passTypeIdentifier": config["passTypeIdentifier"],
        "teamIdentifier": config["teamIdentifier"],
        "organizationName": airline_name,
        "serialNumber": f"{leg['pnr']}-{flight_compact}-{fdate.isoformat()}",
        "description": f"{airline_name} boarding pass {o_city} to {d_city}",
        "groupingIdentifier": leg["pnr"],
        "sharingProhibited": False,
        "foregroundColor": fg,
        "backgroundColor": bg,
        "labelColor": label,
        "relevantDate": relevant,
        "expirationDate": expire,
        "barcodes": [{
            "format": "PKBarcodeFormatQR",
            "message": leg["raw"],
            "messageEncoding": "iso-8859-1",
            "altText": f"Seat {leg['seat']} · Seq {leg['seq']}",
        }],
        "boardingPass": {
            "transitType": "PKTransitTypeAir",
            "headerFields": [
                {"key": "flight", "label": "Flight", "value": flight_disp},
                {"key": "seat", "label": "Seat", "value": leg["seat"]},
            ],
            "primaryFields": [
                {"key": "origin", "label": o_city, "value": leg["origin"]},
                {"key": "destination", "label": d_city, "value": leg["dest"]},
            ],
            "secondaryFields": [
                {"key": "passenger", "label": "Passenger", "value": leg["passenger"]},
                {"key": "pnr", "label": "PNR", "value": leg["pnr"]},
                {"key": "seq", "label": "Seq", "value": leg["seq"]},
            ],
            "auxiliaryFields": [],
            "backFields": [
                {"key": "pnr-back", "label": "PNR / booking reference", "value": leg["pnr"]},
                {"key": "track-fa", "label": "Track on FlightAware",
                 "value": fa, "attributedValue": f"<a href='{fa}'>{flight_disp} status</a>"},
                {"key": "track-pf", "label": "Track on Planefinder",
                 "value": pf, "attributedValue": f"<a href='{pf}'>{flight_disp} live map</a>"},
                {"key": "generated", "label": "Note",
                 "value": "Pass generated by pass2wallet from the airline PDF. "
                          "Gate and times can change; check airport screens."},
            ],
        },
    }

    aux = p["boardingPass"]["auxiliaryFields"]
    if leg.get("depart_time"):
        aux.append({"key": "departs", "label": "Departs",
                    "value": f"{fdate.strftime('%d %b')}, {leg['depart_time'][0]:02d}:{leg['depart_time'][1]:02d}"})
    if leg.get("board_time"):
        aux.append({"key": "boarding", "label": "Boarding",
                    "value": f"{leg['board_time'][0]:02d}:{leg['board_time'][1]:02d}",
                    "changeMessage": "Boarding time changed to %@"})
    if leg.get("gate") and leg["gate"] != "-":
        aux.append({"key": "gate", "label": "Gate", "value": leg["gate"],
                    "changeMessage": "Gate changed to %@"})
    if leg.get("terminal") and len(leg["terminal"]) > 1:
        aux.append({"key": "terminal", "label": "Terminal", "value": leg["terminal"]})
    if leg.get("zone"):
        aux.append({"key": "zone", "label": "Zone", "value": leg["zone"]})

    if o:
        p["locations"] = [{"latitude": o[2], "longitude": o[3],
                           "relevantText": f"{o[1]} · {flight_disp} boards"
                                           + (f" at gate {leg['gate']}" if leg.get("gate") and leg["gate"] != "-" else "")}]

    semantics = {
        "airlineCode": carrier,
        "transitProvider": airline_name,
        "departureAirportCode": leg["origin"],
        "destinationAirportCode": leg["dest"],
        "departureAirportName": o[1] if o else leg["origin"],
        "destinationAirportName": d[1] if d else leg["dest"],
        "originalDepartureDate": depart_iso,
        "originalBoardingDate": relevant,
        "confirmationNumber": leg["pnr"],
        "passengerName": {"givenName": leg["passenger"].split(" ")[0],
                          "familyName": leg["passenger"].split(" ")[-1]},
    }
    try:
        semantics["flightNumber"] = int(leg["flight_num"])
    except ValueError:
        pass
    m = re.match(r"(\d+)([A-Z])", leg["seat"] or "")
    if m:
        semantics["seats"] = [{"seatRow": m.group(1), "seatNumber": m.group(2)}]
    if leg.get("gate") and leg["gate"] != "-":
        semantics["departureGate"] = leg["gate"]
    if leg.get("terminal") and len(leg["terminal"]) > 1:
        semantics["departureTerminal"] = leg["terminal"].lstrip("T")
    if o:
        semantics["departureLocation"] = {"latitude": o[2], "longitude": o[3]}
    if d:
        semantics["destinationLocation"] = {"latitude": d[2], "longitude": d[3]}
    p["semantics"] = semantics
    return p


# ---------------- images ----------------

def _font(size):
    for f in ("/System/Library/Fonts/HelveticaNeue.ttc", "/System/Library/Fonts/Helvetica.ttc"):
        try:
            return ImageFont.truetype(f, size)
        except OSError:
            continue
    return ImageFont.load_default()


def parse_rgb(s):
    return tuple(int(x) for x in re.findall(r"\d+", s))


def make_icon(bg_rgb, size):
    img = Image.new("RGB", (size, size), bg_rgb)
    d = ImageDraw.Draw(img)
    s = size
    # simple paper plane
    pts = [(0.14 * s, 0.52 * s), (0.86 * s, 0.22 * s), (0.52 * s, 0.80 * s),
           (0.42 * s, 0.60 * s), (0.60 * s, 0.40 * s), (0.38 * s, 0.56 * s)]
    d.polygon(pts, fill=(255, 255, 255))
    return img


def make_logo(text, size_w, size_h, scale):
    img = Image.new("RGBA", (size_w * scale, size_h * scale), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    f = _font(int(size_h * scale * 0.55))
    d.text((0, size_h * scale * 0.18), text, font=f, fill=(255, 255, 255, 255))
    bbox = img.getbbox()
    if bbox:
        img = img.crop((0, 0, min(size_w * scale, bbox[2] + 4 * scale), size_h * scale))
    return img


def build_assets(pass_json):
    bg = parse_rgb(pass_json["backgroundColor"])
    out = {}
    for name, size in (("icon.png", 29), ("icon@2x.png", 58), ("icon@3x.png", 87)):
        buf = io.BytesIO()
        make_icon(bg, size).save(buf, "PNG")
        out[name] = buf.getvalue()
    for name, scale in (("logo.png", 1), ("logo@2x.png", 2)):
        buf = io.BytesIO()
        make_logo(pass_json["organizationName"], 160, 50, scale).save(buf, "PNG")
        out[name] = buf.getvalue()
    return out


# ---------------- free signing via walletwallet.dev ----------------
# their server signs with their Apple certificate · free tier 1000 passes/month.
# free tier limits: generic layout (not the two-column boarding layout),
# no relevantDate, no location trigger, preset colors only.
# the .ics file written next to the pass covers the "right time" alert instead.

WW_PRESETS = {"6E": "blue", "AI": "red", "IX": "orange", "QP": "purple",
              "SG": "red", "EK": "red", "QR": "purple", "SQ": "blue",
              "BA": "blue", "LH": "blue", "EY": "dark"}


def build_ww_payload(leg):
    o = AIRPORTS.get(leg["origin"])
    d = AIRPORTS.get(leg["dest"])
    carrier = leg["carrier"]
    airline_name = AIRLINES.get(carrier, (carrier,))[0]
    icao = AIRLINES.get(carrier, (carrier, carrier))[1]
    flight_disp = f"{carrier} {leg['flight_num']}"
    fdate = leg.get("date") or julian_to_date(leg["julian_day"])
    dep = leg.get("depart_time")
    sub = fdate.strftime("%d %b").upper() + (f" · DEP {dep[0]:02d}:{dep[1]:02d}" if dep else "")
    secondary = [{"label": "PASSENGER", "value": leg["passenger"]}]
    if leg.get("board_time"):
        secondary.append({"label": "BOARDING",
                          "value": f"{leg['board_time'][0]:02d}:{leg['board_time'][1]:02d}",
                          "changeMessage": "Boarding time changed to %@"})
    if leg.get("gate") and leg["gate"] != "-":
        secondary.append({"label": "GATE", "value": leg["gate"],
                          "changeMessage": "Gate changed to %@"})
    if leg.get("status"):
        secondary.append({"label": "STATUS", "value": leg["status"],
                          "changeMessage": "%@"})
    pf = f"https://planefinder.net/flight/{carrier}{leg['flight_num']}"
    fa = f"https://www.flightaware.com/live/flight/{icao}{leg['flight_num']}"
    return {
        "barcodeValue": leg["raw"],
        "barcodeFormat": "QR",
        "barcodeAltText": f"Seat {leg['seat']} · Seq {leg['seq']}",
        "logoText": f"{airline_name} · {flight_disp}",
        "organizationName": airline_name,
        "headerFields": [{"label": "SEAT", "value": leg["seat"]}],
        "primaryFields": [{"label": sub, "value": f"{leg['origin']} → {leg['dest']}"}],
        "secondaryFields": secondary,
        "backFields": [
            {"label": "PNR / booking reference", "value": leg["pnr"]},
            {"label": "Route", "value": f"{o[0] if o else leg['origin']} to {d[0] if d else leg['dest']}"},
            {"label": "Sequence", "value": leg["seq"]},
            {"label": "Track on FlightAware", "value": fa},
            {"label": "Track on Planefinder", "value": pf},
        ],
        "colorPreset": WW_PRESETS.get(carrier, "dark"),
        "expirationDays": max(1, (fdate - date.today()).days + 2),
        "sharingProhibited": False,
    }


def ww_key(certdir):
    import os
    key = os.environ.get("WALLETWALLET_API_KEY", "")
    svc = certdir / "services.json"
    if not key and svc.exists():
        key = json.loads(svc.read_text()).get("walletwallet_api_key", "")
    if not key:
        sys.exit("no walletwallet api key. sign up free at https://www.walletwallet.dev/signup/ "
                 "then put {\"walletwallet_api_key\": \"...\"} in certs/services.json")
    return key


def ww_request(url, payload, key, method):
    import urllib.request
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(), method=method,
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}",
                 "User-Agent": "pass2wallet/1.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read())


def registry_path(outdir):
    return Path(outdir) / "issued.json"


def registry_load(outdir):
    p = registry_path(outdir)
    entries = json.loads(p.read_text()) if p.exists() else []
    for e in entries:
        if isinstance(e["leg"].get("date"), str):
            e["leg"]["date"] = date.fromisoformat(e["leg"]["date"])
        for k in ("board_time", "depart_time"):
            if e["leg"].get(k):
                e["leg"][k] = tuple(e["leg"][k])
    return entries


def registry_save(entries, outdir):
    def enc(o):
        return o.isoformat() if isinstance(o, date) else o
    registry_path(outdir).write_text(json.dumps(entries, default=enc, indent=1))


def sign_via_walletwallet(leg, outdir, certdir):
    import base64
    key = ww_key(certdir)
    body = ww_request("https://api.walletwallet.dev/api/passes",
                      build_ww_payload(leg), key, "POST")
    fdate = leg.get("date") or julian_to_date(leg["julian_day"])
    out = outdir / f"WW-{leg['pnr']}-{leg['carrier']}{leg['flight_num']}-{fdate.isoformat()}.pkpass"
    out.write_bytes(base64.b64decode(body["applePass"]))
    entries = registry_load(outdir)
    flight_id = f"{leg['carrier']}{leg['flight_num']}"
    entries = [e for e in entries
               if not (e["flight"] == flight_id and e["leg"].get("date") == fdate)]
    entries.append({"serial": body["serialNumber"], "flight": flight_id,
                    "share": body.get("shareUrl", ""), "leg": dict(leg)})
    registry_save(entries, outdir)
    return out, body.get("shareUrl", "")


# ---------------- pass updates (gate, delay, boarding) ----------------

def fetch_aeroapi_status(leg, certdir):
    """flight status from FlightAware AeroAPI (free personal tier).
    returns dict of overrides or exits with a clear message."""
    svc = certdir / "services.json"
    key = json.loads(svc.read_text()).get("aeroapi_key", "") if svc.exists() else ""
    if not key:
        sys.exit("no aeroapi key. get a free one at https://www.flightaware.com/aeroapi/portal "
                 "then add {\"aeroapi_key\": \"...\"} to certs/services.json")
    import urllib.request
    icao = AIRLINES.get(leg["carrier"], (leg["carrier"], leg["carrier"]))[1]
    url = f"https://aeroapi.flightaware.com/aeroapi/flights/{icao}{leg['flight_num']}"
    req = urllib.request.Request(url, headers={"x-apikey": key,
                                               "User-Agent": "pass2wallet/1.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read())
    o = AIRPORTS.get(leg["origin"])
    tz = ZoneInfo(o[4] if o else "Asia/Kolkata")
    fdate = leg["date"] if isinstance(leg.get("date"), date) else julian_to_date(leg["julian_day"])
    flight = None
    for f in data.get("flights", []):
        sched = f.get("scheduled_out") or f.get("scheduled_off")
        if sched and datetime.fromisoformat(sched.replace("Z", "+00:00")).astimezone(tz).date() == fdate:
            flight = f
            break
    if not flight:
        sys.exit(f"aeroapi has no {icao}{leg['flight_num']} on {fdate}")
    over = {}
    if flight.get("gate_origin"):
        over["gate"] = flight["gate_origin"]
    est = flight.get("estimated_out") or flight.get("estimated_off")
    if est:
        loc = datetime.fromisoformat(est.replace("Z", "+00:00")).astimezone(tz)
        over["depart_time"] = (loc.hour, loc.minute)
    delay = flight.get("departure_delay") or 0
    if delay > 300:
        over["status"] = f"Delayed {delay // 60} min"
    elif flight.get("cancelled"):
        over["status"] = "CANCELLED · contact airline"
    else:
        over["status"] = "On time"
    return over


def update_pass(flight_id, overrides, outdir, certdir, auto=False):
    entries = registry_load(outdir)
    match = [e for e in entries if flight_id.replace(" ", "").upper()
             in (e["flight"], e["serial"])]
    if not match:
        sys.exit(f"no issued pass found for {flight_id} in {registry_path(outdir)}")
    e = match[-1]
    if auto:
        overrides = {**fetch_aeroapi_status(e["leg"], certdir), **overrides}
    before = build_ww_payload(e["leg"])
    e["leg"].update({k: v for k, v in overrides.items() if v is not None})
    payload = build_ww_payload(e["leg"])
    key = ww_key(certdir)
    ww_request(f"https://api.walletwallet.dev/api/passes/{e['serial']}",
               payload, key, "PUT")
    registry_save(entries, outdir)
    changed = payload != before
    print(f"{e['flight']} · {'updated, phones notified' if changed else 'no change, nothing sent'}"
          + (f" · {overrides}" if changed else ""))


# ---------------- ics calendar with boarding alarm ----------------

def ics_dt(d, hm, tzname):
    tz = ZoneInfo(tzname)
    dt = datetime(d.year, d.month, d.day, hm[0], hm[1], tzinfo=tz)
    return dt.astimezone(ZoneInfo("UTC")).strftime("%Y%m%dT%H%M%SZ")


def write_ics(legs, outdir):
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//pass2wallet//EN"]
    for leg in legs:
        o = AIRPORTS.get(leg["origin"])
        tzname = o[4] if o else "Asia/Kolkata"
        fdate = leg.get("date") or julian_to_date(leg["julian_day"])
        dep = leg.get("depart_time") or leg.get("board_time") or (12, 0)
        board = leg.get("board_time") or dep
        flight_disp = f"{leg['carrier']} {leg['flight_num']}"
        icao = AIRLINES.get(leg["carrier"], (leg["carrier"], leg["carrier"]))[1]
        fa = f"https://www.flightaware.com/live/flight/{icao}{leg['flight_num']}"
        pf = f"https://planefinder.net/flight/{leg['carrier']}{leg['flight_num']}"
        desc = (f"PNR {leg['pnr']} · seat {leg['seat']} · seq {leg['seq']}"
                + (f" · gate {leg['gate']}" if leg.get("gate") and leg["gate"] != "-" else "")
                + f"\\nFlightAware: {fa}\\nPlanefinder: {pf}")
        start = ics_dt(fdate, dep, tzname)
        end_dt = datetime.strptime(start, "%Y%m%dT%H%M%SZ") + timedelta(hours=2, minutes=30)
        lead = max(0, int((datetime(fdate.year, fdate.month, fdate.day, dep[0], dep[1])
                           - datetime(fdate.year, fdate.month, fdate.day, board[0], board[1])
                           ).total_seconds() // 60))
        lines += [
            "BEGIN:VEVENT",
            f"UID:{leg['pnr']}-{leg['carrier']}{leg['flight_num']}-{fdate.isoformat()}@pass2wallet",
            f"DTSTART:{start}",
            f"DTEND:{end_dt.strftime('%Y%m%dT%H%M%SZ')}",
            f"SUMMARY:{flight_disp} {leg['origin']} to {leg['dest']} · seat {leg['seat']}",
            f"LOCATION:{o[1] if o else leg['origin']}",
            f"DESCRIPTION:{desc}",
            f"URL:{fa}",
            "BEGIN:VALARM",
            "ACTION:DISPLAY",
            f"DESCRIPTION:Boarding now · {flight_disp} · seat {leg['seat']}",
            f"TRIGGER:-PT{lead}M",
            "END:VALARM",
            "BEGIN:VALARM",
            "ACTION:DISPLAY",
            f"DESCRIPTION:Leave for the gate · {flight_disp}",
            f"TRIGGER:-PT{lead + 30}M",
            "END:VALARM",
            "END:VEVENT",
        ]
    lines.append("END:VCALENDAR")
    out = outdir / "flights.ics"
    out.write_text("\r\n".join(lines) + "\r\n")
    return out


# ---------------- signing + packaging ----------------

def load_config(certdir):
    cfg_file = certdir / "config.json"
    if cfg_file.exists():
        return json.loads(cfg_file.read_text())
    return {"passTypeIdentifier": "pass.example.boardingpass",
            "teamIdentifier": "UNSIGNED000"}


def sign_manifest(manifest_bytes, certdir):
    cert_f, key_f, wwdr_f = certdir / "pass_cert.pem", certdir / "pass_key.pem", certdir / "wwdr.pem"
    if not (cert_f.exists() and key_f.exists() and wwdr_f.exists()):
        return None
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.serialization import pkcs7
    cert = x509.load_pem_x509_certificate(cert_f.read_bytes())
    key = serialization.load_pem_private_key(key_f.read_bytes(), password=None)
    wwdr = x509.load_pem_x509_certificate(wwdr_f.read_bytes())
    return (pkcs7.PKCS7SignatureBuilder()
            .set_data(manifest_bytes)
            .add_signer(cert, key, hashes.SHA256())
            .add_certificate(wwdr)
            .sign(serialization.Encoding.DER,
                  [pkcs7.PKCS7Options.DetachedSignature, pkcs7.PKCS7Options.Binary]))


def package(pass_json, outdir, certdir):
    files = {"pass.json": json.dumps(pass_json, indent=2, ensure_ascii=False).encode()}
    files.update(build_assets(pass_json))
    manifest = {name: hashlib.sha1(data).hexdigest() for name, data in files.items()}
    files["manifest.json"] = json.dumps(manifest, indent=2).encode()
    sig = sign_manifest(files["manifest.json"], certdir)
    signed = sig is not None
    if signed:
        files["signature"] = sig
    stem = pass_json["serialNumber"]
    name = f"{stem}.pkpass" if signed else f"UNSIGNED-{stem}.pkpass"
    out = outdir / name
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for fname, data in files.items():
            z.writestr(fname, data)
    return out, signed


# ---------------- main ----------------

def convert(input_path, outdir, certdir, via="local", ics=True):
    input_path = Path(input_path)
    outdir = Path(outdir); outdir.mkdir(parents=True, exist_ok=True)
    certdir = Path(certdir)
    if input_path.suffix.lower() == ".pdf":
        text, payloads = extract_from_pdf(input_path)
    else:
        text, payloads = extract_from_image(input_path)
    legs = [l for l in (parse_bcbp(p) for p in payloads) if l]
    if not legs:
        sys.exit("no boarding pass barcode found in input. "
                 "if the file is a scan, try a sharper image.")
    parse_text_details(text, legs)
    config = load_config(certdir)
    results = []
    for leg in legs:
        if via == "walletwallet":
            out, share = sign_via_walletwallet(leg, outdir, certdir)
            print(f"{out.name}  ·  {leg['carrier']} {leg['flight_num']} "
                  f"{leg['origin']}>{leg['dest']} seat {leg['seat']}  ·  signed by walletwallet")
            if share:
                print(f"  open on iPhone to add: {share}")
        else:
            out, signed = package(build_pass_json(leg, config), outdir, certdir)
            state = "signed" if signed else "UNSIGNED (iPhone will reject it · add certs, see --help)"
            print(f"{out.name}  ·  {leg['carrier']} {leg['flight_num']} "
                  f"{leg['origin']}>{leg['dest']} seat {leg['seat']}  ·  {state}")
        results.append((out, leg))
    if ics:
        cal = write_ics(legs, outdir)
        print(f"{cal.name}  ·  calendar with boarding alarms · AirDrop it to the iPhone")
    return results


def main():
    ap = argparse.ArgumentParser(description=__doc__, epilog=version_stamp(),
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version", action="version", version=version_stamp())
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("convert", help="convert a PDF/image boarding pass to .pkpass")
    c.add_argument("input")
    c.add_argument("-o", "--outdir", default="out")
    c.add_argument("--certs", default=str(HERE / "certs"))
    c.add_argument("--via", choices=["local", "walletwallet"], default="local",
                   help="local = sign with own certs · walletwallet = free signing service")
    c.add_argument("--no-ics", action="store_true", help="skip the calendar file")
    u = sub.add_parser("update", help="push a change to an issued pass (gate, delay, times)")
    u.add_argument("flight", help="flight id like AI123, or the pass serial")
    u.add_argument("--gate")
    u.add_argument("--boarding", help="HH:MM")
    u.add_argument("--departs", help="HH:MM")
    u.add_argument("--status", help='free text, e.g. "Delayed 45 min"')
    u.add_argument("--auto", action="store_true",
                   help="pull gate/delay/times from FlightAware AeroAPI (needs aeroapi_key)")
    u.add_argument("-o", "--outdir", default="out")
    u.add_argument("--certs", default=str(HERE / "certs"))
    args = ap.parse_args()
    if args.cmd == "convert":
        convert(args.input, args.outdir, args.certs, via=args.via, ics=not args.no_ics)
    elif args.cmd == "update":
        def hm(s):
            return tuple(int(x) for x in s.split(":")) if s else None
        update_pass(args.flight,
                    {"gate": args.gate, "board_time": hm(args.boarding),
                     "depart_time": hm(args.departs), "status": args.status},
                    Path(args.outdir), Path(args.certs), auto=args.auto)


if __name__ == "__main__":
    main()
