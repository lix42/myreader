import pipeline as pl


def test_jload_default_on_missing_or_broken(tmp_path):
    assert pl.jload(str(tmp_path / "missing.json"), {"d": 1}) == {"d": 1}
    bad = tmp_path / "bad.json"
    bad.write_text("{not json")
    assert pl.jload(str(bad), []) == []


def test_jsave_roundtrip_creates_dirs_and_leaves_no_tmp(tmp_path):
    p = tmp_path / "a" / "b" / "x.json"
    pl.jsave(str(p), {"t": "café"})
    assert pl.jload(str(p), None) == {"t": "café"}
    assert [f.name for f in p.parent.iterdir()] == ["x.json"]


def test_jsonl_append_and_read(tmp_path):
    p = str(tmp_path / "rows.jsonl")
    assert pl.jl_read(p) == []
    pl.jl_append(p, [{"a": 1}])
    pl.jl_append(p, [{"a": 2}, {"a": 3}])
    with open(p, "a") as f:
        f.write("\n")  # blank lines are skipped
    assert pl.jl_read(p) == [{"a": 1}, {"a": 2}, {"a": 3}]
