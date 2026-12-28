"""Replay offline del HAR sintetico (strumenti/sintetiche/wikicasa.py): un trasporto finto serve le risposte per
percorso, nessuna rete."""
from __future__ import annotations

import json
import pathlib
from urllib.parse import urlencode, urlsplit


from motore.clienti.wikicasa import Client, Pagina
from motore.trasporto import Risposta, _controlla

RADICE = pathlib.Path(__file__).resolve().parents[2]
HAR = RADICE / "tests" / "fixtures" / "har" / "wikicasa.har"
MAPPA = RADICE / "plugin" / "motore" / "filtri" / "wikicasa.json"


class TrasportoHar:
    def __init__(self, har: pathlib.Path):
        self.risposte: dict[str, Risposta] = {}
        for e in json.loads(har.read_text(encoding="utf-8"))["log"]["entries"]:
            if e["request"]["method"] != "GET":
                continue
            u = urlsplit(e["request"]["url"])
            chiave = u.path + ("?" + u.query if u.query else "")
            self.risposte[chiave] = Risposta(e["response"]["status"], e["response"]["content"].get("text") or "",
                                             e["request"]["url"])
        self.chiamate: list[str] = []

    def get(self, percorso, params=None, intestazioni=None):
        chiave = percorso + ("?" + urlencode(params) if params else "")
        self.chiamate.append(chiave)
        if chiave not in self.risposte:
            raise AssertionError(f"{chiave} non è nel HAR")
        return _controlla(self.risposte[chiave])


def main() -> None:
    t = TrasportoHar(HAR)
    c = Client(t)
    p = c.cerca("Bologna")
    assert isinstance(p, Pagina)
    assert t.chiamate == ["/vendita-case/bologna/"], t.chiamate

    # zone lette dai link della pagina del comune (la stessa della ricerca, una richiesta per comune)
    zone = c.zone("Bologna")
    assert zone == ("zona-navile", "zona-savena", "zona-santo-stefano", "zona-porto-saragozza",
                    "zona-san-donato-san-vitale", "zona-borgo-panigale-reno"), zone
    assert c.zone("BOLOGNA") == zone and t.chiamate == ["/vendita-case/bologna/"] * 2, t.chiamate
    try:
        c.cerca("Bologna", zona="zona-inesistente")
    except ValueError as e:
        assert "zona-porto-saragozza" in str(e), e
    else:
        raise AssertionError("zona inesistente doveva sollevare ValueError")
    t.chiamate.clear()

    n = len(p.annunci)
    assert n == 25, n
    assert p.totale == 405, p.totale
    assert p.pagine == 17, p.pagine
    for campo in ("id", "url", "prezzo"):
        pieni = sum(1 for a in p.annunci if getattr(a, campo))
        assert pieni >= 0.8 * n, f"{campo}: {pieni}/{n}"
    assert len({a.id for a in p.annunci}) == n
    assert all(a.portale == "wikicasa" and a.url.startswith("https://www.wikicasa.it/annuncio/") for a in p.annunci)

    per_id = {a.id: a for a in p.annunci}
    a = per_id["17236408"]  # è anche l'annuncio della pagina di dettaglio
    assert (a.prezzo, a.mq, a.locali, a.bagni) == (278832, 160, "3", "2"), a
    assert a.indirizzo == "Via Daderova 104" and a.zona == "Porto-Saragozza"
    assert (a.lat, a.lon) == (44.499, 11.36967) and a.agenzia == "Agenzia Nolavave"
    assert a.foto == "https://images.wk-cdn.it/d5273ae5d0a758a863188623229b084e/webp/e3e6437a26.webp"
    assert a.caratteristiche == [
        "giardino privato", "giardino condominiale", "classe energetica B", "virtual tour"]

    # casi limite: prezzo riservato, ribasso, campi assenti, foto senza il formato grande, HTML nella descrizione
    assert [x.id for x in p.annunci if x.prezzo is None] == ["86597794"]
    assert {x.id: x.ribasso_pct for x in p.annunci if x.ribasso_pct is not None} == {"52416206": 2.5}
    assert (per_id["61995873"].locali, per_id["48724850"].bagni) == (None, None)
    assert (per_id["32293527"].lat, per_id["32293527"].lon) == (None, None)
    assert per_id["74879045"].foto is None
    assert per_id["19465323"].foto == "https://images.wk-cdn.it/9787d5e1653c14dbcd30b00f8e7a8d0a/webp/813x394.webp"
    assert (per_id["69916214"].zona, per_id["69916214"].agenzia) == (None, None)
    assert per_id["11095695"].descrizione.startswith("Quadrilocale & cantina\nCasa inventata per i test")
    assert [per_id[i].condizione for i in ("17236408", "69916214", "35714457", "52416206", "86597794")] == [
        "ristrutturato", "buono stato", "nuovo", "da ristrutturare", None]

    # filtri: forma dell'URL vista al clic nel pannello
    R = Client.richiesta
    assert R("Bologna", pagina=3) == ("/vendita-case/bologna/", {"p": "3"})
    assert R("Bologna", prezzo_min=100000, prezzo_max=300000, ascensore=True, classe_energetica="1", piano="1",
             con_video=True) == ("/vendita-case/bologna/", {"PrezzoMinimo": "100000", "PrezzoMassimo": "300000",
                                                            "Ascensore": "true", "ClasseEnergetica": "1", "Piano": "1",
                                                            "Media": "VIDEO"})
    assert R("Bologna", "affitto")[0] == "/affitto-case/bologna/"
    assert R("Bologna", "asta", tipologia="appartamenti")[0] == "/asta-appartamenti/bologna/"
    assert R("Bologna", zona="zona-porto-saragozza") == ("/vendita-case/bologna/zona-porto-saragozza/", {})
    assert R("Bologna", ordinamento="0") == ("/vendita-case/bologna/", {})
    assert R("Bologna", ordinamento="2") == ("/vendita-case/bologna/economiche/", {})
    pol = "11.32,44.51;11.37,44.51;11.37,44.48;11.32,44.48;11.32,44.51"
    assert R("Bologna", mappa_area=pol) == ("/vendita-case/ricerca/", {"Poligono": pol})
    for kw in ({"contratto": "affitto-breve"}, {"pippo": 1}, {"prezzo_min": "100k"}, {"ascensore": False},
               {"tipologia": "castelli"}, {"zona": "Navile"}, {"ordinamento": "9"},
               {"con_video": True, "tour_matterport": True}, {"mappa_area": "11,44;12,44"}, {"pagina": 0}):
        try:
            R("Bologna", **kw)
        except ValueError:
            pass
        else:
            raise AssertionError(f"{kw} doveva sollevare ValueError")

    # ogni chiave di FILTRI, con il valore della sua prova nella mappa, cambia la richiesta costruita
    mappa = json.loads(MAPPA.read_text(encoding="utf-8"))
    assert {v["chiave"] for v in mappa["filtri"]} - {"comune", "contratto", "pagina"} == Client.FILTRI
    for v in mappa["filtri"]:
        if v["chiave"] not in Client.FILTRI:
            continue
        for prova in v["prova"] if isinstance(v["prova"], list) else [v["prova"]]:
            comune, contratto = prova.get("comune", "Bologna"), prova.get("contratto", "vendita")
            t.chiamate.clear()
            for filtri in ({}, {v["chiave"]: prova["valore"]}):
                try:
                    c.cerca(comune, contratto, **filtri)
                except AssertionError:
                    pass  # percorso fuori dal HAR: conta solo la richiesta catturata
            senza, con = t.chiamate
            assert con != senza, f"{v['chiave']}={prova['valore']!r} non cambia la richiesta: {con}"

    print(f"OK: {n} annunci, totale={p.totale}, pagine={p.pagine}")
    for x in p.annunci[:3]:
        print(" ", x.id, x.prezzo, x.mq, x.locali, x.zona, x.agenzia, x.ribasso_pct, x.url)


def test_wikicasa() -> None:
    main()
