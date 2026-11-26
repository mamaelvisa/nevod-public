from python_bridge.analyze_grid_stats import _split_by_schema, summarize_grids


def _row(schema_version=2, levels=2, profit=10.0, closed=True):
    row = {"direction": 1, "levels": levels, "closed": closed, "lifetime_hours": 5.0, "profit": profit}
    if schema_version is not None:
        row["schema_version"] = schema_version
    return row


def test_split_by_schema_separates_current_from_legacy():
    rows = [_row(schema_version=2), _row(schema_version=None), _row(schema_version=1)]
    current, legacy = _split_by_schema(rows)
    assert len(current) == 1
    assert len(legacy) == 2


def test_summarize_grids_excludes_legacy_by_default(capsys):
    rows = [_row(schema_version=2, profit=10.0)] + [_row(schema_version=None, profit=999.0) for _ in range(5)]
    summarize_grids(rows)
    out = capsys.readouterr().out
    assert "Всего сеток (циклов): 1" in out
    assert "Пропускаю 5" in out


def test_summarize_grids_include_legacy_combines_both(capsys):
    rows = [_row(schema_version=2, profit=10.0)] + [_row(schema_version=None, profit=999.0) for _ in range(5)]
    summarize_grids(rows, include_legacy=True)
    out = capsys.readouterr().out
    assert "Всего сеток (циклов): 6" in out
    assert "ВНИМАНИЕ" in out


def test_summarize_grids_no_legacy_no_warning(capsys):
    rows = [_row(schema_version=2)]
    summarize_grids(rows)
    out = capsys.readouterr().out
    assert "Пропускаю" not in out
    assert "ВНИМАНИЕ" not in out
