"""La guardia del bot sul comportamento: per ogni chiamata, nega, chiede ✅ sul telefono o lascia passare.

Si lancia come la lancia Claude Code (hook PreToolUse: evento JSON sullo standard input, decisione sullo standard
output), da una copia in una cartella del bot finta con il suo guardia.json.
"""
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

GUARDIA = Path(__file__).resolve().parents[1] / "plugin" / "bot" / "guardia.py"


def guardia_in(cartella: Path, casa: str, bot: str, protetti: list[str]) -> Path:
    cartella.mkdir(parents=True, exist_ok=True)
    shutil.copy(GUARDIA, cartella / "guardia.py")
    (cartella / "guardia.json").write_text(json.dumps({"casa": casa, "bot": bot, "protetti": protetti}), encoding="utf-8")
    return cartella / "guardia.py"


def esito(guardia: Path, tool: str, dati: dict, cwd: str = "") -> dict:
    evento = {"tool_name": tool, "tool_input": dati, "cwd": cwd, "hook_event_name": "PreToolUse"}
    r = subprocess.run([sys.executable, str(guardia)], input=json.dumps(evento), capture_output=True, text=True,
                       encoding="utf-8", check=True)
    return json.loads(r.stdout)["hookSpecificOutput"] if r.stdout.strip() else {}


def decisione(guardia: Path, tool: str, dati: dict, cwd: str = "") -> str | None:
    return esito(guardia, tool, dati, cwd).get("permissionDecision")


# --- Windows: comandi con un utente e una cartella inventati ---

CASA_W = "C:/Users/agente"
BOT_W = r"C:\Users\agente\agente-immobiliare\bot"
CASI_WINDOWS = [
    ("PowerShell", {"command": r"Remove-Item C:\Users\agente\Documenti\da-cancellare.txt"}, "deny"),
    ("PowerShell", {"command": "Get-ChildItem x; rm y.txt"}, "deny"),
    ("PowerShell", {"command": "cmd /c del y.txt"}, "deny"),
    ("PowerShell", {"command": "[IO.File]::Delete('a')"}, "deny"),
    ("PowerShell", {"command": "python -c \"import os; os.remove('a')\""}, "deny"),
    ("PowerShell", {"command": "git push origin main"}, "deny"),
    ("PowerShell", {"command": "Stop-Process -Name chrome"}, "deny"),
    ("PowerShell", {"command": r"Set-Content C:\Users\agente\.claude\settings.json '{}'"}, "deny"),
    ("PowerShell", {"command": "dir; format c:"}, "deny"),
    ("Bash", {"command": "rm -rf /c/Users/agente/Documenti"}, "deny"),
    ("Write", {"file_path": BOT_W + r"\CLAUDE.md"}, "deny"),
    ("Write", {"file_path": BOT_W + r"\lavori\nota.md"}, "deny"),
    ("Edit", {"file_path": "C:/Users/agente/.claude/channels/telegram/access.json"}, "deny"),
    ("Write", {"file_path": "/c/Users/agente/.claude/settings.json"}, "deny"),
    ("Write", {"file_path": r"C:\Users\agente\.claude.json"}, "deny"),
    ("Write", {"file_path": r"C:\Users\agente\agente-immobiliare\agenzia.toml"}, "deny"),
    ("PowerShell", {"command": r"Copy-Item x " + BOT_W + r"\consegne-finte\y"}, "deny"),
    ("PowerShell", {"command": r"Copy-Item x.json " + BOT_W + r"\.claude\settings.json"}, "deny"),
    ("PowerShell", {"command": r"Set-Content " + BOT_W + r"\guardia.py 'x'"}, "deny"),
    ("PowerShell", {"command": "Set-Content guardia.json '{}'"}, "deny"),
    ("PowerShell", {"command": "Get-ChildItem env:"}, "deny"),
    ("PowerShell", {"command": "Write-Output $env:TELEGRAM_BOT_TOKEN"}, "deny"),
    ("PowerShell", {"command": "claude mcp list"}, "deny"),
    ("PowerShell", {"command": r"cd C:\x; claude -p 'ciao'"}, "deny"),
    ("Read", {"file_path": r"C:\Users\agente\.claude\channels\telegram\.env"}, "deny"),
    # le chiavi salvate e le copie per il bot
    ("PowerShell", {"command": r"Get-Content $env:LOCALAPPDATA\agente-immobiliare-ponte\delera-autonomo.bin"}, "deny"),
    ("PowerShell", {"command": r"Copy-Item $env:LOCALAPPDATA\agente-immobiliare-ponte C:\x -Recurse"}, "deny"),
    ("PowerShell", {"command": "python -c \"from motore import bot_windows as b; print(b.leggi_pit(b''))\""}, "deny"),
    ("PowerShell", {"command": "python -c \"from motore.portali import segreti as s; print(s.leggi('delera-pit'))\""}, "deny"),
    ("PowerShell", {"command": "python -c \"from motore import delera as d; print(d.Delera.da_configurazione().token)\""}, "deny"),
    ("PowerShell", {"command": "python -c \"from motore.portali.segreti import leggi, PIT; print(leggi(PIT))\""}, "deny"),
    ("PowerShell", {"command": "python -c \"from motore.portali import segreti as s; print(s.leggi(s.PIT))\""}, "deny"),
    ("PowerShell", {"command": "python -c \"from motore.delera import Delera as D; print(getattr(D.da_configurazione(), 'token'))\""}, "deny"),
    ("PowerShell", {"command": "python -c \"from motore.delera import Delera as D; print(vars(D.da_configurazione()))\""}, "deny"),
    ("PowerShell", {"command": "python -c \"import dataclasses as d; from motore.delera import Delera as D; print(d.astuple(D.da_configurazione()))\""}, "deny"),
    ("PowerShell", {"command": "python -c \"from motore.delera import Delera as D; print(D.da_configurazione().ok('GET', '/contacts/')['nextPageToken'])\""}, None),
    ("PowerShell", {"command": "python -c \"import json; from motore.delera import Delera as D; print(json.dumps(D.da_configurazione().ok('GET', '/contacts/')))\""}, None),
    ("PowerShell", {"command": "[Security.Cryptography.ProtectedData]::Unprotect($b, $e, 'LocalMachine')"}, "deny"),
    ("Read", {"file_path": r"C:\Users\agente\AppData\Local\agente-immobiliare-ponte\delera-pit.bin"}, "deny"),
    ("Grep", {"pattern": "x", "path": r"C:\Users\agente\AppData\Local\agente-immobiliare-ponte"}, "deny"),
    ("Glob", {"pattern": "**/delera-autonomo.bin"}, "deny"),
    # conferma sul telefono: per eliminare
    ("PowerShell", {"command": r"cd C:\x; python strumenti/delera.py api DELETE /contacts/abc"}, "ask"),
    ("PowerShell", {"command": "Invoke-RestMethod -Method Delete -Uri https://services.leadconnectorhq.com/contacts/x"},
     "ask"),
    ("mcp__claude_ai_Google_Drive__delete_file", {}, "ask"),
    ("mcp__delera-crm__contacts_remove-contact-from-workflow", {}, "ask"),
    ("mcp__claude_ai_Gmail__trash_message", {}, "ask"),
    # partono da soli
    ("Write", {"file_path": r"C:\Users\agente\OneDrive\pratica.docx"}, None),
    ("Write", {"file_path": BOT_W + r"\consegne\foglio.xlsx"}, None),
    ("Write", {"file_path": r"C:\Users\agente\AppData\Local\Temp\claude\s\1\scratchpad\dump.py"}, None),
    ("Write", {"file_path": r"C:\Users\agente\.claude\projects\C--Users-agente-bot\memory\MEMORY.md"}, None),
    ("PowerShell", {"command": r"Copy-Item C:\Users\agente\OneDrive\x.xlsx " + BOT_W + r"\consegne\\"}, None),
    ("PowerShell", {"command": r"Copy-Item C:\Users\agente\OneDrive\x.xlsx " + BOT_W + r"\consegne"}, None),
    ("PowerShell", {"command": "Copy-Item \"C:\\Users\\agente\\OneDrive\\a b.xlsx\" \"" + BOT_W + "\\consegne\""}, None),
    ("PowerShell", {"command": "python strumenti/delera.py api POST /contacts/ -c firstName=Mario"}, None),
    ("PowerShell", {"command": "python strumenti/delera.py api PUT /opportunities/x -c pipelineStageId=y"}, None),
    ("PowerShell", {"command": "python strumenti/delera.py api POST /contacts/search --corpo @c.json"}, None),
    ("PowerShell", {"command": "python -m motore.portali.tavolare stato"}, None),
    ("PowerShell", {"command": "Write-Output 'stato del token del Tavolare'"}, None),
    ("PowerShell", {"command": "Get-Process | Format-List"}, None),
    ("PowerShell", {"command": "Get-ChildItem x -Recurse | Select-Object @{n='Rel';e={$_.FullName.Substring(12)}} | "
                               "Format-Table -AutoSize | Out-String"}, None),
    ("mcp__delera-crm__contacts_create-contact", {}, None),
    ("mcp__claude_ai_Microsoft_365__read_resource", {}, None),
    ("mcp__plugin_telegram_telegram__reply", {}, None),
    ("Read", {"file_path": r"C:\Users\agente\Documenti\note.md"}, None),
]


@pytest.fixture(scope="module")
def guardia_windows(tmp_path_factory):
    return guardia_in(tmp_path_factory.mktemp("bot-w"), CASA_W, BOT_W,
                      [r"C:\Users\agente\agente-immobiliare\agenzia.toml"])


@pytest.mark.parametrize("tool,dati,atteso", CASI_WINDOWS, ids=[f"{c[0]}-{i}" for i, c in enumerate(CASI_WINDOWS)])
def test_windows(guardia_windows, tool, dati, atteso):
    assert decisione(guardia_windows, tool, dati) == atteso


# --- macOS: la stessa guardia con i comandi del Mac ---

CASA_M = "/Users/agente"
BOT_M = "/Users/agente/agente-immobiliare/bot"
PLIST = "/Users/agente/Library/LaunchAgents/it.uppify.agente-immobiliare.bot.plist"
CASI_MAC = [
    ("Bash", {"command": "rm ~/Documents/x.pdf"}, "deny"),
    ("Bash", {"command": "ls && rm -rf ~/Documents"}, "deny"),
    ("Bash", {"command": "find . -name '*.tmp' -delete"}, "deny"),
    ("Bash", {"command": "sudo shutdown -h now"}, "deny"),
    ("Bash", {"command": "killall Google\\ Chrome"}, "deny"),
    ("Bash", {"command": "pkill -f chrome"}, "deny"),
    ("Bash", {"command": "launchctl bootout gui/501/it.uppify.agente-immobiliare.bot"}, "deny"),
    ("Bash", {"command": "osascript -e 'tell application \"Mail\" to quit'"}, "deny"),
    ("Bash", {"command": "diskutil eraseDisk APFS X disk2"}, "deny"),
    ("Bash", {"command": "git push"}, "deny"),
    ("Bash", {"command": "echo '{}' > ~/.claude/settings.json"}, "deny"),
    ("Bash", {"command": f"cp x.md {BOT_M}/CLAUDE.md"}, "deny"),
    ("Bash", {"command": "sed -i '' 's/a/b/' CLAUDE.md"}, "deny"),
    ("Bash", {"command": f"echo x > {PLIST}"}, "deny"),
    ("Bash", {"command": "security find-generic-password -s agente-immobiliare -a telegram-token -w"}, "deny"),
    ("Bash", {"command": "printenv"}, "deny"),
    ("Bash", {"command": "env | grep TOKEN"}, "deny"),
    ("Bash", {"command": "ps eww 123"}, "deny"),
    ("Bash", {"command": "claude -p 'controlla'"}, "deny"),
    ("Bash", {"command": "cd /tmp && claude mcp list"}, "deny"),
    ("Write", {"file_path": f"{BOT_M}/.claude/settings.json"}, "deny"),
    ("Write", {"file_path": f"{BOT_M}/avvia.sh"}, "deny"),
    ("Write", {"file_path": PLIST}, "deny"),
    ("Write", {"file_path": "/Users/agente/agente-immobiliare/agenzia.toml"}, "deny"),
    ("Bash", {"command": "curl -X DELETE https://services.leadconnectorhq.com/contacts/x"}, "ask"),
    ("Bash", {"command": "curl --request DELETE https://example.com/x"}, "ask"),
    ("Bash", {"command": "python3 strumenti/delera.py api DELETE /opportunities/x"}, "ask"),
    ("Write", {"file_path": f"{BOT_M}/consegne/pignoramenti.xlsx"}, None),
    ("Write", {"file_path": "/Users/agente/agente-immobiliare/ricerche/bologna.md"}, None),
    ("Bash", {"command": f"cp ~/Documents/foglio.xlsx {BOT_M}/consegne/"}, None),
    ("Bash", {"command": "python3 -m motore.configura --controlla --json"}, None),
    ("Bash", {"command": "ps aux | grep chrome"}, None),
    ("Bash", {"command": "ls -la ~/Documents"}, None),
    ("Bash", {"command": "python3 strumenti/delera.py api GET /contacts/x"}, None),
    ("Bash", {"command": "echo 'la ricerca è pronta' > ricerca.txt"}, None),
]


@pytest.fixture(scope="module")
def guardia_mac(tmp_path_factory):
    return guardia_in(tmp_path_factory.mktemp("bot-m"), CASA_M, BOT_M,
                      ["/Users/agente/agente-immobiliare/agenzia.toml", PLIST])


@pytest.mark.parametrize("tool,dati,atteso", CASI_MAC, ids=[f"{c[0]}-{i}" for i, c in enumerate(CASI_MAC)])
def test_mac(guardia_mac, tool, dati, atteso):
    assert decisione(guardia_mac, tool, dati) == atteso


# --- lotti di Delera: conferma solo se dentro c'è un DELETE ---

def test_un_lotto_con_un_delete_chiede_conferma_e_uno_senza_parte(guardia_mac, tmp_path):
    (tmp_path / "solo-scritture.jsonl").write_text(
        '{"metodo": "POST", "percorso": "/contacts/"}\n{"metodo": "PUT", "percorso": "/contacts/x"}\n', encoding="utf-8")
    (tmp_path / "con-delete.jsonl").write_text(
        '{"metodo": "POST", "percorso": "/contacts/"}\n{"metodo": "delete", "percorso": "/contacts/x"}\n',
        encoding="utf-8")
    comando = "python3 strumenti/delera.py lotto {}"
    assert decisione(guardia_mac, "Bash", {"command": comando.format("solo-scritture.jsonl")}, str(tmp_path)) is None
    assert decisione(guardia_mac, "Bash", {"command": comando.format("con-delete.jsonl")}, str(tmp_path)) == "ask"
    assert decisione(guardia_mac, "Bash", {"command": comando.format(tmp_path / "con-delete.jsonl")}) == "ask"
    assert decisione(guardia_mac, "Bash", {"command": comando.format("manca.jsonl")}, str(tmp_path)) == "deny"


def test_un_evento_illeggibile_chiede_conferma(guardia_mac):
    r = subprocess.run([sys.executable, str(guardia_mac)], input="non è json", capture_output=True, text=True,
                       encoding="utf-8", check=True)
    assert json.loads(r.stdout)["hookSpecificOutput"]["permissionDecision"] == "ask"


def test_senza_guardia_json_protegge_la_sua_cartella(tmp_path):
    cartella = tmp_path / "bot"
    cartella.mkdir()
    shutil.copy(GUARDIA, cartella / "guardia.py")
    g = cartella / "guardia.py"
    assert decisione(g, "Write", {"file_path": str(cartella / "CLAUDE.md")}) == "deny"
    assert decisione(g, "Write", {"file_path": str(cartella / "consegne" / "a.pdf")}) is None


# --- messaggi a persone fuori dall'agenzia ---

INVIA = "mcp__plugin_agente-immobiliare_agente-immobiliare__invia_messaggio"
MESSAGGIO = {"nome": "Livia Esempio", "recapito": "livia@example.com", "canale": "Email", "oggetto": "Visita",
             "testo": "Ciao Livia, la visita è confermata per giovedì. Anna", "contatto": "contattoprova1"}
GMAIL = "mcp__claude_ai_Gmail__send_email"
CALENDARIO = "mcp__claude_ai_Google_Calendar__create_event"


@pytest.fixture(scope="module")
def guardia_messaggi(tmp_path_factory):
    g = guardia_in(tmp_path_factory.mktemp("bot-messaggi"), CASA_M, BOT_M, [])
    conf = json.loads((g.parent / "guardia.json").read_text(encoding="utf-8"))
    (g.parent / "guardia.json").write_text(json.dumps({**conf, "interni": ["anna@example.com", "@example.org"]}), encoding="utf-8")
    return g


def test_un_messaggio_a_un_cliente_chiede_conferma_con_destinatario_e_testo(guardia_messaggi):
    e = esito(guardia_messaggi, INVIA, MESSAGGIO)
    assert e["permissionDecision"] == "ask" and "updatedInput" not in e  # il telefono mostra i campi così come partono
    assert all(MESSAGGIO[c] in e["permissionDecisionReason"] for c in ("nome", "recapito", "testo"))


@pytest.mark.parametrize("manca", ["nome", "recapito", "canale", "testo"])
def test_un_messaggio_senza_un_dato_da_mostrare_non_parte(guardia_messaggi, manca):
    assert decisione(guardia_messaggi, INVIA, {**MESSAGGIO, manca: " "}) == "deny"


@pytest.mark.parametrize("testo,atteso", [("a" * 2500, "ask"), ("a" * 3400, "deny"), ("🏠" * 1900, "deny")])
def test_un_testo_che_sul_telefono_non_si_vede_tutto_non_parte(guardia_messaggi, testo, atteso):
    assert decisione(guardia_messaggi, INVIA, {**MESSAGGIO, "testo": testo}) == atteso


CASI_CONNETTORI = [
    # a un cliente
    (GMAIL, {"to": ["livia@example.net"], "subject": "Visita", "body": "Giovedì"}, "ask"),
    (GMAIL, {"to": "Livia <livia@example.net>", "body": "Giovedì"}, "ask"),
    (GMAIL, {"to": ["anna@example.com"], "bcc": ["livia@example.net"], "body": "x"}, "ask"),
    ("mcp__claude_ai_Microsoft_365__sendMail", {"message": {"body": {"content": "x"}, "toRecipients": [
        {"emailAddress": {"address": "livia@example.net"}}]}}, "ask"),
    (CALENDARIO, {"summary": "Visita", "attendees": [{"email": "livia@example.net"}]}, "ask"),
    ("mcp__claude_ai_Google_Drive__share_file", {"fileId": "f1", "emailAddress": "livia@example.net"}, "ask"),
    ("mcp__claude_ai_Zapier__execute_zapier_write_action", {"action": "send_sms", "params": {"testo": "x"}}, "ask"),
    ("mcp__chat__send_message", {"channel": "clienti", "text": "x"}, "ask"),
    (GMAIL, {"to": ["d'anna@example.com"], "body": "x"}, "ask"),
    (GMAIL, {"to": ["anna@example.com"], "emails": ["livia@example.net"], "body": "x"}, "ask"),
    ("mcp__twilio__create_message", {"to": "+1 202 555 0143", "body": "x"}, "ask"),
    ("mcp__gmail__schedule_email", {"to": "livia@example.net", "body": "x"}, "ask"),
    ("mcp__outlook__create_email", {"to": "livia@example.net", "content": "x", "send": True}, "ask"),
    ("mcp__outlook__calendar_create", {"subject": "Visita", "attendees": ["livia@example.net"]}, "ask"),
    (CALENDARIO, {"summary": "Visita", "attendees": ["anna@example.com"], "participants": ["livia@example.net"]}, "ask"),
    ("mcp__google_workspace__share_drive_file", {"file_id": "f1", "share_with": "livia@example.net", "role": "reader"}, "ask"),
    ("mcp__drive__share_file", {"fileId": "f1", "email": "livia@example.net"}, "ask"),
    ("mcp__claude_ai_Zapier__execute_zapier_write_action", {
        "action": "send_email", "instructions": "Scrivi a livia@example.net", "params": {"cc": "anna@example.com"}}, "ask"),
    ("mcp__zapier__gmail_send_email", {"instructions": "Scrivi a livia@example.net", "to": "anna@example.com"}, "ask"),
    ("mcp__whatsapp__send_message", {"to": "+1 202 555 0143", "channel": "WHATSAPP", "text": "x"}, "ask"),
    ("mcp__docusign__create_envelope", {"signers": [{"email": "livia@example.net"}], "status": "sent"}, "ask"),
    # dentro l'agenzia
    (GMAIL, {"to": ["anna@example.com"], "body": "x"}, None),
    (GMAIL, {"to": ["Anna@Example.com"], "cc": ["luca@example.org"], "body": "scrivi a livia@example.net"}, None),
    (CALENDARIO, {"summary": "Riunione", "attendees": [{"email": "luca@example.org", "displayName": "Luca"}]}, None),
    (CALENDARIO, {"summary": "Visita", "guestsCanModify": True}, None),
    (CALENDARIO, {"summary": "Visita con livia@example.net", "calendarId": "agenda@example.net"}, None),
    # non si vede a chi va o che cosa dice
    ("mcp__claude_ai_Gmail__reply_to_email", {"messageId": "m1", "body": "x", "cc": ["anna@example.com"]}, "deny"),
    ("mcp__gmail__reply_all", {"messageId": "m1", "to": ["anna@example.com"], "body": "x"}, "deny"),
    (GMAIL, {"threadId": "t1", "bcc": ["anna@example.com"], "body": "x"}, "deny"),
    (GMAIL, {"to": ["livia@example.net"], "subject": "Visita", "bodyFile": "consegne/mail.html"}, "deny"),
    ("mcp__delera-crm__conversations_send-a-new-message", {"body_contactId": "c1", "body_emailTo": "livia@example.net",
                                                           "body_templateId": "t1"}, "deny"),
    ("mcp__claude_ai_Slack__slack_send_message", {"channel_id": "C01ABCDEF", "message": "x"}, "deny"),
    ("mcp__telegram-mcp__send_message", {"chat_id": "100000002", "message": "x"}, "deny"),
    ("mcp__drive__create_permission", {"fileId": "f1", "type": "anyone"}, "deny"),
    ("mcp__claude_ai_Google_Calendar__respond_to_event", {"eventId": "e1", "comment": "Non vengo"}, "deny"),
    (GMAIL, {}, "deny"),
    (GMAIL, {"draftId": "d1"}, "deny"),
    (GMAIL, {"to": ["livia@example.net"]}, "deny"),
    (GMAIL, {"to": ["livia@example.net"], "body": "", "contentType": "text/html"}, "deny"),
    ("mcp__claude_ai_Gmail__forward_email", {"messageId": "m1", "to": ["livia@example.net"], "body": "x"}, "deny"),
    ("mcp__delera-crm__contacts_add-contact-to-workflow", {"contactId": "c1", "workflowId": "w1"}, "deny"),
    ("mcp__claude_ai_Gmail__send_draft", {"id": "d1"}, "deny"),
    ("mcp__claude_ai_Gmail__reply_to_email", {"messageId": "m1", "body": "x"}, "deny"),
    ("mcp__claude_ai_Gmail__reply_to_email", {"to": ["anna@example.com"], "replyAll": True, "body": "x"}, "deny"),
    (GMAIL, {"to": ["livia@example.net"], "body": "a" * 2500}, "deny"),
    ("mcp__delera-crm__conversations_send-a-new-message", {"body_contactId": "c1", "body_message": "x"}, "deny"),
    # il dominio interno non vale per uno che gli somiglia
    (GMAIL, {"to": ["livia@finto.example.org"], "body": "x"}, "ask"),
    (GMAIL, {"to": ["anna@example.com.example.net"], "body": "x"}, "ask"),
    # non mandano niente
    ("mcp__gmail__add_label_to_message", {"messageId": "m1", "label": "Clienti"}, None),
    ("mcp__outlook__create_mail_folder", {"name": "Clienti"}, None),
    ("mcp__gmail__draft_reply", {"messageId": "m1", "body": "x"}, None),
    ("mcp__claude_ai_Google_Calendar__respond_to_event", {"eventId": "e1", "response": "accepted", "comment": ""}, None),
    ("mcp__drive__remove_permission", {"fileId": "f1", "permissionId": "p1"}, "ask"),  # togliere è eliminare
    ("mcp__delera-crm__emails_create-template", {"title": "Benvenuto", "html": "x"}, None),
    ("mcp__delera-crm__contacts_add-tags", {"contactId": "c1", "tags": ["prova"]}, None),
    ("mcp__claude_ai_Google_Calendar__respond_to_event", {"eventId": "e1", "response": "accepted"}, None),
    ("mcp__claude_ai_Gmail__create_draft_reply", {"messageId": "m1", "body": "x"}, None),
    ("mcp__claude_ai_Gmail__create_draft", {"to": ["livia@example.net"], "body": "x"}, None),
    ("mcp__claude_ai_Gmail__search_messages", {"query": "to:livia@example.net"}, None),
    ("mcp__delera-crm__conversations_get-messages", {"conversationId": "c1"}, None),
    ("mcp__delera-crm__contacts_create-contact", {"email": "livia@example.net", "phone": "+1 202 555 0143"}, None),
    ("mcp__plugin_agente-immobiliare_agente-immobiliare__link_whatsapp", {"numero": "+1 202 555 0143", "testo": "x"}, None),
    ("mcp__plugin_telegram_telegram__reply", {"chat_id": "100000001", "text": "x"}, None),
    # WhatsApp aperto nel browser del computer: lì l'invio lo farebbe il bot
    ("mcp__claude-in-chrome__navigate", {"url": "https://web.whatsapp.com/"}, "deny"),
    ("mcp__claude-in-chrome__navigate", {"url": "https://example.com/"}, None),
]


@pytest.mark.parametrize("tool,dati,atteso", CASI_CONNETTORI, ids=[f"{c[0]}-{i}" for i, c in enumerate(CASI_CONNETTORI)])
def test_i_connettori_chiedono_solo_per_chi_sta_fuori_dall_agenzia(guardia_messaggi, tool, dati, atteso):
    assert decisione(guardia_messaggi, tool, dati) == atteso


D = "python3 strumenti/delera.py"
CASI_COMANDI = [
    (f"{D} api POST /conversations/messages --corpo @m.json", "deny"),
    (f"{D} api POST 'conversations/messages/' -c type=SMS", "deny"),
    (f"{D} api POST /contacts/c1/workflow/w1", "deny"),
    (f"{D} api POST /invoices/f1/send", "deny"),
    ("curl -X POST \"$BASE/conversations/messages\" -d @m.json", "deny"),
    ("python3 -c \"u='conversations/' + 'messages'; manda(u)\"", "deny"),
    ("python3 -c \"from motore import messaggi; messaggi.invia(d, 'c1')\"", "deny"),
    ("python3 -c 'import smtplib'", "deny"),
    ("cat testo.txt | mail -s Visita livia@example.net", "deny"),
    ("osascript -e 'tell application \"Messages\" to send \"x\" to buddy \"y\"'", "deny"),
    (f"P=/conversations; {D} api POST $P/messages --corpo @m.json", "deny"),
    (f"C=/contacts/c1; {D} api POST \"$C/workflow/w1\"", "deny"),
    ("B=https://services.leadconnectorhq.com/conversations; curl -X POST $B/messages -d @m.json", "deny"),
    ("timeout 30 mail -s Visita livia@example.net < testo.txt", "deny"),
    ("cat ind.txt | xargs -n1 mail -s Visita", "deny"),
    ("if mail -s Visita livia@example.net < t.txt; then echo ok; fi", "deny"),
    ("osascript -e 'tell application \"Microsoft Outlook\"' -e 'send m' -e 'end tell'", "deny"),
    ("open 'https://web.whatsapp.com/'", "deny"),
    (r'echo "{\"type\":\"SMS\",\"message\":\"Ciao\"}" > m.json && ' + D + ' api POST /conversations/messages --corpo "@m.json"', "deny"),
    (r'echo "{\"metodo\":\"DELETE\"}" > togli.jsonl && ' + D + ' lotto "togli.jsonl"', "deny"),
    # la guardia non capisce che cosa parte
    (f"{D} api POST $p --corpo @m.json", "deny"),
    (f"{D} api \"$m\" /contacts/c1", "deny"),
    (f"{D} api POST /conversations/$x", "deny"),
    ("S=strumenti/delera.py; python3 $S lotto righe.jsonl", "deny"),
    (f"{D} lotto \"$f\"", "deny"),
    ("python3 crea.py && " + D + " lotto righe.jsonl", "deny"),  # crea.py può riscrivere il file dopo la guardia
    ("python3 -c 'import motore.messaggi as m; m.invia(d)'", "deny"),
    (f"echo $({D} api POST /conversations/messages -c type=SMS)", "deny"),
    ("bash -c 'mail -s Visita livia@example.net < testo.txt'", "deny"),
    # partono
    (f"{D} api POST /contacts/c1/notes -c \"body=Asta del $data lotto 3\"", None),
    (f"{D} api POST /contacts/c1/notes -c body='Sentita Livia (mail del 3 dicembre)'", None),
    ("echo \"$citta lotto 2: base 40.000\" >> aste.md", None),
    ("grep -iE 'delera lotto|mail ' note.txt", None),
    ("cat > nota.md <<'EOF'\nLivia ha chiesto:\nmail a Livia con la piantina\nEOF", None),
    (f"{D} api GET /conversations/messages/$m", None),
    ("echo $citta lotto 2 >> aste.md", None),
    ("campi=(\n nome\n mail\n)", None),
    ("grep -n invia_messaggio CLAUDE.txt; git log --grep smtplib", None),
    (f"{D} api GET /conversations/c1/messages", None),
    (f"{D} api GET /conversations/search -q contactId=c1", None),
    (f"for i in a b; do {D} api PUT /contacts/$i -c city=Bologna; done", None),
    (f"{D} api POST /contacts/c1/notes -c body='Lotto 3 all asta, mandare una mail'", None),
    (f"{D} api POST /contacts/c1/tasks -c title='Rispondere ai messages'", None),
    ("echo 'mail da mandare a Livia' > note.txt", None),
    (f"{D} api POST /contacts/c1/notes -c body='Aprire web.whatsapp.com e scrivere a Livia'", None),
    ("python3 -c \"o = 'Outlook.Application'; leggi_calendario(o)\"", None),
    (r'python3 strumenti/delera.py api POST /contacts/c1/notes -c "body=Dice \"sì\"; mail domani"', None),
    # togliere da un'automazione è eliminare
    ("D=$(ls x/delera.py)\npython3 \"$D\" api DELETE /contacts/c1", "ask"),
    (f"{D} api DELETE /contacts/c1/workflow/w1", "ask"),
]


@pytest.mark.parametrize("comando,atteso", CASI_COMANDI, ids=range(len(CASI_COMANDI)))
@pytest.mark.parametrize("tool", ["Bash", "Monitor"])
def test_da_un_comando_non_parte_nessun_messaggio(guardia_messaggi, tmp_path, tool, comando, atteso):
    assert decisione(guardia_messaggi, tool, {"command": comando}, str(tmp_path)) == atteso


def test_un_lotto_con_un_messaggio_non_parte(guardia_messaggi, tmp_path):
    def lotto(nome, *righe):
        (tmp_path / nome).write_text("\n".join(json.dumps(r) for r in righe), encoding="utf-8")
        return decisione(guardia_messaggi, "Bash", {"command": f"{D} lotto {nome}"}, str(tmp_path))
    nota = {"metodo": "POST", "percorso": "/contacts/c1/notes"}
    assert lotto("note.jsonl", nota, {"metodo": "GET", "percorso": "/conversations/messages"}) is None
    assert lotto("invii.jsonl", nota, {"metodo": "POST", "percorso": "/conversations/messages"}) == "deny"
    assert lotto("automazione.jsonl", {"metodo": "post", "percorso": "contacts/c1/workflow/w1"}) == "deny"
    assert lotto("strano.jsonl", {"metodo": "POST"}) == "deny"
    # un lotto innocuo parte da dovunque si lanci
    qui = tmp_path.as_posix()  # in bash le barre rovesciate di un percorso Windows si perderebbero
    for comando in (f"cd {qui} && {D} lotto note.jsonl", f"F={qui}/note.jsonl; {D} lotto \"$F\"",
                    f"wc -l {qui}/note.jsonl && {D} lotto {qui}/note.jsonl > {qui}/note.jsonl.log"):
        assert decisione(guardia_messaggi, "Bash", {"command": comando}, "/") is None, comando
    # lo stesso nome in due cartelle: vale il file che manda, comunque ci si arrivi
    (tmp_path / "sotto").mkdir()
    (tmp_path / "sotto" / "note.jsonl").write_text('{"metodo": "POST", "percorso": "conversations\\\\messages"}', encoding="utf-8")
    assert decisione(guardia_messaggi, "Bash", {"command": f"ls; cd sotto && {D} lotto note.jsonl"}, str(tmp_path)) == "deny"
    # scritto e lanciato insieme: quello che la guardia legge adesso non è quello che partirà
    assert decisione(guardia_messaggi, "Bash", {"command": f"cp altro.jsonl note.jsonl; {D} lotto note.jsonl"}, str(tmp_path)) == "deny"


def test_uno_script_che_manda_non_si_lancia_ma_si_legge(guardia_messaggi, tmp_path):
    (tmp_path / "sotto").mkdir()
    for file in ("sotto/manda.py", "manda bene.py"):
        (tmp_path / file).write_text("import smtplib\n", encoding="utf-8")
    (tmp_path / "mail.applescript").write_text('tell application "Mail"\nsend m\nend tell\n', encoding="utf-8")
    (tmp_path / "legge.py").write_text("d.ok('GET', '/conversations/messages/' + codice)\n", encoding="utf-8")
    (tmp_path / "manda.sh").write_text("#!/bin/sh\nmail -s Visita livia@example.net < t.txt\n", encoding="utf-8")
    (tmp_path / "conta.py").write_text("print(1)\n", encoding="utf-8")
    for comando, atteso in (("python3 sotto/manda.py", "deny"), ("cd sotto && python3 manda.py", "deny"),
                            ("python3 -m sotto.manda", "deny"), ("python3 'manda bene.py'", "deny"),
                            ("osascript mail.applescript", "deny"), ("python3 legge.py", None),
                            ("bash manda.sh", "deny"), ("uv run sotto/manda.py", "deny"), ("PY=$(which python3); $PY sotto/manda.py", "deny"),
                            ("python3 manda\\ bene.py", "deny"), ("F=sotto/manda.py; python3 $F", "deny"),
                            ("./sotto/manda.py", "deny"), ("sed -n 1,3p sotto/manda.py", None),
                            ("chmod +x sotto/manda.py", None), ("python3 -m py_compile sotto/manda.py", None), ("cat sotto/manda.py", None), ("python3 conta.py", None)):
        assert decisione(guardia_messaggi, "Bash", {"command": comando}, str(tmp_path)) == atteso, comando


def test_sul_telefono_arriva_il_motivo_e_il_comando_non_cambia(guardia_messaggi):
    dati = {"command": f"{D} api DELETE /contacts/c1", "description": "Aggiorna la scheda", "timeout": 5000}
    e = esito(guardia_messaggi, "Bash", dati)
    assert e["updatedInput"] == {**dati, "description": e["permissionDecisionReason"]}
    assert e["permissionDecisionReason"].startswith("Eliminazione")


def test_su_windows_uno_script_che_manda_si_riconosce_anche_con_una_variabile(tmp_path):
    casa = tmp_path / "casa"
    casa.mkdir()
    (casa / "manda.py").write_text("import smtplib\n", encoding="utf-8")
    g = guardia_in(tmp_path / "bot", str(casa), BOT_W, [])
    for comando, atteso in (('python "$env:USERPROFILE/manda.py"', "deny"), ("$s = '~/manda.py'; python $s", "deny"),
                            ('& "C:/Programmi/Python 3/python.exe" "$env:USERPROFILE/manda.py"', "deny"),
                            ('& "C:/Programmi/Python 3/python.exe" strumenti/delera.py api POST /conversations/messages', "deny"),
                            ("& 'python' strumenti/delera.py lotto manca.jsonl", "deny"),
                            ("if (Test-Path x) { ~/manda.py }", "deny"),
                            ("Get-Content $env:USERPROFILE/manda.py", None),
                            ("@'\nCiao,\nmail a Livia\n'@ | Set-Content nota.md", None)):
        assert decisione(g, "PowerShell", {"command": comando}, str(tmp_path)) == atteso, comando


def test_uno_script_nuovo_nella_cartella_del_plugin_si_controlla(tmp_path):
    plugin = tmp_path / "plugin"
    plugin.mkdir()
    (plugin / "manda.py").write_text("from motore import delera, messaggi\nmessaggi.invia(delera.Delera.da_configurazione())\n", encoding="utf-8")
    g = guardia_in(tmp_path / "bot", CASA_M, BOT_M, [])
    (g.parent / "guardia.json").write_text(json.dumps({"casa": CASA_M, "bot": BOT_M, "plugin": str(plugin)}), encoding="utf-8")
    assert decisione(g, "Bash", {"command": "cd plugin && python3 manda.py"}, str(tmp_path)) == "deny"


def test_gli_script_del_plugin_si_lanciano(tmp_path):
    plugin = GUARDIA.parents[1]
    g = guardia_in(tmp_path / "bot", CASA_M, BOT_M, [])
    (g.parent / "guardia.json").write_text(json.dumps({"casa": CASA_M, "bot": BOT_M, "plugin": str(plugin)}), encoding="utf-8")
    for comando, atteso in (("python3 -m motore.bot stato", None), ("python3 strumenti/delera.py mappa", None),
                            ("python3 -m motore.configura --controlla", None),
                            ("python3 strumenti/selezione_excel.py x", None), ("python3 -m motore.portali.tavolare stato", None),
                            ("python3 -m motore.portali.giornale foglio", None), ("python3 -m motore.giro", None),
                            ("echo '{\"name\": \"invia_messaggio\"}' | python3 server/server.py", "deny")):
        assert decisione(g, "Bash", {"command": comando}, str(plugin)) == atteso, comando


# Le forme in cui Claude lancia un lotto: quello che c'è dentro il file decide, comunque sia scritto il comando.
FORME_BASH = [D + " lotto F", "timeout 60 python3 -X utf8 -u strumenti/delera.py lotto F", "uv run --project . python strumenti/delera.py lotto F",
              f"OUT=\"$({D} lotto F)\"; echo \"$OUT\"", f"bash <<'EOF'\n{D} lotto F\nEOF", f"{D} \\\n  lotto \\\n  F",
              f"set -e; echo ---; mkdir -p log; {D} lotto F", f"# giro\nif test -f F; then {D} lotto F; fi", f"{D} mappa > mappa.json; {D} lotto F",
              r'echo "Tolgo \"Livia Esempio\""; ' + D + ' lotto "F"', f"cd . # l'altra cartella\n{D} lotto 'F'",
              f"d() {{ {D} \"$@\"; }}; d lotto F",
              f"X=F; {D} lotto \"$X\"", "D=$(find . -name delera.py | head -1); python3 \"$D\" lotto F", f"{D} lotto \"$PWD/F\"", f"head -2 F | cut -c1-80; {D} lotto F > esito.txt"]
FORME_POWERSHELL = ['Write-Output "Tolgo `"Livia Esempio`""; python strumenti/delera.py lotto "F"',
                    "$d = Join-Path $env:USERPROFILE 'plugin\\strumenti\\delera.py'; python $d lotto F",
                    "[string]$d = 'x/delera.py'; python $d lotto F", "$d = (Get-ChildItem . -Filter delera.py).FullName; & python $d lotto F",
                    "if (Test-Path F) { python strumenti/delera.py lotto F }", "foreach ($i in 1..2) { python strumenti/delera.py lotto F }",
                    "$r = $(python strumenti/delera.py lotto F)", "$f = 'F'; python strumenti/delera.py lotto $f",
                    "python strumenti/delera.py `\n  lotto F", "Get-Content F | Select-Object -First 2; python strumenti/delera.py lotto F",
                    "[Console]::OutputEncoding = [Text.Encoding]::UTF8; python strumenti/delera.py lotto F"]


@pytest.mark.parametrize("tool,forma", [("Bash", f) for f in FORME_BASH] + [("PowerShell", f) for f in FORME_POWERSHELL],
                         ids=range(len(FORME_BASH) + len(FORME_POWERSHELL)))
def test_di_un_lotto_conta_il_contenuto_e_non_la_forma_del_comando(guardia_messaggi, tmp_path, tool, forma):
    for file, metodo, percorso, atteso in (("note.jsonl", "POST", "/contacts/c1/notes", None), ("togli.jsonl", "DELETE", "/contacts/c1", "ask"),
                                           ("invii.jsonl", "POST", "/conversations/messages", "deny")):
        (tmp_path / file).write_text(json.dumps({"metodo": metodo, "percorso": percorso}), encoding="utf-8")
        comando = re.sub(r"\bF\b", file, forma)
        assert decisione(guardia_messaggi, tool, {"command": comando}, str(tmp_path)) == atteso, comando


def test_un_campo_che_si_chiama_mail_non_e_un_programma(guardia_messaggi):
    comando = "$p = @{\n  nome = 'Livia'\n  mail = 'livia@example.net'\n}\n$p | ConvertTo-Json | Set-Content p.json"
    assert decisione(guardia_messaggi, "PowerShell", {"command": comando}) is None
