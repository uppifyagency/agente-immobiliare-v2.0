"""Il Giornale per atti tavolari letto dalla stessa API che usa l'app del Tavolare, in sola lettura.

    python -m motore.portali.giornale raccogli [--corsia pignoramenti|proprieta] [--ufficio <ufficio>] [--dal gg/mm/aaaa] [--al gg/mm/aaaa] [--massimo N]
    python -m motore.portali.giornale conta [--corsia pignoramenti] [--dal gg/mm/aaaa] [--al gg/mm/aaaa]
    python -m motore.portali.giornale foglio [--ufficio <ufficio>] [--modello <foglio precedente .xlsx>] [--uscita <file .xlsx>]

L'ufficio tavolare (uno di UFFICI) si passa con --ufficio o si legge dalla configurazione dell'agenzia
([tavolare] ufficio in agenzia.toml). Ogni ufficio ha la sua cartella e il suo foglio.

`raccogli` entra nel Tavolare con il token salvato (tavolare.entra), cerca gli atti della corsia nel periodo
(predefinito: dal 1° gennaio dell'anno a oggi), e per ogni pratica salva il dettaglio e il PDF da leggere con le prime
pagine in PNG, da leggere come immagine: il Titolo per i pignoramenti, la Domanda per le intavolazioni di proprietà
(compravendite e successioni si distinguono solo da lì). Si può rilanciare: rilegge il dettaglio delle pratiche non
chiuse (lo stato cambia) e non riscarica i PDF già presenti. Con `--massimo N` apre al più N pratiche, prima le nuove
e poi le aperte da rileggere; la corsa dopo riparte da lì.
`conta` fa una sola ricerca per ufficio e dice quante pratiche ci sono, senza aprirle.
`foglio` scrive il foglio Excel sul modello di quello precedente, unendo i dettagli e la lettura dei Titoli
(`titoli-letti.json`, scritto da chi legge le pagine). Senza --modello prende l'ultimo foglio scritto nella cartella
dell'ufficio; la prima volta parte da un modello vuoto (foglio_pignoramenti.modello_vuoto).

Mappa dell'API e prove: references/mappa-tavolare.md nella skill tavolare. Servono openpyxl e pypdfium2.
"""
import argparse
import base64
import json
import sys
import time
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import quote

from .. import agenzia

# Uffici tavolari attivi del portale FVG (lista-uffici.json; Cormons è soppresso dal 2012).
UFFICI = {
    "Trieste": "0a647231-d99b-44be-bd16-74bf8ce068df",
    "Gorizia": "42386c57-d35f-43ea-a382-5c5ff6e04743",
    "Monfalcone": "eb873370-873c-11e2-9e96-0800200c9a66",
    "Gradisca d'Isonzo": "a84cf3f0-8738-11e2-9e96-0800200c9a66",
    "Cervignano del Friuli": "5dbaf550-873b-11e2-9e96-0800200c9a66",
    "Pontebba": "0a9ad410-873d-11e2-9e96-0800200c9a66",
}
CORSIE = {"pignoramenti": ("A", "569"), "proprieta": ("I", "1")}  # tipo di richiesta e tipologia
# Il documento scansionato da leggere e quante pagine: l'importo è quasi sempre nelle prime 3 pagine del Titolo;
# la Domanda di un'intavolazione è di 1-2 pagine e dice il titolo (contratto, certificato di eredità).
DOCUMENTO = {"pignoramenti": ("Titolo", 3), "proprieta": ("Domanda", 2)}
# Un pignoramento «eseguita» può tornare «notificata»: si rilegge ogni volta.
STATI_CHIUSI = {"pignoramenti": {"ritirata"}, "proprieta": {"ritirata", "eseguita"}}
DIMENSIONE_PAGINA = 50
PAUSA_FRA_PRATICHE_SECONDI = 3
FILE_TITOLI = "titoli-letti.json"
FILE_DA_CONTROLLARE = "documenti-da-controllare.json"  # {GN: motivo}, dei documenti rovinati o incompleti
NON_FINITO = "scaricamento non finito"
LATO_MASSIMO = 4000  # pixel di una pagina in PNG

PRIORITA = {"decretata": "🔴 ALTA", "notificata": "🔴 ALTA", "in istruttoria": "🟡 MEDIA",
            "ritirata": "⚫ BASSA", "eseguita": "🔵 ASTA"}

CHIAMA = r"""(async () => {
  const jwt = sessionStorage.getItem('interrogazioniJwtToken'), prof = sessionStorage.getItem('interrogazioniProfileId');
  const h = { Authorization: 'Bearer ' + jwt, Accept: 'application/json' };
  if (prof) h['Interrogazioni-Profilo-Id'] = prof;
  const r = await fetch('../api/v1/' + %s, { headers: h });
  if (%s) {
    const b = new Uint8Array(await r.arrayBuffer());
    let s = ''; for (let i = 0; i < b.length; i += 32768) s += String.fromCharCode(...b.subarray(i, i + 32768));
    return { stato: r.status, base64: btoa(s) };
  }
  return { stato: r.status, corpo: await r.text() };
})()"""


def cartella() -> Path:
    """Dove restano dettagli, PDF e fogli: sul computer dell'agenzia, mai in Delera."""
    return agenzia.carica().cartella("tavolare")


def millisecondi(giorno: str) -> int:
    """gg/mm/aaaa come l'app lo manda all'API: mezzanotte locale in millisecondi."""
    return int(datetime.strptime(giorno, "%d/%m/%Y").timestamp() * 1000)


def da_millisecondi(ms) -> datetime | None:
    # Windows non accetta fromtimestamp prima del 1970 (date di nascita). +3 h tiene la mezzanotte italiana
    # (UTC+1 o UTC+2) nello stesso giorno.
    return datetime(1970, 1, 1) + timedelta(milliseconds=ms + 3 * 3600_000) if ms else None


def priorita(stato: str) -> str:
    return PRIORITA.get(stato.lower(), "")


def da_rileggere(stato: str, corsia: str = "pignoramenti") -> bool:
    """Lo stato di una pratica cambia (istruttoria, decretata, eseguita, notificata): si rilegge finché non è chiusa."""
    return stato.lower() not in STATI_CHIUSI[corsia]


def importo(titolo: dict) -> tuple[float | None, str]:
    """Il credito per cui si procede (totale del precetto) o, se manca, il capitale del titolo, con la fonte."""
    if titolo.get("importo_precetto_totale"):
        return titolo["importo_precetto_totale"], "precetto"
    if titolo.get("importo_capitale"):
        return titolo["importo_capitale"], "capitale del titolo"
    return None, "importo non nelle prime pagine"


def eta(nascita: datetime | None, oggi: date) -> int | None:
    if nascita is None:
        return None
    return oggi.year - nascita.year - ((oggi.month, oggi.day) < (nascita.month, nascita.day))


# --- chiamate, dalla tab del Tavolare aperta dal ponte ---

def chiama(scheda, percorso: str) -> dict:
    r = json.loads(scheda.esegui(CHIAMA % (json.dumps(percorso), "false")))
    if r["stato"] != 200:
        raise RuntimeError(f"Tavolare: {percorso} ha risposto HTTP {r['stato']}")
    return json.loads(r["corpo"])


def ricerca(ufficio: str, dal: str, al: str, corsia: str, pagina: int, dimensione: int) -> str:
    tipo, tipologia = CORSIE[corsia]
    return (f"domande?idUfficio={UFFICI[ufficio]}&dataPresentazioneDal={millisecondi(dal)}"
            f"&dataPresentazioneAl={millisecondi(al)}&idTipoRichiesta={tipo}"
            f"&idTipologiaRichiesta={tipologia}&pageNumber={pagina}&pageSize={dimensione}")


def ufficio_configurato() -> str | None:
    """L'ufficio tavolare di agenzia.toml, se c'è (agenzia.py lo controlla). None anche se il file manca ancora:
    allora la riga di comando chiede --ufficio."""
    if not agenzia.percorso().exists():
        return None
    t = agenzia.carica().tavolare
    return t.ufficio if t else None


def nome_breve(ufficio: str) -> str:
    """La prima parola dell'ufficio senza apostrofi: il nome della cartella e del foglio."""
    return ufficio.split()[0].replace("'", "")


def cartella_corsia(corsia: str, ufficio: str) -> Path:
    """Ogni ufficio ha la sua cartella per corsia, con il suo foglio."""
    return cartella() / f"{corsia}-{nome_breve(ufficio)}"


def cerca(scheda, dal: str, al: str, corsia: str, ufficio: str) -> list[dict]:
    elenco, pagina = [], 0
    while True:
        corpo = chiama(scheda, ricerca(ufficio, dal, al, corsia, pagina, DIMENSIONE_PAGINA))
        elenco += corpo["content"]
        if corpo["last"]:
            return elenco
        pagina += 1


def scarica_titolo(scheda, dettaglio: dict, dove: Path, documento: str = "Titolo") -> Path | None:
    """Il PDF del documento come lo scarica il pulsante dell'app; None se la pratica non lo ha o è riservato."""
    doc = next((x for x in dettaglio.get("documentiDomanda") or []
                if x["descrizioneTipoDocumento"].lower() == documento.lower()), None)
    if doc is None or not doc.get("numeroDocumento"):
        return None
    r = json.loads(scheda.esegui(CHIAMA % (json.dumps(
        f"documentoDownload?idCopia={quote(doc['numeroDocumento'])}&idVersione={quote(doc['idVersione'])}"
        f"&gn={quote(doc['gn'])}"), "true")))
    if r["stato"] != 200:
        raise RuntimeError(f"Tavolare: {documento} del GN {dettaglio['numeroGN']} ha risposto HTTP {r['stato']}")
    pdf = dove / f"{dettaglio['numeroGN']}-{dettaglio['annoGN']}-{documento}.pdf"
    pdf.write_bytes(base64.b64decode(r["base64"]))
    return pdf


def pagine_png(pdf: Path, pagine: int = 3) -> str:
    """Titolo e Domanda sono scansioni senza testo: le prime pagine in PNG grigio, da leggere come immagine. Torna cosa
    manca, o niente se ci sono tutte. Se non si apre nessuna pagina, ErroreLettura."""
    from pypdfium2 import PdfiumError

    from ..archivio import lettori
    documento, interrotto = lettori.apri_pdf(pdf.read_bytes())
    with closing(documento):
        quante, rovinate = min(pagine, len(documento)), []
        for i in range(quante):
            try:
                pagina = documento[i]
                scala = min(100 / 72, LATO_MASSIMO / max(*pagina.get_size(), 1))  # una misura assurda riempie la memoria
                foglio = pagina.render(scale=scala, grayscale=True).to_pil()
            except PdfiumError:
                rovinate.append(i)
                continue
            foglio.save(pdf.with_name(f"{pdf.stem}-p{i + 1}.png"))
    if len(rovinate) == quante:
        raise lettori.ErroreLettura("PDF rovinato")
    return "; ".join([lettori.INTERROTTO] * interrotto + [f"non si aprono le pagine {lettori.elenco(rovinate)}"] * bool(rovinate))


def prendi_documento(scheda, dettaglio: dict, dove: Path, documento: str, pagine: int, da_controllare: dict) -> None:
    """Il PDF e le sue immagini, se mancano. `da_controllare` si salva prima e dopo: una corsa interrotta a metà si
    riprende. Un documento arrivato rovinato o incompleto non si riscarica da solo: chi legge potrebbe averlo già usato."""
    from ..archivio.lettori import ErroreLettura

    gn = f"{dettaglio['numeroGN']}-{dettaglio['annoGN']}"
    pdf, motivo = dove / f"{gn}-{documento}.pdf", da_controllare.get(gn)
    immagini = list(dove.glob(f"{gn}-{documento}-p*.png"))
    if pdf.exists() and motivo != NON_FINITO and (motivo or immagini):
        return
    da_controllare[gn] = NON_FINITO
    _salva_da_controllare(dove, da_controllare)
    manca = ""
    arrivato = (pdf.exists() and not motivo) or scarica_titolo(scheda, dettaglio, dove, documento)
    if pdf.exists():
        for vecchia in immagini:  # il documento di prima poteva avere più pagine
            vecchia.unlink()
        try:
            manca = pagine_png(pdf, pagine)
        except ErroreLettura as errore:
            manca = str(errore)
        manca = manca or ("" if arrivato else "scaricamento interrotto, e il portale non dà più il documento")
    if manca:
        da_controllare[gn] = manca
    else:
        del da_controllare[gn]
    _salva_da_controllare(dove, da_controllare)


def _salva_da_controllare(dove: Path, da_controllare: dict) -> None:
    from ..archivio.aggiorna import scrivi_json
    scrivi_json(dove / FILE_DA_CONTROLLARE, da_controllare)


def conta(dal: str, al: str, corsia: str) -> dict:
    """Una ricerca da un risultato per ufficio: quante pratiche ci sono nel periodo, senza aprirle."""
    from .browser import Scheda
    from .tavolare import entra

    conteggi = {}
    with Scheda() as scheda:
        entra(scheda)
        for ufficio in UFFICI:
            conteggi[ufficio] = chiama(scheda, ricerca(ufficio, dal, al, corsia, 0, 1))["totalElements"]
            time.sleep(PAUSA_FRA_PRATICHE_SECONDI)
    return {"corsia": corsia, "dal": dal, "al": al, "pratiche_per_ufficio": conteggi}


def da_aprire(elenco: list[dict], dove: Path, massimo: int | None, corsia: str = "pignoramenti") -> tuple[list[dict], int]:
    """Le pratiche da aprire in questa corsa, prima le nuove e poi le aperte da rileggere, al più `massimo`.
    Restituisce anche quante restano per la corsa dopo."""
    nuove, aperte = [], []
    for voce in elenco:
        file = dove / f"dettaglio-{voce['numeroGN']}-{voce['annoGN']}.json"
        if not file.exists():
            nuove.append(voce)
        elif da_rileggere(json.loads(file.read_text(encoding="utf-8"))["statoDomanda"], corsia):
            aperte.append(voce)
    tutte = nuove + aperte
    oggi = tutte if massimo is None else tutte[:massimo]
    return oggi, len(tutte) - len(oggi)


def raccogli(dal: str, al: str, corsia: str, ufficio: str, massimo: int | None = None) -> dict:
    from .browser import Scheda
    from .tavolare import entra

    dove = cartella_corsia(corsia, ufficio)
    dove.mkdir(parents=True, exist_ok=True)
    documento, pagine = DOCUMENTO[corsia]
    nuove, aggiornate = [], []
    file = dove / FILE_DA_CONTROLLARE
    da_controllare = json.loads(file.read_text(encoding="utf-8")) if file.exists() else {}
    # Chi ha controllato un documento cancella il suo PDF: esce dall'elenco e, se la pratica è aperta, si riscarica.
    da_controllare = {gn: motivo for gn, motivo in da_controllare.items() if (dove / f"{gn}-{documento}.pdf").exists()}
    _salva_da_controllare(dove, da_controllare)
    with Scheda() as scheda:
        entra(scheda)
        elenco = cerca(scheda, dal, al, corsia, ufficio)
        oggi, restano = da_aprire(elenco, dove, massimo, corsia)
        for voce in oggi:
            gn = f"{voce['numeroGN']}-{voce['annoGN']}"
            file = dove / f"dettaglio-{gn}.json"
            prima = json.loads(file.read_text(encoding="utf-8")) if file.exists() else None
            dettaglio = chiama(scheda, f"domanda/{voce['id']}")
            prendi_documento(scheda, dettaglio, dove, documento, pagine, da_controllare)
            file.write_text(json.dumps(dettaglio, ensure_ascii=False, indent=1), encoding="utf-8")  # per ultimo
            if prima is None:
                nuove.append(gn)
            elif prima["statoDomanda"] != dettaglio["statoDomanda"]:
                aggiornate.append(f"{gn}: {prima['statoDomanda']} → {dettaglio['statoDomanda']}")
            time.sleep(PAUSA_FRA_PRATICHE_SECONDI)
    return {"cartella": str(dove), "pratiche_nel_periodo": len(elenco), "aperte_oggi": len(oggi),
            "restano_da_aprire": restano, "nuove": nuove, "stati_cambiati": aggiornate, "titoli_da_leggere": titoli_da_leggere(dove, documento),
            "documenti_da_controllare": da_controllare,
            "file_titoli": str(dove / FILE_TITOLI)}


def titoli_letti(dove: Path) -> dict:
    file = dove / FILE_TITOLI
    return json.loads(file.read_text(encoding="utf-8")) if file.exists() else {}


def titoli_da_leggere(dove: Path, documento: str = "Titolo") -> list[str]:
    """I GN con le pagine del documento pronte e non ancora in titoli-letti.json (anche da una corsa interrotta)."""
    letti = titoli_letti(dove)
    pronti = {p.name.split(f"-{documento}-")[0] for p in dove.glob(f"*-{documento}-p*.png")}
    return sorted((gn for gn in pronti if gn.replace("-", "/") not in letti), key=lambda g: int(g.split("-")[0]))


def main(argv: list[str]) -> None:
    oggi = date.today()
    configurato = ufficio_configurato()
    p = argparse.ArgumentParser(prog=f"{agenzia.PYTHON} -m motore.portali.giornale")
    sotto = p.add_subparsers(dest="comando", required=True)
    r = sotto.add_parser("raccogli")
    r.add_argument("--corsia", default="pignoramenti", choices=sorted(CORSIE))
    r.add_argument("--ufficio", default=configurato, required=configurato is None, choices=list(UFFICI))
    r.add_argument("--dal", default=f"01/01/{oggi.year}")
    r.add_argument("--al", default=f"{oggi:%d/%m/%Y}")
    r.add_argument("--massimo", type=int, help="pratiche da aprire al più in questa corsa (predefinito: tutte)")
    c = sotto.add_parser("conta")
    c.add_argument("--corsia", default="pignoramenti", choices=sorted(CORSIE))
    c.add_argument("--dal", default=f"01/01/{oggi.year}")
    c.add_argument("--al", default=f"{oggi:%d/%m/%Y}")
    f = sotto.add_parser("foglio")
    f.add_argument("--corsia", default="pignoramenti", choices=["pignoramenti"])
    f.add_argument("--ufficio", default=configurato, required=configurato is None, choices=list(UFFICI))
    f.add_argument("--modello", help="il foglio precedente; predefinito: l'ultimo scritto, o un modello vuoto")
    f.add_argument("--uscita")
    a = p.parse_args(argv)
    if a.comando == "raccogli":
        print(json.dumps(raccogli(a.dal, a.al, a.corsia, a.ufficio, a.massimo), ensure_ascii=False, indent=1))
    elif a.comando == "conta":
        print(json.dumps(conta(a.dal, a.al, a.corsia), ensure_ascii=False, indent=1))
    else:
        from .foglio_pignoramenti import modello_predefinito, scrivi
        dove = cartella_corsia(a.corsia, a.ufficio)
        dove.mkdir(parents=True, exist_ok=True)
        citta = nome_breve(a.ufficio)
        uscita = Path(a.uscita) if a.uscita else dove / f"Pignoramenti_{citta}_{oggi.year}_{oggi:%Y-%m-%d}.xlsx"
        modello = Path(a.modello) if a.modello else modello_predefinito(dove, uscita)
        print(json.dumps(scrivi(modello, dove, uscita, oggi, a.ufficio), ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main(sys.argv[1:])
