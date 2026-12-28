"""Le risposte sintetiche di Subito (strumenti/sintetiche/subito.py), servite per percorso da un trasporto finto. Nessuna rete.

La ricerca geografica (hades /v1/geo/search) la serve `geo`, con la forma della risposta del sito e pochi comuni."""
from __future__ import annotations

import json
import pathlib
from urllib.parse import urlsplit

from motore.clienti.subito import GEO_RICERCA, HADES, Client, Pagina, scegli_comune
from motore.trasporto import Risposta

RADICE = pathlib.Path(__file__).resolve().parents[2]
HAR = RADICE / "tests" / "fixtures" / "har" / "subito.har"
MAPPA = RADICE / "plugin" / "motore" / "filtri" / "subito.json"
BASE = "/annunci-emilia-romagna/vendita/appartamenti/bologna/bologna/"


def _voce(comune, slug, provincia, sigla, slug_prov, regione, slug_reg, lat, lon):
    return {"region": {"value": regione, "friendly_name": slug_reg},
            "city": {"value": provincia, "short_name": sigla, "friendly_name": slug_prov},
            "town": {"value": comune, "friendly_name": slug, "lat": lat, "lon": lon}}


LUOGHI = [
    _voce("Bologna", "bologna", "Bologna", "BO", "bologna", "Emilia Romagna", "emilia-romagna", 44.4949, 11.3426),
    _voce("Imola", "imola", "Bologna", "BO", "bologna", "Emilia Romagna", "emilia-romagna", 44.3, 11.7),
    _voce("Borgo di Prova-Prüf Dorf", "borgo-di-prova-pruf-dorf", "Bolzano", "BZ", "bolzano",
          "Trentino Alto Adige", "trentino-alto-adige", 46.5, 11.4),
    _voce("Milano", "milano", "Milano", "MI", "milano", "Lombardia", "lombardia", 45.4, 9.1),
    _voce("Carpi", "carpi", "Modena", "MO", "modena", "Emilia Romagna", "emilia-romagna", 44.8, 10.9),
    _voce("Calliano", "calliano", "Trento", "TN", "trento", "Trentino Alto Adige", "trentino-alto-adige", 45.9, 11.1),
    _voce("Calliano", "calliano", "Asti", "AT", "asti", "Piemonte", "piemonte", 45.1, 8.2),
]


def geo(chiave: str) -> Risposta:
    dati = [x for x in LUOGHI if x["town"]["value"].lower().startswith(chiave.lower()[:4])]
    return Risposta(200, json.dumps({"data": dati}), HADES + GEO_RICERCA)


class TrasportoHar:
    def __init__(self, har: pathlib.Path):
        self.risposte: dict[str, Risposta] = {}
        self.chiamate: list[tuple[str, dict | None]] = []
        self.geo = 0
        for e in json.loads(har.read_text(encoding="utf-8"))["log"]["entries"]:
            u = urlsplit(e["request"]["url"])
            chiave = u.path if u.netloc == "www.subito.it" else u.netloc + u.path
            self.risposte.setdefault(chiave, Risposta(e["response"]["status"],
                                                      e["response"]["content"].get("text") or "",
                                                      e["request"]["url"]))

    def get(self, percorso, params=None, intestazioni=None):
        if percorso == HADES + GEO_RICERCA:
            self.geo += 1
            return geo(params["key"])
        self.chiamate.append((percorso, params))
        u = urlsplit(percorso)
        chiave = u.netloc + u.path if u.netloc else u.path
        if chiave not in self.risposte:
            raise KeyError(f"percorso non presente nel HAR: {percorso}")
        return self.risposte[chiave]


def main() -> None:
    t = TrasportoHar(HAR)
    c = Client(t)
    p = c.cerca("bologna", "vendita")
    assert isinstance(p, Pagina)
    assert t.chiamate == [("/annunci-emilia-romagna/vendita/appartamenti/bologna/bologna/", None)], t.chiamate
    assert p.totale == 131 and p.pagine == 5, (p.totale, p.pagine)
    assert len(p.annunci) == 30, len(p.annunci)
    n = len(p.annunci)
    for campo in ("id", "url", "prezzo"):
        pieni = sum(getattr(a, campo) not in (None, "") for a in p.annunci)
        assert pieni >= 0.8 * n, f"{campo}: {pieni}/{n}"
    assert len({a.id for a in p.annunci}) == n
    a = p.annunci[0]
    assert a.portale == "subito" and a.id == "530263225" and a.prezzo == 76789 and a.mq == 160
    assert a.url == "https://www.subito.it/appartamenti/via-babedavi-530263225.htm"
    assert a.ascensore is False and a.piano == "2" and a.condizione == "Buono - abitabile"
    assert (a.locali, a.bagni, a.agenzia, a.zona) == ("2", "3", "Agenzia Lalefire", "Bologna")
    assert (a.indirizzo, a.lat, a.lon) == ("Via Babedavi,36,40100 Bologna BO, Italia", 44.49342, 11.33252)
    assert a.foto == ("https://images.example.org/api/v1/images/1a/203ecf82-0cdc-4e85-8fd3-85c82e476349"
                      "?rule=gallery-desktop-2x-auto")
    # nella pagina a capo, virgolette, < > e & sono scritti come escape del JSON
    segni = p.annunci[14]
    assert "esempio.\nLa cucina" in segni.descrizione and segni.descrizione.endswith('Detta "la casa <b>finta</b> & bella".')
    # una caratteristica "No" o senza valori non si riporta, una con due valori li riporta tutti
    assert a.caratteristiche == ["Riscaldamento: Autonomo", "Parcheggio: Box privato", "Classe energetica: E"]
    assert p.annunci[21].caratteristiche == ["Riscaldamento: Autonomo", "Parcheggio: Posto auto libero, Box privato",
                                             "Classe energetica: G"]
    assert p.annunci[23].caratteristiche == ["Balcone", "Riscaldamento: Centralizzato", "Classe energetica: E"]
    assert "Giardino" in p.annunci[1].caratteristiche and p.annunci[2].ascensore is True
    # il negozio di un privato e il negozio senza nome non sono un'agenzia
    assert [p.annunci[k].agenzia for k in (8, 17)] == [None, None]
    assert (p.annunci[9].zona, p.annunci[9].agenzia) == ("Borgo Panigale-Reno", None)
    assert (p.annunci[2].indirizzo, p.annunci[2].lat, p.annunci[2].lon) == (None, None, None)
    assert (p.annunci[17].indirizzo, p.annunci[17].lat) == (None, 44.50004)
    assert [k for k, x in enumerate(p.annunci) if x.prezzo is None] == [6]
    assert [k for k, x in enumerate(p.annunci) if x.ascensore is None] == [22]
    assert [k for k, x in enumerate(p.annunci) if (x.mq, x.locali) == (None, None)] == [24]
    assert [k for k, x in enumerate(p.annunci) if x.foto is None] == [28]
    assert any(x.lat for x in p.annunci) and any(x.indirizzo for x in p.annunci)

    # parametri dei filtri (costruzione URL, senza rete), nella forma che scrive il sito
    t.chiamate.clear()
    c.cerca("bologna", prezzo_min=100000, prezzo_max="250000", locali_min=3, mq_min=60, pagina=2)
    assert t.chiamate[0][1] == {"o": "2", "ps": "100000", "pe": "250000", "szs": "60", "rs": "3"}, t.chiamate
    assert c.richiesta("Bologna", balcone=True, ascensore=True) == (BASE + "con-terrazzo/", {"el": "true"})
    assert c.richiesta("Bologna", pubblicato_da="0,2") == (BASE + "da-privati/", {})
    assert c.richiesta("Bologna", pubblicato_da="1", ordinamento="priceasc") == (BASE, {"order": "priceasc", "advt": "1"})
    assert c.richiesta("Bologna", contratto="cerco")[0] == BASE.replace("/vendita/", "/cerco/")
    assert c.richiesta("Imola")[0] == BASE.replace("/bologna/bologna/", "/bologna/imola/")
    assert c.richiesta("Borgo di Prova Pruf Dorf")[0] == \
        "/annunci-trentino-alto-adige/vendita/appartamenti/bolzano/borgo-di-prova-pruf-dorf/"
    assert c.richiesta("Bologna", ordinamento="datedesc") == (BASE, {})
    assert c.richiesta("Bologna", raggio=1000) == (
        "/annunci-locali/vendita/appartamenti/", {"rad": "1000", "lat": "44.4949", "lon": "11.3426"})
    assert c.richiesta("Bologna", posto_auto=["2"], box_auto=True) == (BASE, {"prk": "2,1"})
    for errato in (dict(comune="atlantide"), dict(comune="bologna", contratto="asta"), dict(comune="bologna", pippo=1),
                   dict(comune="bologna", prezzo_max=280000), dict(comune="bologna", contratto="affitto", prezzo_max=250000),
                   dict(comune="bologna", balcone=False), dict(comune="bologna", zona="centro"),
                   dict(comune="bologna", raggio=50), dict(comune="bologna", tipologia="case-vacanza"),
                   dict(comune="bologna", pubblicato_da="1", da_privato=True), dict(comune="bologna", pagina=0),
                   dict(comune="bologna", arredato=True), dict(comune="bologna", giardino=True)):
        try:
            c.cerca(**errato)
        except ValueError:
            pass
        else:
            raise AssertionError(f"atteso ValueError per {errato}")

    # ogni chiave di FILTRI, con il valore della sua prova nella mappa, cambia la richiesta costruita
    mappa = json.loads(MAPPA.read_text(encoding="utf-8"))
    assert {v["chiave"] for v in mappa["filtri"]} - {"comune", "contratto", "pagina"} == Client.FILTRI
    for v in mappa["filtri"]:
        if v["chiave"] not in Client.FILTRI:
            continue
        for prova in v["prova"] if isinstance(v["prova"], list) else [v["prova"]]:
            comune, contratto = prova.get("comune", "Bologna"), prova.get("contratto", "vendita")
            t.chiamate.clear()
            base = {"tipologia": "ville-singole-e-a-schiera"} if v["chiave"] == "giardino" else {}
            for filtri in (base, {**base, v["chiave"]: prova["valore"]}):
                try:
                    c.cerca(comune, contratto, **filtri)
                except KeyError:
                    pass  # percorso fuori dal HAR: conta solo la richiesta catturata
            senza, con = t.chiamate
            assert con != senza, f"{v['chiave']}={prova['valore']!r} non cambia la richiesta: {con}"

    # luogo dalla ricerca geografica: una richiesta per comune, omonimi risolti dalla provincia
    assert c.luogo("Bologna") == ("emilia-romagna", "bologna", "bologna", (44.4949, 11.3426))
    prima = t.geo
    c.luogo("bologna")
    assert t.geo == prima
    assert c.luogo("emilia-romagna/bologna/imola") == ("emilia-romagna", "bologna", "imola", None)
    assert Client(t, provincia="Modena").richiesta("Carpi")[0] == "/annunci-emilia-romagna/vendita/appartamenti/modena/carpi/"
    assert scegli_comune(LUOGHI, "calliano", "Provincia di Asti")[:3] == ("piemonte", "asti", "calliano")
    assert scegli_comune(LUOGHI, "Calliano", "TN")[:3] == ("trentino-alto-adige", "trento", "calliano")
    for comune, provincia in (("Calliano", None), ("Carpi", "Trento"), ("Atlantide", None)):
        try:
            Client(t, provincia=provincia).richiesta(comune)
        except ValueError as e:
            print("ok ValueError:", e)
        else:
            raise AssertionError(f"{comune} in {provincia} doveva sollevare ValueError")
    try:
        c.richiesta("emilia-romagna/bologna/imola", raggio=1000)
    except ValueError as e:
        print("ok ValueError:", e)
    else:
        raise AssertionError("raggio senza centro doveva sollevare ValueError")

    # valori di riferimento da hades
    assert [v["key"] for v in c.valori("/v1/values/rooms")][:3] == ["1", "2", "3"]
    assert c.valori("/v1/values/rooms")[-1] == {"key": "11", "value": "Più di 10"}

    print(f"OK: totale={p.totale} pagine={p.pagine} annunci={n}")
    for campo in ("id", "url", "prezzo", "mq", "locali", "agenzia", "lat"):
        print(f"  {campo}: {sum(getattr(x, campo) is not None for x in p.annunci)}/{n}")


def test_subito() -> None:
    main()
