"""riduci_har.py eseguito davvero, su un repository finto con un HAR di tre voci di cui una sola serve al test."""
import json
import pathlib
import shutil
import subprocess
import sys

RADICE = pathlib.Path(__file__).resolve().parent.parent
TEST = '''import json, pathlib
def test_voce():
    har = pathlib.Path(__file__).parents[1] / "fixtures" / "har" / "finto.har"
    voci = json.loads(har.read_text(encoding="utf-8"))["log"]["entries"]
    assert any(v["request"]["url"].endswith("/serve") for v in voci)
'''


def _repository(tmp_path, *percorsi):
    (tmp_path / "strumenti").mkdir()
    shutil.copy(RADICE / "strumenti" / "riduci_har.py", tmp_path / "strumenti")
    (tmp_path / "tests" / "clienti").mkdir(parents=True)
    (tmp_path / "tests" / "clienti" / "test_finto.py").write_text(TEST, encoding="utf-8")
    har = tmp_path / "tests" / "fixtures" / "har" / "finto.har"
    har.parent.mkdir(parents=True)
    voci = [{"request": {"method": "GET", "url": f"https://example.org/{p}"}} for p in percorsi]
    har.write_text(json.dumps({"log": {"entries": voci}}), encoding="utf-8")
    return har


def _lancia(tmp_path):
    return subprocess.run([sys.executable, str(tmp_path / "strumenti" / "riduci_har.py"), "finto"],
                          capture_output=True, text=True, encoding="utf-8")


def test_tiene_solo_la_voce_che_serve(tmp_path):
    har = _repository(tmp_path, "uno", "serve", "due")
    esito = _lancia(tmp_path)
    assert esito.returncode == 0, esito.stderr
    assert "voci 3 -> 1" in esito.stdout
    voci = json.loads(har.read_text(encoding="utf-8"))["log"]["entries"]
    assert [v["request"]["url"] for v in voci] == ["https://example.org/serve"]


def test_con_il_test_gia_rosso_non_tocca_l_har(tmp_path):
    har = _repository(tmp_path, "uno")
    prima = har.read_bytes()
    esito = _lancia(tmp_path)
    assert esito.returncode != 0 and "rosso" in esito.stderr
    assert har.read_bytes() == prima
