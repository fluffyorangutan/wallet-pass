# decisions

1. 26 aug 2026 · Barcode is the source of truth (name, PNR, route, flight, date, seat, seq). PDF text only fills times, gate, zone, terminal. The barcode payload is copied byte-for-byte into the pass so airline scanners read exactly what the airline issued.
2. 26 aug 2026 · Lock screen behaviour via standard PassKit fields · `relevantDate` set to boarding time, `locations` set to departure airport coordinates. No server, no push updates.
3. 26 aug 2026 · Flight tracking as back-of-pass links (Flightradar24, FlightAware). Flighty has no public deep-link scheme.
4. 26 aug 2026 · Signing with `cryptography` PKCS7 in Python · no openssl CLI dependency, no brew.
5. 26 aug 2026 · Both legs of one PNR share `groupingIdentifier` so Wallet stacks them.
6. 26 aug 2026 · `certs/` and `out/` are git-ignored. Private keys, API keys and personal passes never enter the repo.
7. 26 aug 2026 · No Apple Developer account for now. Free signing via walletwallet.dev API (`--via walletwallet`) · their cert signs, free tier 1000 passes/month. Trade-offs accepted: generic layout instead of the boarding two-column, no location trigger, barcode + name + PNR pass through their server. Rejected: Pass2U API (enterprise only, key by email), NeatPass (manual scanner app), MakePass (site gone).
8. 26 aug 2026 · The tool always also writes `out/flights.ics` · calendar events with alarms at boarding time and 30 min before boarding. This restores the lock-screen-at-the-right-time behaviour the free signer cannot provide.
9. 26 aug 2026 · Trackers on the pass: FlightAware + Planefinder (both link formats verified live). Flightradar24 removed on Nevil's call. Flighty gets no link · their per-flight URLs only exist as shares out of the app (verified: even AA100 404s). Flighty connection is via calendar sync of `flights.ics` instead.
10. 26 aug 2026 · Live pass updates via WalletWallet `PUT /api/passes/<serial>` · phones get an Apple push in seconds, fields with changeMessage raise a lock screen banner, unchanged PUTs are free. Issued serials tracked in `out/issued.json`. Status source for `--auto` is FlightAware AeroAPI. A live map on the pass is impossible · Wallet has no such surface, Flighty covers it.
11. 27 aug 2026 · AeroAPI auto-updates parked · no key set up. Planefinder covers live tracking. The `--auto` code stays in the tool, dormant. Manual `update` flags are the supported path.
12. 7 dec 2026 · Public cut: fresh repo with one first commit, MIT licence, CREDITS.md, VERSION as the one stamp source (printed by `--help` and `--version`). Sample ids only in the docs. Airport table sorted by code.
