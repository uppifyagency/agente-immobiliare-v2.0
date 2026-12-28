"""Guardia del bot Telegram: hook PreToolUse della sessione del bot (la cartella del bot, accanto a questo file).

Chi scrive al bot da Telegram comanda il computer, e la modalità auto approva da sola. Qui:
- nega i comandi che cancellano, formattano, spengono, chiudono processi o pubblicano (git push), quelli che leggono il
  token del bot e quelli che lanciano `claude` (dalla cartella del bot partirebbe un secondo poller Telegram);
- nega le modifiche alle impostazioni di Claude, al token, a agenzia.toml e alle regole del bot (la cartella
  `consegne` del bot resta scrivibile: il connettore di Drive carica i file solo dalla cartella di lavoro del bot);
- chiede conferma sul telefono (bottoni del canale) per eliminare: CRM, Gmail, Drive, Calendar, chiamate DELETE e lotti
  di Delera con un DELETE;
- chiede conferma per ogni messaggio a una persona fuori dall'agenzia, con destinatario e testo in vista: lo strumento
  `invia_messaggio` del plugin e i connettori di posta. Se destinatario o testo non si vedrebbero, nega: vale per gli invii
  scritti a mano in un comando, che la guardia non prova a interpretare, per le bozze e per i testi troppo lunghi;
- scrivere file e nel CRM partono da soli.
- lascia cercare nell'archivio dell'agenzia (documenti, calendari e posta) solo nelle fonti di `[archivio] bot`, di
  base nessuna, e nega i comandi e le ricerche che arrivano al file dell'indice o alla copia della posta.
Non è un confine di sicurezza: copre i modi normali in cui Claude scrive i comandi. Che cosa passa è in docs/sicurezza.md.

Percorsi in `guardia.json` accanto a questo file (lo scrive `python -m motore.bot prepara`): `casa`, `bot`,
`protetti` (agenzia.toml, avvio automatico), `archivio` (fonti permesse), `indice` (la cartella degli indici),
`indice_vecchio` (dove stava prima: conta finché il file c'è), `interni` (indirizzi dell'agenzia, o «@dominio», a cui si
scrive senza conferma), `plugin` (la cartella del plugin). Senza il file: la cartella dell'utente, questa cartella, niente archivio e nessun indirizzo interno.
Solo libreria standard: gira con qualunque Python, anche fuori dal plugin.
"""
import fnmatch
import json
import os
import posixpath
import re
import sys
import time
from functools import lru_cache
from pathlib import Path

QUI = Path(__file__).resolve().parent


def _configurazione() -> dict:
    try:
        return json.loads((QUI / "guardia.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


CONF = _configurazione()
CASA_GREZZA = (CONF.get("casa") or str(Path.home())).replace("\\", "/")
WINDOWS = re.match(r"[a-zA-Z]:/", CASA_GREZZA) is not None


def percorso(p: str) -> str:
    """Forma confrontabile: barre in avanti, minuscole (NTFS e APFS non distinguono), /c/ di Git Bash come c:/."""
    p = p.replace("\\", "/").lower()
    if WINDOWS:
        p = re.sub(r"^/([a-z])/", r"\1:/", p)
    return re.sub(r"/+", "/", p).rstrip("/")


CASA = percorso(CASA_GREZZA)
BOT = percorso(CONF.get("bot") or str(QUI))
PROTETTI = [percorso(p) for p in CONF.get("protetti", [])]
ARCHIVIO = set(CONF.get("archivio", []))
PLUGIN = percorso(CONF["plugin"]) if CONF.get("plugin") else None
INTERNI = {i.lower() for i in CONF.get("interni", [])}
# (cartella, livelli tra lei e i file dell'indice)
INDICI = [(percorso(CONF.get("indice") or f"{CASA}/.agente-immobiliare-archivio"), 1)]
if CONF.get("indice_vecchio") and Path(CONF["indice_vecchio"], "indice.sqlite").exists():
    INDICI.append((percorso(CONF["indice_vecchio"]), 0))

VIETATO = ("Vietato dal bot Telegram: niente comandi che cancellano, spengono, chiudono programmi o pubblicano. "
           "Rispondi in chat che questa azione la fa una persona al computer.")
VIETATO_REGOLE = "Vietato dal bot Telegram: non si toccano impostazioni, token o regole del bot."
VIETATO_TOKEN = "Vietato dal bot Telegram: token, chiavi salvate e variabili d'ambiente non si leggono."
VIETATO_CLAUDE = ("Vietato dal bot Telegram: `claude` lanciato da qui accende un secondo bot sullo stesso token e "
                  "spegne questo. Rispondi in chat che va fatto da una persona al computer, fuori da questa cartella.")
VIETATO_ARCHIVIO = ("Vietato dal bot Telegram: questa parte dell'archivio dell'agenzia non è aperta al bot. "
                    "Rispondi in chat che la cerca una persona al computer.")
VIETATO_LARGA = ("Vietato dal bot Telegram: la ricerca passa anche sull'archivio dell'agenzia. Ripetila in una cartella più "
                 "precisa, o solo sui file che cerchi (per esempio *.pdf).")
VIETATO_LUNGO = ("Vietato dal bot Telegram: il comando è troppo lungo da controllare. Dividilo, o scrivi i dati in un file con lo "
                 "strumento Write.")
VIETATO_INVIO = ("Vietato dal bot Telegram: da un comando non parte nessun messaggio, perché sul telefono non si vedrebbe bene a chi va e "
                 "che cosa dice. Non è partito niente. Per scrivere a un contatto di Delera usa lo strumento `invia_messaggio`, una "
                 "persona alla volta. Automazioni, fatture e documenti da firmare li manda una persona da Delera: dillo in chat.")
VIETATO_NON_CAPITO = ("Vietato dal bot Telegram: da qui non si capisce quale chiamata a Delera parte. Scrivi il percorso della chiamata "
                      "per intero, senza variabili. Un lotto: scrivi il file in un comando e lancialo in quello dopo, da solo.")
VIETATO_BOZZA = ("Vietato dal bot Telegram: di una bozza o di un inoltro la richiesta sul telefono mostrerebbe solo un codice. Resta tutto "
                 "com'è. Scrivi una mail nuova con destinatari e testo nella chiamata, oppure avvisa in chat che la bozza va spedita a mano.")
VIETATO_VUOTO = ("Vietato dal bot Telegram: nella chiamata non c'è il testo, e sul telefono nessuno saprebbe che cosa approva. Non è "
                 "partito niente. Ripetila con il testo intero.")
VIETATO_DESTINATARIO = ("Vietato dal bot Telegram: sul telefono non si vedrebbe a chi va. Non è partito niente. Scrivi tutti i "
                        "destinatari nella chiamata, senza «rispondi a tutti». Per un contatto di Delera usa `invia_messaggio`.")
VIETATO_TESTO = ("Vietato dal bot Telegram: il messaggio è troppo lungo per vederlo tutto sul telefono. Non è partito niente. "
                 "Accorcialo, oppure prepara una bozza e di' in chat che la spedisce una persona.")
VIETATO_WHATSAPP = ("Vietato dal bot Telegram: su WhatsApp scrive una persona. Prepara il link con lo strumento `link_whatsapp` e "
                    "mandalo in chat.")
FONTE_ARCHIVIO = "Dal bot si cerca solo in: {}. Ripeti la ricerca con `fonte`."

INIZIO = r"(^|[;&|\n({`]|\bcmd(\.exe)?\s+/c|\bpowershell(\.exe)?\s+(-\w+\s+)*|\bsudo\s+|\bxargs\s+)[^\S\n]*"
CANCELLA = re.compile(
    INIZIO +
    r"(rm|rmdir|rd|del|erase|ri|unlink|shred|srm|trash|remove-item|clear-content|clear-item|clear-recyclebin|format|"
    r"format-volume|diskpart|cipher|stop-computer|restart-computer|shutdown|reboot|halt|taskkill|stop-process|kill|"
    r"killall|pkill|unregister-scheduledtask|remove-itemproperty|remove-appxpackage|uninstall-package)(?![\w-])",
    re.IGNORECASE,
)
CANCELLA_OVUNQUE = re.compile(
    r"[.:]delete\s*\(|\bos\.(remove|unlink|rmdir|removedirs)\b|\bshutil\.rmtree\b|\.unlink\s*\(|\.rmtree\s*\(|"
    r"\breg(\.exe)?\s+delete\b|\bschtasks(\.exe)?\s+/delete\b|\bwinget\s+uninstall\b|\bbrew\s+uninstall\b|"
    r"\bgit\s+(push|reset\s+--hard|clean)\b|\bset-executionpolicy\b|\bvssadmin\b|\bwmic\b.*\bdelete\b|"
    r"\brobocopy\b.*\s/(mir|purge)\b|\bfind\b.*\s-delete\b|\bdiskutil\s+(erase|zero|secureerase|partition|unmount)|"
    r"\blaunchctl\s+(bootout|unload|remove|disable|kill)\b|\bosascript\b.*\b(quit|shut\s*down|restart|delete)\b",
    re.IGNORECASE,
)
TOKEN = re.compile(
    r"telegram_bot_token|telegram-token|delera-pit|(telegram|delera)-autonomo|agente-immobiliare-ponte|\bbot_windows\b|\bleggi_(pit|token)\b|"
    r"\b_dpapi\b|\bprotecteddata\b|crypt(un)?protectdata|\bnome_segreto\b|da_configurazione[\s\S]{0,400}(\.token\b|['\"]token\b|__(dict|getstate)__)|\b(vars|as(dict|tuple)|pickle\.dumps?|getattr)\([\s\S]{0,400}da_configurazione|"
    r"da_configurazione[\s\S]{0,400}\b(vars|as(dict|tuple)|pickle\.dumps?)\(|\b(motore|portali)\b[\s\S]{0,400}\bsegreti\b[\s\S]{0,400}\bleggi\b|"
    r"archivio-ics-|segreto_calendario|segreto_casella|\bsegreti\.leggi\b|"
    r"\bprintenv\b|(^|[;&|\n]\s*)(env|set)\s*($|[;&|>\n])|"
    r"\b(get-childitem|gci|dir|ls)\s+env:|\[environment\]::getenvironmentvariable|"
    r"\bsecurity\s+(find|dump|delete)-|channels[\\/]telegram[\\/]\.env|\bps\s+(-\w*[eE]\w*|[auxwe]*e[auxwe]*)(\s|$)",
    re.IGNORECASE,
)
CARTELLA_SEGRETI = re.compile(r"agente-immobiliare-ponte|(telegram|delera)-autonomo")  # su Windows ci stanno i segreti cifrati
# La password di una casella si chiama posta-<indirizzo>. Un indirizzo che comincia così, da solo, si può cercare.
PASSWORD_POSTA = re.compile(r"\bposta-[\w.+-]+@", re.IGNORECASE)
CASSAFORTE = re.compile(r"security|keyring|password|segreti|agente-immobiliare|\bponte\b|\.bin\b|[$*?%]", re.IGNORECASE)
LANCIA_CLAUDE = re.compile(INIZIO + r"(&\s*)?claude(\.exe|\.cmd)?(?![\w.-])", re.IGNORECASE)
SCRIVE = re.compile(r"set-content|add-content|out-file|>|\bcopy|\bcp\b|\bmove|\bmv\b|new-item|writealltext|\btee\b|"
                    r"\bsed\s+-i|\bchmod\b|\bln\b|\btouch\b", re.IGNORECASE)
# File del bot scritti con un percorso relativo (il cwd della sessione è la cartella del bot).
FILE_DEL_BOT = re.compile(r"(?<![\w.-])(claude\.md|guardia\.(py|json)|avvia\.(sh|ps1)|settings(\.local)?\.json|"
                          r"access\.json|agenzia\.toml)(?![\w.-])", re.IGNORECASE)
ELIMINA_MCP = re.compile(r"(delete|trash|remove)", re.IGNORECASE)
ELIMINA_COMANDO = re.compile(
    r"delera\.py\b.*\bapi\s+delete\b|"
    r"-method\s+['\"]?delete\b|-x\s*['\"]?delete\b|--request[\s=]+['\"]?delete\b|\bmethod\s*=\s*['\"]delete['\"]",
    re.IGNORECASE,
)
# --- messaggi a persone fuori dall'agenzia ---
# Le chiamate di Delera che mandano qualcosa, o che mettono il contatto in un'automazione che lo fa.
CHIAMATE_CHE_INVIANO = (r"conversations/+messages/*(?![\w/${-])|contacts/+[^/\s]+/+(campaigns|workflow)/|"
                        r"invoices/+\S{1,80}/send\b|invoices/+schedule/+[^/\s]+/+schedule\b|invoices/+text2pay\b|proposals/+(document|templates)/+send\b")
INVIA = re.compile(
    CHIAMATE_CHE_INVIANO + r"|\binvia_messaggio\b|messages/send\b|\bsendmail\b|\bsmtplib\b|\bsmtpclient\b|\bsend-mailmessage\b|"
    r"\bnodemailer\b|\boutlook\.application\b.*\.send\b|\bhooks\.zapier\.com\b|\bsend-mgusermail\b|\bsmtps?://|\b(messages|drafts)(\(\))?\.send\(|"
    r"\bgws\b[^\n;|]*\s\+?send\b|\bgraph\.microsoft\.com\S*/(send|reply|replyall|forward)\b|\b(open|start|start-process|explorer)\s[^\n;|&]*(web\.whatsapp\.com|whatsapp://)|"
    r"\bmessaggi\.invia\b|\bmotore(\.messaggi)?\s+import\b[^\n;]*\b(messaggi|invia)\b|\bimport\s+motore\.messaggi\b|"
    r"\bapp(lication)?( id)?[( ]+(mail|messages|microsoft outlook|com\.apple\.(mail|mobilesms|ichat))\b.*\bsend\b", re.IGNORECASE | re.DOTALL)
SPEDISCE = {"mail", "mailx", "mutt", "msmtp", "swaks"}  # programmi: contano solo dove un comando comincia
TOGLIE_AUTOMAZIONE = re.compile(r"\bdelete\s+[\"']?/?contacts/[^/\s]+/(campaigns|workflow)/\S+", re.IGNORECASE)
SCRIPT = re.compile(r"\.(py|pyw|ps1|psm1|mjs|cjs|js|ts|sh|bat|cmd|vbs|applescript|scpt)$", re.IGNORECASE)
GUARDA = {"cat", "less", "head", "tail", "grep", "rg", "ls", "dir", "wc", "diff", "sed", "awk", "test", "cd", "pwd", "sort", "cut", "tr", "uniq", "date", "get-content", "gc",
          "type", "get-childitem", "gci", "select-string", "test-path", "set-location"}
SCRIVE_TESTO = {"echo", "printf", "tee", "cp", "mv", "git", "write-output", "set-content", "add-content", "out-file", "copy-item",
                "move-item"}  # scrivono un testo o un file, ma non lo eseguono
INTERPRETE = re.compile(r"(.*[/\\])?(python[\d.]*|py|node|bun|deno|bash|sh|zsh|pwsh|powershell|perl|ruby|osascript|cscript|wscript|cmd|source|uv|npx|"
                        r"start-process)(\.exe)?", re.IGNORECASE)
# Un valore scritto per intero: X=valore in bash, $x = 'valore' in PowerShell. Un valore calcolato non si conosce.
ASSEGNA = re.compile(r"(?:^|[\s;&])(\w+)=(\"[^\"]*\"|'[^']*'|(?![$(`]\(?)[^\s;&|]+)|"
                     r"\$(\w+)\s?=\s?(\"[^\"]*\"|'[^']*'|[^\s;&|(]+)(?=\s*(?:[;\n|&})]|$))")
A_CAPO = re.compile(r"[\\`]\r?\n")  # un comando spezzato su più righe
PREFISSI = re.compile(r"\w+=.*|sudo|xargs|env|time|timeout|nohup|nice|if|elif|while|until|do|then|else|[!{&]", re.DOTALL)
OPZIONI_DEL_PREFISSO = re.compile(r"-.*|\d+(\.\d+)?[smhd]?|\{\}")  # timeout 30, xargs -n1
TESTO_LUNGO = re.compile(r"<<-?[ \t]*(['\"]?)(\w+)\1([^\n]*)\n(?:.*?\n)?[ \t]*\2(?=\s|$)|@(['\"])[ \t]*\r?\n.*?\n\4@", re.DOTALL)
# Una stringa finisce alla prima virgoletta non protetta: \\" in bash, `" o "" in PowerShell. Chiuderla prima sposterebbe tutto il resto.
STRINGA = {False: r"\"(?:\\.|[^\"\\])*\"|'[^']*'", True: r"\"(?:`.|\"\"|[^\"`])*\"|'(?:''|[^'])*'"}
COMMENTO = {ps: re.compile(rf"({s}{'' if ps else r'|\\.'})|(?<![^\s;&|(])#[^\n]*", re.DOTALL) for ps, s in STRINGA.items()}
PASSO = {ps: re.compile(rf"(?:{s}|\\.|[^;&|\n\"'\\])+", re.DOTALL) for ps, s in STRINGA.items()}
PAROLE = {ps: re.compile(rf"(?:{s}|\\.|[^\s;|&<>()\"'\\])+", re.DOTALL) for ps, s in STRINGA.items()}
INTERA = {ps: re.compile(rf"({s})|\\(.)", re.DOTALL) for ps, s in STRINGA.items()}
VARIABILE = re.compile(r"\$env:(\w+)|\$\{(\w+)\}|\$(\w+)|%(\w+)%", re.IGNORECASE)
VERBI_LETTURA = {"get", "list", "search", "read", "find", "check", "query", "fetch"}
VERBI_INVIO = {"send", "resend", "reply", "forward", "text2pay"}
SCRIVONO = {"create", "post", "schedule", "compose"}  # mandano quando l'oggetto è un messaggio
NON_MESSAGGI = {"template", "label", "labels", "folder", "rule", "filter"}  # create_mail_folder
MESSAGGI = {"message", "messages", "email", "emails", "mail", "sms"}
AUTOMAZIONI = {"workflow", "workflows", "campaign", "campaigns"}
INVITI = {"event", "events", "meeting", "calendar", "appointment", "appointments"}  # avvisano per mail chi è dentro
CONDIVIDE = {"share", "invite", "permission", "permissions", "access"}  # avvisano per mail chi riceve, che va sempre detto
CANALE_TELEGRAM = "plugin_telegram_telegram"  # scrive solo alle persone ammesse. Altri server Telegram scrivono a chiunque
DESTINATARI = re.compile(r"^(to|cc|bcc)$|^(to|cc|bcc)_?(number|address|email|recipients)|recipient|attendee|guest|invit|signer|phone|"
                         r"channel|chat|email_?(address|to|cc|bcc)", re.IGNORECASE)
DESTINATARI_IN_COPIA = re.compile(r"^b?cc", re.IGNORECASE)
NOSTRI = re.compile(r"from|sender|organizer|calendar|account|mailbox|^user", re.IGNORECASE)  # chi scrive, non chi riceve
CORPO = re.compile(r"(?!.*(type|format|file|path|id|to|from)$).*(body|text|html|content|comment|message$|testo$|params$|instructions)", re.IGNORECASE)
TITOLO = re.compile(r"subject|title|summary|description|notes?$|name$|query", re.IGNORECASE)
INDIRIZZO = re.compile(r"[^\s@<>\"(),;:\\\[\]]+@[\w-]+(?:\.[\w-]+)+")
CODICE_DI_CANALE = re.compile(r"(?=.*\d)[A-Z][A-Z0-9]{5,}|-?\d+")  # C01ABCDEF: sul telefono non dice niente a nessuno
TELEFONO = 4000            # un messaggio di Telegram tiene 4096 caratteri: oltre, «See more» non si apre
CAMPO = 3500               # oltre, Claude Code taglia il campo prima di passarlo al canale
DESCRIZIONE_ALTRUI = 2100  # il canale mostra anche la descrizione dello strumento, che qui non si conosce: circa 2048 al massimo
DESCRIZIONE_NOSTRA = 400


def protetto(p: str) -> bool:
    if p.startswith(f"{CASA}/.claude/projects/"):  # memoria e conversazioni del bot
        return False
    return (
        p.startswith(f"{CASA}/.claude/")
        or p.startswith(f"{CASA}/.claude.json")
        or (p == BOT or p.startswith(f"{BOT}/")) and not p.startswith(f"{BOT}/consegne/")
        or p in PROTETTI
    )


def _scrive_in_protetti(comando: str) -> bool:
    if not SCRIVE.search(comando):
        return False
    c = percorso(comando)
    if re.search(r"\.claude/(?!projects/)|\.claude\.json", c) or FILE_DEL_BOT.search(comando):
        return True
    if any(p in c for p in PROTETTI):
        return True
    return re.search(re.escape(BOT) + r"/(?!consegne(?![\w-]))", c) is not None


# --- i messaggi: da un comando non partono, da uno strumento chiedono ---

def _espandi(comando: str, cwd: str):
    """Una funzione che mette al posto delle variabili note il loro valore."""
    valori = {"home": CASA_GREZZA, "userprofile": CASA_GREZZA, "pwd": cwd}
    valori |= {(a or b).lower(): (v or w).strip("'\"") for a, v, b, w in ASSEGNA.findall(comando)}

    def espandi(parola: str) -> str:
        for _ in range(3):  # una variabile può contenerne un'altra
            parola = VARIABILE.sub(lambda m: valori.get(m[m.lastindex].lower()) or os.environ.get(m[m.lastindex]) or m[0], parola)
        parola = re.sub(r"^~(?=[/\\]|$)", lambda _: CASA_GREZZA, parola)
        return re.sub(r"^/([a-zA-Z])/", r"\1:/", parola) if WINDOWS else parola
    return espandi


def _passi(comando: str, cwd: str, powershell: bool) -> list:
    """[(parole, cartella)] dei comandi uno per uno: senza virgolette, con le variabili note al loro valore e senza i testi
    lunghi (heredoc). Una frase tra virgolette resta una parola sola, così quello che racconta non sembra un comando."""
    espandi = _espandi(comando, cwd)
    c = TESTO_LUNGO.sub(lambda m: m.group(3) or "", comando)
    c = SHELL_DENTRO.sub(lambda m: f"; {m.group(1)[1:-1]} ;", c)
    c = re.sub(r"\"\$\(([^\"()]*)\)\"", r" ; \1 ; ", c)

    c = COMMENTO[powershell].sub(lambda m: m[1] or "", c)
    if powershell:  # if (...) { python x.py }: quello che sta nel blocco è un comando a sé
        c = re.sub(r"(?<!\$)[{}]", " ; ", c)

    def intera(parola: str) -> str:  # la barra rovesciata protegge un carattere solo in bash
        def nuda(m):
            if m[1]:
                dentro = m[1][1:-1]
                return dentro if powershell or m[1][0] == "'" else re.sub(r"\\([\"\\$`])", r"\1", dentro)
            return ("\\" if powershell else "") + m[2]
        return espandi(INTERA[powershell].sub(nuda, parola))

    passi, cartella = [], cwd or "."
    for m in PASSO[powershell].finditer(c):
        # Un testo passato al comando dopo. Con & davanti è un programma: & "C:\\Programmi\\python.exe" script.py
        if powershell and m.group().lstrip().startswith(("'", '"')) and c[:m.start()].rstrip()[-1:] != "&":
            continue
        parole = [intera(p) for p in PAROLE[powershell].findall(m.group())]
        prefisso = False
        while parole and (PREFISSI.fullmatch(parole[0]) or prefisso and OPZIONI_DEL_PREFISSO.fullmatch(parole[0])):
            parole.pop(0)
            prefisso = True
        if parole:
            if parole[0].lower() in ("cd", "set-location", "pushd") and len(parole) > 1:
                cartella = os.path.join(cartella, parole[-1])
            passi.append((parole, cartella))
    return passi


def _programma(parole: list) -> str:
    return re.sub(r"\.exe$", "", re.split(r"[/\\]", parole[0])[-1].lower())


def _spedisce(passi: list) -> bool:
    return any(len(parole) > 1 and _programma(parole) in SPEDISCE for parole, _ in passi)


def _contiene_invio(testo: str, cwd: str) -> bool:
    return any(INVIA.search(re.sub(r"\s?\+\s?|[\"'`^]", "", t).replace("\\", "/"))  # 'conversations/' + 'messages'
               for t in (testo, _espandi(testo, cwd)(testo)))                         # P=/conversations; ... $P/messages


def _script_che_invia(parole: list, cartella: str) -> bool:
    """Il comando lancia uno script che contiene un invio? Guarda un livello solo."""
    moduli = [parole[i + 1].replace(".", "/") + ".py" for i, p in enumerate(parole[:-1]) if p == "-m"]
    if "py_compile" in parole:
        return False
    lanciati = [p for i, p in enumerate(parole) if SCRIPT.search(p) and (i == 0 or parole[0].startswith("$") or any(map(INTERPRETE.fullmatch, parole[:i])))]
    for nome in lanciati + moduli:
        file = os.path.join(cartella, nome)
        if PLUGIN and posixpath.normpath(percorso(file)) == PLUGIN + "/motore/bot.py":  # nomina gli strumenti, non invia
            continue
        try:
            with open(file, encoding="utf-8", errors="replace") as f:
                testo = f.read(500_000)
            if _contiene_invio(testo, cartella) or nome.lower().endswith(".sh") and _spedisce(_passi(testo, cartella, False)):
                return True
        except (OSError, ValueError):
            continue
    return False


def _lotto(file: str):
    """Un lotto di Delera è un file JSONL di chiamate: (decisione, motivo) secondo quello che c'è dentro."""
    try:
        righe = [json.loads(r) for r in Path(file).read_text(encoding="utf-8-sig").splitlines() if r.strip()]
        chiamate = [(str(r["metodo"]).upper(), str(r["percorso"]).replace("\\", "/")) for r in righe]
    except (OSError, ValueError, KeyError, TypeError):
        return "deny", VIETATO_NON_CAPITO
    if any(metodo not in ("GET", "DELETE") and re.search(CHIAMATE_CHE_INVIANO, p, re.IGNORECASE) for metodo, p in chiamate):
        return "deny", VIETATO_INVIO
    return ("ask", "Eliminazione") if any(metodo == "DELETE" for metodo, _ in chiamate) else (None, None)


def _delera(comando: str, passi: list, cwd: str):
    """Le chiamate a delera.py, ovunque siano nel testo del comando: (decisione, motivo)."""
    con_nome = re.findall(r"(\w+)\s?=[^\n;]*\bdelera\.py", comando)  # anche se il percorso è calcolato
    funzioni = [a or b for a, b in re.findall(r"(\w+)\s*\(\)\s*\{[^\n]*\bdelera\.py|\bfunction\s+(\w+)[^\n]*\bdelera\.py", comando)]
    strumento = r"(?:\bdelera\.py" + "".join([rf"|\$\{{?{n}\}}?" for n in con_nome] + [rf"|\b{f}" for f in funzioni]) + r")[\"']?\s+"
    espandi, elimina = _espandi(comando, cwd), False
    for m in re.finditer(strumento + r"lotto\s+(\"[^\"]+\"|'[^']+'|(?:\\.|[^\s;|&)])+)", comando, re.IGNORECASE):
        nome = m[1].strip("'\"")
        file, prima = espandi(nome), re.sub(r"[^;&|\n({]*\Z", "", comando[:m.start()])  # i comandi prima di questo
        base = re.escape(re.split(r"[/\\]", file)[-1])
        # Quello che si legge ora non è quello che parte, se il file lo scrive questo stesso comando.
        scritto = re.search(rf"(>|\b(tee|out-file|set-content|add-content|cp|mv|copy-item|move-item)\b)[^\n;]*({base}|{re.escape(nome)})", prima, re.IGNORECASE)
        altri = any(any(map(INTERPRETE.fullmatch, parole)) and any(SCRIPT.search(x) or x in ("-c", "-m") for x in parole)
                    and not any("delera.py" in x for x in parole) for parole, _ in _passi(prima, "", False))
        if scritto or altri:
            return "deny", VIETATO_NON_CAPITO
        # Il file può stare in ognuna delle cartelle per cui passa il comando: vale l'esito più severo.
        dove = [os.path.join(c, file) for c in dict.fromkeys(c for _, c in passi)] or [file]
        for f in [f for f in dove if os.path.isfile(f)] or dove[:1]:
            decisione, motivo = _lotto(f)
            if decisione == "deny":
                return decisione, motivo
            elimina |= decisione == "ask"
    for m in re.finditer(strumento + r"api\s+[\"']?([^\s\"']+)[\"']?\s+[\"']?([^\s\"']+)", comando, re.IGNORECASE):
        metodo, chiamata = espandi(m[1]), espandi(m[2])
        if re.match(r"[$%{]", metodo) or metodo.upper() not in ("GET", "DELETE") and re.match(r"/?(conversations/)?[$%{]", chiamata):
            return "deny", VIETATO_NON_CAPITO
        elimina |= metodo.upper() == "DELETE"
    return ("ask", f"Eliminazione: {comando[:300]}") if elimina else (None, None)


def _invio_da_comando(comando: str, cwd: str, powershell: bool):
    """(decisione, motivo) per gli invii e per i lotti di Delera."""
    comando = A_CAPO.sub(" ", comando)
    passi = _passi(comando, cwd, powershell)
    if all(_programma(parole) in GUARDA | SCRIVE_TESTO for parole, _ in passi) and not re.search(r"\$\(|`|<\(", comando):
        return _delera(comando, passi, cwd)  # si leggono e si scrivono solo testi, ma un lotto si guarda comunque
    if not powershell and _spedisce(passi) or any(
            _programma(parole) not in GUARDA | SCRIVE_TESTO and _script_che_invia(parole, cartella) for parole, cartella in passi):
        return "deny", VIETATO_INVIO
    if _contiene_invio(TOGLIE_AUTOMAZIONE.sub(" ", comando), cwd):
        return "deny", VIETATO_INVIO
    return _delera(comando, passi, cwd)


def _campi(dati):
    """(nome, valore) di ogni campo, anche annidato."""
    if isinstance(dati, dict):
        for nome, valore in dati.items():
            yield nome, valore
            yield from _campi(valore)
    elif isinstance(dati, list):
        for valore in dati:
            yield from _campi(valore)


def _nome_campo(nome: str) -> str:
    return re.sub(r"^body_", "", nome)  # i connettori di Delera scrivono body_message, body_contactId


def _destinatari(dati: dict, copie: bool = True) -> list:
    """Chi riceve, secondo la chiamata: i campi dei destinatari e ogni indirizzo fuori dai testi, comunque si chiami il campo.
    "" sta per un destinatario che non è un indirizzo. `copie` False: senza cc e bcc."""
    trovati = []
    for nome, valore in _campi(dati):
        nome = _nome_campo(nome)
        if not copie and DESTINATARI_IN_COPIA.search(nome) or NOSTRI.search(nome):
            continue
        scritto_li = DESTINATARI.search(nome)
        if scritto_li or not CORPO.match(nome) and not TITOLO.search(nome):
            for voce in valore if isinstance(valore, list) else [valore]:
                if isinstance(voce, dict) and not scritto_li:
                    continue  # i suoi campi passano da qui uno per uno
                if voce and not isinstance(voce, bool):  # guestsCanModify non è un invitato
                    trovati += INDIRIZZO.findall(json.dumps(voce, ensure_ascii=False).lower()) or ([""] if scritto_li else [])
    return trovati


def _interno(indirizzo: str) -> bool:
    return indirizzo in INTERNI or "@" + indirizzo.rpartition("@")[2] in INTERNI


def _chiede(tool: str, dati: dict, descrizione: int):
    """Chiede la conferma se sul telefono si vede tutto, altrimenti nega."""
    schermo = f"{tool}{tool}{json.dumps(dati, ensure_ascii=False, indent=2)}"
    if (len(schermo.encode("utf-16-le", "surrogatepass")) // 2 + descrizione + 80 > TELEFONO
            or any(len(v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)) > CAMPO for v in dati.values())):
        return "deny", VIETATO_TESTO
    return "ask", "Messaggio a una persona fuori dall'agenzia: " + json.dumps(dati, ensure_ascii=False)


def _invio_da_strumento(tool: str, server: str, nome: str, dati: dict):
    if nome == "invia_messaggio":
        if not all(str(dati.get(c) or "").strip() for c in ("nome", "recapito", "canale", "testo")):
            return "deny", VIETATO_DESTINATARIO
        return _chiede(tool, dati, DESCRIZIONE_NOSTRA)
    if any(nome_campo.lower() == "url" and re.search(r"\bwa\.me/|\bwhatsapp(\.com|:)", str(v), re.IGNORECASE) for nome_campo, v in _campi(dati)):
        return "deny", VIETATO_WHATSAPP
    parole = re.split(r"[^a-z0-9]+", re.sub(r"(?<=[a-z])(?=[A-Z])", "_", nome).lower())
    insieme, zapier = set(parole), "zapier" in f"{server}{nome}".lower()
    campi = {re.sub("[^a-z]", "", _nome_campo(n).lower()): v for n, v in _campi(dati)}
    if next((p for p in parole if p in VERBI_LETTURA | VERBI_INVIO | SCRIVONO), "") in VERBI_LETTURA:
        return None, None
    if AUTOMAZIONI & insieme and {"add", "enroll", "start"} & insieme:
        return "deny", VIETATO_INVIO
    if "draft" in insieme and not {"send", "resend", "forward"} & insieme and campi.get("send") is not True:
        return None, None
    destinatari = _destinatari(dati)
    if zapier and "write" in insieme:
        return _chiede(tool, dati, DESCRIZIONE_ALTRUI)  # un'azione qualunque, e il destinatario può stare nelle istruzioni
    if VERBI_INVIO & insieme or SCRIVONO & insieme and MESSAGGI & insieme and not NON_MESSAGGI & insieme or campi.get("send") is True:
        if "draft" in insieme or campi.get("draftid") or "forward" in insieme:
            return "deny", VIETATO_BOZZA
        canali = [str(v) for n, v in _campi(dati) if re.search("channel|chat", n, re.IGNORECASE) and isinstance(v, (str, int))]
        if (not _destinatari(dati, copie=False) or campi.get("replyall") or {"reply", "all"} <= insieme
                or any(map(CODICE_DI_CANALE.fullmatch, canali))):
            return "deny", VIETATO_DESTINATARIO
        if not any(CORPO.match(_nome_campo(n)) and isinstance(v, str) and v.strip() for n, v in _campi(dati)):
            return "deny", VIETATO_VUOTO
    elif CONDIVIDE & insieme and not {"remove", "delete", "revoke"} & insieme:
        if not destinatari:
            return "deny", VIETATO_DESTINATARIO
    elif INVITI & insieme:
        if "respond" in insieme and any("comment" in n and v for n, v in campi.items()):  # il commento va a chi ha creato l'evento, che qui non si vede
            return "deny", VIETATO_DESTINATARIO
    elif not any(re.search("signer|recipient", n) for n in campi):
        return None, None
    return (None, None) if not zapier and all(map(_interno, destinatari)) else _chiede(tool, dati, DESCRIZIONE_ALTRUI)



# --- l'indice dell'archivio: dal bot si passa solo dagli strumenti, che dicono la fonte ---
#
# Ogni parola di un comando che può essere un percorso si risolve da tutte le cartelle in cui il comando può trovarsi, e si
# confronta, caratteri jolly compresi, con il percorso dei file dell'indice: può arrivarci DENTRO o starci SOPRA. Una
# cartella che sta sopra si può elencare, ma non leggere o copiare con le sottocartelle, salvo un filtro che esclude l'indice.

DENTRO, SOPRA = "dentro", "sopra"
FILE_INDICE = ("indice.sqlite", "indice.sqlite-wal", "indice.sqlite-shm", "stato.json", "stato.json.nuovo",
               "aggiornamento.log", "aggiornamento.lock")
MESSAGGIO, NESSUNO = "\0.eml", "\0\0.eml"  # un nome di 64 cifre esadecimali, e uno che si prende solo con `*`
# La copia della posta, accanto all'indice: una cartella per casella, None sta per un nome qualunque.
FILE_POSTA = (("posta", None, "copia.sqlite"), ("posta", None, "messaggi", None, MESSAGGIO))
# Il modulo e gli strumenti dell'archivio lanciati a mano, senza passare dal controllo della fonte.
COMANDO_ARCHIVIO = re.compile(r"motore[./\\]+archivio|motore\s+import\b[^\n;]*archivio|indice\.sqlite|"
                              r"\b(cerca|leggi|stato)_archivio\b", re.IGNORECASE)
# Un comando che legge o copia una cartella con tutte le sottocartelle: il nome e, se serve, l'opzione che lo rende tale.
COMANDI_RICORSIVI = [(re.compile(rf"(?<![\w.-])(?:{nome})(?![\w(-])"), re.compile(opzione) if opzione else None) for nome, opzione in (
    (r"rg|ag|ack|ugrep|find|fd|zip|7za?|ditto|rsync|robocopy|xcopy|compress-archive|mklink|symboliclink|junction|forfiles|"
     r"for\s+/r|mv|ln|move-item|(?:bsd)?tar(?!\s+-?\w*x)|git\s+(?:-c\s+\S+\s+)?grep", ""),
    (r"\w*grep|diff", r"\s-\w*r|\s--(dereference-)?recursive|\s-d\s*recurse|\s--directories"),
    (r"git\s+(?:-c\s+\S+\s+)?diff", r"\s--no-index"),
    (r"cp|scp", r"\s-\w*[ra]|\s--recursive|\s--archive"),
    (r"get-childitem|gci|dir|ls|copy-item|copy|cpi|cp", r"\s-(r(e\w*)?|depth)\b"),
    (r"findstr|dir|where|xcopy", r"\s/[a-z]{0,3}[sr][a-z]{0,3}(?=\s|$)"))]
CODICE_RICORSIVO = re.compile(r"\b(os\.walk|copytree|make_archive|rglob|enumerate(files|directories|filesystementries)|getfiles)\b|"
                              r"\brecursive\s*[:=]\s*true\b")
COPIA = re.compile(r"\s*(sudo\s+)?(cp|mv|ln|scp|rsync|ditto|robocopy|copy-item|copy|cpi|move-item)\b")
CERCA_QUI = re.compile(r"[\s({]*(?:sudo\s+)?(rg|ag|ack|ugrep|find|fd|git\s+(?:-c\s+\S+\s+)?grep|\w*grep|get-childitem|gci|dir|ls|findstr)"
                       r"(?=\s|$)")
ELENCA = ("get-childitem", "gci", "dir", "ls")
VALORE = r"""((?:"[^"]*"|'[^']*'|,\s*|[^\s;|&)"',])+)"""  # anche un elenco: *.pdf, '*.docx'
FILTRO = re.compile(r"(?:\s-(?:i?name|filter|include|g|-i?glob|-include)[\s=]+|\brglob\(\s*)" + VALORE)
NEGATO = re.compile(r"\s(?:-not|\\?!)\s+-\w+\s+" + VALORE + r"|\s-i?path\s+" + VALORE + r"\s+-prune\s+-o(?=\s)")
OPZIONE_CON_VALORE = re.compile(
    r"\s-(?:i?name|filter|include|exclude|g|e|t|type|depth|maxdepth|erroraction|-i?glob|-include|-exclude|-type)[\s=]+" + VALORE +
    r"|\s-m\s?\d+|\d?>+&?\s*\S+")
DESTINAZIONE = re.compile(r"\s(?:-destination|-t|--target-directory)[\s=]+" + VALORE)
CAMBIA_CARTELLA = re.compile(
    r"""(\b(cd|chdir|pushd|set-location|sl|push-location)\b(\s+(-\w+|/d|--)(?=\s))*[\s('"]*|\bgit\s+-c\s+)$""")
CODICE = re.compile(r"\b(python[\d.]*|py|node|perl|ruby|osascript)\b")
PEZZO = re.compile(r"""(?:"[^"]*"|'[^']*'|\\.|[^;&|\n"'\\])+""", re.DOTALL)
PAROLA = re.compile(r"""(?:"[^"]*"|'[^']*'|\\.|[^\s;|&<>()"'\\])+""", re.DOTALL)
PAROLA_DI_CODICE = re.compile(r"""[^\s;|&<>()\[\]{}"',=]+""")
SECONDI = 5  # Claude Code smette di aspettare la guardia dopo 15, e allora il comando parte


@lru_cache(maxsize=4096)
def _prende_un_messaggio(schema: str) -> bool:
    """Vero se uno schema può prendere un nome di 64 cifre esadecimali e `.eml`: `*0*.eml`, `3f*`."""
    pezzi = re.findall(r"\[!?\]?[^\]]*\]|.", schema)
    prova = lambda qui: {i + 1 for i in qui if i < len(pezzi) and pezzi[i] == "*"} - qui  # noqa: E731
    qui = {0}
    for posto in range(69):
        while prova(qui):
            qui |= prova(qui)
        if posto == 68:
            break
        cifre = "0123456789abcdef" if posto < 64 else ".eml"[posto - 64]
        qui = {i if pezzi[i] == "*" else i + 1 for i in qui if i < len(pezzi)
               and (pezzi[i] == "*" or any(fnmatch.fnmatchcase(x, pezzi[i]) for x in cifre))}
    return len(pezzi) in qui


def _dice_eml(schema: str) -> bool:
    fine = schema.rpartition(".")[2] if "." in schema else ""
    return schema.endswith("eml") or fine.strip("*") != "" and fnmatch.fnmatchcase("eml", fine)


def _segmento(schema: str, nome, nascosti: bool) -> bool:
    """`nome` None è una cartella qualunque. `nascosti`: i caratteri jolly prendono anche i nomi con il punto davanti."""
    if nome is None:
        return True
    if WINDOWS and re.fullmatch(r"[^~]{1,8}~\d", schema):  # il nome corto di Windows: AGENTE~1
        return re.sub("[ .]", "", nome).startswith(schema.split("~")[0])
    if nome.startswith(".") and not nascosti and not schema.startswith("."):
        return False
    return fnmatch.fnmatchcase(nome, schema) or nome == MESSAGGIO and _prende_un_messaggio(schema)


def _confronta(schema: list, nomi: list, nascosti: bool) -> set:
    """Dove porta uno schema con caratteri jolly rispetto a un file: DENTRO se lo prende, SOPRA se prende una sua cartella."""
    if not nomi:
        return set() if any(s != "**" for s in schema) else {DENTRO}
    if not schema:
        return {SOPRA}
    if schema[0] == "**":
        while schema[1:2] == ["**"]:
            schema = schema[1:]
        esito = _confronta(schema[1:], nomi, nascosti)
        if nascosti or not (nomi[0] or "").startswith("."):
            esito |= _confronta(schema, nomi[1:], nascosti)
        return esito
    return _confronta(schema[1:], nomi[1:], nascosti) if _segmento(schema[0], nomi[0], nascosti) else set()


def _graffe(schema: str) -> list:
    """a{b,c} -> ab, ac."""
    m = re.search(r"\{([^{}]*,[^{}]*)\}", schema)
    if not m or schema.count("{") > 4:
        return [schema]
    return [x for p in m.group(1).split(",") for x in _graffe(schema[:m.start()] + p + schema[m.end():])]


def _nomi(p: str) -> list:
    return [n for n in p.split("/") if n]


@lru_cache(maxsize=4096)
def _arriva(risolto: str, nascosti: bool = True) -> str:
    """DENTRO, SOPRA o "" per un percorso già risolto, anche con caratteri jolly."""
    esiti = set()
    for schema in _graffe(risolto):
        nomi = _nomi(schema)
        eml = bool(nomi) and _dice_eml(nomi[-1])
        for cartella, livelli in INDICI:
            if schema == cartella or schema.startswith(cartella + "/"):
                return DENTRO
            # Cercare `*2024*` dappertutto non è cercare i messaggi, anche se 2024 può capitare tra le cifre di uno.
            per_caso = not eml and not any(n in ("posta", "messaggi") or n.startswith("casella-") or n.strip("*?")
                                           and _segmento(n, _nomi(cartella)[-1], nascosti) for n in nomi[:-1])
            for file in (*((nome,) for nome in FILE_INDICE), *FILE_POSTA):
                if per_caso and file[-1] == MESSAGGIO:
                    file = (*file[:-1], NESSUNO)
                esiti |= _confronta(nomi, [*_nomi(cartella), *[None] * livelli, *file], nascosti)
    return DENTRO if DENTRO in esiti else SOPRA if SOPRA in esiti else ""


def _risolvi(p: str, cwd: str) -> str:
    p = re.sub(r"^~(?=/|$)", lambda _: CASA, percorso(p) or p)
    if WINDOWS and p.startswith("/"):  # \Users è sul disco in cui ci si trova
        p = CASA[:2] + p
    return posixpath.normpath(p if re.match(r"/|[a-z]:", p) else f"{cwd}/{p}")


def _elenco(filtri: str) -> list:
    return re.findall(r"(?:\{[^}]*\}|[^\s,{])+", filtri)


def _filtro_esclude(cartelle, filtri: list) -> bool:
    """Vero se nessun filtro prende l'indice. Senza barra un filtro vale per il nome, a qualunque profondità."""
    filtri = [g for f in filtri if not f.startswith("!") for g in _graffe(percorso(f))]
    return bool(filtri) and not any(
        _segmento(f, _nomi(cartella)[-1], True) or _arriva(f"{c}/{f}" if "/" in f else f"{c}/**/{f}") == DENTRO
        for f in filtri for c in cartelle for cartella, _ in INDICI)


def _ricerca(tool: str, dati: dict, cwd: str):
    """Il motivo del divieto, o None. Grep legge i file con tutte le sottocartelle, Glob ne elenca i nomi."""
    dove = _risolvi(str(dati.get("path") or "."), cwd)
    arriva = _arriva(dove)
    if arriva == DENTRO:
        return VIETATO_ARCHIVIO
    if tool == "Glob":
        return VIETATO_LARGA if _arriva(_risolvi(str(dati.get("pattern") or "*"), dove)) == DENTRO else None
    filtri = _elenco(str(dati.get("glob") or ""))
    return VIETATO_LARGA if arriva == SOPRA and not _filtro_esclude([dove], filtri) else None


UTENTE = re.compile(r"\$\{?(?:user|logname)\b\}?|\$env:username\b|%username%|\$\(whoami\)")
CARTELLA_UTENTE = re.compile(
    r"\$env:homedrive\$env:homepath|%homedrive%%homepath%|\$\{(?:env:)?(?:home|userprofile)\b[^}]*\}|\$(?:env:)?(?:home|userprofile)\b|"
    r"%userprofile%|(?:pathlib\.)?\bpath\.home\(\)|(?:\brequire\(['\"](?:node:)?os['\"]\)\.|\bos\.)?\bhomedir\(\)|"
    r"\bdir\.home\b|\bprocess\.env\.(?:home|userprofile)\b|"
    r"\b(?:os\.path\.)?expanduser\(\s*['\"]~['\"]\s*\)|\benv\[['\"]home['\"]\]|"
    r"\b(?:os\.)?(?:environ\[|environ\.get\(|getenv\()\s*['\"](?:home|userprofile)['\"]\s*[\])]|"
    r"\[(?:system\.)?environment\]::getfolderpath\(['\"]userprofile['\"]\)")
SHELL_DENTRO = re.compile(r"\b(?:bash|sh|zsh|cmd|powershell|pwsh)(?:\.exe)?\s+(?:[-/]\w+\s+)+(\"[^\"]*\"|'[^']*')")


def _normale(comando: str, powershell: bool) -> str:
    """Il comando in minuscolo, con `~` al posto della cartella dell'utente, le variabili assegnate al loro valore e i
    percorsi composti a pezzi già uniti."""
    c = re.sub(r"[`^]", "", re.sub(r"[`\\]\r?\n", " ", comando))
    c = re.sub(r"(?<=\s)-[ABC]\s?\d+(?=\s)", " ", c).lower()  # righe di contorno di grep: in minuscolo sarebbero altre opzioni
    c = c.replace(CASA.replace(" ", "\\ "), CASA)
    if powershell:  # qui la barra rovesciata non protegge lo spazio: C:\ -Recurse
        c = c.replace("\\", "/")
    if WINDOWS:
        c = re.sub(r"(?<![^\s\"'=(@<>,;&|])/([a-z])(?=/)", r"\1:", re.sub(r"(?:\\(?! )|/)+", "/", c))
        c = c.replace(CASA.replace(" ", "\\ "), CASA)
    c = SHELL_DENTRO.sub(lambda m: f"; {m.group(1)[1:-1]} ;", c)
    c = re.sub(r"\$\{?pwd\b\}?|\$\(pwd\)|%cd%|\bos\.getcwd\(\)|(?:pathlib\.)?\bpath\.cwd\(\)|\bprocess\.cwd\(\)", ".", c)
    c = CARTELLA_UTENTE.sub("~", UTENTE.sub(lambda _: CASA.rsplit("/", 1)[-1], c))
    c = re.sub(rf"(?<![\w.~-]){re.escape(CASA)}(?![\w.-])", "~", c)
    c = re.sub(r"(?<=[~.])\.parents\[(\d)\]", lambda m: "/.." * (int(m.group(1)) + 1), c)
    c = re.sub(r"(?<=[~.])((?:\.parent\b)+)", lambda m: "/.." * m.group(1).count(".parent"), c)
    c = re.sub(r"([~.])(?=\.\w+\()", r"\1 ", c) if CODICE.search(c) else c  # Path.home().rglob(...)
    c = re.sub(r"\bjoin-path\s+(?:-path\s+)?(\S+)\s+(?:-childpath\s+)?", r"\1/", c)
    c = re.sub(r"(\bjoin(?:path)?\()([^()]*)", lambda m: m.group(1) + re.sub(r"['\"]?\s*,\s*['\"]", "/", m.group(2)), c)
    c = re.sub(r"(?<=[\w~*])['\")]{0,3}\s?[/+]\s?[rfbu]?['\"]/?(?=[\w.*?\[])", "/", c)  # casa / 'a', casa + '/a'
    assegnate = re.findall(r"(?:^|[\s;&|\"'(])\$?(\w+)\s?=\s?" + VALORE, c)[:20]
    cicli = [(n, "{" + ",".join(v.split()) + "}" if len(v.split()) > 1 else v.strip())
             for n, v in re.findall(r"\bfor\s+(\w+)\s+in\s+([^;\n]+)", c)[:10]]
    for nome, valore in assegnate + cicli:
        valore = valore.strip("'\"")
        c = re.sub(rf"\$\{{?{nome}\b\}}?", lambda _: valore, c)
        if CODICE.search(c) and re.match(r"~|/|\.\.?(/|$)", valore):  # casa = ...; casa + '/a', f'{casa}/a'
            c = re.sub(rf"\{{{nome}\}}|(?<![\w.'\"/])\b{nome}\b(?!\s*=)", lambda _: valore, c)
            c = re.sub(r"(?<=~)\s?[/+]\s?[rfbu]?['\"]/?", "/", c)
            c = re.sub(r"~(?=\.\w+\()", "~ ", c)
    return c


def _parole(testo: str):
    """(quello che la precede, la parola): le parole di un comando, i valori delle opzioni e il codice tra virgolette."""
    for m in PAROLA.finditer(testo):
        parola, prima = m.group(), testo[max(0, m.start() - 100):m.start()]
        nuda = re.sub(r"\\(.)", r"\1", re.sub("[\"']", "", parola))
        yield prima, re.sub(r"^(file://|@)", "", nuda)
        if nuda.startswith("["):  # un elenco nel codice: [Path.home()]
            yield prima, nuda.strip("[]:,")
        if "=" in nuda:
            yield "", nuda.split("=", 1)[1].lstrip("@")
        if "," in nuda:
            yield from (("", x) for x in re.split(r",(?![^{]*\})", nuda))
        for q in re.finditer(r"\"([^\"]*)\"|'([^']*)'", parola):
            codice = q.group(1) or q.group(2) or ""
            for d in PAROLA_DI_CODICE.finditer(codice):
                yield codice[max(0, d.start() - 100):d.start()], d.group()


def _ricorsivo(pezzo: str) -> bool:
    piano = re.sub(r"[\"',]+", " ", pezzo)  # anche ['grep', '-r', ...]
    # Da una cartella detta per intero, a questa profondità si vedono solo nomi: i file dell'indice stanno più sotto.
    if re.search(r"\bfind\s+(~/?\s(.*\s)?-maxdepth\s+[0-2]|[~/][^\s*?\[]*\s(.*\s)?-maxdepth\s+[01])\b", piano) and "-exec" not in piano:
        return False
    return CODICE_RICORSIVO.search(pezzo) is not None or any(
        nome.search(piano) and (not opzione or opzione.search(piano)) for nome, opzione in COMANDI_RICORSIVI)


def _operandi(pezzo: str) -> list:
    """Le parole di un comando che non sono opzioni, né il loro valore, né il nome del comando."""
    coperto = OPZIONE_CON_VALORE.sub(lambda m: " " * len(m.group()), pezzo)
    m = re.match(r"[\s({]*(?:sudo\s+)?(?:git\s+(?:-c\s+\S+\s+)?)?[\w.-]+", coperto)
    return [w for w in PAROLA.finditer(coperto, m.end() if m else 0) if not re.match(r"-|/\w{1,4}$|[{}]+$", w.group())]


def _togli(pezzo: str, m) -> str:
    return pezzo[:m.start()] + " " * (m.end() - m.start()) + pezzo[m.end():]


def _filtri(pezzo: str) -> list:
    """I filtri sui nomi di una ricerca; nessuno se non bastano a dire che cosa resta fuori."""
    pezzo = NEGATO.sub(" ", pezzo)  # restringe e basta
    filtri = [f for elenco in FILTRO.findall(pezzo) for f in _elenco(re.sub(r"[\"'\\]", "", elenco))]
    if re.search(r"\brsync\b|\s(-not|\\?!)\s", pezzo):
        return []
    if re.search(r"\bfind\b", pezzo) and len(filtri) <= len(re.findall(r"\s-o(?:r)?\s", pezzo)):
        return []
    return filtri


def _comando_sull_indice(comando: str, cwd: str, powershell: bool):
    """Il motivo del divieto, o None."""
    fine = time.monotonic() + SECONDI
    nudo = percorso(re.sub(r"\s?\+\s?|[\"'`^]", "", comando))
    if COMANDO_ARCHIVIO.search(comando) or COMANDO_ARCHIVIO.search(nudo) or _nomi(INDICI[0][0])[-1] in nudo:
        return VIETATO_ARCHIVIO
    c = _normale(comando, powershell)
    codice = CODICE.search(c) is not None
    nascosti = powershell or codice or re.search(r"dotglob|glob_?dots|\b(powershell|pwsh|cmd)\b", comando.lower()) is not None
    torna = re.search(r"\(|\|\||\bpopd\b|\bpop-location\b", c) is not None  # dopo un cd può tornare dov'era
    cartelle, viste_sopra = [cwd], set()
    for m in [re.fullmatch(r"(?s).*", c)] if codice else PEZZO.finditer(c):
        pezzo = m.group()
        dopo_pipe = c[max(0, m.start() - 2):m.start()].endswith("|") and not c[:m.start()].endswith("||")
        ricorsivo, cerca = _ricorsivo(pezzo), CERCA_QUI.match(pezzo)
        operandi = _operandi(pezzo) if cerca or COPIA.match(pezzo) else []
        if re.search(r"(?:^|[\s({;'\"])cd\s*(?:$|[)};'\"\n])", pezzo):
            cartelle.append(CASA)
        cerca = cerca.group(1).split()[-1] if cerca else ""
        qui = False  # `rg parola` e `find -name x` non dicono una cartella: vale quella in cui ci si trova
        if cerca == "find":
            qui = re.match(r"[\s({]*(sudo\s+)?find\s*(\s-|$)", pezzo) is not None
        elif cerca in ELENCA:
            qui = not operandi
        elif cerca:
            qui = len(operandi) <= 1 and not (dopo_pipe and cerca in ("rg", "ag", "ack"))
            if operandi and not re.search(r"\s(-e|-f|--files|--regexp)\b", pezzo):
                pezzo = _togli(pezzo, operandi[0])  # quello che si cerca non è un percorso
        elif operandi and DESTINAZIONE.search(pezzo):
            pezzo = DESTINAZIONE.sub(" ", pezzo)
        elif len(operandi) > 1:
            pezzo = _togli(pezzo, operandi[-1])  # la destinazione, da controllare a parte
            if _arriva(_risolvi(re.sub(r"[\"'\\]", "", operandi[-1].group()), cartelle[-1]), nascosti) == DENTRO:
                return VIETATO_ARCHIVIO
        sopra = set()
        for prima, intera in _parole(pezzo):
            if time.monotonic() > fine:
                return VIETATO_LUNGO
            if not intera or len(intera) > 400 or intera.startswith("-"):
                continue
            if codice and not intera.strip("/") and not re.search(r"(walk|path)\(\s*['\"]?$", prima):  # una divisione
                continue
            for parola in _graffe(intera):
                if CAMBIA_CARTELLA.search(prima):
                    nuove = [_risolvi(parola, d) for d in cartelle[:10]]
                    tiene = torna or codice or "git" in prima
                    cartelle = list(dict.fromkeys([*(cartelle if tiene else []), *nuove]))[:40]
                    if not tiene:
                        sopra |= {d for d in nuove if _arriva(d, nascosti) == SOPRA}
                        if any(_arriva(d, nascosti) == DENTRO for d in nuove):
                            return VIETATO_ARCHIVIO
                        continue
                for p in dict.fromkeys(_risolvi(parola, d) for d in cartelle):
                    arriva = _arriva(p, nascosti)
                    if arriva == DENTRO:
                        return VIETATO_ARCHIVIO
                    if arriva:
                        sopra.add(p)
                        if codice and p not in cartelle and len(cartelle) < 40:  # base = Path.home(); base.glob('*/*')
                            cartelle.append(p)
                    # Con -Recurse e /s l'ultimo pezzo del percorso è un filtro: dir /s C:\cartella\*.sqlite
                    if ricorsivo and re.search(r"[*?\[]", p) and _arriva("/**/".join(posixpath.split(p)), nascosti) == DENTRO:
                        return VIETATO_LARGA
        viste_sopra |= sopra
        if ricorsivo:
            if qui:
                sopra |= {d for d in cartelle if _arriva(d) == SOPRA}
            # La cartella arriva da un'altra parte del comando: xargs, $variabile, $_, { }, `Get-Item x | gci -Recurse`
            if re.search(r"\$|\{\}|\bxargs\b", pezzo) or dopo_pipe and cerca in ELENCA:
                sopra |= viste_sopra
            if sopra and not _filtro_esclude(sopra, _filtri(pezzo)):
                return VIETATO_LARGA
    return None


def _archivio(nome: str, dati: dict):
    if nome == "stato_archivio":  # elenca nomi di file o di mail: vale come cercare in quella fonte, di base nei documenti
        return (None, None) if (dati.get("fonte") or "documenti") in ARCHIVIO else ("deny", VIETATO_ARCHIVIO)
    fonte = str(dati.get("id") or "").partition(":")[0] if nome == "leggi_archivio" else dati.get("fonte")
    if fonte in ARCHIVIO:
        return None, None
    if not fonte and ARCHIVIO:
        return "deny", FONTE_ARCHIVIO.format(", ".join(sorted(ARCHIVIO)))
    return "deny", VIETATO_ARCHIVIO


def decidi(tool: str, dati: dict, cwd: str = ""):
    qui = percorso(cwd) or BOT
    if tool in ("Read", "Grep", "Glob", "Edit", "Write", "MultiEdit") and CARTELLA_SEGRETI.search(
            percorso(" ".join(str(dati.get(c) or "") for c in ("file_path", "path", "pattern", "glob")))):
        return "deny", VIETATO_TOKEN
    if tool in ("Bash", "PowerShell", "Monitor"):
        # Le file di spazi e a capo non dicono niente, e su migliaia le espressioni regolari rallentano molto.
        comando = re.sub(r"\s{2,}", lambda m: "\n" if "\n" in m.group() else " ", dati.get("command", ""))
        if TOKEN.search(comando) or PASSWORD_POSTA.search(comando) and CASSAFORTE.search(comando):
            return "deny", VIETATO_TOKEN
        if LANCIA_CLAUDE.search(comando):
            return "deny", VIETATO_CLAUDE
        if CANCELLA.search(comando) or CANCELLA_OVUNQUE.search(comando):
            return "deny", VIETATO
        if _scrive_in_protetti(comando):
            return "deny", VIETATO_REGOLE
        motivo = _comando_sull_indice(comando, qui, tool == "PowerShell")
        if motivo:
            return "deny", motivo
        decisione, motivo = _invio_da_comando(dati.get("command", ""), cwd, tool == "PowerShell")
        if not decisione and ELIMINA_COMANDO.search(comando):
            return "ask", f"Eliminazione: {comando[:300]}"
        return decisione, motivo
    if tool in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
        p = percorso(dati.get("file_path") or dati.get("notebook_path") or "")
        if protetto(p):
            return "deny", VIETATO_REGOLE
        if _arriva(_risolvi(p, qui)) == DENTRO:
            return "deny", VIETATO_ARCHIVIO
        return None, None
    if tool == "Read":
        p = percorso(dati.get("file_path") or "")
        if p.endswith("/channels/telegram/.env"):
            return "deny", VIETATO_TOKEN
        if "/indice.sqlite" in p or _arriva(_risolvi(p, qui)) == DENTRO:
            return "deny", VIETATO_ARCHIVIO
        return None, None
    if tool in ("Grep", "Glob"):
        motivo = _ricerca(tool, dati, qui)
        return ("deny", motivo) if motivo else (None, None)
    if tool.startswith("mcp__"):
        parti = tool.split("__")
        server, nome = parti[1], "__".join(parti[2:])
        if server.lower() == CANALE_TELEGRAM:
            return None, None
        if nome.endswith("_archivio"):
            return _archivio(nome, dati)
        decisione, motivo = _invio_da_strumento(tool, server, nome, dati)
        if not decisione and ELIMINA_MCP.search(nome):
            return "ask", f"Eliminazione: {server} / {nome}"
        return decisione, motivo
    return None, None


def main():
    dati = {}
    try:
        evento = json.loads(sys.stdin.buffer.read().decode("utf-8"))
        dati = evento.get("tool_input") or {}
        decisione, motivo = decidi(evento.get("tool_name", ""), dati, evento.get("cwd", ""))
    except Exception as errore:
        decisione, motivo = "ask", f"La guardia del bot non ha capito questa azione ({errore}): serve conferma."
    if decisione:
        esito = {"hookEventName": "PreToolUse", "permissionDecision": decisione, "permissionDecisionReason": motivo}
        if decisione == "ask" and "command" in dati:  # il motivo resta nel terminale: sul telefono arriva la descrizione
            esito["updatedInput"] = {**dati, "description": motivo}
        print(json.dumps({"hookSpecificOutput": esito}))


if __name__ == "__main__":
    main()
