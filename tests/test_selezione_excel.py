"""L'Excel con tutte le case: ogni gruppo di unisci è una riga, i giudizi si agganciano a qualsiasi link della casa."""
import importlib.util
import json
from pathlib import Path

import openpyxl

spec = importlib.util.spec_from_file_location("selezione", Path(__file__).parents[1] / "plugin/strumenti/selezione_excel.py")
selezione = importlib.util.module_from_spec(spec)
spec.loader.exec_module(selezione)


def gruppo(etichetta, link, prezzo):
    return {"etichetta": etichetta, "portali": ["a", "b"][:len(link)], "link": link, "motivo": "", "avvisi": [],
            "annunci": [{"prezzo": prezzo, "mq": 61, "indirizzo": etichetta, "piano": "7"}]}


def test_ogni_casa_ha_una_riga_e_le_proposte_vengono_prima(tmp_path):
    unione = tmp_path / "unione.json"
    unione.write_text(json.dumps({"gruppi": [
        gruppo("Via Uno", ["https://a/1", "https://b/1"], 170000),
        gruppo("Via Due", ["https://a/2"], 160000),
        gruppo("Via Tre", ["https://a/3"], 162000),
        gruppo("Via Uno", ["https://b/9"], 171000),  # etichette uguali: la chiave è il link
    ]}), encoding="utf-8")
    giudizi = tmp_path / "giudizi.json"
    giudizi.write_text(json.dumps({"richiesta": "bilocale", "case": {
        "https://b/1": {"esito": "proposta 1", "motivo": "motivo uno"},   # secondo link della casa
        "https://a/3": {"esito": "scartata", "motivo": "motivo due"},
        "https://a/404": {"esito": "tenuta"},
    }}), encoding="utf-8")
    uscita = tmp_path / "case.xlsx"

    selezione.main(str(unione), str(giudizi), str(uscita))

    righe = list(openpyxl.load_workbook(uscita)["Case"].iter_rows(min_row=4, values_only=True))
    assert [(r[0], r[4]) for r in righe] == [("proposta 1", "Via Uno"), ("non valutata", "Via Due"),
                                             ("non valutata", "Via Uno"), ("scartata", "Via Tre")]
    assert righe[0][15:17] == ("https://a/1", "https://b/1")


def test_un_giudizio_su_un_link_che_non_esiste_viene_segnalato(tmp_path, capsys):
    unione = tmp_path / "unione.json"
    unione.write_text(json.dumps({"gruppi": [gruppo("Via Uno", ["https://a/1"], 1)]}), encoding="utf-8")
    giudizi = tmp_path / "giudizi.json"
    giudizi.write_text(json.dumps({"case": {"https://a/404": {"esito": "proposta 1"}}}), encoding="utf-8")

    selezione.main(str(unione), str(giudizi), str(tmp_path / "case.xlsx"))

    assert json.loads(capsys.readouterr().out)["giudizi_senza_casa"] == ["https://a/404"]
