"""Gli eventi di un calendario dal suo indirizzo ICS (Google: «Indirizzo segreto in formato iCal»; Outlook: «Pubblica
calendario»). Sola lettura.

L'indirizzo vale come una password: chi lo ha legge tutta l'agenda. Sta in `segreti`, arriva qui in memoria e non
compare mai in un messaggio: gli errori di urllib si traducono, perché alcuni lo contengono.
"""
import datetime as dt
import hashlib
import http.client
import io
import re
import urllib.error
import urllib.request
from collections import Counter
from dataclasses import dataclass, field
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from ..trasporto import _contesto_tls
from .lettori import _html

MASSIMO_BYTE = 60 * 1024 * 1024
ATTESA = 60
AVANTI = dt.timedelta(days=400)  # fin dove si scrivono le ripetizioni di un evento senza fine
MASSIME_RIPETIZIONI = 3000
LOCALI = ("127.0.0.1", "localhost")


class ErroreCalendario(RuntimeError):
    """Il testo dice cosa fare, senza l'indirizzo."""


@dataclass
class Evento:
    uid: str
    titolo: str
    inizio: str                       # AAAA-MM-GG, oppure AAAA-MM-GGTHH:MM nell'ora del computer
    fine: str
    contesto: str                     # luogo e persone
    descrizione: str
    dettagli: dict                    # quello che la ricerca mostra: luogo, si_ripete
    volte: list[tuple[str, str]] = field(default_factory=list)  # ogni volta che cade, compresa la prima

    @property
    def impronta(self) -> str:
        return hashlib.sha256(repr((self.titolo, self.inizio, self.fine, self.contesto, self.descrizione,
                                    self.dettagli)).encode("utf-8")).hexdigest()


# --- rete ---

def normalizza(indirizzo: str) -> str:
    """https:// (webcal:// è lo stesso indirizzo). In chiaro solo verso questo computer, per le prove."""
    indirizzo = indirizzo.strip()
    if indirizzo.lower().startswith("webcal://"):
        indirizzo = "https://" + indirizzo[9:]
    try:
        parti = urlsplit(indirizzo)
        host = parti.hostname
    except ValueError:
        host = None
    if not host or re.search(r"\s", indirizzo) or not (
            parti.scheme.lower() == "https" or parti.scheme.lower() == "http" and host in LOCALI):
        raise ErroreCalendario("l'indirizzo del calendario deve iniziare con https:// o webcal://")
    return indirizzo


class _SoloCifrato(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        normalizza(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def scarica(indirizzo: str) -> str:
    richiesta = urllib.request.Request(normalizza(indirizzo), headers={"User-Agent": "agente-immobiliare", "Accept": "text/calendar"})
    try:
        apri = urllib.request.build_opener(_SoloCifrato, urllib.request.HTTPSHandler(context=_contesto_tls())).open
        with apri(richiesta, timeout=ATTESA) as risposta:
            corpo = risposta.read(MASSIMO_BYTE + 1)
    except urllib.error.HTTPError as errore:
        codice = errore.code
        errore.close()
        if codice in (401, 403, 404, 410):
            raise ErroreCalendario(f"l'indirizzo non vale più (HTTP {codice}): copialo di nuovo dalle impostazioni del "
                                   "calendario e rilancia la configurazione guidata") from None
        raise ErroreCalendario(f"il servizio del calendario ha risposto HTTP {codice}") from None
    except ErroreCalendario:
        raise
    except (OSError, http.client.HTTPException, ValueError) as errore:
        raise ErroreCalendario(f"il servizio del calendario non risponde ({type(errore).__name__})") from None
    if len(corpo) > MASSIMO_BYTE:
        raise ErroreCalendario("il calendario è troppo grande")
    return corpo.decode("utf-8-sig", "replace")


# --- lettura del formato (RFC 5545) ---

def _righe(testo: str) -> list[str]:
    # Non splitlines: spezzerebbe anche sui separatori Unicode che possono stare dentro una descrizione.
    return re.split(r"\r?\n", re.sub(r"\r?\n[ \t]", "", testo))


def _riga(riga: str) -> tuple[str, dict, str]:
    """NOME;PARAMETRO="a:b":valore -> (nome, parametri, valore)."""
    m = re.match(r'([^:;]+)((?:;[^=;:]+=(?:"[^"]*"|[^;:,]*)(?:,(?:"[^"]*"|[^;:,]*))*)*):(.*)', riga, re.S)
    if not m:
        return "", {}, ""
    parametri = {k.upper(): v.strip('"') for k, v in re.findall(r';([^=;:]+)=("[^"]*"|[^;:]*)', m[2])}
    return m[1].upper(), parametri, m[3]


def _testo(valore: str) -> str:
    return re.sub(r"\\(.)", lambda m: "\n" if m[1] in "nN" else m[1], valore)


def _blocchi(testo: str) -> list[dict]:
    """Un dizionario per VEVENT: nome -> elenco di (parametri, valore). I promemoria annidati restano fuori."""
    pila, eventi, corrente = [], [], None
    for riga in _righe(testo):
        nome, parametri, valore = _riga(riga)
        if nome == "BEGIN":
            pila.append(valore.strip().upper())
            if pila[-1] == "VEVENT":
                corrente = {}
        elif nome == "END":
            if pila and pila.pop() == "VEVENT" and corrente is not None:
                eventi.append(corrente)
                corrente = None
        elif nome and corrente is not None and pila[-1] == "VEVENT":
            corrente.setdefault(nome, []).append((parametri, valore))
    return eventi


def _momento(parametri: dict, valore: str) -> dt.datetime | dt.date:
    """Un giorno intero, o un'ora con il suo fuso. Un'ora senza fuso, o con un fuso sconosciuto che il
    calendario non descrive, vale come ora del computer."""
    valore = valore.strip()
    if parametri.get("VALUE", "").upper() == "DATE" or re.fullmatch(r"\d{8}", valore):
        return dt.datetime.strptime(valore[:8], "%Y%m%d").date()
    momento = dt.datetime.strptime(valore.rstrip("Zz")[:15], "%Y%m%dT%H%M%S")
    if valore[-1] in "Zz":
        return momento.replace(tzinfo=dt.timezone.utc)
    try:
        return momento.replace(tzinfo=ZoneInfo(parametri["TZID"]))
    except (KeyError, ValueError, OSError):  # ZoneInfoNotFoundError è un KeyError
        return momento.replace(tzinfo=parametri.get("fuso"))


def _fusi(testo: str) -> dict:
    """I fusi descritti dentro il calendario: Outlook usa nomi suoi, come «W. Europe Standard Time»."""
    from dateutil.tz import tzical
    fusi = {}
    for blocco in re.findall(r"^BEGIN:VTIMEZONE\s*$.*?^END:VTIMEZONE\s*$", "\n".join(_righe(testo)), re.S | re.M | re.I):
        righe = [r for r in blocco.splitlines() if r and not r.upper().startswith("X-")]  # tzical rifiuta le estensioni
        try:
            letto = tzical(io.StringIO("\n".join(righe)))
            fusi.update({nome: letto.get(nome) for nome in letto.keys()})
        except (ValueError, IndexError, KeyError, TypeError):
            continue
    return fusi


def _durata(valore: str) -> dt.timedelta:
    m = re.fullmatch(r"[+]?P(?:(\d+)W)?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?", valore.strip().upper())
    settimane, giorni, ore, minuti, secondi = (int(x or 0) for x in m.groups()) if m else (0,) * 5
    return dt.timedelta(weeks=settimane, days=giorni, hours=ore, minutes=minuti, seconds=secondi)


def _scrivi(m: dt.datetime | dt.date) -> str:
    if not isinstance(m, dt.datetime):
        return m.isoformat()
    if m.tzinfo:
        m = m.astimezone().replace(tzinfo=None)  # l'ora di questo computer
    return m.isoformat(timespec="minutes")


def _fine(inizio, durata) -> str:
    if isinstance(inizio, dt.datetime):
        return _scrivi(inizio + durata)
    return _scrivi(inizio + max(durata, dt.timedelta(days=1)) - dt.timedelta(days=1))  # DTEND è il giorno dopo


def _chiave(m: dt.datetime | dt.date) -> str:
    """La stessa volta, comunque sia scritta: serve a togliere le date cancellate o spostate."""
    if isinstance(m, dt.datetime) and m.tzinfo:
        m = m.astimezone(dt.timezone.utc).replace(tzinfo=None)
    return m.isoformat()


FREQUENZE = {"DAILY": ("ogni giorno", "ogni {} giorni"), "WEEKLY": ("ogni settimana", "ogni {} settimane"),
             "MONTHLY": ("ogni mese", "ogni {} mesi"), "YEARLY": ("ogni anno", "ogni {} anni")}


def _a_parole(regola: str) -> str:
    voci = dict(p.split("=", 1) for p in regola.upper().split(";") if "=" in p)
    una, tante = FREQUENZE.get(voci.get("FREQ", ""), ("si ripete", "si ripete"))
    ogni = voci.get("INTERVAL", "1")
    return una if ogni == "1" else tante.format(ogni)


def _ripeti(blocco: dict, inizio, oggi: dt.date) -> list:
    """Le volte in cui cade l'evento, da RRULE e RDATE meno EXDATE, fino a poco più di un anno da oggi."""
    from dateutil.rrule import rrulestr
    giornata = not isinstance(inizio, dt.datetime)
    fuso = None if giornata else inizio.tzinfo
    # Si conta con l'ora locale dell'evento: «alle 9» resta alle 9 anche dopo il cambio dell'ora.
    base = dt.datetime.combine(inizio, dt.time()) if giornata else inizio.replace(tzinfo=None)
    limite = dt.datetime.combine(max(oggi + AVANTI, inizio if giornata else inizio.date()), dt.time.max)
    volte = {base}
    for _, regola in blocco.get("RRULE", []):
        fino = re.search(r"UNTIL=(\d{8})(T\d{6})?(Z?)", regola, re.I)
        if fino:
            fine = dt.datetime.combine(dt.datetime.strptime(fino[1], "%Y%m%d"), dt.time.max)
            if fino[2]:
                fine = dt.datetime.strptime(fino[1] + fino[2].upper(), "%Y%m%dT%H%M%S")
            if fino[2] and fino[3]:  # senza fuso l'inizio è nell'ora del computer: anche la fine
                fine = fine.replace(tzinfo=dt.timezone.utc).astimezone(fuso).replace(tzinfo=None)
            limite = min(limite, fine)
            regola = regola.replace(fino[0], "").replace(";;", ";").strip(";")
        for n, volta in enumerate(rrulestr(regola, dtstart=base)):
            if volta > limite or n > 100_000:
                break
            volte.add(volta)
    volte = {v.date() if giornata else v.replace(tzinfo=fuso) for v in volte}
    for parametri, valori in blocco.get("RDATE", []):
        volte |= {_momento(parametri, v.split("/")[0]) for v in valori.split(",")}
    tolte = {_chiave(_momento(p, v)) for p, valori in blocco.get("EXDATE", []) for v in valori.split(",")}
    return sorted((v for v in volte if _chiave(v) not in tolte), key=_chiave)[-MASSIME_RIPETIZIONI:]


def _persone(blocco: dict) -> list[str]:
    persone = []
    for campo in ("ORGANIZER", "ATTENDEE"):
        for parametri, valore in blocco.get(campo, []):
            indirizzo = re.sub(r"^mailto:", "", valore.strip(), flags=re.I)
            persone += [x for x in (parametri.get("CN"), indirizzo) if x]
    return list(dict.fromkeys(persone))


def leggi(testo: str, oggi: dt.date | None = None) -> tuple[list[Evento], int]:
    """(eventi, quanti non si sono capiti). Una volta spostata di una serie è un evento a sé, tolto dalla serie."""
    pulito = testo.strip()
    if not pulito.upper().startswith("BEGIN:VCALENDAR"):
        raise ErroreCalendario("l'indirizzo non porta a un calendario ICS: controlla di aver copiato quello in formato iCal")
    if not pulito.upper().endswith("END:VCALENDAR"):
        raise ErroreCalendario("il calendario è arrivato a metà: si riprova al prossimo aggiornamento")
    oggi = oggi or dt.date.today()
    blocchi, eventi, saltati = _blocchi(testo), [], 0
    fusi = _fusi(testo)
    for parametri in (p for b in blocchi for voci in b.values() for p, _ in voci if "TZID" in p):
        parametri["fuso"] = fusi.get(parametri["TZID"])
    uno = lambda b, n: b.get(n, [({}, "")])[0]  # noqa: E731
    spostate: dict[str, set] = {}
    for b in blocchi:
        if "RECURRENCE-ID" in b:
            try:
                spostate.setdefault(uno(b, "UID")[1], set()).add(_chiave(_momento(*uno(b, "RECURRENCE-ID"))))
            except ValueError:
                saltati += 1
    for b in blocchi:
        if uno(b, "STATUS")[1].strip().upper() == "CANCELLED":
            continue
        try:
            evento = _evento(b, uno, spostate, oggi)
        except (ValueError, OverflowError, TypeError, OSError):  # OSError: su Windows, un'ora prima del 1970
            saltati += 1
            continue
        if evento:
            eventi.append(evento)
    # Eventi diversi con lo stesso UID: la data li distingue. Con la stessa data è una versione nuova, e vale l'ultima.
    quanti = Counter(e.uid for e in eventi)
    for e in eventi:
        if quanti[e.uid] > 1:
            e.uid += "|" + e.inizio
    return list({e.uid: e for e in eventi}.values()), saltati


def _evento(b: dict, uno, spostate: dict[str, set], oggi: dt.date) -> Evento | None:
    uid = uno(b, "UID")[1].strip()
    inizio = _momento(*uno(b, "DTSTART"))
    if "DTEND" in b:
        durata = _differenza(_momento(*uno(b, "DTEND")), inizio)
    else:
        durata = _durata(uno(b, "DURATION")[1]) if "DURATION" in b else dt.timedelta()
    durata = max(durata, dt.timedelta())
    titolo = _testo(uno(b, "SUMMARY")[1]).strip() or "(senza titolo)"
    luogo = _testo(uno(b, "LOCATION")[1]).strip()
    dettagli = {"luogo": luogo} if luogo else {}
    if "RECURRENCE-ID" in b:
        uid += "|" + _chiave(_momento(*uno(b, "RECURRENCE-ID")))
        volte = [inizio]
    elif "RRULE" in b or "RDATE" in b:
        tolte = spostate.get(uid, set())
        volte = [v for v in _ripeti(b, inizio, oggi) if _chiave(v) not in tolte]
        if not volte:
            return None
        dettagli["si_ripete"] = _a_parole(uno(b, "RRULE")[1])
    else:
        volte = [inizio]
    if not uid:
        uid = hashlib.sha256(f"{titolo}|{_chiave(inizio)}".encode("utf-8")).hexdigest()[:24]
    return Evento(uid, titolo, _scrivi(volte[0]), _fine(volte[0], durata), "\n".join(filter(None, [luogo, *_persone(b)])),
                  _descrizione(_testo(uno(b, "DESCRIPTION")[1])), dettagli, [(_scrivi(v), _fine(v, durata)) for v in volte])


def _descrizione(testo: str) -> str:
    """Alcuni servizi la scrivono in HTML. Nelle altre un indirizzo tra < e > non è un tag."""
    return _html(testo) if re.search(r"</?(br|p|div|span|html|ul|li|b|a)(\s[^<>]*)?/?>", testo, re.I) else "\n".join(testo.splitlines()).strip()


def _differenza(fine, inizio) -> dt.timedelta:
    if isinstance(fine, dt.datetime) != isinstance(inizio, dt.datetime):
        raise ValueError("inizio e fine di tipo diverso")
    if isinstance(fine, dt.datetime) and bool(fine.tzinfo) != bool(inizio.tzinfo):
        fine, inizio = fine.replace(tzinfo=None), inizio.replace(tzinfo=None)
    return fine - inizio
