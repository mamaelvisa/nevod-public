# -*- coding: utf-8 -*-
"""Nevod human-facing report (TESTER_CONCEPT §4а): on-demand, results
first, set-file in the footer, PDF export. Machine processing keeps using
the catalog/library - this package is for humans only."""
from .builder import LegReport, ReportData, build_html, save_pdf  # noqa: F401
