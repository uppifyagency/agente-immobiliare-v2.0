#!/usr/bin/env python3
"""Cerca dati personali e segreti prima che escano dal computer: nei file, nei messaggi di commit e nel testo della PR.

Trova codici fiscali, partite IVA, IBAN, email, telefoni, IP pubblici, chiavi e token, percorsi con il nome
dell'utente, nomi vietati e nomi di persona o di agenzia nei campi che li contengono (first_name, soggetto-nome…).
Legge anche il JSON annidato negli HAR, i contenuti in base64, le entità HTML, gli ZIP e i file di Office.
Le risposte dei portali (tests/fixtures) devono essere quelle scritte da genera_registrazioni.py, in ogni commit, e i
valori scritti nei generatori stanno in una lista chiusa: vedi registrazioni.py. I commit devono avere un indirizzo noreply, perché autore e committer diventano pubblici.
Un errore dice file, riga e tipo di dato. Il valore non si stampa mai: il registro della CI è pubblico.

Uso:
  controlla_dati.py                      tutti i file del repository, anche quelli non ancora aggiunti
  controlla_dati.py FILE...              solo questi file
  controlla_dati.py --commit INTERVALLO  ogni versione dei file, nomi e messaggi dei commit (es. origin/main..HEAD)
  controlla_dati.py --testo FILE         un testo, per esempio quello della PR (- legge lo standard input)
  controlla_dati.py --pr                 titolo, testo e ramo della PR, dall'evento di GitHub Actions
  controlla_dati.py --push REMOTO        quello che chiama l'hook pre-push
  controlla_dati.py --impronta           legge un valore dallo standard input e ne stampa l'impronta
Aggiungi --conteggi per avere solo il numero di dati per tipo. Esce 1 se trova qualcosa.
"""
from __future__ import annotations

import argparse
import base64
import binascii
import collections
import hashlib
import html
import io
import ipaddress
import json
import os
import pathlib
import re
import subprocess
import sys
import tarfile
import tempfile
import zipfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import registrazioni  # noqa: E402

RADICE = pathlib.Path(__file__).resolve().parent.parent
REGISTRATE = "tests/fixtures/"
GENERATE = (REGISTRATE, "tests/clienti/", "tests/test_dettaglio.py", "strumenti/sintetiche/", "strumenti/genera_registrazioni.py",
            "strumenti/registrazioni.py", "strumenti/valori_ammessi.json")  # se cambia uno di questi, si rigenera e si confronta
PROVE = ("tests/test_controlla_dati.py", "tests/test_registrazioni.py")  # sono piene di valori inventati ma fuori lista
CODICE = (".py", ".md", ".json", ".toml", ".yml", ".html", ".svg", ".js", ".txt", ".ps1", ".sh", ".cmd")
# Impronte sha256 troncate dei valori che non sono dati personali, ognuna con il suo motivo.
REGOLE = json.loads((pathlib.Path(__file__).resolve().parent / "dati_ammessi.json").read_text(encoding="utf-8"))
AMMESSI = {a["impronta"] for a in REGOLE["ammessi"]}
PROFONDITA = 4                      # archivi e base64 uno dentro l'altro
LIMITE_ARCHIVIO = 200 * 1024 * 1024  # byte estratti da un archivio


def impronta(valore: str) -> str:
    return hashlib.sha256(re.sub(r"\s+", " ", valore.strip().lower()).encode()).hexdigest()[:16]


def ammesso(valore: str) -> bool:
    return impronta(valore) in AMMESSI


# --- Testo in chiaro -------------------------------------------------------------------------------------------------

def _unicode(m: re.Match) -> str:
    c = int(m[1], 16)
    return " " if c < 32 or 0xD800 <= c < 0xE000 else chr(c)


def in_chiaro(testo: str) -> str:
    """Toglie gli escape a qualunque livello. Le righe restano al loro posto, così il numero di riga è giusto."""
    testo = re.sub(r"\\+u([0-9a-fA-F]{4})", _unicode, testo)
    testo = re.sub(r"%([2-7][0-9a-fA-F])", lambda m: chr(int(m[1], 16)), testo)
    for _ in range(3):
        if "&" not in testo:
            break
        testo = re.sub(r"&(?:#\d{1,6}|#x[0-9a-fA-F]{1,6}|[a-zA-Z]{2,8});",
                       lambda m: " " if (c := html.unescape(m[0])) in "\r\n\xa0" else c, testo)
    testo = re.sub(r"\\+([\"'/&])", r"\1", testo)
    return testo.replace("\xa0", " ")


def _senza_a_capo_scritti(testo: str) -> str:
    """`\\nanna@…` dentro un JSON: la n è di un a capo, non del dato. Non vale per i percorsi (`C:\\nome`)."""
    return re.sub(r"\\+[nrt](?![a-z]*\\)", " ", testo)


# --- Forme dei dati --------------------------------------------------------------------------------------------------

CODICE_FISCALE = re.compile(r"(?i)(?<![0-9A-Z])[A-Z]{6}[\dLMNP-V]{2}[A-EHLMPRST][\dLMNP-V]{2}[A-Z][\dLMNP-V]{3}[A-Z](?![0-9A-Z])")
CONTESTO_IVA = re.compile(r"(?i)(?:p(?:artita|\.)?[\s_.-]*iva|(?<![a-z])vat|fiscal|(?<![a-z])c\.?\s?f\.?(?![a-z]))[^\n]{0,60}$")
UNDICI = re.compile(r"(?i)(?<![0-9A-Z.])(IT)?(\d{11})(?![0-9A-Z])")
IBAN = re.compile(r"(?i)(?<![0-9A-Z])IT\d{2}\s?[A-Z]\s?(?:\d\s?){10}(?:[0-9A-Z]\s?){11}[0-9A-Z](?![0-9A-Z])")
EMAIL = re.compile(r"(?<![\w.+-])[\w.+-]{1,64}@(?:[A-Za-z0-9-]{1,63}\.)+[A-Za-z]{2,24}(?![\w-])")
EMAIL_AMMESSE = re.compile(r"(?i)@(?:[\w-]+\.)*(?:example\.(?:com|org|net|it)|invalid|test|localhost)$|^noreply@(?:anthropic|github)\.com$"
                           r"|@users\.noreply\.github\.com$|^git@github\.com$|\.(?:png|jpe?g|gif|svg|webp|css|js|mjs|avif)$")
CELLULARE = re.compile(r"(?<![\w.,\-])(?P<pre>(?:\+|00)39[\s./-]?)?\(?3\d{2}\)?(?P<s1>[\s./-]{0,3})\d{2,3}(?P<s2>[\s.-]?)\d{2,3}(?P<s3>[\s.-]?)\d{2,3}(?![\w]|[.,]\d)")
FISSO = re.compile(r"(?<![\w.,+-])(?P<pre>(?:\+|00)39[\s./-]?)?\(?0[1-9]\d{0,2}\)?[\s./-]{0,3}\d{2,4}[\s.-]?\d{2,4}[\s.-]?\d{0,4}(?![\w]|[.,]\d)")
CONTESTO_TELEFONO = re.compile(r"(?i)(?:tel(?:efono|ephone)?|phone|cell(?:ulare)?|mobile|whatsapp|wa\.me|fax|chiam\w+|contatt\w+)[^\n\d]{0,25}$")
# Un numero nudo di 9 o 10 cifre che comincia per 3 può essere l'id di un annuncio, di una pubblicità o di una misura.
CONTESTO_ID = re.compile(r"(?i)(?:[\w-]*(?:id|ids|slot|code|codice|key|hash|time|timestamp|date|version|ref|rif|sku|adunit|number|count|token|build|price|prezzo)"
                         r"[\"']?\s*[:=]\s*[\[\"'{]*|[/=_#&?-]|\b(?:id|rif\.?|annuncio|asta|lotto|cod\.?)\s*[:#]?\s*)$")
IP = re.compile(r"(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?![\w]|\.\d)")
CONTESTO_VERSIONE = re.compile(r"(?i)(?:[a-z]/|\bv(?:er(?:sion[ei]?)?)?[\s\"':=.]{0,4}|version[\"']?\s*[:=]\s*[\"']?)$")
IP_AMMESSI = {"1.1.1.1", "1.0.0.1", "8.8.8.8", "8.8.4.4", "9.9.9.9"}  # DNS pubblici
CHIAVI = re.compile(
    r"-----BEGIN (?:[A-Z]+ )*PRIVATE KEY-----"
    r"|(?<![\w-])(?:sk-(?:ant|proj|live|or)-[\w-]{16,}|sk-[A-Za-z0-9]{32,}|sk_live_\w{16,}|gh[pousr]_[A-Za-z0-9]{30,}|github_pat_\w{30,}"
    r"|pit-[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}|A(?:KIA|SIA)[A-Z0-9]{16}|AIza[\w-]{35}|xox[abprs]-[\w-]{10,}"
    r"|\d{8,10}:[A-Za-z0-9_-]{35}|glpat-[\w-]{20,}|hf_[A-Za-z0-9]{30,})(?![\w])"
    r"|(?<![\w-])eyJ[\w-]{10,}\.eyJ[\w-]{10,}\.[\w-]{20,}"
    r"|(?i:\bbearer)\s+(?=[\w.-]*\d)[A-Za-z0-9._-]{30,}"
    r"|(?i:(?:password|passwd|client_secret|api[_-]?key|secret[_-]?key))[\"']?\s*[:=]\s*[\"'](?=[^\"'\s]*\d)(?=[^\"'\s]*[A-Za-z])[^\"'\s${}<>]{12,}[\"']")
NOME_SEGRETO = (r"(?:[\w-]*(?:password|passwd|passphrase|passcode|passw|psw|pwd|secret|credential[a-z]*|credenzial[a-z]*"
                r"|(?:api|private|access|secret)[_-]?key|token)|(?!compass|bypass|trespass)[\w-]*pass)"
                r"(?:[_-]?(?:ftp|smtp|db|api|value|key|hash|old|new|confirm(?:ation)?|repeat|import|export|user|admin|prod|\d{1,3})){0,3}")
_S = r"\s{0,20}"  # un limite: con \s* una riga piena di spazi ferma il controllo per minuti
_V = r"(?:\"([^\"\n]{4,2000})\"|'([^'\n]{4,2000})')"
CAMPO_SEGRETO = re.compile(
    rf"(?i)[\"']{NOME_SEGRETO}[\"']{_S}:{_S}(?:\[{_S})?(?:{_V}|(\d{{4,}}))"  # un campo, anche annidato
    rf"|[\"']name[\"']{_S}:{_S}[\"']{NOME_SEGRETO}[\"']{_S},{_S}[\"']value[\"']{_S}:{_S}{_V}"  # un modulo in un HAR
    rf"|[\"']value[\"']{_S}:{_S}{_V}{_S},{_S}[\"']name[\"']{_S}:{_S}[\"']{NOME_SEGRETO}[\"']"
    rf"|[\"']name[\"']{_S}:{_S}[\"'](?:set-)?cookie[\"']{_S},{_S}[\"']value[\"']{_S}:{_S}{_V}"  # un'intestazione in un HAR
    rf"|<(?:input|meta)\b(?=[^<>]{{0,2000}}?\b(?:name|id|property)=[\"']?(?:[\w.\[\]-]{{1,80}}[\[.])?{NOME_SEGRETO}\]?[\"'\s])(?=[^<>]{{0,2000}}?\b(?:value|content)=[\"']([^\"'<>\n]{{4,2000}})[\"'])"
    rf"|<input\b(?=[^<>]{{0,2000}}?\btype=[\"']?password\b)(?=[^<>]{{0,2000}}?\bvalue=[\"']([^\"'<>\n]{{4,2000}})[\"'])"
    rf"|(?<![\w-]){NOME_SEGRETO}(?:[\"']\])?{_S}(?::{_S}[\w.\[\] |]{{1,30}}?{_S})?={_S}[frb]{{0,2}}(?:{_V}|`([^`\n]{{4,2000}})`)"  # un'assegnazione
    rf"|(?<![\w\"'-]){NOME_SEGRETO}:{_S}{_V}"  # YAML e JavaScript
    rf"|^[ \t]{{0,20}}(?:export |set )?{NOME_SEGRETO}=([^\s\"'$<(,)]{{4,2000}})[ \t]{{0,20}}(?:#[^\n]*)?\r?$"  # un file di ambiente
    rf"|(?:[?&;]{_S}|(?<=[\"'])|(?:\[|%5B|(?<=\w)\.)(?={NOME_SEGRETO}(?:\]|%5D|=)))"  # un indirizzo, un cookie o il corpo di un modulo
    rf"{NOME_SEGRETO}(?:\]|%5D)?=([^\s&;\"'<>(){{}}$]{{4,2000}})"
    rf"|\bform-data;{_S}name=[\"'](?:[\w.\[\]-]{{1,80}}[\[.])?{NOME_SEGRETO}\]?[\"'](?:\s|\\+[rn]){{2,20}}([^\r\n\\]{{4,2000}}?)(?=(?:\s|\\+[rn]){{0,20}}(?:--|\n|$))"  # un modulo in più parti
    r"|\b(?:set-)?cookie[\"']?\s{0,20}:\s{0,20}[\"']?[^\s\"'=;,<>]{1,200}=([^\s\"';,<>(){}]{4,2000})"
    rf"|<{NOME_SEGRETO}>([^<\n]{{4,2000}})</"
    rf"|\bauthorization[\"']?{_S}(?:[:=]|,{_S}[\"']value[\"']{_S}:){_S}[\"']?(?:basic|bearer)\s([\w+/=.~-]{{4,}})"
    r"|\b[a-z][a-z0-9+]{1,9}://[^\s/:@\"'<>]{0,200}:([^\s/@\"'<>]{4,200})@", re.M)  # utente e password in un indirizzo
E_SEGRETO = re.compile(rf"(?i){NOME_SEGRETO}")
SEGNAPOSTO = re.compile(r"(?i)(?<![^\W\d_])(?:fint[aoei]|esempio|prova|example|fake)(?![^\W\d_])|x{6,}|0{8}")
CHIAVE_FINTA = re.compile(r"(?i)fint[ao]|esempio|prova|example|fake|x{6,}|0{8}")
PERCORSO = re.compile(r"(?:(?<![\w.])/Users/|(?<![\w.])/home/|(?i:[A-Z]:[\\/]+Users[\\/]+)|-Users-(?=(?P<t>[^\\/\s\"'-]+)))(?P<u>[^\\/\s\"'`<>:;,)|*?(]+)")
UTENTI_AMMESSI = {"agente", "utente", "user", "nome", "tuonome", "<utente>", "shared", "public", "default", "runner", "runneradmin", "x", "tu", "esempio",
                  "anna", "username", "$user", "%username%", "...", "…"}

# Campi che contengono il nome di una persona o di un'agenzia: il valore passa solo se è chiaramente inventato.
_CAMPI = (r"first_?names?|last_?names?|full_?names?|surname|cognome|nominativo|soggetto[-_](?:nome|cognome)|nome[-_]?(?:completo|cognome|utente)"
          r"|agent_?names?|agency_?names?|cust_agency_name|publisher_?names?|publisher_?slug|shop_?name|owner_?names?|seller_?names?|contact_?(?:name|person)|advertiser_?name"
          r"|legal_?name|ragione_?sociale|intestatari[oa]|debitore|esecutato|custode|curatore|delegat[oa]|giudice|referente|inserzionista")
CAMPO_JSON = re.compile(r"(?i)[\"'](?P<k>" + _CAMPI + r")[\"']\s*[:=]\s*\[?\s*[\"'](?P<v>[^\"'\n]{2,120})[\"']")
CAMPO_ANNIDATO = re.compile(r"(?i)[\"'](?:advertiser|seller|owner|agent|agency|publisher|author|contact|person)[\"']\s*:\s*\{(?:[^{}\"]|\"(?!name\")[^\"]*\"){0,400}?\"name\"\s*:\s*\"(?P<v>[^\"\n]{2,120})\"")
CAMPO_TIPO = re.compile(r"(?i)\"@type\"\s*:\s*\[?\s*\"(?:Person|RealEstateAgent)\"\]?\s*,\s*\"name\"\s*:\s*\"(?P<v>[^\"\n]{2,120})\"")
CAMPO_HTML = re.compile(r"(?i)(?:class=[\"'][^\"'\n]*(?:agent_?-?name|agency_?-?name|soggetto-(?:nome|cognome))[^\"'\n]*[\"'][^<>]*>|"
                        r"<(?:dc:creator|cp:lastModifiedBy)\b[^<>]*>)\s*(?P<v>[^<>\n]{2,120}?)\s*<")
CAMPO_ALT = re.compile(r"(?i)(?:alt|title)=[\"'](?:immagine profilo|foto (?:di|profilo)|logo agenzia)\s+(?P<v>[^\"'\n]{2,120})[\"']")
CAMPO_MODULO = re.compile(r"(?i)<input\b(?=[^<>]*\bname=[\"'](?:" + _CAMPI + r"|nome)[\"'])(?=[^<>]*\bvalue=[\"'](?P<v>[^\"'<>\n]{2,120})[\"'])")
PROFILO = re.compile(r"(?i)(?:linkedin\.com/in/|/agenzie-immobiliari/\d+/|/agenzia-immobiliare/|/agenzie/(?=[\w%.-]+-\d{3,}/)|/vetrina/immobiliare/|(?<![\w.])/pro/|idealista\.it/pro/)"
                     r"(?P<v>[\w%.-]{3,80})")
# Il testo del logo di un inserzionista, e la ragione sociale scritta nell'indirizzo della sua pagina.
CAMPO_LOGO = re.compile(r"(?i)<img\b(?=[^<>]*\bclass=[\"'][^\"'<>]*Logo_image)(?=[^<>]*\balt=[\"'](?P<v>[^\"'<>\n]{2,120})[\"'])")
CAMPO_SLUG = re.compile(r"(?i)[\"']slug[\"']\s*:\s*[\"'](?P<v>[\w-]+-(?:snc|srls?|sas|spa)(?:-[\w-]*)?)[\"']")
CATASTO = re.compile(r"(?i)datiCatastali-(?:foglio|particella|subparticella|subalterno)[^<>]*>\s*(?!1\s*<)\d+\s*<")
CAMPI = (CAMPO_JSON, CAMPO_ANNIDATO, CAMPO_TIPO, CAMPO_HTML, CAMPO_ALT, CAMPO_MODULO, CAMPO_LOGO, CAMPO_SLUG, PROFILO)
INVENTATO = re.compile(r"(?i)esempio|example|prova|finto|finta|inventat|\btest\b|(?:z[aeiou]){3}|^nome\b|^cognome$|^immobiliare(?:\.it)?$|^x+$|^[\W\d_]+$|[{}<>$]")
NOME_IN_UN_CAMPO = "nome di persona o agenzia in un campo"
NOME = re.compile(r"[^\W\d_]{2}")
_PAYLOAD = re.compile(r"(?is)<script\b[^<>]*__NUXT_DATA__[^<>]*>\s*(\[.*?\])\s*</script>")


def _cellulare(testo: str, m: re.Match) -> bool:
    cifre = re.sub(r"\D", "", m[0][len(m["pre"] or ""):])
    if not 9 <= len(cifre) <= 10 or len(set(cifre)) == 1:
        return False
    if m["pre"]:
        return True
    prima = testo[max(0, m.start() - 60):m.start()]
    if CONTESTO_TELEFONO.search(prima):
        return True
    if m["s1"] or m["s2"] or m["s3"]:
        # «320 240 320 240» in un disegno, «333, 100» in una lista: un numero di telefono è 3 cifre più 6 o 7
        return len(cifre) == 10 and not re.search(r"\d[\s,.-]$", prima) and not re.match(r"[\s,.-]\d", testo[m.end():m.end() + 2])
    return len(cifre) == 10 and not CONTESTO_ID.search(prima) and not re.match(r"[\"']\s*:|[/_-]\w|,\d", testo[m.end():m.end() + 4])


def _fisso(testo: str, m: re.Match) -> bool:
    cifre = re.sub(r"\D", "", m[0][len(m["pre"] or ""):])
    return 8 <= len(cifre) <= 11 and bool(m["pre"] or CONTESTO_TELEFONO.search(testo[max(0, m.start() - 40):m.start()]))


def _ip(testo: str, m: re.Match) -> bool:
    try:
        indirizzo = ipaddress.ip_address(m[0])
    except ValueError:
        return False
    return indirizzo.is_global and m[0] not in IP_AMMESSI and not CONTESTO_VERSIONE.search(testo[max(0, m.start() - 14):m.start()])


def _nomi_locali() -> list[str]:
    """Nomi in chiaro tenuti solo su questo computer, uno per riga, in .git/nomi-vietati.txt."""
    try:
        p = subprocess.run(["git", "rev-parse", "--git-path", "nomi-vietati.txt"], cwd=RADICE, capture_output=True, text=True, encoding="utf-8")
        file = RADICE / p.stdout.strip()
        righe = file.read_text(encoding="utf-8").splitlines() if p.returncode == 0 and file.is_file() else []
    except OSError:
        return []
    return [r.strip() for r in righe if r.strip() and not r.startswith("#")]


def _forma_nomi(nomi: list[str]) -> re.Pattern | None:
    alternative = [r"[\W_]{1,3}".join(map(re.escape, re.findall(r"[^\W_]+", n))) for n in nomi]
    return re.compile(r"(?i)(?<![^\W_])(?:" + "|".join(a for a in alternative if a) + r")(?![^\W_])") if any(alternative) else None


_locali: re.Pattern | None | bool = False


def _credenziale(v: str) -> bool:
    """Il valore di un campo segreto è una credenziale, e non un segnaposto, un'opzione di fetch, codice o una frase."""
    return (len(v) >= 4 and v not in ("include", "same-origin", "omit") and not v.startswith(".length") and v.count(" ") <= 5
            and not SEGNAPOSTO.search(v) and not ammesso(v))


def _dentro_il_json(testo: str):
    """(chiave, valore) di ogni campo segreto e (None, pagina) di ogni pagina di Nuxt, a ogni livello di JSON scritto dentro altro JSON.

    Vede quello che la ricerca nel testo perde: valori con le virgolette, elenchi, pagine salvate dentro un HAR."""
    da_vedere = [testo]
    while da_vedere:
        v = da_vedere.pop()
        if isinstance(v, str):
            if v is not testo and "__NUXT_DATA__" in v:
                yield None, v
            if v.lstrip()[:1] in ("{", "["):
                try:
                    da_vedere.append(json.loads(v))
                except (ValueError, RecursionError):
                    pass
        elif isinstance(v, list):
            da_vedere.extend(v)
        elif isinstance(v, dict):
            coppie = list(v.items())
            if isinstance(v.get("name"), str) and "value" in v:
                coppie.append((v["name"], v["value"]))
            for k, x in coppie:
                if k.lower() == "cookies" and isinstance(x, list):
                    yield from ((k, y["value"]) for y in x if isinstance(y, dict) and isinstance(y.get("value"), str))
                if E_SEGRETO.fullmatch(k):
                    for y in x if isinstance(x, list) else [x]:
                        if isinstance(y, str) or isinstance(y, int) and not isinstance(y, bool) and y > 999:
                            yield k, str(y)
            da_vedere.extend(v.values())


def _payload_nuxt(testo: str):
    """Nuxt scrive gli oggetti come {"campo": posizione} in un elenco unico: il valore sta lontano dal suo campo."""
    campo = re.compile(r"(?i)^(?:" + _CAMPI + r")$")
    for m in _PAYLOAD.finditer(testo):
        try:
            elenco = json.loads(m[1])
        except ValueError:
            continue
        for voce in elenco:
            for k, i in (voce.items() if isinstance(voce, dict) else ()):
                while isinstance(i, int) and 0 <= i < len(elenco) and isinstance(elenco[i], list) and len(elenco[i]) == 2 and elenco[i][0] in ("Ref", "ShallowRef", "Reactive"):
                    i = elenco[i][1] if elenco[i][1] != i else None
                if isinstance(i, int) and 0 <= i < len(elenco) and isinstance(elenco[i], (str, int)) and not isinstance(elenco[i], bool):
                    if E_SEGRETO.fullmatch(k):
                        yield m.start(), str(elenco[i]), True
                    elif campo.match(k) and isinstance(elenco[i], str):
                        yield m.start(), elenco[i], False


def trova(testo: str) -> list[tuple[int, str]]:
    """(riga, tipo) per ogni dato trovato. Non restituisce mai il valore."""
    global _locali
    if _locali is False:
        _locali = _forma_nomi(_nomi_locali())
    chiaro = in_chiaro(testo)
    piano = _senza_a_capo_scritti(chiaro)
    trovati: list[tuple[int, str]] = []

    def segna(t: str, posizione: int, tipo: str) -> None:
        trovati.append((t.count("\n", 0, posizione) + 1, tipo))

    for m in CODICE_FISCALE.finditer(piano):
        if not ammesso(m[0]):
            segna(piano, m.start(), "codice fiscale")
    for m in UNDICI.finditer(piano):
        if len(set(m[2])) > 1 and (m[1] or CONTESTO_IVA.search(piano[max(0, m.start() - 80):m.start()])) \
                and not ammesso(m[2]):
            segna(piano, m.start(), "partita IVA o codice fiscale numerico")
    for m in IBAN.finditer(piano):
        segna(piano, m.start(), "IBAN")
    for m in EMAIL.finditer(piano):
        if not EMAIL_AMMESSE.search(m[0]) and not ammesso(m[0]):
            segna(piano, m.start(), "email")
    for m in CELLULARE.finditer(piano):
        if _cellulare(piano, m) and not ammesso(m[0]):
            segna(piano, m.start(), "cellulare")
    for m in FISSO.finditer(piano):
        if _fisso(piano, m) and not ammesso(m[0]):
            segna(piano, m.start(), "telefono fisso")
    for m in IP.finditer(piano):
        if _ip(piano, m) and not ammesso(m[0]):
            segna(piano, m.start(), "IP pubblico")
    for m in CHIAVI.finditer(piano):
        if not CHIAVE_FINTA.search(m[0]) and not ammesso(m[0]):
            segna(piano, m.start(), "chiave o token")
    for m in CAMPO_SEGRETO.finditer(piano):
        valore = next(filter(None, m.groups()))
        if _credenziale(valore) and not CHIAVI.search(m[0]):
            segna(piano, m.start(), "password o segreto in un campo")
    for m in PERCORSO.finditer(chiaro):
        utente = (m["t"] or m["u"]).lower().rstrip(".")  # C--Users-anna-lavoro: il nome finisce al trattino
        if utente not in UTENTI_AMMESSI and re.match(r"\w", utente) and not ammesso(utente):
            segna(chiaro, m.start(), "percorso con il nome dell'utente")
    for forma in CAMPI:
        for m in forma.finditer(piano):
            if NOME.search(m["v"]) and not INVENTATO.search(m["v"]) and not ammesso(m["v"]):
                segna(piano, m.start(), NOME_IN_UN_CAMPO)
    pagine = [testo] if "__NUXT_DATA__" in testo else []
    for k, v in _dentro_il_json(testo):
        if k is None:
            pagine.append(v)
        elif _credenziale(v) and (1, "password o segreto in un campo") not in trovati:
            segna(testo, max(0, testo.find(k)), "password o segreto in un campo")
    for pagina in pagine:
        for posizione, v, segreto in _payload_nuxt(pagina):
            posizione = posizione if pagina is testo else max(0, testo.find("__NUXT_DATA__"))
            if segreto:
                if _credenziale(v):
                    segna(testo, posizione, "password o segreto in un campo")
            elif NOME.search(v) and not INVENTATO.search(v) and not ammesso(v):
                segna(testo, posizione, NOME_IN_UN_CAMPO)
    for m in CATASTO.finditer(piano):
        segna(piano, m.start(), "dato catastale")
    if _locali:
        for m in _locali.finditer(piano):
            segna(piano, m.start(), "nome vietato")
    return sorted(trovati)


# --- File ------------------------------------------------------------------------------------------------------------

def _testo(dati: bytes) -> str | None:
    if dati[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return dati.decode("utf-16", "replace")
    if b"\0" in dati[:8192]:
        return None
    try:
        return dati.decode("utf-8-sig")
    except UnicodeDecodeError:
        return dati.decode("cp1252", "replace")


def _base64(testo: str):
    """I contenuti in base64: le risposte degli HAR e gli indirizzi data: nelle pagine."""
    for m in re.finditer(r"base64\s*,\s*([A-Za-z0-9+/]{80,}={0,2})", testo):
        yield m[1]
    if re.search(r"\"encoding\\*\"\s*:\s*\\*\"base64", testo):
        try:
            da_vedere = [json.loads(testo)]
        except ValueError:
            return
        while da_vedere:
            v = da_vedere.pop()
            if isinstance(v, dict):
                if v.get("encoding") == "base64" and isinstance(v.get("text"), str):
                    yield v["text"]
                da_vedere.extend(v.values())
            elif isinstance(v, list):
                da_vedere.extend(v)


def _pdf(dati: bytes) -> str | None:
    """Metadati e testo. Niente se c'è dell'altro da guardare: immagini (forse scansioni), commenti, campi, allegati,
    metadati XMP."""
    nomi = re.sub(rb"#([0-9A-Fa-f]{2})", lambda m: bytes.fromhex(m[1].decode()), dati)  # /#49mage è /Image
    if re.search(rb"/Subtype\s*/Image\b|/Metadata\b", nomi):
        return None
    try:
        import pypdfium2  # già tra le dipendenze del plugin
        from pypdfium2 import raw
        documento = pypdfium2.PdfDocument(dati)
        try:
            if documento.count_attachments() or documento.get_formtype():
                return None
            parti = [json.dumps(documento.get_metadata_dict(), ensure_ascii=False), *(s.get_title() for s in documento.get_toc(max_depth=10**6))]
            for pagina in documento:
                if raw.FPDFPage_GetAnnotCount(pagina) or any(pagina.get_objects([raw.FPDF_PAGEOBJ_IMAGE])):
                    return None
                parti.append(pagina.get_textpage().get_text_range())
            return "\n".join(parti)
        finally:
            documento.close()
    except Exception:  # libreria assente o file rovinato: si comporta come un file illeggibile
        return None


def controlla_dati(nome: str, dati: bytes, livello: int = 0) -> list[tuple[str, int, str]]:
    """(file, riga, tipo) per ogni dato in un file. Un file che non si può leggere è un errore: va guardato da una persona."""
    if hashlib.sha256(dati).hexdigest()[:16] in AMMESSI:
        return []
    if nome.startswith("tests/") and "!" not in nome and (_testo(dati) is None or dati[:4] in (b"PK\x03\x04", b"%PDF")):
        return [(nome, 0, "file binario tra i test: immagini, Excel e PDF si creano dentro il test, con valori inventati")]
    if dati[:4] == b"PK\x03\x04":
        if livello >= PROFONDITA:
            return [(nome, 0, "archivio annidato troppe volte")]
        trovati, letti = [], 0
        try:
            with zipfile.ZipFile(io.BytesIO(dati)) as z:
                for voce in z.infolist():
                    letti += voce.file_size
                    if voce.flag_bits & 1 or letti > LIMITE_ARCHIVIO:
                        return trovati + [(nome, 0, "archivio illeggibile (password o troppo grande)")]
                    if not voce.is_dir():
                        trovati += [(nome, 0, t) for _, t in trova(voce.filename)]
                        trovati += controlla_dati(f"{nome}!{voce.filename}", z.read(voce), livello + 1)
        except (zipfile.BadZipFile, NotImplementedError, OSError, RuntimeError):
            return [(nome, 0, "archivio illeggibile")]
        return trovati
    testo = _pdf(dati) if dati[:5] == b"%PDF-" else _testo(dati)
    if testo is None:
        return [(nome, 0, "file che il controllo non sa leggere: guardalo, poi aggiungi la sua impronta a dati_ammessi.json")]
    trovati = [(nome, riga, tipo) for riga, tipo in trova(testo)]
    if nome.startswith(REGISTRATE):  # i nomi li inventa il catalogo: il confronto con il generatore lo garantisce
        trovati = [x for x in trovati if x[2] != NOME_IN_UN_CAMPO]
    elif nome.endswith(CODICE) and nome not in PROVE and not nome.startswith(GENERATE):
        trovati += [(nome, riga, tipo) for riga, tipo in registrazioni.fuori_lista_codice(testo)]
    if livello < PROFONDITA:
        for codice in _base64(testo):
            try:
                dentro = base64.b64decode(codice + "=" * (-len(codice) % 4))
            except (binascii.Error, ValueError):
                continue
            if _testo(dentro) is not None or dentro[:4] == b"PK\x03\x04":  # le icone dentro le pagine non sono testo
                trovati += [(f"{f} (base64)", r, t) for f, r, t in controlla_dati(nome, dentro, livello + 1)]
    return trovati


# --- Git -------------------------------------------------------------------------------------------------------------

def git(*argomenti: str, entrata: bytes | None = None) -> bytes:
    p = subprocess.run(["git", *argomenti], cwd=RADICE, input=entrata, capture_output=True)
    if p.returncode:
        raise SystemExit(f"git {argomenti[0]} non riuscito: {p.stderr.decode('utf-8', 'replace').strip()}")
    return p.stdout


def file_del_repository() -> list[str]:
    elenco = git("ls-files", "-z", "--cached", "--others", "--exclude-standard").decode("utf-8", "replace")
    return sorted({f for f in elenco.split("\0") if f and (RADICE / f).is_file()})


def controlla_risposte(cartella: pathlib.Path, dove: str = "") -> list[tuple[str, int, str]]:
    """Rigenera le risposte dei portali con il generatore che sta in quella cartella e le confronta."""
    if not (cartella / REGISTRATE).exists():
        return []
    if not (cartella / "strumenti" / "genera_registrazioni.py").is_file():
        return [(REGISTRATE + dove, 0, "risposte dei portali senza il loro generatore")]
    p = subprocess.run([sys.executable, "-B", "strumenti/genera_registrazioni.py", "--controlla"], cwd=cartella, capture_output=True,
                       text=True, encoding="utf-8")
    if p.returncode and not p.stdout.strip():
        return [(REGISTRATE + dove, 0, "il generatore delle risposte non parte")]
    righe = [re.fullmatch(r"(.+?)(?::(\d+))?: (.+)", r) for r in p.stdout.splitlines()[:-1]]
    return [(m[1] + dove, int(m[2] or 0), m[3]) for m in righe if m]


def controlla_file(nomi: list[str]) -> list[tuple[str, int, str]]:
    trovati = controlla_risposte(RADICE) if any(n.startswith(GENERATE) for n in nomi) else []
    for nome in nomi:
        trovati += [(nome, 0, f"{t} nel nome del file") for _, t in trova(nome)]
        trovati += controlla_dati(nome, (RADICE / nome).read_bytes())
    return trovati


NOREPLY = re.compile(r"(?i)noreply@[\w.-]+|[^@\s]+@(?:[\w-]+\.)*noreply\.[\w.-]+")


def _risposte_del_commit(c: str) -> list[tuple[str, int, str]]:
    cartelle = {r.split("/")[0] for r in git("ls-tree", "-r", "--name-only", c, "--", "strumenti", "tests").decode("utf-8", "replace").splitlines()}
    if not cartelle:
        return []
    with tempfile.TemporaryDirectory() as t, tarfile.open(fileobj=io.BytesIO(git("-c", "core.autocrlf=false", "archive", c, *sorted(cartelle)))) as a:
        for voce in a.getmembers():
            if voce.isfile():
                destinazione = pathlib.Path(t) / voce.name
                destinazione.parent.mkdir(parents=True, exist_ok=True)
                destinazione.write_bytes(a.extractfile(voce).read())
        return controlla_risposte(pathlib.Path(t), f" (commit {c[:9]})")


def controlla_commit(argomenti: list[str]) -> tuple[int, list[tuple[str, int, str]]]:
    """Ogni commit scelto da `git rev-list argomenti`: messaggio, nomi dei file e ogni versione di ogni file."""
    commit = git("rev-list", *argomenti).decode().split()
    if not commit:
        return 0, []
    trovati = []
    for c in commit:
        for chi, email in zip(("autore", "committer"), git("show", "-s", "--format=%ae%n%ce", c).decode("utf-8", "replace").split("\n")):
            if not NOREPLY.fullmatch(email):
                trovati.append((f"commit {c[:9]}", 0, f"email dell'{chi}" if chi == "autore" else f"email del {chi}"))
        messaggio = git("show", "-s", "--format=%B", c).decode("utf-8", "replace")
        trovati += [(f"messaggio del commit {c[:9]}", r, t) for r, t in trova(messaggio)]
        nomi = git("diff-tree", "--root", "-m", "-r", "-z", "--no-commit-id", "--name-only", c).decode("utf-8", "replace")
        trovati += [(f"nome di un file nel commit {c[:9]}", 0, t) for n in set(nomi.split("\0")) for _, t in trova(n)]
        if any(n.startswith(GENERATE) for n in nomi.split("\0")):
            trovati += _risposte_del_commit(c)
    oggetti = {}
    for riga in git("rev-list", "--objects", *argomenti).decode("utf-8", "replace").splitlines():
        sha, _, percorso = riga.partition(" ")
        if percorso:
            oggetti.setdefault(sha, percorso)
    uscita = io.BytesIO(git("cat-file", "--batch", entrata="".join(f"{s}\n" for s in oggetti).encode()))
    for sha, percorso in oggetti.items():
        _, tipo, lunghezza = uscita.readline().split()
        dati = uscita.read(int(lunghezza))
        uscita.read(1)
        if tipo == b"blob":
            trovati += [(f"{f} (versione {sha[:9]})", r, t) for f, r, t in controlla_dati(percorso, dati)]
    return len(commit), trovati


def controlla_push(remoto: str, righe: list[str]) -> tuple[int, list[tuple[str, int, str]]]:
    """Le righe che git passa a pre-push: <ramo locale> <sha> <ramo remoto> <sha remoto>."""
    totale, trovati = 0, []
    for riga in righe:
        campi = riga.split()
        if len(campi) != 4 or not campi[1].strip("0"):
            continue  # il push cancella un ramo: non pubblica niente
        _, sha, ramo, sha_remoto = campi
        trovati += [("nome del ramo o del tag", 0, t) for _, t in trova(ramo)]
        tag = sha
        while git("cat-file", "-t", tag).strip() == b"tag":  # un tag può puntare a un altro tag: escono tutti
            testa, _, messaggio = git("cat-file", "tag", tag).decode("utf-8", "replace").partition("\n\n")
            trovati += [(f"messaggio del tag {tag[:9]}", r, t) for r, t in trova(messaggio)]
            trovati += [(f"tag {tag[:9]}", 0, "email di chi ha creato il tag")
                        for email in re.findall(r"(?m)^tagger .*<(.*)>", testa) if not NOREPLY.fullmatch(email)]
            tag = re.search(r"(?m)^object (\w+)", testa)[1]
        noti = ["--not", f"--remotes={remoto}"]
        if sha_remoto.strip("0") and subprocess.run(["git", "cat-file", "-e", sha_remoto], cwd=RADICE, capture_output=True).returncode == 0:
            noti.append(sha_remoto)
        n, t = controlla_commit([sha, *noti])
        totale, trovati = totale + n, trovati + t
    return totale, trovati


def testo_pr() -> str:
    evento = json.loads(pathlib.Path(os.environ["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8"))
    pr = evento.get("pull_request") or {}
    return "\n".join([pr.get("title") or "", (pr.get("head") or {}).get("ref") or "", pr.get("body") or ""])


def _senza_dati(dove: str) -> str:
    """Il percorso da stampare: una parte che contiene un dato, come «visura-<codice fiscale>.pdf», non si stampa."""
    parti = [("[nome nascosto]" if trova(p) else p) for p in re.split(r"([/!])", dove)]
    pulito = "".join(parti)
    return "[percorso nascosto]" if trova(pulito) else pulito


def racconta(trovati: list[tuple[str, int, str]], cosa: str, conteggi: bool) -> int:
    if conteggi:
        for tipo, n in sorted(collections.Counter(t for _, _, t in trovati).items()):
            print(f"{n:6}  {tipo}")
    else:
        for (dove, riga, tipo), n in sorted(collections.Counter((_senza_dati(d), r, t) for d, r, t in trovati).items()):
            print(f"{dove}{f':{riga}' if riga else ''}: {tipo}{f' ({n} volte)' if n > 1 else ''}")
    print(f"{cosa}: " + (f"{len(trovati)} dati da togliere" if trovati else "nessun dato personale trovato"))
    return 1 if trovati else 0


def main(argomenti: list[str] | None = None) -> int:
    for flusso in (sys.stdout, sys.stderr):
        if hasattr(flusso, "reconfigure"):
            flusso.reconfigure(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser(description="Cerca dati personali e segreti prima di un push.")
    p.add_argument("file", nargs="*")
    p.add_argument("--conteggi", action="store_true")
    modo = p.add_mutually_exclusive_group()
    modo.add_argument("--commit", metavar="INTERVALLO")
    modo.add_argument("--testo", metavar="FILE")
    modo.add_argument("--pr", action="store_true")
    modo.add_argument("--push", metavar="REMOTO")
    modo.add_argument("--impronta", action="store_true")
    a = p.parse_args(argomenti)
    if a.impronta:
        print(impronta(sys.stdin.read()))
        return 0
    if a.commit:
        n, trovati = controlla_commit([a.commit])
        return racconta(trovati, f"{n} commit controllati", a.conteggi)
    if a.push is not None:
        n, trovati = controlla_push(a.push, sys.stdin.read().splitlines())
        esito = racconta(trovati, f"{n} commit nuovi controllati", a.conteggi)
        if esito:
            print("Push fermato. Togli i dati anche dai commit già fatti (git commit --amend o git rebase), poi riprova.")
        return esito
    if a.testo or a.pr:
        testo = testo_pr() if a.pr else (sys.stdin.buffer.read() if a.testo == "-" else pathlib.Path(a.testo).read_bytes()).decode("utf-8", "replace")
        return racconta([("testo", r, t) for r, t in trova(testo)], "Testo controllato", a.conteggi)
    nomi = [pathlib.Path(f).resolve().relative_to(RADICE).as_posix() for f in a.file] or file_del_repository()
    return racconta(controlla_file(nomi), f"{len(nomi)} file controllati", a.conteggi)


if __name__ == "__main__":
    sys.exit(main())
