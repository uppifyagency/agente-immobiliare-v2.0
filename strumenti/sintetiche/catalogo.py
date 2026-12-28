"""Annunci inventati. Ogni valore dipende solo dal seme e dal nome del portale: due esecuzioni danno gli stessi valori."""
from __future__ import annotations

import datetime
import json
import random
from dataclasses import dataclass, field

SEME = "sintetiche-1"

# Luoghi pubblici: la città di prova, i suoi quartieri e i comuni vicini.
COMUNE, PROVINCIA, SIGLA, REGIONE, CAP = "Bologna", "Bologna", "BO", "Emilia-Romagna", "40100"
CENTRO = (44.4949, 11.3426)  # piazza principale, arrotondata
QUARTIERI = ("Navile", "Savena", "Santo Stefano", "Porto-Saragozza", "San Donato-San Vitale", "Borgo Panigale-Reno")
VICINI = ("Casalecchio di Reno", "San Lazzaro di Savena", "Castel Maggiore", "Imola")
SILLABE = "ba be bo da de do fa fi go la le lo ma mi mo na ne no pa pe ra re ri ro sa se so ta te to va ve vi zo".split()
FRASI = ("Casa inventata per i test, in una località di esempio.", "La stanza più grande è un esempio.",
         "C'è un balcone che non esiste.", "La cucina è inventata, come tutto il resto.",
         "Il palazzo è stato immaginato per questa prova.", "Le finestre danno su una piazza di fantasia.",
         "Il testo serve a controllare virgole, apostrofi e lettere accentate: città, perché, così.")
FINE = "Qui finisce la descrizione inventata."


class Sorte:
    """Valori a caso ma ripetibili. Usa solo random(), l'unico metodo garantito uguale tra le versioni di Python."""

    def __init__(self, seme: str) -> None:
        self._r = random.Random(seme)
        self._usati: set[str] = set()

    def intero(self, basso: int, alto: int) -> int:
        """Da basso ad alto, compresi."""
        return basso + int(self._r.random() * (alto - basso + 1))

    def decimale(self, basso: float, alto: float, cifre: int = 2) -> float:
        return round(basso + self._r.random() * (alto - basso), cifre)

    def scelta(self, valori):
        return valori[self.intero(0, len(valori) - 1)]

    def _unico(self, crea) -> str:
        while (v := crea()) in self._usati:
            pass
        self._usati.add(v)
        return v

    def cifre(self, n: int) -> str:
        """Un id di n cifre, mai ripetuto."""
        return self._unico(lambda: str(self.intero(10 ** (n - 1), 10 ** n - 1)))

    def esadecimale(self, n: int) -> str:
        """Un id esadecimale di n caratteri, mai ripetuto."""
        return self._unico(lambda: "".join(self.scelta("0123456789abcdef") for _ in range(n)))

    def uuid(self) -> str:
        e = self.esadecimale(32)
        return f"{e[:8]}-{e[8:12]}-4{e[13:16]}-8{e[17:20]}-{e[20:]}"

    def parola(self, sillabe: int = 4) -> str:
        """Una parola di fantasia, mai ripetuta."""
        return self._unico(lambda: "".join(self.scelta(SILLABE) for _ in range(sillabe)))

    def data(self, da: int = 0, a: int = 300) -> datetime.datetime:
        """Un momento tra il 2051 e il 2052: nessuna risposta vera può averlo. da e a sono giorni."""
        return datetime.datetime(2051, 1, 1) + datetime.timedelta(minutes=self.intero(da * 1440, a * 1440))


@dataclass(frozen=True)
class Agenzia:
    id: str
    nome: str
    slug: str


@dataclass(frozen=True)
class Casa:
    """Un annuncio inventato. I moduli dei portali lo scrivono nel loro formato, senza aggiungere valori propri."""
    n: int
    tipologia: str        # "Appartamento", "Attico", "Villa"
    locali: int
    camere: int
    bagni: int
    mq: int
    piano: int
    piani: int            # del palazzo
    ascensore: bool
    prezzo: int
    prezzo_prima: int     # più alto: serve ai ribassi
    canone: int
    spese: int            # al mese
    anno: int
    classe: str
    via: str              # "Via Badelomo"
    civico: int
    quartiere: str
    comune: str
    lat: float
    lon: float
    agenzia: Agenzia
    riferimento: str
    pubblicato: datetime.datetime
    aggiornato: datetime.datetime
    foto: int             # quante
    sorte: Sorte = field(repr=False, compare=False)  # per gli altri valori che servono al portale: id, codici, distanze

    @property
    def titolo(self) -> str:
        nome = {1: "Monolocale", 2: "Bilocale", 3: "Trilocale", 4: "Quadrilocale"}.get(self.locali, self.tipologia)
        return f"{nome} in {self.via}, {self.quartiere}, {self.comune}"

    @property
    def indirizzo(self) -> str:
        return f"{self.via}, {self.civico}"

    @property
    def descrizione(self) -> str:
        return " ".join([FRASI[0], *(FRASI[1 + (self.n + i) % (len(FRASI) - 1)] for i in range(3)), FINE])


class Catalogo(Sorte):
    def __init__(self, portale: str, seme: str = SEME) -> None:
        super().__init__(f"{seme}/{portale}")
        self.portale = portale

    def agenzia(self) -> Agenzia:
        nome = self.parola().capitalize()
        return Agenzia(self.cifre(6), f"Agenzia {nome}", f"agenzia-{nome.lower()}")

    def casa(self, n: int, prezzo: tuple[int, int] = (65_000, 298_000), mq: tuple[int, int] = (38, 165),
             locali: tuple[int, int] = (2, 5), comune: str = COMUNE, tipologia: str = "") -> Casa:
        """La casa numero n. Gli intervalli servono a rispettare i filtri della ricerca registrata."""
        p, loc, piani = self.intero(*prezzo), self.intero(*locali), self.intero(3, 9)
        pubblicato = self.data()
        return Casa(
            n=n, tipologia=tipologia or self.scelta(("Appartamento", "Appartamento", "Attico", "Villa")), locali=loc,
            camere=max(loc - 1, 1), bagni=self.intero(1, 3), mq=self.intero(*mq), piano=self.intero(1, piani), piani=piani,
            ascensore=self.intero(0, 1) == 1, prezzo=p, prezzo_prima=p + self.intero(3_000, 30_000),
            canone=self.intero(420, 2_900), spese=self.intero(25, 280), anno=self.intero(1905, 2024),
            classe=self.scelta("ABCDEFG"), via=f"Via {self.parola().capitalize()}", civico=self.intero(1, 199),
            quartiere=self.scelta(QUARTIERI), comune=comune, lat=self.decimale(CENTRO[0] - .04, CENTRO[0] + .04, 5),
            lon=self.decimale(CENTRO[1] - .06, CENTRO[1] + .06, 5), agenzia=self.agenzia(),
            riferimento=f"RIF-{self.cifre(5)}", pubblicato=pubblicato,
            aggiornato=pubblicato + datetime.timedelta(days=self.intero(1, 60)), foto=self.intero(3, 25), sorte=self)

    def case(self, quante: int, **limiti) -> list[Casa]:
        return [self.casa(n, **limiti) for n in range(quante)]


# --- Formati ---------------------------------------------------------------------------------------------------------

def migliaia(n: int, segno: str = ".") -> str:
    return f"{n:,}".replace(",", segno)


def breve(n: int) -> str:
    """Il prezzo in migliaia come sui segnaposto delle mappe: 123.450 diventa "123,5"."""
    return f"{n / 1000:.1f}".removesuffix(".0").replace(".", ",")


def compatto(dati) -> str:
    return json.dumps(dati, ensure_ascii=False, separators=(",", ":"))


def in_stringa(testo: str) -> str:
    """Il testo dentro una stringa JavaScript o JSON, senza le virgolette attorno."""
    return json.dumps(testo, ensure_ascii=False)[1:-1]


def voce(url: str, testo: str, stato: int = 200, tipo: str = "text/html; charset=utf-8", metodo: str = "GET",
         corpo: str | None = None) -> dict:
    """Una richiesta con la sua risposta, nel formato HAR ridotto che leggono i test."""
    richiesta = {"method": metodo, "url": url} | ({"postData": {"text": corpo}} if corpo is not None else {})
    return {"request": richiesta, "response": {"status": stato, "content": {"mimeType": tipo, "text": testo}}}


def har(*voci: dict) -> str:
    return json.dumps({"log": {"entries": list(voci)}}, ensure_ascii=False)
