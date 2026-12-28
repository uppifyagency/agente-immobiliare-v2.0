#!/usr/bin/env python3
"""Riduce tests/fixtures/har/<portale>.har alle sole voci che tests/clienti/test_<portale>.py usa davvero.

Toglie una voce alla volta e rilancia il test: se resta verde la voce non serve e resta fuori, altrimenti torna dentro.
Rilanciato su un HAR già ridotto non toglie nulla.
L'uscita contiene ancora risposte vere: serve solo a capire quali voci imitare in strumenti/sintetiche/<portale>.py.
Non va mai nel repository: il controllo prima del push rifiuta ogni file che non viene dal generatore.
Uso: riduci_har.py <portale> [<portale> ...]
"""
import json
import pathlib
import subprocess
import sys

RADICE = pathlib.Path(__file__).resolve().parent.parent


def verde(portale: str) -> bool:
    test = RADICE / "tests" / "clienti" / f"test_{portale}.py"
    return subprocess.run([sys.executable, "-m", "pytest", "-q", "-x", str(test)], cwd=RADICE,
                          capture_output=True).returncode == 0


def riduci(portale: str) -> None:
    har = RADICE / "tests" / "fixtures" / "har" / f"{portale}.har"
    originale = har.read_text(encoding="utf-8")
    if not verde(portale):
        sys.exit(f"{portale}: il test è rosso già con l'HAR intero, non riduco")
    dati = json.loads(originale)
    voci = dati["log"]["entries"]
    tenute = list(voci)
    try:
        for voce in voci:
            prova = [v for v in tenute if v is not voce]
            dati["log"]["entries"] = prova
            har.write_text(json.dumps(dati, ensure_ascii=False), encoding="utf-8")
            if verde(portale):
                tenute = prova
        dati["log"]["entries"] = tenute
        har.write_text(json.dumps(dati, ensure_ascii=False), encoding="utf-8")
        if not verde(portale):
            raise RuntimeError("test rosso con l'HAR ridotto")
    except BaseException:
        har.write_text(originale, encoding="utf-8")
        raise
    print(f"{portale}: voci {len(voci)} -> {len(tenute)}, byte {len(originale.encode())} -> {har.stat().st_size}")
    for v in tenute:
        print("   ", v["request"]["method"], v["request"]["url"][:160])


if __name__ == "__main__":
    for flusso in (sys.stdout, sys.stderr):
        flusso.reconfigure(encoding="utf-8", errors="replace")
    for nome in sys.argv[1:]:
        riduci(nome)
