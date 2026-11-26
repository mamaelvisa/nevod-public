# -*- coding: utf-8 -*-
"""US macro news windows for the news-avoidance hypothesis (user
2026-08-02: XAU turbulent stretches overlay FOMC meetings / big data
prints; skipping them should cut blowups).

Coverage & honesty:
- FOMC: decision-day table 2022..2026-01 (statement 14:00 ET + presser).
  Dates PAST the 2026-01 meeting are not known here — consumers must
  respect `FOMC_COVERAGE_END` instead of silently assuming none happen.
- NFP: rule-based — first Friday of the month, 08:30 ET. The BLS
  occasionally shifts a release (holidays); the rule is documented as an
  approximation, good enough for a clustering test.
- CPI: modeled since 2026-08-03 (CPI_DATES; 2026 + Q4-2025 from the
  published BLS schedule, 2022..mid-2025 reconstructed - screening-grade).
- The rest of the calendar (PPI/PCE/JOLTS/ECB...) is NOT modeled;
  a user-supplied CSV (utc_datetime,label) can be passed via extra_csv
  when a real calendar file is available.

Windows are conservative UTC brackets covering both DST regimes:
- FOMC: 17:30..21:00 UTC on the decision day (14:00 ET statement is
  18:00 UTC in summer / 19:00 in winter, +presser).
- NFP: 12:00..15:00 UTC on the release day (08:30 ET is 12:30/13:30 UTC).
"""
from __future__ import annotations

import csv
import os
from datetime import date, datetime, timedelta

import numpy as np

FOMC_DATES = [
    # decision (statement) days
    "2022-01-26", "2022-03-16", "2022-05-04", "2022-06-15", "2022-07-27",
    "2022-09-21", "2022-11-02", "2022-12-14",
    "2023-02-01", "2023-03-22", "2023-05-03", "2023-06-14", "2023-07-26",
    "2023-09-20", "2023-11-01", "2023-12-13",
    "2024-01-31", "2024-03-20", "2024-05-01", "2024-06-12", "2024-07-31",
    "2024-09-18", "2024-11-07", "2024-12-18",
    "2025-01-29", "2025-03-19", "2025-05-07", "2025-06-18", "2025-07-30",
    "2025-09-17", "2025-10-29", "2025-12-10",
    # 2026: official Fed calendar (verified federalreserve.gov 2026-08-03)
    "2026-01-28", "2026-03-18", "2026-04-29", "2026-06-17", "2026-07-29",
    "2026-09-16", "2026-10-28", "2026-12-09",
]
FOMC_COVERAGE_END = date(2027, 1, 1)   # full official 2026 schedule included

# --------------------------------------------------------------------------
# REGIONAL CENTRAL BANKS (T-205, added 2026-09-03 on the operator's request:
# "add the regional meetings too - BoE and BoJ for GBPJPY, and so on").
#
# WHY THEY MATTER, measured the same day: an FOMC decision moves crosses that
# hold NO dollar at all (GBPJPY monster-swing rate on day+1 is 5.2x baseline,
# GBPCHF 3.9x), while NFP - a dollar-specific data print - does not move them
# (GBPJPY day 0: 0.5x, below baseline). So the rate decision is the global
# event and the local ones had never been modelled here at all.
#
# SOURCING RULE, and it earned itself immediately: dates are transcribed from
# the ISSUING BANK's own page, never from memory or a summary. The first
# extraction of the BoE 2023 table returned SEVEN dates and silently dropped
# 2023-05-11; only a verbatim re-read of the table caught it. An incomplete
# calendar is worse than none - the missing meetings fall into the BASELINE
# bucket and dilute the very effect being measured.
#
# Bank of England - MPC announcement days, 12:00 London. Eight per year, all
# Thursdays. Sources (fetched 2026-09-03):
#   2022 bankofengland.co.uk/news/2021/september/monetary-policy-committee-dates-for-2022
#   2023 bankofengland.co.uk/news/2022/september/monetary-policy-committee-dates-for-2023
#   2024 bankofengland.co.uk/news/2022/december/mpc-dates-for-2024
#   2025 bankofengland.co.uk/news/2023/december/mpc-dates-for-2025
#   2026 bankofengland.co.uk/monetary-policy/upcoming-mpc-dates
BOE_DATES = [
    "2022-02-03", "2022-03-17", "2022-05-05", "2022-06-16",
    "2022-08-04", "2022-09-15", "2022-11-03", "2022-12-15",
    "2023-02-02", "2023-03-23", "2023-05-11", "2023-06-22",
    "2023-08-03", "2023-09-21", "2023-11-02", "2023-12-14",
    "2024-02-01", "2024-03-21", "2024-05-09", "2024-06-20",
    "2024-08-01", "2024-09-19", "2024-11-07", "2024-12-19",
    "2025-02-06", "2025-03-20", "2025-05-08", "2025-06-19",
    "2025-08-07", "2025-09-18", "2025-11-06", "2025-12-18",
    "2026-02-05", "2026-03-19", "2026-04-30", "2026-06-18",
    "2026-07-30", "2026-09-17", "2026-11-05", "2026-12-17",
]
BOE_COVERAGE_END = date(2027, 1, 1)    # full confirmed 2026 schedule included

# Bank of Japan - DECISION day (the final day of each two-day meeting). Eight
# per year. Sources (fetched 2026-09-03):
#   2022-2025 boj.or.jp/en/mopo/mpmsche_minu/past.htm
#   2026      boj.or.jp/en/mopo/mpmsche_minu/index.htm
# HONEST COVERAGE: the 2026 page listed meetings through 2026-07-31 only, so
# the constant stops there - consumers must respect it instead of assuming no
# later meetings happen. Our FX tape ends 2026-07-15 anyway.
BOJ_DATES = [
    "2022-01-18", "2022-03-18", "2022-04-28", "2022-06-17",
    "2022-07-21", "2022-09-22", "2022-10-28", "2022-12-20",
    "2023-01-18", "2023-03-10", "2023-04-28", "2023-06-16",
    "2023-07-28", "2023-09-22", "2023-10-31", "2023-12-19",
    "2024-01-23", "2024-03-19", "2024-04-26", "2024-06-14",
    "2024-07-31", "2024-09-20", "2024-10-31", "2024-12-19",
    "2025-01-24", "2025-03-19", "2025-05-01", "2025-06-17",
    "2025-07-31", "2025-09-19", "2025-10-30", "2025-12-19",
    "2026-01-23", "2026-03-19", "2026-04-28", "2026-06-16",
    "2026-07-31",
]
BOJ_COVERAGE_END = date(2026, 8, 1)    # last date the official page listed

# European Central Bank - Governing Council MONETARY POLICY decision days,
# 14:15 CET press release. Eight per year. Sources (fetched 2026-09-04):
#   2022-2025 ecb.europa.eu/press/govcdec/mopo/<YEAR>/html/index_include.en.html
#   2026      the same page (five decisions already taken) PLUS the meeting
#             calendar ecb.europa.eu/press/calendars/mgcgc/html/index.en.html
#             for the three still ahead - neither page carries the whole year.
# EARNED CAUTION: the first read of the 2025 page returned "5 May" where the
# page says "5 June". It was caught by the RHYTHM, not by luck - ECB decides
# every ~6 weeks and 17 Apr -> 5 May -> 24 Jul leaves an eleven-week hole. Any
# date that breaks a bank's own cadence gets re-read before it is written here.
ECB_DATES = [
    "2022-02-03", "2022-03-10", "2022-04-14", "2022-06-09",
    "2022-07-21", "2022-09-08", "2022-10-27", "2022-12-15",
    "2023-02-02", "2023-03-16", "2023-05-04", "2023-06-15",
    "2023-07-27", "2023-09-14", "2023-10-26", "2023-12-14",
    "2024-01-25", "2024-03-07", "2024-04-11", "2024-06-06",
    "2024-07-18", "2024-09-12", "2024-10-17", "2024-12-12",
    "2025-01-30", "2025-03-06", "2025-04-17", "2025-06-05",
    "2025-07-24", "2025-09-11", "2025-10-30", "2025-12-18",
    "2026-02-05", "2026-03-19", "2026-04-30", "2026-06-11",
    "2026-07-23", "2026-09-10", "2026-10-29", "2026-12-17",
]
ECB_COVERAGE_END = date(2027, 1, 1)

# Bank of Canada - policy interest rate announcements, 09:45 ET. Eight fixed
# dates a year. Sources (fetched 2026-09-04), one press release per year:
#   bankofcanada.ca/<YEAR-1>/<MM>/...schedule-...-announcements...
BOC_DATES = [
    "2022-01-26", "2022-03-02", "2022-04-13", "2022-06-01",
    "2022-07-13", "2022-09-07", "2022-10-26", "2022-12-07",
    "2023-01-25", "2023-03-08", "2023-04-12", "2023-06-07",
    "2023-07-12", "2023-09-06", "2023-10-25", "2023-12-06",
    "2024-01-24", "2024-03-06", "2024-04-10", "2024-06-05",
    "2024-07-24", "2024-09-04", "2024-10-23", "2024-12-11",
    "2025-01-29", "2025-03-12", "2025-04-16", "2025-06-04",
    "2025-07-30", "2025-09-17", "2025-10-29", "2025-12-10",
    "2026-01-28", "2026-03-18", "2026-04-29", "2026-06-10",
    "2026-07-15", "2026-09-02", "2026-10-28", "2026-12-09",
]
BOC_COVERAGE_END = date(2027, 1, 1)

# Swiss National Bank - quarterly monetary policy assessments (March, June,
# September, December). Source (fetched 2026-09-04):
#   snb.ch/en/the-snb/mandates-goals/monetary-policy/decisions
# The page carries 2000..2026; only our window is transcribed. 2026 lists two
# assessments so far, hence the coverage constant.
SNB_DATES = [
    "2022-03-24", "2022-06-16", "2022-09-22", "2022-12-15",
    "2023-03-23", "2023-06-22", "2023-09-21", "2023-12-14",
    "2024-03-21", "2024-06-20", "2024-09-26", "2024-12-12",
    "2025-03-20", "2025-06-19", "2025-09-25", "2025-12-11",
    "2026-03-19", "2026-06-18",
]
SNB_COVERAGE_END = date(2026, 7, 1)

# Reserve Bank of Australia - decision day (the last day of the meeting).
# Source (fetched 2026-09-04): rba.gov.au/monetary-policy/int-rate-decisions/<YEAR>/
# NOTE THE SCHEDULE CHANGE, and it is not a transcription error: 2022 and 2023
# have ELEVEN meetings (monthly except January); from 2024 the RBA moved to
# EIGHT. A count check that assumed a constant number per year would have
# "fixed" the right data into the wrong data.
RBA_DATES = [
    "2022-02-01", "2022-03-01", "2022-04-05", "2022-05-03", "2022-06-07",
    "2022-07-05", "2022-08-02", "2022-09-06", "2022-10-04", "2022-11-01",
    "2022-12-06",
    "2023-02-07", "2023-03-07", "2023-04-04", "2023-05-02", "2023-06-06",
    "2023-07-04", "2023-08-01", "2023-09-05", "2023-10-03", "2023-11-07",
    "2023-12-05",
    "2024-02-06", "2024-03-19", "2024-05-07", "2024-06-18", "2024-08-06",
    "2024-09-24", "2024-11-05", "2024-12-10",
    "2025-02-18", "2025-04-01", "2025-05-20", "2025-07-08", "2025-08-12",
    "2025-09-30", "2025-11-04", "2025-12-09",
]
RBA_COVERAGE_END = date(2026, 1, 1)      # 2026 schedule not transcribed yet

# RBNZ: NOT MODELLED. rbnz.govt.nz answers 403 to a plain fetch (two entry
# points tried 2026-09-04). Dates are NOT written from memory - see the
# sourcing rule above. Needs a different channel (a browser session), not a
# guess. NZD pairs therefore carry FOMC only until this is closed.

#: which banks a symbol should be profiled against (T-205). USD is on the
#: list for every pair, not because of the quote currency but because the
#: measurement above shows the Fed moving crosses that hold no dollar.
SYMBOL_BANKS = {
    "EURUSD": ("FOMC", "ECB"),   "EURGBP": ("FOMC", "ECB", "BOE"),
    "EURCHF": ("FOMC", "ECB", "SNB"),  "EURCAD": ("FOMC", "ECB", "BOC"),
    "EURJPY": ("FOMC", "ECB", "BOJ"),  "EURAUD": ("FOMC", "ECB", "RBA"),
    "GBPUSD": ("FOMC", "BOE"),   "GBPJPY": ("FOMC", "BOE", "BOJ"),
    "GBPCHF": ("FOMC", "BOE", "SNB"),  "GBPCAD": ("FOMC", "BOE", "BOC"),
    "GBPAUD": ("FOMC", "BOE", "RBA"),
    "USDJPY": ("FOMC", "BOJ"),   "USDCHF": ("FOMC", "SNB"),
    "USDCAD": ("FOMC", "BOC"),
    "CADJPY": ("FOMC", "BOC", "BOJ"),  "CADCHF": ("FOMC", "BOC", "SNB"),
    "CHFJPY": ("FOMC", "SNB", "BOJ"),
    "AUDCAD": ("FOMC", "RBA", "BOC"),  "AUDCHF": ("FOMC", "RBA", "SNB"),
    "AUDJPY": ("FOMC", "RBA", "BOJ"),  "AUDUSD": ("FOMC", "RBA"),
    # NZD-пары несут только ФРС: RBNZ недоступен (403), а вписывать даты по
    # памяти запрещено правилом источника выше.
    "NZDUSD": ("FOMC",), "NZDCAD": ("FOMC", "BOC"), "NZDCHF": ("FOMC", "SNB"),
    "NZDJPY": ("FOMC", "BOJ"),
    "XAUUSD": ("FOMC",),
}

BANK_DATES = {"FOMC": FOMC_DATES, "BOE": BOE_DATES, "BOJ": BOJ_DATES,
              "ECB": ECB_DATES, "BOC": BOC_DATES, "SNB": SNB_DATES,
              "RBA": RBA_DATES}

# CPI release days (08:30 ET prints). Sources: 2026 + Q4-2025 from the
# published BLS schedule (fetched 2026-08-03; Oct-2025 report CANCELED in
# the shutdown - no date for it; Nov-2025 data moved to Dec 18); 2022..
# mid-2025 reconstructed from the historical record - screening-grade,
# spot-check against bls.gov before using for anything contractual.
CPI_DATES = [
    "2022-01-12", "2022-02-10", "2022-03-10", "2022-04-12", "2022-05-11",
    "2022-06-10", "2022-07-13", "2022-08-10", "2022-09-13", "2022-10-13",
    "2022-11-10", "2022-12-13",
    "2023-01-12", "2023-02-14", "2023-03-14", "2023-04-12", "2023-05-10",
    "2023-06-13", "2023-07-12", "2023-08-10", "2023-09-13", "2023-10-12",
    "2023-11-14", "2023-12-12",
    "2024-01-11", "2024-02-13", "2024-03-12", "2024-04-10", "2024-05-15",
    "2024-06-12", "2024-07-11", "2024-08-14", "2024-09-11", "2024-10-10",
    "2024-11-13", "2024-12-11",
    "2025-01-15", "2025-02-12", "2025-03-12", "2025-04-10", "2025-05-13",
    "2025-06-11", "2025-07-15", "2025-08-12", "2025-09-11", "2025-10-24",
    "2025-12-18",
    "2026-01-13", "2026-02-13", "2026-03-11", "2026-04-10", "2026-05-12",
    "2026-06-10", "2026-07-14", "2026-08-12", "2026-09-11", "2026-10-14",
    "2026-11-10", "2026-12-10",
]


def nfp_dates(year_from: int, year_to: int) -> list[date]:
    """First Friday of each month (approximation, see module docstring)."""
    out = []
    for y in range(year_from, year_to + 1):
        for m in range(1, 13):
            d = date(y, m, 1)
            d += timedelta(days=(4 - d.weekday()) % 7)
            out.append(d)
    return out


def windows(date_from: datetime, date_to: datetime,
            extra_csv: str | None = None) -> list[tuple[np.datetime64, np.datetime64, str]]:
    """All modeled news windows intersecting [date_from, date_to), as
    (start_utc, end_utc, label). Consumers must check FOMC coverage."""
    out = []
    for iso in FOMC_DATES:
        d = datetime.fromisoformat(iso)
        if date_from - timedelta(days=1) <= d <= date_to:
            out.append((np.datetime64(d + timedelta(hours=17, minutes=30)),
                        np.datetime64(d + timedelta(hours=21)), "FOMC"))
    for d in nfp_dates(date_from.year, date_to.year):
        dt = datetime(d.year, d.month, d.day)
        if date_from - timedelta(days=1) <= dt <= date_to:
            out.append((np.datetime64(dt + timedelta(hours=12)),
                        np.datetime64(dt + timedelta(hours=15)), "NFP"))
    for iso in CPI_DATES:
        d = datetime.fromisoformat(iso)
        if date_from - timedelta(days=1) <= d <= date_to:
            # same conservative bracket as NFP: 08:30 ET print is
            # 12:30/13:30 UTC depending on DST
            out.append((np.datetime64(d + timedelta(hours=12)),
                        np.datetime64(d + timedelta(hours=15)), "CPI"))
    if extra_csv and os.path.exists(extra_csv):
        with open(extra_csv, newline="", encoding="utf-8") as f:
            for row in csv.reader(f):
                if not row or row[0].startswith("#"):
                    continue
                t = np.datetime64(row[0])
                half = np.timedelta64(90, "m")
                out.append((t - half, t + half, row[1] if len(row) > 1 else "extra"))
    out.sort(key=lambda w: w[0])
    return out


def in_any_window(t: np.datetime64, wins: list, pad_before_h: float = 0.0,
                  pad_after_h: float = 0.0) -> str | None:
    """Label of the first window containing t (with optional padding), or
    None. Linear scan is fine for study-scale usage; vectorize if hot."""
    pb = np.timedelta64(int(pad_before_h * 60), "m")
    pa = np.timedelta64(int(pad_after_h * 60), "m")
    for s, e, lbl in wins:
        if s - pb <= t <= e + pa:
            return lbl
    return None
