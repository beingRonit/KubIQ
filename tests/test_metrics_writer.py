import json
import pytest
from pipeline.email_processing.src.eval import metrics_writer as mw

def test_write_metric_twice_and_signature(tmp_path):
    p=tmp_path/'metrics.json'
    mw.write_metric('E1','synthetic_test',{'n':1},p)
    mw.write_metric('E1','synthetic_test',{'n':2},p)
    assert json.loads(p.read_text())['experiments']['E1']['synthetic_test']['n']==2
    assert mw.write_metric.__name__=='write_metric'

def test_invalid_existing_preserved_and_backed_up(tmp_path):
    p=tmp_path/'metrics.json';p.write_text('{bad')
    with pytest.raises(mw.InvalidMetricsFile):mw.write_metric('E1','x',{},p)
    assert p.read_text()=='{bad' and (tmp_path/'metrics.corrupt.bak').read_text()=='{bad'

def test_failed_replace_preserves_previous(tmp_path,monkeypatch):
    p=tmp_path/'metrics.json'; p.write_text('{"schema_version":"1.0","experiments":{}}')
    original=p.read_bytes()
    def fail(*a):raise OSError('simulated replace failure')
    monkeypatch.setattr(mw.os,'replace',fail)
    with pytest.raises(OSError,match='simulated'):mw.write_metric('E1','x',{},p)
    assert p.read_bytes()==original
