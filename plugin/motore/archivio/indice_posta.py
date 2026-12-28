"""I messaggi di una copia dentro l'indice: una voce per messaggio e una per allegato, così un allegato ha il suo stato, passa
dai lettori e dall'OCR come un documento, e si trova con il nome, il testo o l'oggetto della mail che lo porta.
"""
import datetime as dt
import hashlib
import json
import sqlite3
from collections.abc import Callable
from pathlib import Path

from . import indice, lettura, messaggi, posta

LETTURE = 3  # giri per un messaggio che non si finisce di leggere: la prima volta può essere colpa del momento


def contesto(origine: str, dettagli: dict) -> str:
    """Le parole di contorno con cui si trova la voce."""
    righe = [origine, dettagli.get("oggetto", ""), dettagli["mittente"], dettagli.get("destinatari", ""),
             " / ".join(dettagli["cartelle"]), ", ".join(dettagli.get("allegati", []))]
    return "\n".join(r for r in righe if r)


def _data(scritta: str, arrivo: str) -> str:
    """La data scritta nel messaggio, se è credibile; altrimenti quella di arrivo."""
    try:
        arrivato = messaggi.locale(dt.datetime.fromisoformat(arrivo).replace(tzinfo=dt.timezone.utc))
        domani = (dt.datetime.fromisoformat(arrivato) + dt.timedelta(days=1)).isoformat(timespec="minutes")
    except (ValueError, OverflowError, OSError):
        return scritta
    return scritta if "1980" < scritta <= domani else arrivato


class IndicePosta:
    def __init__(self, c: sqlite3.Connection, tipo: Callable[[str, int], str], archivio: Path,
                 apri: Callable[[bytes], messaggi.Messaggio]):
        self.c, self.tipo, self.archivio, self.apri = c, tipo, archivio, apri  # tipo: lo stato di partenza di un allegato
        self.non_aperti: set[str] = set()
        self.letti: set[str] = set()  # in questo giro

    def _escluso(self, copia: posta.Copia, riga: sqlite3.Row) -> bool:
        return messaggi.escluso(riga["mittenti"].split(), copia.casella.mittenti_esclusi)

    def aggiungi(self, copia: posta.Copia, impronte: list[str]) -> None:
        """I messaggi appena copiati."""
        for impronta, (riga, cartelle) in copia.presenti(impronte).items():
            if not self._escluso(copia, riga):
                self._metti(copia, riga, cartelle)
        self.c.commit()

    def allinea(self, copia: posta.Copia, completo: bool, rileggi: bool = False) -> int:
        """L'indice uguale alla copia: messaggi nuovi, cartelle cambiate, mittenti esclusi o riammessi. Un messaggio cancellato
        dal server esce quando esce dalla copia. Torna quanti sono usciti."""
        presenti, attesa = copia.presenti(), copia.in_attesa()
        righe = {**attesa, **{k: riga for k, (riga, _) in presenti.items()}}
        esclusi = {k for k, riga in righe.items() if self._escluso(copia, riga)}
        voci: dict[str, list[int]] = {}
        dettagli: dict[str, dict] = {}
        immagini: dict[str, set[str]] = {}
        for r in self.c.execute("select id, rif, sha, dettagli from voce where fonte='posta' and origine=?", (copia.casella.indirizzo,)):
            impronta, _, allegato = r["rif"].partition("/")
            voci.setdefault(impronta, []).append(r["id"])
            if allegato:
                immagini.setdefault(impronta, set()).add(r["sha"])
            else:
                dettagli[impronta] = json.loads(r["dettagli"])
        via = [k for k in voci if k in esclusi or completo and k not in righe]
        indice.togli(self.c, [v for k in via for v in voci[k]])
        self.c.commit()
        uscite = set().union(*(immagini.get(k, ()) for k in via))
        for n, (impronta, (riga, cartelle)) in enumerate(presenti.items()):
            if impronta in esclusi:
                continue
            if rileggi or impronta not in dettagli or uscite & set(dettagli[impronta].get("altrove", ())) \
                    or impronta not in self.letti and 0 < dettagli[impronta].get("interrotta", 0) < LETTURE:
                self._metti(copia, riga, cartelle, rileggi)
            elif tuple(dettagli[impronta]["cartelle"]) != cartelle:
                self._cambia_cartelle(copia.casella.indirizzo, voci[impronta], cartelle)
            if n % 200 == 0:
                self.c.commit()
        self.c.commit()
        return len(via)

    def _cambia_cartelle(self, indirizzo: str, voci: list[int], cartelle: tuple[str, ...]) -> None:
        for voce in voci:
            r = self.c.execute("select v.titolo, v.dettagli, t.corpo from voce v join testo t on t.rowid=v.id where v.id=?", (voce,)).fetchone()
            nuovi = {**json.loads(r["dettagli"]), "cartelle": list(cartelle)}
            self.c.execute("update voce set dettagli=? where id=?", (json.dumps(nuovi, ensure_ascii=False), voce))
            indice.metti_testo(self.c, voce, r["titolo"], contesto(indirizzo, nuovi), r["corpo"])

    def _metti(self, copia: posta.Copia, riga: sqlite3.Row, cartelle: tuple[str, ...], rileggi: bool = False) -> None:
        impronta, indirizzo = riga["impronta"], copia.casella.indirizzo
        try:
            contenuto = copia.contenuto(impronta)
        except (OSError, MemoryError):
            self.non_aperti.add(impronta)  # il prossimo giro ci riprova, e se il file è sparito lo riscarica
            return
        self.non_aperti.discard(impronta)
        m = self.apri(contenuto)
        self.letti.add(impronta)
        data = _data(m.data, riga["arrivo"])
        comuni = {"mittente": m.da, "cartelle": list(cartelle), "file": copia.file(impronta).relative_to(self.archivio).as_posix()}
        if riga["stato"] == posta.TROPPO_GRANDE:
            stato, motivo = "troppo_grande", ""
        elif riga["stato"] == posta.NON_CONSEGNATO:
            stato, motivo = "errore", "il server non lo consegna"
        elif m.manca:
            stato, motivo = "errore" if m.manca == messaggi.ROVINATO else "letto_in_parte", m.manca
        else:
            stato, motivo = "letto" if any(x.isalnum() for x in m.testo) else "senza_testo", ""
        dettagli = {**comuni, "destinatari": m.a, "allegati": [a.nome for a in m.allegati]}
        if m.manca == lettura.NON_FINISCE:
            prima = self.c.execute("select dettagli from voce where fonte='posta' and origine=? and rif=?", (indirizzo, impronta)).fetchone()
            dettagli["interrotta"] = (json.loads(prima["dettagli"]).get("interrotta", 0) if prima else 0) + 1
        # Il logo della firma sta in ogni messaggio: si legge e si trova una volta sola. Gli altri ne tengono l'impronta, così se
        # quel messaggio esce l'immagine passa a uno di loro.
        in_linea = {n: hashlib.sha256(a.contenuto).hexdigest() for n, a in enumerate(m.allegati, 1) if a.in_linea}
        altrove = {n: sha for n, sha in in_linea.items() if self._altrove(indirizzo, impronta, n, sha)}
        if altrove:
            dettagli["altrove"] = sorted(set(altrove.values()))
        voce = self._voce(indirizzo, impronta, m.oggetto, data, riga["dichiarati"] or len(contenuto), stato, motivo, dettagli, True)
        indice.metti_testo(self.c, voce, m.oggetto, contesto(indirizzo, dettagli), m.testo)

        tenuti = [impronta]
        for n, a in enumerate(m.allegati, 1):
            rif = f"{impronta}/{n}/{a.nome}"
            sha = in_linea.get(n)
            if n in altrove:
                continue
            tenuti.append(rif)
            quelli = {**comuni, "oggetto": m.oggetto, "allegato_di": f"posta:{voce}"}
            nuova = self.c.execute("select 1 from voce where fonte='posta' and origine=? and rif=?", (indirizzo, rif)).fetchone() is None
            sua = self._voce(indirizzo, rif, a.nome, data, len(a.contenuto), self.tipo(a.nome, len(a.contenuto)), "", quelli,
                             nuova or rileggi)
            if sha:
                self.c.execute("update voce set sha=? where id=?", (sha, sua))
            if nuova:
                indice.metti_testo(self.c, sua, a.nome, contesto(indirizzo, quelli), "")
        vecchie = [r["id"] for r in self.c.execute("select id, rif from voce where fonte='posta' and origine=? and (rif=? or rif like ?)",
                                                   (indirizzo, impronta, impronta + "/%")) if r["rif"] not in tenuti]
        indice.togli(self.c, vecchie)

    def _altrove(self, indirizzo: str, impronta: str, numero: int, sha: str) -> bool:
        return self.c.execute("select 1 from voce where fonte='posta' and origine=? and sha=? and rif not like ? limit 1",
                              (indirizzo, sha, f"{impronta}/{numero}/%")).fetchone() is not None

    def _voce(self, indirizzo, rif, titolo, data, byte, stato, motivo, dettagli, anche_stato: bool) -> int:
        stato_nuovo = ", stato=excluded.stato, motivo=excluded.motivo, completo='', tentativi=0" if anche_stato else ""
        self.c.execute(
            "insert into voce(fonte, origine, rif, titolo, inizio, fine, byte, stato, motivo, dettagli) values('posta',?,?,?,?,?,?,?,?,?) "
            "on conflict(fonte, origine, rif) do update set titolo=excluded.titolo, inizio=excluded.inizio, fine=excluded.fine, "
            f"byte=excluded.byte, dettagli=excluded.dettagli, presente=1{stato_nuovo}",
            (indirizzo, rif, titolo, data, data, byte, stato, motivo, json.dumps(dettagli, ensure_ascii=False)))
        return self.c.execute("select id from voce where fonte='posta' and origine=? and rif=?", (indirizzo, rif)).fetchone()[0]
