"""L'archivio da riga di comando, dalla cartella plugin/.

    python -m motore.archivio aggiorna [--minuti 30] [--riprova] [--da-capo]
    python -m motore.archivio cerca "parole" [--fonte documenti|calendari|posta] [--mittente anna] [--dal 2026-01-01] [--al 2026-03-31]
    python -m motore.archivio stato
    python -m motore.archivio pianifica | togli      # l'aggiornamento automatico
    python -m motore.archivio password info@example.com        # la chiede nascosta, la prova e la salva cifrata
    python -m motore.archivio togli-casella info@example.com   # cancella copia, testo e password da questo computer
    python -m motore.archivio allegato posta:12 [--in cartella]
"""
import argparse
import json
import os
import sys
from pathlib import Path

from .. import agenzia
from ..portali import segreti
from . import aggiorna, caselle, controllo, imap, indice, pianifica, trasloco

GIA_IN_CORSO = 5


def _registro(a: agenzia.Agenzia) -> None:
    """Con pythonw su Windows non c'è uscita: si scrive nel registro. Il file riparte da zero quando passa 1 MB."""
    file = aggiorna.cartella_indice(a) / pianifica.REGISTRO
    file.parent.mkdir(parents=True, exist_ok=True)
    if file.exists() and file.stat().st_size > 1_000_000:
        os.truncate(file, 0)
    if sys.stdout is None or sys.stderr is None:
        sys.stdout = sys.stderr = open(file, "a", encoding="utf-8", buffering=1)


def _stampa_giro(stato: dict) -> None:
    print(f"{stato['fine']} {stato['esito']}: " + ", ".join(
        f"{k.replace('_', ' ')} {v}" for k, v in stato.get("fatti", {}).items()))
    for riga in stato["errori"]:
        print(f"  errore: {riga}")
    for riga in stato["avvisi"]:
        print(f"  avviso: {riga}")


def _dove(r: dict) -> str:
    if r["fonte"] == "posta":
        return f"{r['mittente']} | {r['titolo']} | {', '.join(r['cartelle'])} | {r['id']}"
    return r.get("percorso") or f"{r['calendario']}: {r['titolo']}"


def _stampa_ricerca(esito: dict) -> None:
    if "avvertenza" in esito:
        print(esito["avvertenza"])
    for r in esito["risultati"]:
        print(f"- {r['data']} | {_dove(r)}"
              + (f" | {r['contenuto']}" if "contenuto" in r else "") + (f" | {r['avviso']}" if "avviso" in r else ""))
        if r.get("estratto"):
            print(f"    {r['estratto']}")
    print(f"{len(esito['risultati'])} risultati su {esito['trovati']}")


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(prog=f"{agenzia.PYTHON} -m motore.archivio", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    comandi = p.add_subparsers(dest="comando", required=True)
    c = comandi.add_parser("aggiorna")
    c.add_argument("--minuti", type=float, default=0, help="si ferma dopo tanti minuti; il prossimo giro riprende")
    c.add_argument("--da-capo", action="store_true", help="cancella l'indice e lo rifà")
    c.add_argument("--riprova", action="store_true", help="rilegge anche i file rovinati o letti in parte")
    c.add_argument("--automatico", action="store_true", help=argparse.SUPPRESS)
    c.add_argument("--agenzia", help=argparse.SUPPRESS)
    c = comandi.add_parser("cerca")
    c.add_argument("parole", nargs="?", default="")
    c.add_argument("--fonte", choices=agenzia.FONTI_ARCHIVIO, default="")
    c.add_argument("--dal", default="")
    c.add_argument("--al", default="")
    c.add_argument("--dove", default="", help="una parte del percorso, il nome del calendario o la cartella della posta")
    c.add_argument("--mittente", default="", help="una parte del nome o dell'indirizzo: solo posta")
    c.add_argument("--ordina", choices=("rilevanza", "data"), default="rilevanza")
    c.add_argument("--n", type=int, default=15)
    c = comandi.add_parser("stato")
    c.add_argument("--json", action="store_true")
    c.add_argument("--fonte", choices=("documenti", "posta"), default="documenti", help="di quale mostrare gli elementi non letti")
    c = comandi.add_parser("password")
    c.add_argument("indirizzo")
    c = comandi.add_parser("togli-casella")
    c.add_argument("indirizzo")
    c = comandi.add_parser("allegato")
    c.add_argument("id")
    c.add_argument("--in", dest="cartella", type=Path, default=None, help="di base la cartella delle consegne")
    comandi.add_parser("pianifica")
    comandi.add_parser("togli")
    o = p.parse_args(argv)
    if getattr(o, "agenzia", None):
        os.environ[agenzia.VARIABILE] = o.agenzia
    try:
        a = agenzia.carica()
        cartella = aggiorna.cartella_indice(a)
        if getattr(o, "automatico", False):
            _registro(a)
        if a.archivio and o.comando != "togli":
            trasloco.sposta(a)
        if o.comando == "aggiorna":
            stato = aggiorna.aggiorna(a, o.minuti, o.da_capo, o.riprova)
            _stampa_giro(stato)
            return 1 if stato["esito"] == aggiorna.CON_ERRORI else 0
        if o.comando == "togli":
            pianifica.togli()
            print("Aggiornamento automatico tolto. L'indice resta.")
            return 0
        if o.comando == "togli-casella":
            print("Fatto: " + caselle.togli(a, o.indirizzo))
            return 0
        if a.archivio is None:
            raise agenzia.ErroreConfigurazione(f"in agenzia.toml non c'è [archivio]: rilancia `{agenzia.COMANDO_CONFIGURA}`")
        if o.comando == "pianifica":
            print(pianifica.installa(a))
        elif o.comando == "cerca":
            _stampa_ricerca(indice.cerca(cartella, o.parole, o.fonte, o.dal, o.al, o.dove, o.ordina, o.n, o.mittente))
        elif o.comando == "password":
            print("Fatto: " + caselle.nuova_password(a, o.indirizzo))
        elif o.comando == "allegato":
            print(caselle.salva_allegato(a, o.id, o.cartella))
        elif o.json:
            print(json.dumps(controllo.riassunto(a, fonte=o.fonte), ensure_ascii=False, indent=1))
        else:
            r = controllo.riassunto(a, fonte=o.fonte)
            giro = r["ultimo_aggiornamento"]
            if "avvertenza" in r:
                print(r["avvertenza"])
            print(f"Ultimo aggiornamento: {giro.get('esito', 'mai')} {giro.get('fine') or giro.get('inizio', '')}\n"
                  f"Ultima riuscita: {giro.get('ultima_riuscita') or 'mai'}")
            for riga in giro.get("errori", []):
                print(f"  errore: {riga}")
            for riga in giro.get("avvisi", []):
                print(f"  avviso: {riga}")
            for indirizzo, c in giro.get("caselle", {}).items():
                print(f"casella {indirizzo}: {c['esito']}, {c.get('messaggi', 0)} messaggi, ultima riuscita: {c.get('ultima_riuscita') or 'mai'}"
                      + (f", lasciate fuori: {', '.join(c['lasciate_fuori'])}" if c.get("lasciate_fuori") else ""))
            for fonte, stati in r["voci"].items():
                print(f"{fonte}: {sum(stati.values())}")
            for s in r["segnalati"].values():
                print(f"{s['quanti']} {s['significato']}")
                for e in s["esempi"]:
                    print(f"    {e['percorso']}" + (f" ({e['motivo']})" if e.get("motivo") else ""))
        return 0
    except aggiorna.GiaInCorso as errore:
        print(f"Saltato: {errore}")
        return GIA_IN_CORSO
    except (agenzia.ErroreConfigurazione, indice.ErroreIndice, pianifica.ErrorePianificazione, imap.ErrorePosta,
            segreti.ErroreSegreti, caselle.Annullata) as errore:
        print(f"Fermato: {errore}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
