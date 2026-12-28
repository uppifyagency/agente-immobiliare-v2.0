"""Pignoramenti dal Tavolare: regole del foglio (priorità, importo, date) e foglio scritto sul modello precedente."""
import json
from datetime import date, datetime

import openpyxl
import pytest
from openpyxl.styles import PatternFill

from motore.portali import giornale
from tests.conftest import usa_agenzia
from motore.portali.foglio_pignoramenti import modello_predefinito, modello_vuoto, scrivi


def test_la_priorita_viene_dallo_stato():
    assert giornale.priorita("decretata") == giornale.priorita("notificata") == "🔴 ALTA"
    assert giornale.priorita("IN ISTRUTTORIA") == "🟡 MEDIA"
    assert giornale.priorita("ritirata") == "⚫ BASSA"
    assert giornale.priorita("eseguita") == "🔵 ASTA"


def test_dei_pignoramenti_si_rilegge_tutto_tranne_le_ritirate():
    assert giornale.da_rileggere("IN ISTRUTTORIA") and giornale.da_rileggere("decretata")
    assert giornale.da_rileggere("eseguita") and not giornale.da_rileggere("ritirata")
    assert not giornale.da_rileggere("eseguita", "proprieta") and giornale.da_rileggere("decretata", "proprieta")


def test_l_importo_e_il_precetto_e_senza_precetto_il_capitale():
    assert giornale.importo({"importo_precetto_totale": 1010.5, "importo_capitale": 930.4}) == (1010.5, "precetto")
    assert giornale.importo({"importo_precetto_totale": None, "importo_capitale": 930.4}) == (
        930.4, "capitale del titolo")
    assert giornale.importo({})[0] is None


def test_una_nascita_d_estate_prima_del_1970_resta_nel_suo_giorno():
    # 02/07/1969 a mezzanotte in Italia (ora legale): come la manda l'API
    ms = int((datetime(1969, 7, 1, 22, 0) - datetime(1970, 1, 1)).total_seconds() * 1000)
    assert giornale.da_millisecondi(ms).date() == date(1969, 7, 2)
    assert giornale.eta(giornale.da_millisecondi(ms), date(2051, 12, 10)) == 82
    assert giornale.eta(giornale.da_millisecondi(ms), date(2051, 7, 1)) == 81


def test_restano_da_leggere_i_titoli_con_le_pagine_e_senza_lettura(tmp_path):
    for gn in ("9001-2051", "9103-2051", "9112-2051"):
        (tmp_path / f"{gn}-Titolo-p1.png").write_bytes(b"")
    (tmp_path / "titoli-letti.json").write_text(json.dumps({"9103/2051": {}}), encoding="utf-8")
    assert giornale.titoli_da_leggere(tmp_path) == ["9001-2051", "9112-2051"]


def test_con_un_tetto_si_aprono_prima_le_nuove_poi_le_aperte(tmp_path):
    elenco = [{"id": str(n), "numeroGN": n, "annoGN": 2051} for n in (1, 2, 3, 4, 5)]
    for n, stato in ((1, "decretata"), (2, "eseguita"), (3, "ritirata")):
        (tmp_path / f"dettaglio-{n}-2051.json").write_text(json.dumps({"statoDomanda": stato}), encoding="utf-8")
    oggi, restano = giornale.da_aprire(elenco, tmp_path, 3)
    assert [v["numeroGN"] for v in oggi] == [4, 5, 1] and restano == 1  # la 3 è ritirata: non si riapre
    tutte, nessuna = giornale.da_aprire(elenco, tmp_path, None)
    assert [v["numeroGN"] for v in tutte] == [4, 5, 1, 2] and nessuna == 0
    proprieta, _ = giornale.da_aprire(elenco, tmp_path, None, "proprieta")
    assert [v["numeroGN"] for v in proprieta] == [4, 5, 1]  # lì anche «eseguita» è chiusa


def test_per_le_intavolazioni_si_legge_la_domanda(tmp_path):
    for nome in ("9001-2051-Titolo-p1.png", "99002-2051-Domanda-p1.png", "99003-2051-Domanda-p1.png"):
        (tmp_path / nome).write_bytes(b"")
    (tmp_path / "titoli-letti.json").write_text(json.dumps({"99003/2051": {}}), encoding="utf-8")
    assert giornale.titoli_da_leggere(tmp_path, "Domanda") == ["99002-2051"]
    assert giornale.titoli_da_leggere(tmp_path) == ["9001-2051"]
    assert giornale.ricerca("Gorizia", "01/11/2051", "01/12/2051", "proprieta", 0, 50).count("idTipologiaRichiesta=1&") == 1


def modello(percorso):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws["A1"], ws["A2"] = "PIGNORAMENTI", "legenda"
    intestazioni = ["N°", "GN", "Data", "Stato", "Priorità", "Tipo", "Debitore", "C.F. Debitore", "Creditore", "Zona",
                    "N.Partite", "Importo Pig. (€)", "Note Importo", "Telefono", "Piano", "Mq", "Rendita €",
                    "Strategia di Contatto", "Note"]
    for i, t in enumerate(intestazioni, 1):
        ws.cell(3, i, t)
    vecchia = [1, "9001/2051", "15/01/2051", "IN ISTRUTTORIA", "🟡 MEDIA", "Persona", "ESEMPIO Ada", "CF", "COND.",
               "GORIZIA", 3, 5150.4, None, "000 123", None, None, None, "Scrivi ora", None]
    for i, v in enumerate(vecchia, 1):
        ws.cell(4, i, v)
    ws.cell(4, 4).fill = PatternFill("solid", fgColor="DDDDDD")
    ws.cell(5, 1, "TOTALE")
    wb.create_sheet("Guida Strategia Contatto")
    wb.save(percorso)


def dettaglio(numero, stato):
    return {"numeroGN": numero, "annoGN": 2051, "statoDomanda": stato, "presentato": 2557494000000,
            "controparti": [{"cognome": "Esempio", "nome": "Ada", "codiceFiscale": "CF-FITTIZIO",
                             "dataNascita": -157766400000}],
            "ricorrenti": [{"denominazione": "Condominio di esempio"}],
            "partite": [{"denominazioneComuneCatastale": "GORIZIA"}] * 3,
            "decreti": [{"dataAccoglimento": 2559135600000}],
            "documentiDomanda": [{"descrizioneTipoDocumento": "Titolo", "numeroDocumento": "x"}]}


def test_il_foglio_tiene_il_lavoro_delle_persone_e_segnala_cosa_e_cambiato(tmp_path):
    modello(tmp_path / "modello.xlsx")
    (tmp_path / "dettaglio-9001-2051.json").write_text(json.dumps(dettaglio(9001, "decretata")), encoding="utf-8")
    (tmp_path / "dettaglio-9002-2051.json").write_text(json.dumps(dettaglio(9002, "ritirata") | {
        "documentiDomanda": []}), encoding="utf-8")
    (tmp_path / "titoli-letti.json").write_text(json.dumps({"9001/2051": {
        "importo_capitale": 7700.6, "importo_precetto_totale": 8600.3, "note": "nota di prova",
        "immobili": [{"via": "Via Prova", "civico": "14", "piano": "secondo"}]}}), encoding="utf-8")

    esito = scrivi(tmp_path / "modello.xlsx", tmp_path, tmp_path / "nuovo.xlsx", date(2051, 12, 10))

    assert esito["pratiche"] == 2 and esito["stati_cambiati"] == 1 and esito["nuove_rispetto_al_modello"] == ["9002/2051"]
    ws = openpyxl.load_workbook(tmp_path / "nuovo.xlsx").worksheets[0]
    r = {ws.cell(3, c).value: ws.cell(4, c).value for c in range(1, 29)}
    assert r["Priorità"] == "🔴 ALTA" and r["Importo Pig. (€)"] == 8600.3
    assert r["Note Importo"] == "precetto · nel foglio precedente 5.150,40 €"
    assert r["Telefono"] == "000 123" and r["Piano"] == "secondo" and r["Indirizzo immobile"] == "Via Prova 14"
    assert r["Strategia di Contatto"].startswith("⚠ stato cambiato da «IN ISTRUTTORIA»") and "Scrivi ora" in r[
        "Strategia di Contatto"]
    assert r["Età debitore"] == 86 and r["Data decreto"] == "04/02/2051" and r["Capitale titolo (€)"] == 7700.6
    assert ws.cell(5, 13).value == "Titolo assente" and ws.cell(5, 5).value == "⚫ BASSA"
    assert ws.cell(6, 12).value == "=SUM(L4:L5)"
    assert r["Tipo creditore"] == "Condominio" and r["N. debitori"] == 1 and r["Altri debitori"] is None


def test_la_riga_del_totale_unita_nel_modello_non_cancella_una_pratica(tmp_path):
    # se il modello unisce le celle del TOTALE, la pratica scritta su quella riga deve conservare GN e stato
    modello(tmp_path / "modello.xlsx")
    wb = openpyxl.load_workbook(tmp_path / "modello.xlsx")
    wb.worksheets[0].merge_cells("A5:K5")
    wb.save(tmp_path / "modello.xlsx")
    for n in (9001, 9002, 9003):
        (tmp_path / f"dettaglio-{n}-2051.json").write_text(json.dumps(dettaglio(n, "decretata")), encoding="utf-8")

    scrivi(tmp_path / "modello.xlsx", tmp_path, tmp_path / "nuovo.xlsx", date(2051, 12, 10))

    ws = openpyxl.load_workbook(tmp_path / "nuovo.xlsx").worksheets[0]
    assert [ws.cell(r, 2).value for r in (4, 5, 6)] == ["9001/2051", "9002/2051", "9003/2051"]
    assert ws.cell(7, 1).value.startswith("TOTALE") and [str(m) for m in ws.merged_cells.ranges] == ["A7:K7"]


def test_piu_debitori_una_riga_per_pratica_e_una_per_persona_che_conserva_il_telefono(tmp_path):
    modello(tmp_path / "modello.xlsx")
    d = dettaglio(9001, "decretata") | {
        "controparti": [{"denominazione": "ESEMPIO SRL", "codiceFiscale": "PIVA"},
                        {"cognome": "Esempio", "nome": "Ada", "codiceFiscale": "CF-ADA", "dataNascita": -157766400000},
                        {"cognome": "Prova", "nome": "Bruno", "codiceFiscale": "CF-BRUNO"}],
        "ricorrenti": [{"denominazione": "BANCA DI ESEMPIO SPA"}, {"cognome": "Esempio", "nome": "Ugo"}]}
    (tmp_path / "dettaglio-9001-2051.json").write_text(json.dumps(d), encoding="utf-8")
    (tmp_path / "dettaglio-9003-2051.json").write_text(json.dumps(dettaglio(9003, "decretata") | {
        "controparti": [{"cognome": "Prova", "nome": "Bruno", "codiceFiscale": "CF-BRUNO"}]}), encoding="utf-8")

    esito = scrivi(tmp_path / "modello.xlsx", tmp_path, tmp_path / "primo.xlsx", date(2051, 12, 10))

    assert esito["pratiche"] == 2 and esito["persone"] == 4
    wb = openpyxl.load_workbook(tmp_path / "primo.xlsx")
    ws = wb.worksheets[0]
    r = {ws.cell(3, c).value: ws.cell(4, c).value for c in range(1, 29)}
    assert r["Debitore"] == "ESEMPIO Ada" and r["C.F. Debitore"] == "CF-ADA" and r["Tipo"] == "Persona"
    assert r["Altri debitori"] == "PROVA Bruno; ESEMPIO SRL" and r["N. debitori"] == 3
    assert r["Creditore"] == "BANCA DI ESEMPIO SPA" and r["Altri creditori"] == "ESEMPIO Ugo"
    assert r["Tipo creditore"] == "Banca o società"
    persone = list(wb["Persone"].iter_rows(min_row=2, values_only=True))
    assert [(p[0], p[3]) for p in persone] == [("9001/2051", "ESEMPIO Ada"), ("9001/2051", "PROVA Bruno"),
                                               ("9001/2051", "ESEMPIO SRL"), ("9003/2051", "PROVA Bruno")]
    assert persone[0][5] == 86 and persone[0][7] == "000 123"  # il telefono della pratica va al debitore principale
    assert persone[1][6] == "9003/2051" and persone[3][6] == "9001/2051"

    wb["Persone"].cell(3, 8, "333 000")  # chi chiama scrive telefono ed esito di Bruno
    wb["Persone"].cell(3, 10, "chiamare di mattina")
    wb.save(tmp_path / "primo.xlsx")
    scrivi(tmp_path / "primo.xlsx", tmp_path, tmp_path / "secondo.xlsx", date(2051, 12, 17))
    dopo = list(openpyxl.load_workbook(tmp_path / "secondo.xlsx")["Persone"].iter_rows(min_row=2, values_only=True))
    assert dopo[1][7] == "333 000" and dopo[1][9] == "chiamare di mattina" and dopo[0][7] == "000 123"
    assert dopo[3][7] is None  # stessa persona, altra pratica: il dato resta sulla sua riga


def test_il_tipo_di_creditore():
    from motore.portali.foglio_pignoramenti import tipo_creditore
    assert tipo_creditore({"denominazione": "CONDOMINIO VIA ROSE 14"}) == "Condominio"
    assert tipo_creditore({"denominazione": "COMUNE DI ESEMPIO"}) == "Ente"
    assert tipo_creditore({"denominazione": "CREDITI DI PROVA S.P.A."}) == "Banca o società"
    assert tipo_creditore({"cognome": "Esempio", "nome": "Ugo"}) == "Privato"


def test_ogni_ufficio_cerca_con_il_suo_id_e_ha_la_sua_cartella(tmp_path, monkeypatch):
    usa_agenzia(monkeypatch, tmp_path)
    assert "idUfficio=42386c57-d35f-43ea-a382-5c5ff6e04743&" in giornale.ricerca(
        "Gorizia", "01/01/2051", "10/12/2051", "pignoramenti", 0, 1)
    assert giornale.cartella_corsia("pignoramenti", "Monfalcone") == tmp_path / "tavolare" / "pignoramenti-Monfalcone"
    assert giornale.cartella_corsia("pignoramenti", "Gradisca d'Isonzo") == tmp_path / "tavolare" / "pignoramenti-Gradisca"


def test_l_ufficio_viene_dalla_configurazione_e_deve_esistere(monkeypatch, tmp_path):
    assert giornale.ufficio_configurato() is None  # agenzia.toml non c'è ancora
    usa_agenzia(monkeypatch, tmp_path)
    assert giornale.ufficio_configurato() is None  # c'è, senza Tavolare
    usa_agenzia(monkeypatch, tmp_path, tavolare={"ufficio": "gorizia", "persona_spid": "Livia Prova"})
    assert giornale.ufficio_configurato() == "Gorizia"
    with pytest.raises(ValueError, match="Atlantide"):
        usa_agenzia(monkeypatch, tmp_path, tavolare={"ufficio": "Atlantide", "persona_spid": "Livia Prova"})


def test_senza_ufficio_la_riga_di_comando_lo_chiede(monkeypatch, capsys):
    with pytest.raises(SystemExit):
        giornale.main(["raccogli"])
    assert "--ufficio" in capsys.readouterr().err


def test_la_prima_volta_il_foglio_parte_dal_modello_vuoto(tmp_path):
    (tmp_path / "dettaglio-9002-2051.json").write_text(json.dumps(dettaglio(9002, "decretata")), encoding="utf-8")
    (tmp_path / "titoli-letti.json").write_text(json.dumps({"9002/2051": {"importo_precetto_totale": 1010.5}}),
                                                encoding="utf-8")
    uscita = tmp_path / "Pignoramenti_Gorizia_2051_2051-12-10.xlsx"
    modello = modello_predefinito(tmp_path, uscita)
    assert modello.name == "modello-vuoto.xlsx"
    esito = scrivi(modello, tmp_path, uscita, date(2051, 12, 10), "Gorizia")
    assert esito["pratiche"] == 1 and esito["importi"] == 1 and esito["nuove_rispetto_al_modello"] == ["9002/2051"]
    wb = openpyxl.load_workbook(uscita)
    ws = wb.worksheets[0]
    assert ws.cell(1, 1).value.startswith("PIGNORAMENTI IMMOBILIARI GORIZIA 2051")
    assert [ws.cell(3, i).value for i in (2, 4, 12, 18)] == ["GN", "Stato", "Importo Pig. (€)", "Strategia di Contatto"]
    assert ws.cell(4, 2).value == "9002/2051" and ws.cell(4, 5).value == "🔴 ALTA" and ws.cell(4, 12).value == 1010.5
    assert ws.cell(4, 4).fill.fgColor.rgb.endswith("F4CCCC") and "€" in ws.cell(4, 12).number_format
    assert "Guida Strategia Contatto" in wb.sheetnames and "Persone" in wb.sheetnames
    # la volta dopo il modello è l'ultimo foglio scritto, non quello che si sta per scrivere
    assert modello_predefinito(tmp_path, tmp_path / "Pignoramenti_Gorizia_2051_2051-12-17.xlsx") == uscita
    assert modello_vuoto(tmp_path / "altro.xlsx").exists()


def test_pagine_png_disegna_le_prime_pagine_e_dice_quante_sono(tmp_path):
    from PIL import Image
    from tests import documenti_finti as finti
    pdf = tmp_path / "7-2030-Titolo.pdf"
    pdf.write_bytes(finti.scansione(*"abcd"))
    assert giornale.pagine_png(pdf) == ""
    assert sorted(f.name for f in tmp_path.glob("*.png")) == [f"7-2030-Titolo-p{n}.png" for n in (1, 2, 3)]
    with Image.open(tmp_path / "7-2030-Titolo-p1.png") as foglio:
        assert foglio.mode == "L" and foglio.size == (973, 487)  # 700 x 350 punti a 100 dpi


def test_pagine_png_disegna_anche_i_campi_compilati(tmp_path):
    from PIL import Image
    from tests import documenti_finti as finti
    minimi = []
    for valore in ("", "Ribes compilato"):
        pdf = tmp_path / "7-2030-Domanda.pdf"
        pdf.write_bytes(finti.modulo("Prima pagina", valore, con_aspetto=False))
        giornale.pagine_png(pdf)
        with Image.open(tmp_path / "7-2030-Domanda-p1.png") as foglio:
            grigio = foglio.crop([n * 100 // 72 for n in (62, 842 - 618, 298, 842 - 602)]).getcolors()
            minimi.append(len(grigio))
    assert minimi[0] == 1 < minimi[1]


def test_pagine_png_salta_la_pagina_rovinata_e_ricostruisce_un_pdf_interrotto(tmp_path):
    from motore.archivio import lettori
    from tests import documenti_finti as finti
    pdf, intero = tmp_path / "7-2030-Titolo.pdf", finti.scansione(*"abc")
    pdf.write_bytes(intero[:intero.rindex(b"\nxref\n")])
    assert giornale.pagine_png(pdf) == lettori.INTERROTTO and len(list(tmp_path.glob("*.png"))) == 3
    for f in tmp_path.glob("*.png"):
        f.unlink()
    pdf.write_bytes(intero.replace(b"[10 0 R", b"[77 0 R"))
    assert giornale.pagine_png(pdf) == "non si aprono le pagine 1"
    assert sorted(f.name[-6:] for f in tmp_path.glob("*.png")) == ["p2.png", "p3.png"]
    assert giornale.titoli_da_leggere(tmp_path) == ["7-2030"]
    pdf.write_bytes(finti.scansione("a").replace(b"[10 0 R", b"[77 0 R"))
    with pytest.raises(lettori.ErroreLettura):
        giornale.pagine_png(pdf)


@pytest.fixture
def raccolta(monkeypatch, tmp_path):
    """Tre pratiche sul portale finto: `file` è il documento di ognuna, `aperte` quelle che la corsa apre."""
    import contextlib
    import types

    from motore.portali import browser, tavolare
    from tests import documenti_finti as finti
    voci = {n: {"id": n, "numeroGN": n, "annoGN": 2030, "statoDomanda": "decretata"} for n in (1, 2, 3)}
    p = types.SimpleNamespace(dove=tmp_path, aperte=[1, 2, 3], scaricati=[], file={n: finti.scansione("a", "b") for n in voci})

    def scarica(scheda, dettaglio, dove, documento):
        n = dettaglio["numeroGN"]
        p.scaricati.append(n)
        if isinstance(p.file[n], Exception):
            raise p.file[n]
        if p.file[n] is None:
            return None
        pdf = dove / f"{n}-2030-{documento}.pdf"
        pdf.write_bytes(p.file[n])
        return pdf

    def corsa():
        p.scaricati.clear()
        esito = giornale.raccogli("", "", "pignoramenti", "Gorizia")
        return esito["titoli_da_leggere"], esito["documenti_da_controllare"]
    p.corsa = corsa
    monkeypatch.setattr(browser, "Scheda", contextlib.nullcontext)
    monkeypatch.setattr(tavolare, "entra", lambda scheda: None)
    monkeypatch.setattr(giornale, "cartella_corsia", lambda corsia, ufficio: tmp_path)
    monkeypatch.setattr(giornale, "cerca", lambda *a: [voci[n] for n in p.aperte])
    monkeypatch.setattr(giornale, "da_aprire", lambda elenco, dove, massimo, corsia: (elenco, 0))
    monkeypatch.setattr(giornale, "chiama", lambda scheda, percorso: voci[int(percorso.split("/")[1])])
    monkeypatch.setattr(giornale, "scarica_titolo", scarica)
    monkeypatch.setattr(giornale, "PAUSA_FRA_PRATICHE_SECONDI", 0)
    return p


def test_un_documento_rovinato_o_incompleto_si_segnala_finche_qualcuno_non_lo_controlla(raccolta):
    from motore.archivio import lettori
    buono = raccolta.file[1]
    raccolta.file |= {1: b"rovinato", 2: buono[:buono.rindex(b"2 0 obj")]}
    atteso = {"1-2030": "PDF rovinato", "2-2030": lettori.INTERROTTO}
    assert raccolta.corsa() == (["2-2030", "3-2030"], atteso) and raccolta.scaricati == [1, 2, 3]
    raccolta.file |= {1: RuntimeError("HTTP 500"), 2: None}  # il portale non lo dà più: la corsa va avanti
    assert raccolta.corsa()[1] == atteso and raccolta.scaricati == []
    raccolta.aperte = []  # pratiche chiuse
    assert raccolta.corsa()[1] == atteso
    (raccolta.dove / "1-2030-Titolo.pdf").unlink()  # controllato a mano
    assert raccolta.corsa()[1] == {"2-2030": lettori.INTERROTTO} and raccolta.scaricati == []
    raccolta.aperte, raccolta.file = [1, 2, 3], dict.fromkeys((1, 2, 3), buono)
    (raccolta.dove / "2-2030-Titolo.pdf").unlink()
    assert raccolta.corsa() == (["1-2030", "2-2030", "3-2030"], {}) and raccolta.scaricati == [1, 2]


@pytest.mark.parametrize("lato", [1_000_000, 9_000_000, 30_000_000_000])
def test_una_pagina_di_misura_assurda_non_ferma_la_raccolta(raccolta, lato):
    from PIL import Image
    from tests import documenti_finti as finti
    raccolta.file[1] = finti.componi(finti.pagina("", "x", misura=(lato, lato)))
    assert raccolta.corsa()[0] == ["1-2030", "2-2030", "3-2030"]
    for png in raccolta.dove.glob("*.png"):
        with Image.open(png) as foglio:
            assert max(foglio.size) <= giornale.LATO_MASSIMO


def test_le_immagini_che_mancano_si_ridisegnano_dal_pdf_che_c_e_gia(raccolta):
    raccolta.corsa()
    for png in raccolta.dove.glob("1-*.png"):
        png.unlink()
    raccolta.file[1] = RuntimeError("HTTP 403")
    assert raccolta.corsa() == (["1-2030", "2-2030", "3-2030"], {}) and raccolta.scaricati == []


def test_un_documento_riscaricato_non_tiene_le_immagini_di_prima(raccolta):
    from tests import documenti_finti as finti
    raccolta.corsa()
    (raccolta.dove / "1-2030-Titolo.pdf").unlink()
    raccolta.file[1] = finti.scansione("sola")
    raccolta.corsa()
    assert [f.name for f in raccolta.dove.glob("1-*.png")] == ["1-2030-Titolo-p1.png"]


def test_un_documento_a_meta_che_il_portale_non_da_piu_resta_da_controllare(raccolta, monkeypatch):
    def si_ferma(pdf, pagine):
        raise KeyboardInterrupt
    with monkeypatch.context() as m:
        m.setattr(giornale, "pagine_png", si_ferma)
        with pytest.raises(KeyboardInterrupt):
            raccolta.corsa()
    raccolta.file[1] = None
    pronte, da_controllare = raccolta.corsa()
    assert "non dà più" in da_controllare["1-2030"] and "1-2030" in pronte  # quello che c'è si legge


def test_una_raccolta_interrotta_si_riprende_dal_documento_a_meta(raccolta, monkeypatch):
    vera, chiamate = giornale.pagine_png, []

    def si_ferma(pdf, pagine):
        chiamate.append(1)
        if len(chiamate) == 2:
            pdf.with_name(f"{pdf.stem}-p1.png").write_bytes(b"x")  # la prima immagine c'è, la seconda no
            raise KeyboardInterrupt
        return vera(pdf, pagine)
    monkeypatch.setattr(giornale, "pagine_png", si_ferma)
    with pytest.raises(KeyboardInterrupt):
        raccolta.corsa()
    raccolta.file[3] = None  # una pratica senza documento non è da controllare
    assert raccolta.corsa() == (["1-2030", "2-2030"], {}) and raccolta.scaricati == [2, 3]
    assert (raccolta.dove / "2-2030-Titolo-p2.png").exists()
    (raccolta.dove / "1-2030-Titolo-p1.png").unlink()
    (raccolta.dove / "1-2030-Titolo-p2.png").unlink()  # corse di versioni precedenti, senza l'elenco
    raccolta.aperte = [1]
    assert raccolta.corsa()[0] == ["1-2030", "2-2030"]
