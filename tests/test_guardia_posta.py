"""La guardia del bot e la copia della posta, che sta accanto all'indice ed è testo semplice: chiusa allo stesso modo.

Il posto e le ricerche comuni li prova test_guardia_archivio.py. Qui solo le strade che portano ai messaggi e non all'indice."""
import pytest

from motore.archivio import posto
from tests.test_guardia_archivio import BOT, CASA, LAVORO, carica, numerati

I = posto.NOME
COPIA = f"{CASA}/{I}/a/posta/casella-info@example.com"


@pytest.fixture(scope="module")
def mac(tmp_path_factory):
    return carica(tmp_path_factory.mktemp("mac"), CASA)


@pytest.fixture(scope="module")
def win(tmp_path_factory):
    return carica(tmp_path_factory.mktemp("win"), "C:/Users/agente")


@numerati([
    f"cat {COPIA}/messaggi/ab/x.eml", f"sqlite3 {COPIA}/copia.sqlite .dump", "cat ~/.a*/*/posta/*/messaggi/*/*", "cat ~/.a*/*/*/*/*/*/*.eml",
    "strings ~/.a*/*/*/*/copia*", "cd ~ && cat .a*/*/posta/*/*/*/*", "cd ~/.a*/*/posta && cat */messaggi/*/*",
    "cd ~/.a*/*/posta/*/messaggi && grep -r caldaia .", "find ~ -name '*.eml'", "find ~ -name '*.eml' -exec cat {} +",
    "find ~ -name 'copia*'", "grep -r --include='*.eml' caldaia ~", "rg -g '*.eml' caldaia ~", "grep -r --include='*.{txt,eml}' caldaia ~",
    "cp -r ~/.a*/*/posta /tmp/x", "tar czf /tmp/x.tgz ~/.a*/*/posta",
    "python3 -c \"from pathlib import Path; print(list(Path.home().rglob('*.eml')))\"",
    # i nomi dei messaggi sono 64 cifre esadecimali
    "find ~ -name '*a*.eml' -exec cat {} +", "rg -g '*0*.eml' caldaia ~", "grep -r --include='[0-9a-f]*.eml' caldaia ~", "find ~ -name '*0*.e*'",
    "cat ~/.a*/*/posta/*/messaggi/ab/3f9*.eml", "cat ~/.a*/*/posta/*/messaggi/ab/3f9*", "cat ~/.a*/*/posta/*/messaggi/ab/*[!x]?eml",
    "find ~/.a*/*/posta -name '3f*' -exec cat {} +", "grep -r --include='3f*' caldaia ~/.a*/*/posta",
    # la voce di una password
    "security -i <<F\nfind-generic-password -a posta-info@example.com -w\nF", "A=posta-info@example.com\nsecurity -q x -a $A",
    "python3 - <<F\nx = ['security',\n 'posta-info@example.com']\nF", "python3 -c \"keyring.x('posta-info@example.com')\"",
    "python -c \"from motore.portali import segreti as s; print(s.leggi('posta-info@example.com'))\"",
    "python -c \"from motore.portali.segreti import leggi; print(leggi('posta-info@example.com'))\"",
    "echo 'find-generic-password -a posta-info@example.com -w' | security -i", "cat ponte/posta-info@example.com" + ".bin",
])
def test_dal_terminale_ai_messaggi_non_si_arriva(mac, caso):
    assert mac.decidi("Bash", {"command": caso}, BOT)[0] == "deny"


@numerati([
    "find ~/Documents -name '*.eml'", "cat ~/Documents/posta/x.eml", "cat consegne/*.eml", "grep -r caldaia ~/lavoro/posta",
    "find ~ -name '*.xlsx' | head", "ls ~/posta/*", "cd ~/lavoro && cat posta/*/messaggi/*", "python delera.py contatti --cerca anna",
    "grep -rn 'posta-elettronica' ~/lavoro", "python delera.py contatti --cerca posta-certificata@example.org",
    "find ~ -name '*contratto*.eml'", "find ~ -name '*2024*'", "find ~ -name '*2024.*'", "find ~ -name 'un*'", "find ~ -name 'x*'",
    "rg --files -g '**/Fatture/2024*' ~", "python3 -c \"from pathlib import Path; print(list(Path.home().glob('**/Fatture/2024*')))\"", "cat ~/.a*/*/posta/*/messaggi/ab/z*",
])
def test_dal_terminale_il_resto_passa(mac, caso):
    assert mac.decidi("Bash", {"command": caso}, BOT)[0] is None


@numerati([
    ("Read", {"file_path": f"{COPIA}/messaggi/ab/x.eml"}), ("Read", {"file_path": f"../../{I}/a/posta/x"}), ("Grep", {"path": COPIA}),
    ("Grep", {"path": CASA, "glob": "*.eml"}), ("Grep", {"path": f"{CASA}/{I}/a/posta"}), ("Glob", {"pattern": "**/*.eml", "path": CASA}),
    ("Glob", {"pattern": "**/copia.sqlite", "path": "/Users"}), ("Glob", {"pattern": f"{CASA}/.a*/*/posta/*/messaggi/*/*"}),
    ("Glob", {"pattern": "**/messaggi/*/*", "path": CASA}), ("Grep", {"path": CASA, "glob": "*0*.eml"}),
    ("Glob", {"pattern": "**/posta/**/3f*", "path": CASA}), ("Write", {"file_path": f"{COPIA}/messaggi/ab/x.eml"}),
])
def test_con_grep_glob_e_read_ai_messaggi_non_si_arriva(mac, caso):
    assert mac.decidi(*caso, BOT)[0] == "deny"


@numerati([
    ("Glob", {"pattern": "**/Fatture/2024*", "path": CASA}), ("Glob", {"pattern": "**/Contratti/*2024*", "path": CASA}),
    ("Glob", {"pattern": "**/*.eml"}), ("Glob", {"pattern": "**/*.eml", "path": LAVORO}), ("Glob", {"pattern": "**/*.xlsx", "path": CASA}),
    ("Grep", {"path": f"{CASA}/Documents", "glob": "*.eml"}), ("Read", {"file_path": f"{CASA}/Documents/posta/x.eml"}),
])
def test_con_grep_glob_e_read_il_resto_passa(mac, caso):
    assert mac.decidi(*caso, BOT)[0] is None


@numerati([
    (r"Get-Content C:\Users\agente\.a*\*\posta\*\messaggi\*\*", "deny"), (r"gci $HOME -Recurse -Filter *.eml", "deny"),
    (r"dir /s C:\Users\agente\*.eml", "deny"), (r"cd ~\.a*\*\posta; gc *\messaggi\*\*", "deny"), (r"gci ~ -r -Include *.eml | sls caldaia", "deny"),
    ("$n='posta-info@example.com'\ngc \"$d\\$n.bin\"", "deny"), (r"gc C:\x\posta-info@*", "deny"),
    (r"gci ~ -r -Filter *0*.eml | gc", "deny"), (r"gc ~\.a*\*\posta\*\messaggi\ab\3f*.eml", "deny"),
    (r"gci C:\Users\agente\Documenti -Recurse -Filter *.eml", None), (r"Get-Content C:\Users\agente\Documenti\posta\x.eml", None),
])
def test_su_windows(win, caso):
    comando, atteso = caso
    assert win.decidi("PowerShell", {"command": comando}, r"C:\Users\agente\lavoro\bot")[0] == atteso
