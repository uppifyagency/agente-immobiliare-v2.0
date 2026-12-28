"""Riconosce lo stesso immobile pubblicato su portali diversi e lo raggruppa in un Immobile.

Regola (`motivo_coppia`): due annunci di portali diversi sono lo stesso immobile con le regole seguenti. Comuni o piani esplicitamente diversi escludono la fusione.

Per via (`per_via`), quando entrambi hanno una via leggibile (prima scelta):
  1. hanno lo stesso tipo di strada (via, salita, strada...) e lo stesso nome, oppure un nome
     è la coda dell'altro ("Prova" e "Ada Prova");
  2. il civico coincide, oppure manca su uno dei due;
  3. il prezzo differisce al massimo del 2%, contando anche il prezzo prima del ribasso;
  4. i mq differiscono al massimo del 10%.

Per descrizione (`per_descrizione`), anche per vie compatibili con mq mancanti, oppure quando manca la via (bakeca, subito,
tuttocasa e gate-away quasi mai la danno):
  1. almeno il 70% delle terne di parole consecutive della descrizione più corta compare anche
     nell'altra, e la più corta ha almeno 10 terne;
  2. il testo non è un testo modello: nessun altro annuncio dello stesso portale, nello stesso
     gruppo di annunci, ha la stessa descrizione copiata (`testi_modello`);
  3. il prezzo è uguale, contando anche il prezzo prima del ribasso;
  4. i mq differiscono al massimo del 10%, se li hanno entrambi (i portali delle aste non li danno);
  5. il piano è lo stesso, se entrambi ne danno uno solo.

Con via compatibile e mq mancanti valgono anche agenzia e riferimento uguali, a prezzo identico.
Le coppie dubbie restano separate e vengono proposte per verifica.

Perché queste regole. Gli esempi sono inventati, scritti per spiegare la regola.
- Zona: resta fuori. Ogni portale divide la città a modo suo e dà nomi diversi alla stessa via.
- Prezzo e mq: da soli non bastano, due case qualunque possono avere gli stessi. Serve la via.
- Nome della via: articoli e preposizioni non contano, perché ogni portale li scrive a modo suo. Il nome di
  battesimo a volte manca, quindi basta la coda ("Viale Ada Prova" e "Viale Prova"). Il tipo di strada resta
  obbligatorio: "Viale Prova" e "Vicolo Prova" sono due strade.
- Civico: conta solo il numero iniziale, il resto (barra, lettera) cambia da un portale all'altro. Un civico
  diverso esclude.
- Mq: un portale dà i commerciali e un altro i calpestabili, da qui la tolleranza.
- Prezzo: dopo un ribasso un portale può mostrare ancora quello vecchio, quindi conta anche il prezzo di prima.
- Locali: restano fuori, i portali li contano in modi diversi.

Per la descrizione:
- La stessa agenzia copia lo stesso testo su più portali e qualcuno lo tronca: si misura sul testo più corto.
- Un'agenzia riusa parte dei suoi testi per case diverse: la soglia sta sopra quella somiglianza.
- Con poche terne una frase fatta ("appartamento in vendita a <comune>") basterebbe da sola: da qui il minimo.
- Il testo da solo non basta: il costruttore usa lo stesso testo per tutte le unità di un complesso. Per questo
  il prezzo deve essere uguale, senza tolleranza.
- Se un portale ha due annunci con lo stesso testo, quel testo descrive un listino e non una casa: per quegli
  annunci la regola non vale e resta un doppione.
- Il piano separa due appartamenti uguali dello stesso stabile. Le forme a più piani ("T, 2") non contano.
- Le coordinate restano fuori: quando nasconde il civico il portale mette il centro della via, o un punto di
  ripiego uguale per annunci diversi.
- Un'asta può avere il prezzo base su un portale e l'offerta minima su un altro: resta divisa. Meglio un doppione
  che una casa nascosta.
"""

import re
import unicodedata
from collections.abc import Iterable, Set
from dataclasses import dataclass
from enum import IntEnum
from functools import lru_cache
from itertools import combinations, product

from .modello import Annuncio

TOLLERANZA_PREZZO = 0.02
TOLLERANZA_MQ = 0.10
DESCRIZIONE_COPIATA = 0.7
TERNE_MINIME = 10

# Comprende denominazioni regionali. Restano fuori quelle che dividono o uniscono case a torto:
# "frazione" un portale la scrive e un altro no; "Vico I Prova" e "Vico II Prova" sono due strade, ma con "vico" tra i
# tipi la prima sarebbe la coda della seconda; "Costa" o "Ruga" da sole sono un nome, e l'indirizzo resterebbe vuoto.
TIPI_STRADA = frozenset("""
    androna borgo calle campiello campo carrer carruggio contrada corso crosa fondamenta galleria largo localita
    lungomare molo passo piazza piazzale piazzetta riva rotonda salita salizada scala strada trazzera via viale vicolo
""".split())
PARTICELLE = frozenset({
    "di", "de", "del", "della", "dello", "dei", "degli", "delle", "dell", "d",
    "da", "dal", "dalla", "dallo", "dai", "dagli", "dalle", "dall",
    "il", "lo", "la", "i", "gli", "le", "l",
})
PIANO_TERRA = frozenset({"t", "pt", "terra", "piano terra"})
SENZA_CIVICO = re.compile(r"[,\s]+s\.?\s*n\.?\s*c\.?\s*$", re.IGNORECASE)
CIVICO_FINALE = re.compile(r"^(?P<strada>.*?)[,\s]\s*(?P<numero>\d+)(?:\s*/\s*\w+|\s+[a-z])?\s*$", re.IGNORECASE)


class Regola(IntEnum):
    """Le regole che uniscono una coppia, dalla più forte: `raggruppa` unisce prima le coppie più forti."""
    VIA_E_CIVICO = 0
    VIA = 1
    RIFERIMENTO = 2
    DESCRIZIONE = 3
    FOTO = 4


@dataclass(frozen=True)
class Motivo:
    regola: Regola
    testo: str


@dataclass(frozen=True)
class Indirizzo:
    tipo: str
    nome: tuple[str, ...]
    civico: int | None

    def stessa_strada(self, altro: "Indirizzo") -> bool:
        corto, lungo = sorted((self.nome, altro.nome), key=len)
        return self.tipo == altro.tipo and bool(corto) and lungo[len(lungo) - len(corto):] == corto


@dataclass(frozen=True)
class Immobile:
    """Un immobile reale: al massimo un annuncio per portale, `motivo` è None se l'annuncio è solo."""
    annunci: tuple[Annuncio, ...]
    motivo: str | None

    @property
    def portali(self) -> tuple[str, ...]:
        return tuple(a.portale for a in self.annunci)


def chiave(annuncio: Annuncio) -> tuple[str, str]:
    return annuncio.portale, annuncio.id


def piega(testo: str) -> str:
    """Minuscolo, senza accenti, ogni segno di punteggiatura diventa spazio."""
    senza_accenti = "".join(c for c in unicodedata.normalize("NFKD", testo) if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^a-z0-9]+", " ", senza_accenti.lower()).split())


def numero_civico(testo: str) -> int | None:
    """Il numero iniziale del civico: "3/2" -> 3, "18 b" -> 18, "21 /c" -> 21."""
    trovato = re.match(r"\s*(\d+)", testo)
    return int(trovato.group(1)) if trovato else None


def numero_piano(testo: str | None) -> int | None:
    """Il piano se l'annuncio ne dà uno solo: "6" -> 6, "T" -> 0; None per "T, 2", "R" o un piano assente."""
    if testo is None:
        return None
    piegato = piega(testo)
    if piegato in PIANO_TERRA:
        return 0
    return int(piegato) if piegato.isdigit() else None


def normalizza_strada(strada: str) -> str:
    return piega(re.sub(r"\bs\.\s+(?=[a-z])", "san ", strada, flags=re.I))


def chiave_strada(strada: str) -> tuple[str, tuple[str, ...]]:
    parole = normalizza_strada(strada).split()
    tipo = parole.pop(0) if parole and parole[0] in TIPI_STRADA else ""
    return tipo, tuple(p for p in parole if p not in PARTICELLE)


def separa_civico(indirizzo: str) -> tuple[str, int | None]:
    """"Viale Prova, 3" -> ("Viale Prova", 3). Il numero conta come civico solo in fondo,
    così "Via 1 Maggio" resta una strada senza civico."""
    testo = SENZA_CIVICO.sub("", indirizzo.rstrip(" ,"))
    trovato = CIVICO_FINALE.match(testo)
    if not trovato:
        return testo, None
    return trovato.group("strada").rstrip(" ,"), int(trovato.group("numero"))


def indirizzo_di(annuncio: Annuncio) -> Indirizzo | None:
    """La strada dal campo indirizzo; il civico, se lì manca, dal titolo subito dopo la strada.

    immobiliare mette il civico solo nel titolo ("Bilocale via Prova 14, <zona>, <comune>"
    con indirizzo "Via Prova"); idealista lo mette nell'indirizzo ("Via Prova, 14")."""
    if not annuncio.indirizzo:
        return None
    strada, civico = separa_civico(annuncio.indirizzo)
    # Il nome della strada può finire con un numero: "Strada Prova 9" nel campo, "strada Prova 9 14" nel titolo.
    if civico is not None and annuncio.titolo:
        intera = annuncio.indirizzo.rstrip(" ,")
        seguito = re.search(r"(?<!\w)" + re.escape(intera) + r"\s+(\d+)\b", annuncio.titolo, re.I)
        if seguito:
            strada, civico = intera, int(seguito[1])
    if civico is None and annuncio.titolo:
        titolo, cercata = normalizza_strada(annuncio.titolo), normalizza_strada(strada)
        posizione = f" {titolo} ".find(f" {cercata} ")
        if cercata and posizione >= 0:
            civico = numero_civico(titolo[posizione + len(cercata):])
    tipo, nome = chiave_strada(strada)
    return Indirizzo(tipo, nome, civico) if nome else None


def prezzi_possibili(annuncio: Annuncio) -> tuple[int, ...]:
    if annuncio.prezzo is None:
        return ()
    if not annuncio.ribasso_pct:
        return (annuncio.prezzo,)
    return annuncio.prezzo, round(annuncio.prezzo / (1 - annuncio.ribasso_pct / 100))


def vicini(a: int, b: int, tolleranza: float) -> bool:
    return abs(a - b) <= tolleranza * max(a, b)


def mq_vicini(a: Annuncio, b: Annuncio) -> bool:
    return a.mq is not None and b.mq is not None and vicini(a.mq, b.mq, TOLLERANZA_MQ)


def testo_prezzo(a: Annuncio, b: Annuncio, tolleranza: float) -> str | None:
    """Come si confrontano i prezzi, o None se nessuna coppia di prezzi possibili sta nella tolleranza."""
    coppia = next(((pa, pb) for pa in prezzi_possibili(a) for pb in prezzi_possibili(b)
                   if vicini(pa, pb, tolleranza)), None)
    if coppia is None:
        return None
    ribasso = " (uguali prima del ribasso)" if coppia != (a.prezzo, b.prezzo) else ""
    return f"prezzo {a.prezzo} e {b.prezzo}{ribasso}"


@lru_cache(maxsize=4096)
def terne(testo: str | None) -> frozenset[tuple[str, ...]]:
    parole = piega(testo or "").split()
    return frozenset(tuple(parole[i:i + 3]) for i in range(len(parole) - 2))


def descrizione(a: Annuncio) -> str:
    return (a.dettaglio and a.dettaglio.descrizione) or a.descrizione or ""


def descrizione_copiata(a: Annuncio, b: Annuncio) -> float | None:
    """La parte delle terne di parole della descrizione più corta che compare anche nell'altra,
    o None se la più corta ha meno di TERNE_MINIME terne."""
    corta, lunga = sorted((terne(descrizione(a)), terne(descrizione(b))), key=len)
    return len(corta & lunga) / len(corta) if len(corta) >= TERNE_MINIME else None


def copiata(a: Annuncio, b: Annuncio) -> bool:
    quanto = descrizione_copiata(a, b)
    return quanto is not None and quanto >= DESCRIZIONE_COPIATA


def testi_modello(annunci: Iterable[Annuncio]) -> frozenset[tuple[str, str]]:
    """Le chiavi degli annunci la cui descrizione è copiata in un altro annuncio dello stesso portale:
    un testo che il portale usa per due case descrive un listino, non una casa."""
    per_portale: dict[str, list[Annuncio]] = {}
    for annuncio in annunci:
        per_portale.setdefault(annuncio.portale, []).append(annuncio)
    return frozenset(chiave(x) for gruppo in per_portale.values() for a, b in combinations(gruppo, 2)
                     if copiata(a, b) for x in (a, b))


def per_via(a: Annuncio, b: Annuncio, ia: Indirizzo, ib: Indirizzo) -> Motivo | None:
    prezzo = testo_prezzo(a, b, TOLLERANZA_PREZZO)
    if prezzo is None or not mq_vicini(a, b) or not ia.stessa_strada(ib):
        return None
    if ia.civico is not None and ib.civico is not None and ia.civico != ib.civico:
        return None
    strada = " ".join(filter(None, (ia.tipo, *max(ia.nome, ib.nome, key=len))))
    if ia.civico is not None and ib.civico is not None:
        regola, civico = Regola.VIA_E_CIVICO, f"civico {ia.civico}"
    elif ia.civico == ib.civico:
        regola, civico = Regola.VIA, "civico assente su entrambi"
    else:
        regola, civico = Regola.VIA, f"civico {ia.civico or ib.civico} su un solo portale"
    return Motivo(regola, f"{a.portale} {a.id} e {b.portale} {b.id}: {strada}, {civico}, {prezzo}, mq {a.mq} e {b.mq}")


def per_descrizione(a: Annuncio, b: Annuncio) -> Motivo | None:
    """La regola per descrizione senza la condizione sul testo modello, che dipende dagli altri annunci."""
    prezzo = testo_prezzo(a, b, 0)
    if prezzo is None or (a.mq is not None and b.mq is not None and not mq_vicini(a, b)):
        return None
    piano_a, piano_b = numero_piano(a.piano), numero_piano(b.piano)
    if piano_a is not None and piano_b is not None and piano_a != piano_b:
        return None
    quanto = descrizione_copiata(a, b)
    if quanto is None or quanto < DESCRIZIONE_COPIATA:
        return None
    senza_via = " e ".join(x.portale for x in (a, b) if indirizzo_di(x) is None)
    via = f"via assente su {senza_via}" if senza_via else "stessa via, superficie incompleta"
    return Motivo(Regola.DESCRIZIONE, f"{a.portale} {a.id} e {b.portale} {b.id}: {via}, "
                                      f"descrizione uguale al {round(quanto * 100)}%, {prezzo}, mq {a.mq} e {b.mq}")


def riferimento(a: Annuncio) -> str | None:
    m = re.search(r"\brif(?:erimento)?[. :#-]+([a-z0-9/_-]*\d[a-z0-9/_-]*)(?!\w)", descrizione(a), re.I)
    return m[1].casefold() if m else None


def stessa_agenzia(a: Annuncio, b: Annuncio) -> bool:
    # Alcuni portali invertono nome e cognome dell'agente.
    nome = sorted(piega(a.agenzia or "").split())
    return bool(nome) and nome != ["privato"] and nome == sorted(piega(b.agenzia or "").split())


def incompatibili(a: Annuncio, b: Annuncio) -> bool:
    if a.portale == b.portale or (a.comune and b.comune and piega(a.comune) != piega(b.comune)):
        return True
    pa, pb = numero_piano(a.piano), numero_piano(b.piano)
    if pa is not None and pb is not None and pa != pb:
        return True
    ia, ib = indirizzo_di(a), indirizzo_di(b)
    if ia and ib and (not ia.stessa_strada(ib) or
                      (ia.civico is not None and ib.civico is not None and ia.civico != ib.civico)):
        return True
    ra, rb = riferimento(a), riferimento(b)
    return bool(ra and rb and ra != rb and stessa_agenzia(a, b))


def motivo_coppia(a: Annuncio, b: Annuncio, modello: Set[tuple[str, str]] = frozenset()) -> Motivo | None:
    """Una prova testuale può supplire a un dato mancante, mai a un dato incompatibile."""
    if testo_prezzo(a, b, TOLLERANZA_PREZZO) is None or incompatibili(a, b):
        return None
    ia, ib = indirizzo_di(a), indirizzo_di(b)
    if ia and ib and a.mq is not None and b.mq is not None:
        return per_via(a, b, ia, ib)
    if chiave(a) in modello or chiave(b) in modello:
        return None
    rif = riferimento(a)
    if ia and ib and rif and rif == riferimento(b) and stessa_agenzia(a, b) and testo_prezzo(a, b, 0):
        return Motivo(Regola.RIFERIMENTO, f"{a.portale} {a.id} e {b.portale} {b.id}: stessa via, "
                      f"prezzo {a.prezzo}, stessa agenzia e riferimento {rif}")
    return per_descrizione(a, b)


def dubbio(a: Annuncio, b: Annuncio) -> str | None:
    """Indizi per chi rilegge gli annunci, senza modificare i gruppi."""
    if not testo_prezzo(a, b, 0) or incompatibili(a, b):
        return None
    if copiata(a, b):
        if a.mq is not None and b.mq is not None and not mq_vicini(a, b):
            rif = riferimento(a)
            comune = f", stesso rif. {rif}" if rif and rif == riferimento(b) else ""
            return f"testo simile{comune} ma superfici diverse ({a.mq} e {b.mq} mq)"
        return "testo simile, verificare che non sia un modello comune a più unità"
    ia, ib = indirizzo_di(a), indirizzo_di(b)
    if not ia or not ib or (a.mq is not None and b.mq is not None):
        return None
    if a.foto and a.foto == b.foto and "placeholder" not in a.foto.lower():
        return "stessa via, prezzo e URL della foto"
    # Le coordinate di ripiego dei portali non identificano un appartamento.
    if (a.lat and a.lon and b.lat and b.lon and
            abs(a.lat - b.lat) < 0.0003 and abs(a.lon - b.lon) < 0.0003):
        return "stessa via e prezzo, coordinate vicine, superficie da verificare"
    if stessa_agenzia(a, b) or (ia.civico is not None and ia.civico == ib.civico):
        return "stessa via e prezzo, superficie da verificare"
    return None


def avvisi_gruppo(immobile: Immobile) -> list[str]:
    """Dati da confermare anche quando il riconoscimento della pubblicazione è solido."""
    if len(immobile.annunci) < 2:
        return []
    avvisi = []
    piani = {a.piano for a in immobile.annunci if a.piano}
    if len(piani) > 1 and len({numero_piano(p) for p in piani}) > 1:
        avvisi.append("Piani da confrontare: " + ", ".join(f"{a.portale} {a.piano}" for a in immobile.annunci if a.piano))
    if all(not indirizzo_di(a) for a in immobile.annunci) and any(a.mq is None for a in immobile.annunci):
        avvisi.append("Indirizzo assente e superfici incomplete: verificare la corrispondenza.")
    return avvisi


def da_verificare(immobili: list[Immobile], foto_simili=frozenset()) -> list[dict]:
    casi = []
    for ga, gb in combinations(immobili, 2):
        # Evidenzia prima le contraddizioni, anche quando una terza scheda non dà i mq.
        coppie = sorted(product(ga.annunci, gb.annunci),
                        key=lambda ab: ab[0].mq is None or ab[1].mq is None)
        for a, b in coppie:
            motivo = dubbio(a, b)
            if frozenset((chiave(a), chiave(b))) in foto_simili:
                motivo = "copertine simili, " + (motivo or "verificare che siano la stessa unità")
            if motivo:
                casi.append({"link": [a.url, b.url], "motivo": motivo})
                break
    return casi


def raggruppa(annunci: list[Annuncio], foto_simili=frozenset()) -> list[Immobile]:
    """Raggruppa per immobile. Due gruppi si fondono solo se non condividono un portale e ogni
    coppia di annunci tra i due soddisfa la regola, così la fusione non è mai transitiva.
    Le coppie si provano dalla regola più forte, così un gruppo che la via forma non cambia per
    una coppia unita per descrizione; a parità di riferimento, preferisci i testi più simili. Una superficie assente non è zero."""
    ordinati = sorted(annunci, key=chiave)
    modello = testi_modello(ordinati)

    def valuta(a: Annuncio, b: Annuncio) -> Motivo | None:
        motivo = motivo_coppia(a, b, modello)
        if motivo or frozenset((chiave(a), chiave(b))) not in foto_simili:
            return motivo
        # La stessa copertina da sola non basta, neppure per una coppia del gruppo.
        if incompatibili(a, b) or not testo_prezzo(a, b, 0) or not indirizzo_di(a) or not indirizzo_di(b):
            return None
        if (a.mq is not None and b.mq is not None) or chiave(a) in modello or chiave(b) in modello:
            return None
        piano = numero_piano(a.piano)
        if not stessa_agenzia(a, b) and (piano is None or piano != numero_piano(b.piano)):
            return None
        return Motivo(Regola.FOTO, f"{a.portale} {a.id} e {b.portale} {b.id}: foto di copertina simili, "
                      f"stessa via e prezzo {a.prezzo}, superficie incompleta")

    coppie = [(a, b, motivo) for a, b in combinations(ordinati, 2) if (motivo := valuta(a, b))]

    def priorita(coppia: tuple[Annuncio, Annuncio, Motivo]) -> tuple:
        a, b, motivo = coppia
        somiglianza = (descrizione_copiata(a, b) or 0) if motivo.regola == Regola.RIFERIMENTO else 0
        scarto_mq = abs(a.mq - b.mq) if a.mq is not None and b.mq is not None else float("inf")
        return motivo.regola, -somiglianza, abs(a.prezzo - b.prezzo), scarto_mq, chiave(a), chiave(b)

    coppie.sort(key=priorita)
    gruppo_di = {chiave(a): {"annunci": [a], "motivi": []} for a in ordinati}
    for a, b, motivo in coppie:
        ga, gb = gruppo_di[chiave(a)], gruppo_di[chiave(b)]
        if ga is gb or {x.portale for x in ga["annunci"]} & {x.portale for x in gb["annunci"]}:
            continue
        verifiche = [valuta(x, y) for x in ga["annunci"] for y in gb["annunci"]]
        if not all(verifiche):
            continue
        # La coppia che propone la fusione può coincidere per testo, ma una delle
        # altre coppie obbligatorie può dipendere esclusivamente dalla copertina.
        prove_foto = [v.testo for v in verifiche if v.regola == Regola.FOTO and v != motivo]
        unito = {"annunci": sorted(ga["annunci"] + gb["annunci"], key=chiave),
                 "motivi": ga["motivi"] + gb["motivi"] + [motivo.testo] + prove_foto}
        for x in unito["annunci"]:
            gruppo_di[chiave(x)] = unito

    unici = {id(g): g for g in gruppo_di.values()}.values()
    immobili = [Immobile(tuple(g["annunci"]), "; ".join(g["motivi"]) or None) for g in unici]
    return sorted(immobili, key=lambda i: (min(a.prezzo or 0 for a in i.annunci), chiave(i.annunci[0])))
