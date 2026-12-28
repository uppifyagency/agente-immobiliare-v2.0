"""Le voci dell'archivio per `configura --controlla`, e il riassunto che leggono Claude e la persona. Sola lettura."""
import datetime as dt
import sys

from .. import agenzia
from ..portali import segreti
from . import aggiorna, caselle, imap, indice, ocr, pianifica

RIFAI = "rilancia la configurazione guidata (passo Archivio)"


GIORNI_IN_CORSO = 2
GIORNI_FERMO = 4  # un ponte festivo a computer spento non è un guasto


def _giorni(quando: str) -> int:
    return (dt.datetime.now() - dt.datetime.fromisoformat(quando)).days


def riassunto(a: agenzia.Agenzia, esempi: int = 5, fonte: str = "documenti") -> dict:
    """L'ultimo giro, il contenuto dell'indice e gli elementi di `fonte` che non si sono letti. ErroreIndice se l'indice non c'è."""
    cartella = aggiorna.cartella_indice(a)
    stato = aggiorna.leggi_stato(cartella)
    if fonte != "posta" and stato.get("caselle"):
        # I nomi delle cartelle della posta possono contenere clienti: si vedono solo chiedendo della posta.
        visibili = ("esito", "ultima_riuscita", "messaggi")
        stato["caselle"] = {k: {x: c[x] for x in visibili if x in c} for k, c in stato["caselle"].items()}
        for elenco in ("errori", "avvisi"):
            tutti = stato.get(elenco, [])
            altri = [x for x in tutti if not x.startswith("casella ")]
            if len(altri) < len(tutti):
                altri.append(f"{len(tutti) - len(altri)} segnalazioni sulla posta: chiedi lo stato della fonte posta")
            stato[elenco] = altri
    return {"ultimo_aggiornamento": stato, **indice.riepilogo(cartella, esempi, fonte),
            **({"avvertenza": indice.DI_TERZI} if fonte == "posta" else {})}


def _posta(a: agenzia.Agenzia) -> tuple[str, bool, str, str]:
    """Password presenti e nessun accesso rifiutato. Non si collega a nessuna casella."""
    cartella, problemi = aggiorna.cartella_indice(a), []
    for c in a.archivio.caselle:
        if not segreti.leggi(agenzia.segreto_casella(c.indirizzo)):
            problemi.append((c.indirizzo, "senza password"))
            continue
        try:
            if caselle.rifiutata(cartella, c):
                problemi.append((c.indirizzo, "accesso rifiutato"))
        except imap.ErrorePosta as errore:
            problemi.append((c.indirizzo, str(errore)))
    return ("Archivio: posta", not problemi, "; ".join(f"{i}: {p}" for i, p in problemi) or ", ".join(c.indirizzo for c in a.archivio.caselle),
            f"lancia `{agenzia.PYTHON} -m motore.archivio password {problemi[0][0]}`" if problemi else "")


def voci(a: agenzia.Agenzia, piattaforma: str = sys.platform) -> list[tuple[str, bool, str, str]]:
    """(nome, pronta, dettaglio, cosa fare)."""
    if a.archivio is None:
        return [("Archivio", True, "non usato (nessuna sezione [archivio] in agenzia.toml)", "")]
    esito = []
    mancano = [str(c) for c in a.archivio.cartelle if not c.is_dir()]
    esito.append(("Archivio: cartelle", not mancano, f"non trovate: {', '.join(mancano)}" if mancano
                  else f"{len(a.archivio.cartelle)} cartelle", RIFAI if mancano else ""))
    if a.archivio.calendari:
        senza = [n for n in a.archivio.calendari if not segreti.leggi(agenzia.segreto_calendario(n))]
        esito.append(("Archivio: calendari", not senza, f"senza indirizzo segreto: {', '.join(senza)}" if senza
                      else ", ".join(a.archivio.calendari), RIFAI if senza else ""))
    if a.archivio.caselle:
        esito.append(_posta(a))
    try:
        ocr.comando(piattaforma)
        esito.append(("Archivio: OCR", True, "motore del sistema", ""))
    except ocr.OcrAssente as errore:
        esito.append(("Archivio: OCR", False, str(errore), f"poi lancia `{agenzia.PYTHON} -m motore.archivio aggiorna`"))
    stato = aggiorna.leggi_stato(aggiorna.cartella_indice(a))
    ultima = stato.get("ultima_riuscita") or "mai"
    if stato.get("esito") == aggiorna.RIUSCITO and _giorni(ultima) > GIORNI_FERMO:
        esito.append(("Archivio: indice", False, f"fermo da {_giorni(ultima)} giorni, ultima riuscita: {ultima}",
                      f"lancia `{agenzia.PYTHON} -m motore.archivio aggiorna` e controlla l'aggiornamento automatico"))
    elif stato.get("esito") == aggiorna.IN_CORSO and _giorni(stato.get("inizio") or aggiorna._ora()) >= GIORNI_IN_CORSO:
        esito.append(("Archivio: indice", False, f"un aggiornamento è in corso da {_giorni(stato['inizio'])} giorni",
                      f"se non è il primo, che può essere lungo, riavvia il computer e lancia `{agenzia.PYTHON} -m motore.archivio aggiorna`"))
    elif stato.get("esito") in (aggiorna.RIUSCITO, aggiorna.IN_CORSO):
        esito.append(("Archivio: indice", True, f"ultimo giro {stato['esito']}, ultima riuscita: {ultima}", ""))
    elif not stato.get("esito") and not stato.get("errori"):
        esito.append(("Archivio: indice", False, "nessun aggiornamento ancora",
                      f"se hai appena finito la configurazione aspetta qualche minuto e ricontrolla; se resta così lancia "
                      f"`{agenzia.PYTHON} -m motore.archivio aggiorna`"))
    else:
        problemi = "; ".join(stato.get("errori", [])) or stato.get("esito")
        esito.append(("Archivio: indice", False, f"{problemi}. Ultima riuscita: {ultima}",
                      f"correggi e lancia `{agenzia.PYTHON} -m motore.archivio aggiorna`"))
    acceso = pianifica.installato(piattaforma)
    esito.append(("Archivio: aggiornamento automatico", acceso,
                  f"ogni giorno alle {', '.join(a.archivio.orari)}" if acceso else "non installato", "" if acceso else RIFAI))
    return esito
