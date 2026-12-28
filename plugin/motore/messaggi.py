"""I messaggi a una persona fuori dall'agenzia: l'invio da Delera e il link WhatsApp, che invece non invia niente.

`invia` riceve anche nome e recapito, e li confronta con la scheda del contatto prima di mandare: così quello che la
persona ha letto nella richiesta di conferma è per forza chi riceve. Se la scheda dice altro, non parte niente.
"""
import html
import re
import urllib.parse

from .delera import Delera

CANALI = ("SMS", "WhatsApp", "Email")
LINK_MASSIMO = 3500  # con il testo intorno deve stare in un messaggio di Telegram, che ne tiene 4096: un link spezzato non va


class ErroreMessaggio(ValueError):
    """Non è partito niente. Il testo dice cosa correggere."""


def numero_whatsapp(numero: str) -> str:
    """Le cifre con il prefisso internazionale, senza +. Un numero dubbio si rifiuta: il link aprirebbe la chat di un altro."""
    cifre = re.sub(r"[\s().\-/]", "", numero)
    cifre = "+" + cifre[2:] if cifre.startswith("00") else cifre
    if not re.fullmatch(r"\+?[0-9]+", cifre):
        raise ErroreMessaggio("il numero manca o contiene caratteri che non sono cifre")
    if not cifre.startswith("+"):
        if re.fullmatch(r"3[0-9]{8,9}", cifre):
            cifre = "39" + cifre
        elif not re.fullmatch(r"393[0-9]{8,9}", cifre):
            raise ErroreMessaggio("il numero è senza prefisso internazionale e non è un cellulare italiano: chiedi quello intero")
    cifre = cifre.lstrip("+")
    if not re.fullmatch(r"[1-9][0-9]{7,14}", cifre):
        raise ErroreMessaggio("il numero ha una lunghezza sbagliata")
    if cifre.startswith("39") and not re.fullmatch(r"393[0-9]{8,9}", cifre):
        raise ErroreMessaggio("è un numero italiano ma non un cellulare")
    return cifre


def link_whatsapp(numero: str, testo: str) -> str:
    testo = testo.replace("\r\n", "\n").strip()
    if not testo:
        raise ErroreMessaggio("il testo è vuoto")
    link = f"https://wa.me/{numero_whatsapp(numero)}?text={urllib.parse.quote(testo, safe='')}"
    if len(link) > LINK_MASSIMO:
        raise ErroreMessaggio(f"il testo è troppo lungo per un link ({len(link)} caratteri su {LINK_MASSIMO}): accorcialo")
    return link


def _uguali(uno: str, altro: str) -> bool:
    return " ".join(uno.split()).casefold() == " ".join(altro.split()).casefold()


def _forme(numero: str) -> set[str]:
    """Le cifre con il prefisso; senza + può essere un numero intero o un numero italiano. Vuoto se c'è altro oltre al numero."""
    if not re.fullmatch(r"\s*(\+|00)?[0-9\s().\-/]+", numero):
        return set()
    cifre = re.sub("[^0-9]", "", numero)
    if numero.strip().startswith(("+", "00")):
        return {cifre.removeprefix("00")}
    if re.fullmatch(r"3[0-9]{8,9}", cifre):  # un cellulare italiano
        return {"39" + cifre}
    return {cifre, "39" + cifre} if cifre else set()


def _stesso_numero(uno: str, altro: str) -> bool:
    return bool(_forme(uno) & _forme(altro))


def invia(d: Delera, contatto: str, nome: str, recapito: str, canale: str, testo: str, oggetto: str = "") -> dict:
    """Manda un messaggio a un contatto di Delera, se nome e recapito sono quelli della sua scheda."""
    if canale not in CANALI:
        raise ErroreMessaggio(f"il canale può essere {', '.join(CANALI)}")
    if not re.fullmatch(r"[A-Za-z0-9]+", contatto):
        raise ErroreMessaggio("il contatto va indicato con il suo id di Delera")
    if not testo.strip():
        raise ErroreMessaggio("il testo è vuoto")
    if canale == "Email" and not oggetto.strip():
        raise ErroreMessaggio("a una mail serve l'oggetto")
    if canale != "Email" and oggetto:
        raise ErroreMessaggio("l'oggetto c'è solo nelle mail")
    if re.search(r"_LOCATION_|\{\{", testo + oggetto):  # verrebbero sostituiti: partirebbe un testo diverso da quello letto
        raise ErroreMessaggio("il testo non può contenere _LOCATION_ o campi tra doppie graffe: scrivi il valore")
    scheda = d.ok("GET", f"/contacts/{contatto}")["contact"]
    persona = " ".join(x for x in (scheda.get("firstName"), scheda.get("lastName")) if x) or scheda.get("companyName") or ""
    if not persona or not _uguali(nome, persona):
        raise ErroreMessaggio("il nome non è quello della scheda in Delera: rileggi il contatto")
    giusto = _uguali(recapito, scheda.get("email") or "") if canale == "Email" else _stesso_numero(recapito, scheda.get("phone") or "")
    if not recapito.strip() or not giusto:
        raise ErroreMessaggio("il recapito non è quello della scheda in Delera: rileggi il contatto")
    corpo = {"type": canale, "contactId": contatto, "message": testo}
    if canale == "Email":
        corpo.update(subject=oggetto, html=html.escape(testo).replace("\n", "<br>"))
    risposta = d.ok("POST", "/conversations/messages", corpo=corpo)
    return {"consegnato_a_delera": True, "a": persona, "canale": canale,
            "messaggio": risposta.get("messageId") if isinstance(risposta, dict) else None}
