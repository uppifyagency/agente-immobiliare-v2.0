"""La ricerca e la lettura dall'indice."""
import datetime as dt
import sqlite3
import sys
import types

import pytest

from motore.archivio import indice
from tests import documenti_finti as finti
from tests.archivio_finto import Archivio

INDIRIZZO = "https://example.org/x.ics"
OGGI = dt.date.today()


@pytest.fixture
def ar(monkeypatch, tmp_path):
    ar = Archivio(monkeypatch, tmp_path)
    ar.scrivi("Vendite/proposta.txt", "La proposta d'acquisto per l'attico è già firmata")
    ar.scrivi("Vendite/note.txt", "proposta: telefonare domani")
    ar.scrivi("Affitti/canone.txt", "canone concordato, efficienza energetica")
    return ar


def test_tutte_le_parole_senza_accenti_e_maiuscole(ar):
    ar.aggiorna()
    assert ar.trova("PROPOSTA gia") == ["proposta.txt"]
    assert ar.trova("proposta") == ["note.txt", "proposta.txt"] and ar.trova("proposta inesistente") == []


def test_frase_esatta_inizio_di_parola_e_segni(ar):
    ar.aggiorna()
    assert ar.trova('"attico è già"') == ["proposta.txt"] and ar.trova('"già attico"') == []
    assert ar.trova("energ*") == ["canone.txt"] and ar.trova("energ") == []
    # Nessun testo di una persona è un errore di sintassi.
    for strano in ("d'acquisto", 'attico"', "attico AND (", "attico -", "attico: ^", "NEAR/2 attico*"):
        indice.cerca(ar.indice, strano)
    assert ar.trova("d'acquisto -") == ["proposta.txt"]


def test_gli_accenti_ammucchiati_si_fermano_a_un_massimo_e_gli_altri_restano():
    assert indice.pulisci("a" + "\u0323" * 500 + "b") == "ạ" + "\u0323" * (indice.MASSIMI_ACCENTI - 1) + "b"
    assert indice.pulisci("α\u0301" * 50) == "ά" * 50  # una lettera nuova ricomincia il conto
    assert indice.pulisci("pri\xadmu\0la") == "primula"


def test_legature_e_accenti_scomposti_si_trovano(ar):
    ar.scrivi("a.txt", "certi\ufb01cato della citta\u0300, clas\xadse")
    ar.aggiorna()
    assert ar.trova("certificato città classe") == ["a.txt"]


def test_il_nome_e_la_cartella_contano_e_il_nome_pesa_di_piu(ar):
    ar.scrivi("fresia.txt", "una due tre")
    ar.scrivi("altro.txt", "fresia fresia tre")
    ar.aggiorna()
    assert ar.trova("affitti") == ["canone.txt"]
    assert [r["titolo"] for r in indice.cerca(ar.indice, "fresia")["risultati"]] == ["fresia.txt", "altro.txt"]


def test_dove_fonte_massimo_ed_estratto(ar):
    ar.aggiorna()
    assert ar.trova("proposta", dove="vendite\\pro") == ["proposta.txt"] and ar.trova(dove="AFFITTI") == ["canone.txt"]
    assert ar.trova("proposta", fonte="calendari") == []
    esito = indice.cerca(ar.indice, "proposta", massimo=1)
    assert esito["trovati"] == 2 and len(esito["risultati"]) == 1
    r = indice.cerca(ar.indice, "attico")["risultati"][0]
    assert "«attico»" in r["estratto"] and r["percorso"] == str(ar.documenti / "Vendite" / "proposta.txt") and r["data"]
    assert r["id"].startswith("documenti:") and "avviso" not in r and "contenuto" not in r


def test_periodo_e_ordine_per_data(ar):
    import os
    for nome, giorno in (("Vendite/note.txt", (2030, 5, 10)), ("Vendite/proposta.txt", (2030, 5, 12))):
        quando = dt.datetime(*giorno, 15).timestamp()
        os.utime(ar.documenti / nome, (quando, quando))
    ar.aggiorna()
    assert ar.trova("proposta", dal="2030-05-10", al="2030-05-10") == ["note.txt"]
    assert ar.trova("proposta", dal="2030-05-11") == ["proposta.txt"] and ar.trova("proposta", al="2030-05-09") == []
    assert [r["titolo"] for r in indice.cerca(ar.indice, "proposta", ordina="data")["risultati"]] == ["proposta.txt", "note.txt"]


def test_un_evento_che_si_ripete_da_la_data_nel_periodo_o_la_prossima(ar):
    ar.configura(calendari=["Visite"])
    ar.cassaforte["archivio-ics-visite"] = INDIRIZZO
    inizio = dt.datetime.combine(OGGI - dt.timedelta(days=15), dt.time(9))
    ar.ics[INDIRIZZO] = finti.calendario(finti.evento("a", "Riunione", inizio, None, "RRULE:FREQ=WEEKLY"),
                                         finti.evento("b", "Fiera", OGGI, OGGI + dt.timedelta(days=4)))
    ar.aggiorna()

    def data(**periodo):
        r = indice.cerca(ar.indice, "riunione", **periodo)["risultati"]
        return r[0]["data"][:10] if r else None
    passata = (inizio + dt.timedelta(days=7)).date().isoformat()
    assert data(dal=passata, al=passata) == passata
    assert data() == (inizio + dt.timedelta(days=21)).date().isoformat()
    vuoto = (inizio + dt.timedelta(days=8)).date().isoformat()
    assert data(dal=vuoto, al=vuoto) is None
    in_mezzo = (OGGI + dt.timedelta(days=2)).isoformat()  # un evento lungo si trova anche da un giorno in mezzo
    assert ar.trova("fiera", dal=in_mezzo, al=in_mezzo) == ["Fiera"]


def test_le_date_di_una_serie_nel_periodo_e_l_ordine_per_quando_cade(ar):
    ar.configura(calendari=["Visite"])
    ar.cassaforte["archivio-ics-visite"] = INDIRIZZO
    inizio = dt.datetime.combine(OGGI - dt.timedelta(days=300), dt.time(9))
    ar.ics[INDIRIZZO] = finti.calendario(finti.evento("a", "Riunione fissa", inizio, None, "RRULE:FREQ=DAILY"),
                                         finti.evento("b", "Riunione vecchia", inizio + dt.timedelta(days=100)))
    ar.aggiorna()

    def cerca(giorni):
        fine = OGGI + dt.timedelta(days=giorni)
        return indice.cerca(ar.indice, "fissa", dal=OGGI.isoformat(), al=fine.isoformat())["risultati"][0]
    assert [d[:10] for d in cerca(2)["date_nel_periodo"]] == [(OGGI + dt.timedelta(days=n)).isoformat() for n in range(3)]
    assert "date_nel_periodo" not in cerca(0)
    assert len(cerca(60)["date_nel_periodo"]) == indice.MASSIME_DATE + 1 and cerca(60)["date_nel_periodo"][-1] == "…"
    # La serie è cominciata prima dell'altra, ma la sua prossima volta è la più recente.
    assert [r["titolo"] for r in indice.cerca(ar.indice, "riunione", ordina="data")["risultati"]] == ["Riunione fissa", "Riunione vecchia"]


def test_uno_schema_interrotto_a_meta_non_lascia_un_indice_rotto(ar, monkeypatch):
    with monkeypatch.context() as m:
        m.setattr(indice, "SCHEMA", indice.SCHEMA + " create table rotta(; ")
        assert ar.aggiorna()["esito"] == "con errori"
    ar.scrivi("a.txt", "primula")
    assert ar.aggiorna()["esito"] == "riuscito" and ar.trova("primula") == ["a.txt"]


def test_i_percorsi_lunghi_di_windows(monkeypatch):
    monkeypatch.setattr(indice, "sys", types.SimpleNamespace(platform="win32"))
    monkeypatch.setattr(indice.os.path, "abspath", lambda p: p)
    assert indice.percorso_lungo("C:\\a") == "\\\\?\\C:\\a" and indice.percorso_lungo("\\\\nas\\a") == "\\\\?\\UNC\\nas\\a"
    assert indice.percorso_lungo("\\\\?\\C:\\a") == "\\\\?\\C:\\a"


def test_richieste_sbagliate_dicono_cosa_fare(ar):
    with pytest.raises(indice.ErroreIndice, match="non c'è ancora"):
        indice.cerca(ar.indice, "x")
    ar.aggiorna()
    for opzioni, errore in (({"parole": " - "}, "almeno una parola"), ({"parole": "x", "dal": "1/2/2030"}, "AAAA-MM-GG"),
                            ({"parole": "x", "ordina": "boh"}, "rilevanza o data")):
        with pytest.raises(indice.ErroreIndice, match=errore):
            indice.cerca(ar.indice, **opzioni)


def test_leggi_a_pezzi(ar):
    ar.scrivi("lungo.txt", "inizio " + "a" * 100 + " fine")
    ar.aggiorna()
    voce = indice.cerca(ar.indice, "inizio")["risultati"][0]["id"]
    primo = indice.leggi(ar.indice, voce, 0, 50)
    assert len(primo["testo"]) == 50 and primo["continua_da"] == 50 and primo["caratteri_in_tutto"] == 112
    resto = indice.leggi(ar.indice, voce, 50, 500)
    assert (primo["testo"] + resto["testo"]).endswith(" fine") and "continua_da" not in resto
    for sbagliato in ("", "documenti:x", "documenti:999", voce.replace("documenti", "calendari")):
        with pytest.raises(indice.ErroreIndice):
            indice.leggi(ar.indice, sbagliato)


def test_una_versione_piu_recente_non_si_tocca(ar):
    ar.aggiorna()
    c = sqlite3.connect(ar.indice / indice.NOME)
    c.execute("pragma user_version=99")
    c.close()
    assert "aggiorna il plugin" in ar.aggiorna()["errori"][0]


@pytest.mark.skipif(sys.platform == "win32", reason="su Windows valgono i permessi della cartella dell'utente")
def test_la_cartella_dell_indice_e_solo_dell_utente(ar):
    ar.aggiorna()
    assert ar.indice.stat().st_mode & 0o077 == 0


def test_una_fonte_nuova_entra_senza_cambiare_lo_schema(ar):
    """Una riga con una fonte che ancora non esiste si cerca e si legge come le altre."""
    ar.aggiorna()
    c = indice.apri(ar.indice)
    voce = c.execute("insert into voce(fonte, origine, rif, titolo, inizio, stato) values('note','quaderno','m1','Offerta',"
                     "'2030-01-02T10:00','letto')").lastrowid
    indice.metti_testo(c, voce, "Offerta", "anna@example.org", "parola girasole")
    c.commit()
    c.close()
    assert ar.trova("girasole", fonte="note") == ["Offerta"] and ar.trova("offerta", dal="2030-01-02", al="2030-01-02")
    assert "girasole" in indice.leggi(ar.indice, f"note:{voce}")["testo"]
    ar.aggiorna()
    assert ar.trova("girasole") == ["Offerta"]
