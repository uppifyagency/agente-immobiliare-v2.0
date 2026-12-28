"""La pagina dell'annuncio letta dalle pagine sintetiche, e dettagli() con un trasporto finto."""
import importlib.util
import json
import pathlib

import pytest

from motore import dettagli as modulo
from motore import trasporto, trova
from motore.clienti import PORTALI
from motore.dettaglio import SENZA_LETTORE, LETTORI, lettore_di
from motore.portali.modello import Annuncio, ErrorePortale, ErroreRichiesta, Esito, Richiesta, Risultato
from motore.trasporto import Bloccato, Risposta
from tests.conftest import usa_agenzia

spec = importlib.util.spec_from_file_location(
    "server", pathlib.Path(__file__).resolve().parents[1] / "plugin" / "server" / "server.py")
server = importlib.util.module_from_spec(spec)
spec.loader.exec_module(server)
PAGINE = pathlib.Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "dettaglio"
# L'id dell'annuncio nella pagina dettaglio/<portale>.html, dal catalogo sintetico.
ID = {
    "tuttocasa": "8511650",
    "casadaprivato": "994544",
    "casait": "19858198",
    "wikicasa": "17236408",
    "bakeca": "2014897887870",
    "cercacasa": "eeac30414e2af6d254530e2c",
    "astegiudiziarie": "2513583",
}


def leggi(portale: str, id_: str | None = None):
    lettore = lettore_di(portale)
    id_ = id_ or ID[portale]
    dati = lettore.dati_da_html((PAGINE / f"{portale}.html").read_text(encoding="utf-8"))
    return lettore.estrai_dettaglio(dati, id_, letto_il="2026-11-17T14:00:00Z")


def test_ogni_portale_ha_un_lettore_o_il_motivo_per_cui_non_lo_ha():
    assert LETTORI <= set(PORTALI)
    assert LETTORI.isdisjoint(SENZA_LETTORE)
    assert set(PORTALI) == LETTORI | set(SENZA_LETTORE)


def test_tuttocasa_descrizione_intera_e_inserzionista():
    d = leggi("tuttocasa")
    assert d.descrizione.startswith("Casa inventata per i test")
    assert d.descrizione.endswith("Qui finisce la descrizione inventata.")
    assert d.classe_energetica == "F"
    assert "Superficie: 156 M²" in d.caratteristiche
    assert "Inserzionista: Agenzia Labovebo" in d.caratteristiche


def test_casadaprivato_sottotitolo_descrizione_e_dati_principali():
    d = leggi("casadaprivato")
    assert d.descrizione == (
        "Attico in Via Naborego, Santo Stefano, Bologna\n\nCasa inventata per i test, in una località di esempio. "
        "La stanza più grande è un esempio. C'è un balcone che non esiste. La cucina è inventata, come tutto il resto. "
        "Qui finisce la descrizione inventata.")
    assert d.caratteristiche == ["Contratto: Vendita", "Tipologia: Appartamento", "Superficie: 138 mq",
                                 "Locali: Più di 5", "Prezzo: € 148.239,00"]


def test_casait_descrizione_intera_stato_e_caratteristiche():
    d = leggi("casait")
    assert len(d.descrizione) == 202 and d.descrizione.startswith("Casa inventata per i test")
    assert d.descrizione.endswith("Qui finisce la descrizione inventata.")
    assert (d.piano, d.classe_energetica, d.stato) == (None, None, "nuovo")
    for voce in ("Box: triplo 45 m²", "Riscaldamento: assente", "Prezzo: € 111.943 (arredi inclusi)",
                 "Altre caratteristiche: giardino condominiale, balcone"):
        assert voce in d.caratteristiche


def test_wikicasa_piano_anno_e_dotazioni():
    d = leggi("wikicasa")
    assert (d.piano, d.anno_costruzione, d.classe_energetica) == ("4", "1912", "B")
    assert d.caratteristiche == ["cantina", "parcheggio"]
    assert d.descrizione.startswith("Casa inventata per i test")
    lettore = lettore_di("wikicasa")
    dati = lettore.dati_da_html((PAGINE / "wikicasa.html").read_text(encoding="utf-8"))
    col_terrazzo = lettore.estrai_dettaglio(dati | {"hasTerraces": True}, ID["wikicasa"])
    assert col_terrazzo.caratteristiche == ["terrazzo", "cantina", "parcheggio"]


def test_bakeca_descrizione_intera_e_indirizzo():
    d = leggi("bakeca")
    assert d.descrizione.endswith("Qui finisce la descrizione inventata.")
    assert "città" in d.descrizione
    assert "C'è un balcone" in d.descrizione
    assert (d.classe_energetica, d.indirizzo) == ("G", "Via Mopedafa, 93, Casalecchio di Reno")
    assert d.caratteristiche == ["Tipo immobile: Bilocale", "Metri quadri (m2): 75", "Classe energetica: G"]


def test_cercacasa_piano_ascensore_spese_anno():
    d = leggi("cercacasa")
    assert (d.piano, d.spese_condominio, d.classe_energetica, d.anno_costruzione, d.stato) == (
        "3°", "145 € mensili", "A", "1976", "abitabile")
    assert d.indirizzo == "Via Bararolo, 82, Bologna"
    assert d.caratteristiche == ["2 locali", "cucina abitabile", "riscaldamento autonomo", "ascensore", "giardino", "box"]


def test_astegiudiziarie_offerta_minima_disponibilita_e_metri():
    d = leggi("astegiudiziarie")
    assert d.piano == "6"
    for voce in ("Offerta minima: € 254.320,43", "Disponibilità: OCCUPATO DA TERZI", "Metri quadri: 106,00",
                 "Termine presentazione offerte: 14/12/2051 ore 08:20"):
        assert voce in d.caratteristiche
    assert sum(v.startswith("Indirizzo:") for v in d.caratteristiche) == 1
    assert d.descrizione.startswith("Casa inventata per i test")
    assert d.descrizione.endswith("Qui finisce la descrizione inventata.")
    # un trattino vuol dire dato assente; tribunale e recapiti del delegato stanno in un altro riquadro
    assert d.classe_energetica is None
    assert not any(v.startswith(("Vani", "Rialzo", "Certificazione", "Tribunale", "Delegato", "Email")) for v in d.caratteristiche)


@pytest.mark.parametrize("portale", sorted(ID))
def test_la_pagina_di_un_altro_annuncio_e_un_errore(portale):
    with pytest.raises(ErrorePortale, match=ID[portale]):
        leggi(portale, "999")


def test_una_pagina_che_non_e_un_annuncio_e_un_errore():
    for portale in LETTORI:
        with pytest.raises(ErrorePortale):
            lettore_di(portale).dati_da_html("<html><body><p>Accesso negato</p></body></html>")


def chiama_server(nome: str, argomenti: dict) -> tuple[bool, object]:
    esito = server.rispondi({"method": "tools/call", "params": {"name": nome, "arguments": argomenti}})
    testo = esito["content"][0]["text"]
    return esito.get("isError", False), (testo if esito.get("isError") else json.loads(testo))


def annuncio(portale: str, id_: str, url: str) -> Annuncio:
    return Annuncio(portale=portale, id=id_, url=url, titolo=None, prezzo=None, mq=None, locali=None, bagni=None,
                    piano=None, ascensore=None, indirizzo=None, zona=None, lat=None, lon=None, descrizione=None,
                    foto=None, agenzia=None, condizione=None, caratteristiche=[], ribasso_pct=None,
                    letto_il="2026-11-17T10:00:00Z")


BAKECA = "https://bologna.bakeca.it/dettaglio/vendita-case/"


class Trasporto:
    """Risponde con le pagine catturate o con un codice HTTP senza corpo; un url assente è un blocco del portale."""
    aperti: list = []
    pagine: dict = {}

    def __init__(self, origine, altre_origini=()):
        self.origine, self.chieste = origine, []

    def __enter__(self):
        Trasporto.aperti.append(self)
        return self

    def __exit__(self, *exc):
        pass

    def get(self, url, params=None, intestazioni=None):
        self.chieste.append(url)
        if url not in Trasporto.pagine:
            raise Bloccato(f"403 su {url}")
        pagina = Trasporto.pagine[url]
        return Risposta(pagina, "", url) if isinstance(pagina, int) else Risposta(200, pagina, url)


@pytest.fixture
def ambiente(monkeypatch, tmp_path):
    pause = []
    Trasporto.aperti = []
    monkeypatch.setattr(trasporto, "dormi", pause.append)
    monkeypatch.setitem(trasporto.TRASPORTI, "chrome", Trasporto)
    monkeypatch.setitem(trasporto.TRASPORTI, "http", Trasporto)

    def scrivi(portale: str, annunci: list[Annuncio]) -> pathlib.Path:
        (tmp_path / "ricerche").mkdir(exist_ok=True)
        percorso = tmp_path / "ricerche" / f"{portale}.json"
        richiesta = Richiesta.da_json({"id": portale, "portale": portale, "contratto": "vendita", "comune": "Bologna"})
        trova.salva(percorso, richiesta, Risultato(stato=Esito.FATTO, annunci=annunci, pagine_lette=1))
        return percorso
    return scrivi, pause


def test_chrome_legge_dall_url_dell_annuncio_e_al_blocco_tiene_quello_letto(ambiente):
    scrivi, pause = ambiente
    url = BAKECA + f"villa-{ID['bakeca']}"
    Trasporto.pagine = {url: (PAGINE / "bakeca.html").read_text(encoding="utf-8")}
    bloccato = BAKECA + "altra-p1"
    percorso = scrivi("bakeca", [annuncio("bakeca", ID["bakeca"], url), annuncio("bakeca", "p1", bloccato)])

    risultato, gia_letti = modulo.dettagli(percorso, [ID["bakeca"], "p1"])

    assert [t.origine for t in Trasporto.aperti] == [PORTALI["bakeca"].ORIGINE]
    assert Trasporto.aperti[0].chieste == [url, bloccato]
    assert len(pause) == 1 and 8 <= pause[0] <= 20
    assert risultato.stato is Esito.CAPTCHA and "p1" in risultato.messaggio
    salvati = {a["id"]: a for a in json.loads(percorso.read_text(encoding="utf-8"))["annunci"]}
    assert salvati[ID["bakeca"]]["dettaglio"]["indirizzo"] == "Via Mopedafa, 93, Casalecchio di Reno"
    assert salvati["p1"]["dettaglio"] is None
    assert gia_letti == []


def test_astegiudiziarie_apre_la_scheda_sul_sito_e_un_rifiuto_http_non_e_un_captcha(ambiente):
    scrivi, _ = ambiente
    url = f"https://www.astegiudiziarie.it/vendita-asta-appartamento-bologna-l{ID['astegiudiziarie']}-p1"
    Trasporto.pagine = {}
    percorso = scrivi("astegiudiziarie", [annuncio("astegiudiziarie", ID["astegiudiziarie"], url)])

    risultato, _ = modulo.dettagli(percorso, [ID["astegiudiziarie"]])

    assert Trasporto.aperti[0].origine == "https://www.astegiudiziarie.it"
    assert risultato.stato is Esito.ERRORE and "Non riprovare subito" in risultato.messaggio


def test_un_annuncio_rimosso_si_salta_e_gli_altri_si_leggono(ambiente, monkeypatch):
    scrivi, pause = ambiente
    rimosso, cambiato, vivo = BAKECA + "rimosso-p1", BAKECA + "cambiato-p2", BAKECA + f"villa-{ID['bakeca']}"
    Trasporto.pagine = {rimosso: 404, cambiato: "<html><body>Annuncio non più disponibile</body></html>",
                        vivo: (PAGINE / "bakeca.html").read_text(encoding="utf-8")}
    percorso = scrivi("bakeca", [annuncio("bakeca", "p1", rimosso), annuncio("bakeca", "p2", cambiato),
                                 annuncio("bakeca", ID["bakeca"], vivo)])
    usa_agenzia(monkeypatch, percorso.parent.parent)

    errore, esito = chiama_server("dettagli", {"file": percorso.name, "id": ["p1", "p2", ID["bakeca"]]})

    assert not errore, esito
    assert Trasporto.aperti[0].chieste == [rimosso, cambiato, vivo] and len(pause) == 2
    assert esito["dettagli_letti_ora"] == 1
    assert [a["id"] for a in esito["annunci"]] == [ID["bakeca"]]
    assert set(esito["non_letti"]) == {"p1", "p2"} and "HTTP 404" in esito["non_letti"]["p1"]
    assert "JSON-LD" in esito["non_letti"]["p2"]
    salvati = {a["id"]: a["dettaglio"] for a in json.loads(percorso.read_text(encoding="utf-8"))["annunci"]}
    assert salvati["p1"] is None and salvati["p2"] is None and salvati[ID["bakeca"]]["descrizione"]


def test_dopo_un_annuncio_rimosso_un_blocco_ferma_subito_e_tiene_quello_letto(ambiente, monkeypatch):
    scrivi, _ = ambiente
    rimosso, vivo, bloccato, dopo = BAKECA + "rimosso-p1", BAKECA + f"villa-{ID['bakeca']}", BAKECA + "b-p4", BAKECA + "d-p5"
    Trasporto.pagine = {rimosso: 404, vivo: (PAGINE / "bakeca.html").read_text(encoding="utf-8")}
    percorso = scrivi("bakeca", [annuncio("bakeca", i, u) for i, u in
                                 (("p1", rimosso), (ID["bakeca"], vivo), ("p4", bloccato), ("p5", dopo))])
    usa_agenzia(monkeypatch, percorso.parent.parent)

    errore, testo = chiama_server("dettagli", {"file": percorso.name, "id": ["p1", ID["bakeca"], "p4", "p5"]})

    assert errore and "CAPTCHA" in testo and "p4" in testo
    assert Trasporto.aperti[0].chieste == [rimosso, vivo, bloccato]
    salvati = {a["id"]: a["dettaglio"] for a in json.loads(percorso.read_text(encoding="utf-8"))["annunci"]}
    assert salvati[ID["bakeca"]]["indirizzo"] == "Via Mopedafa, 93, Casalecchio di Reno"
    assert salvati["p1"] is None and salvati["p5"] is None


def test_portale_senza_lettore_lo_dice_prima_di_aprire_il_portale(ambiente):
    scrivi, _ = ambiente
    percorso = scrivi("subito", [annuncio("subito", "1", "https://www.subito.it/1.htm")])
    with pytest.raises(ErroreRichiesta, match="la lista di subito porta già"):
        modulo.dettagli(percorso, ["1"])
    assert Trasporto.aperti == []
