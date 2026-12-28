"""Il controllo dei dati personali: cosa trova, cosa lascia passare, e l'hook che ferma un push vero.

I valori sono inventati e composti qui a pezzi: scritti interi, il controllo fermerebbe questo file.
"""
import base64
import html
import importlib.util
import io
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import time
import zipfile

import pytest

from tests import documenti_finti as finti

RADICE = pathlib.Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("controlla_dati", RADICE / "strumenti" / "controlla_dati.py")
dati = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dati)


def u(*pezzi: str) -> str:
    return "".join(pezzi)


CF = u("BNCLRA", "85C41", "F205X")
EMAIL = u("laura", "@", "kwzqbianchi", ".example")
CELL = u("300", "5551234")
TIPI = {
    "codice fiscale": [CF, CF.lower(), u("BNCLRA", "UR", "CQM", "F", "NLR", "X"), u("cf=", CF, ";")],
    "partita IVA o codice fiscale numerico": [u("P.IVA 0123", "4567897"), u("Partita IVA: IT0123", "4567897"), u('"vat_id": "0123', "4567897", '"'),
                                              u("codice fiscale 9", "0012345678")],
    "IBAN": [u("IT60X", "0542811101", "000000123456")],
    "email": [EMAIL, u("mailto:", EMAIL), u("laura%40", "kwzqbianchi.example"), u("laura&#64;", "kwzqbianchi.example"), u("laura\\u0040", "kwzqbianchi.example")],
    "cellulare": [CELL, u("+39 ", CELL), u("0039", CELL), u("300 ", "555 1234"), u("300", "-5551234"), u("300.", "555.12.34"),
                  u("https://wa.me/39", CELL).replace("39300", "+39300"), u('"phone": "', CELL, '"'), u("tel:", CELL)],
    "telefono fisso": [u("+39 01", "0 0555123"), u("Tel. 01", "0/0555123"), u('"phone": "01', "00555123", '"')],
    "IP pubblico": [u("93.184", ".216.34"), u('"clientIp": "', "93.184", '.216.34"')],
    "chiave o token": [u("sk-ant-", "api03-", "a1B2" * 6), u("ghp_", "a1B2" * 9), u("github_pat_", "a1B2" * 9), u("AKIA", "ABCD" * 4),
                       u("AIza", "a1B2c" * 7), u("pit-", "12345678-1234-1234-1234-", "1234567890ab"), u("123456789:", "a1B2c" * 7),
                       u("-----BEGIN RSA ", "PRIVATE KEY-----"), u("eyJhbGciOiJIUzI1NiJ9.", "eyJzdWIiOiIxMjM0In0.", "a1B2" * 6), u("Authorization: Bearer ", "a1B2" * 9)],
    "password o segreto in un campo": [u('"ftp_pass', 'word": "12345678"'), u('"client_sec', 'ret": "abcd1234"'), u('"smtp_pass', 'wd": 4826193')],
    "percorso con il nome dell'utente": [u("/Users/", "laura/Desktop"), u("C:\\Users\\", "laura\\Desktop"), u("C:\\\\Users\\\\", "laura\\\\x"), u("C:/Users/", "laura/x"),
                                         u("/home/", "laura/.ssh"), u("C--Users-", "laura-lavoro")],
    "dato catastale": [u('<span data-pvp-datiCatastali-partic', 'ella="">4321</span>')],
    "nome di persona o agenzia in un campo": [u('"first_na', 'me": "Laura"'), u('"last_na', 'me":"Bianchi"'), u('<span class="soggetto-n', 'ome">Laura</span>'),
                                              u('<div class="x soggetto-cogn', 'ome">\n Bianchi </div>'), u('"agentNa', 'me": "Laura Bianchi"'), u("{'cogno", "me': 'Bianchi'}"),
                                              u('"adverti', 'ser": {"id": "7", "name": "Case Bianchi"}'), u('"@type":"Per', 'son","name":"Laura Bianchi"'),
                                              u('alt="Immagine profilo ', 'Laura Bianchi"'), u('<input name="cognome" type="text" value="', 'Bianchi">'),
                                              u('<img class="Logo_image__x" alt="', 'Case Bianchi">'), u('"slug": "casa-sn', 'c-di-laura-bianchi-77"'),
                                              u('href="/pro/', 'case-bianchi/"'), u("/agenzia-immobiliare/", "case-bianchi-123"),
                                              u("/vetrina/immobiliare/", "casebianchi123/"), u("/agenzie/", "case-bianchi-1234/")],
}


@pytest.mark.parametrize("tipo, testo", [(t, x) for t, tt in TIPI.items() for x in tt])
def test_trova_ogni_tipo_e_dice_la_riga(tipo, testo):
    assert (3, tipo) in dati.trova(f"uno\ndue\n{testo}\nquattro"), testo


def test_i_nomi_delle_prove_su_github_non_mostrano_valori():
    esito = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q", "tests"], cwd=RADICE, capture_output=True,
                           text=True, encoding="utf-8", env={**os.environ, "CI": "true", "PYTHONIOENCODING": "utf-8"})
    assert esito.returncode == 0 and "test_trova_ogni_tipo_e_dice_la_riga[tipo" in esito.stdout
    assert dati.trova(esito.stdout) == []


@pytest.mark.parametrize("tipo", [t for t in TIPI if t != "percorso con il nome dell'utente"])
def test_trova_anche_nel_json_annidato_di_un_har(tipo):
    dentro = json.dumps({"props": json.dumps({"corpo": f"a\n{TIPI[tipo][0]}\nb"})})
    har = json.dumps({"log": {"entries": [{"response": {"content": {"text": f"<script>{dentro}</script>"}}}]}})
    assert tipo in {t for _, _, t in dati.controlla_dati("x.har", har.encode())}


def test_trova_nel_contenuto_base64_di_un_har():
    corpo = base64.b64encode(f"scrivi a {EMAIL}".encode()).decode()
    har = json.dumps({"log": {"entries": [{"response": {"content": {"encoding": "base64", "text": corpo}}}]}})
    assert dati.controlla_dati("x.har", har.encode()) == [("x.har (base64)", 1, "email")]


def test_trova_un_nome_nel_payload_di_nuxt():
    payload = json.dumps([{"agencyName": 1, "prezzo": 2}, u("Case ", "Bianchi"), 100])
    assert dati.trova(f'<script id="__NUXT_DATA__" type="application/json">{payload}</script>') == [(1, "nome di persona o agenzia in un campo")]


@pytest.mark.parametrize("campo", [u("conto_di_prova_ftp_pass", "word"), u("ftpPass", "word"), u("ftp_p", "wd"), u("ftp_import_user_pa", "ss"),
                                   u("smtp_pass", "wd"), u("access", "Token"), u("auth_to", "ken"), u("client_sec", "ret"), u("api", "Key"), u("to", "ken"), u("csrf_to", "ken"),
                                   u("importPa", "ss"), u("pass", "word2"), u("access_", "key"), u("ps", "w")])
@pytest.mark.parametrize("valore", ["cavalloblu", "zq7w", "48261937", "mela verde 9", "a&b<9/z!", "Inventata77xK"])
def test_trova_una_credenziale_in_un_campo_annidato(campo, valore):
    oggetto = json.dumps({"annunci": [{"agenzia": {"conto": {campo: valore}}}]})
    har = {"log": {"entries": [{"response": {"content": {"encoding": "base64", "text": base64.b64encode(oggetto.encode()).decode()}}}]}}
    for nome, testo in {"x.json": oggetto, "y.json": json.dumps({"p": json.dumps({"q": oggetto})}), "x.har": json.dumps(har),
                        "x.html": f'<p data-x="{html.escape(oggetto)}">', "y.html": f"self.__next_f.push([1,{json.dumps(oggetto)}])",
                        "z.html": f'<script id="__NUXT_DATA__" type="application/json">{json.dumps([{campo: 1}, valore])}</script>',
                        "x.py": f'{campo} = "{valore}"'}.items():
        trovati = dati.controlla_dati(nome, testo.encode())
        assert trovati, nome
        assert not any(valore in str(t) for t in trovati)


def test_trova_la_password_in_un_indirizzo_e_in_un_file_di_ambiente():
    assert dati.trova(u("ftp://utente:", "cavallo9blu@ftp.sito.test/x")) == [(1, "password o segreto in un campo")]
    for riga in ("{}=cavallo9blu", "{}=cavallo9blu\r", "  export {}=cavallo9blu  # nota"):
        assert dati.trova("A=1\n" + riga.format(u("FTP_PASS", "WORD")) + "\nB=2") == [(2, "password o segreto in un campo")]


@pytest.mark.parametrize("forma", [
    '{{"name": "{}", "value": "cavallo9blu"}}', '{{"value": "cavallo9blu", "name": "{}"}}', "utente=anna&{}=cavallo9blu", "https://sito.test/x?{}=cavallo9blu",
    'd["{}"] = "cavallo9blu"', '{}: str = "cavallo9blu"', 'const {}: string = "cavallo9blu"', '${} = "cavallo9blu"', '{} = f"cavallo9blu"', "{} = `cavallo9blu`",
    "{}: 'cavallo9blu'", "<{0}>cavallo9blu</{0}>", '<input name="{}" value="cavallo9blu">', '<input value="cavallo9blu" type="{}">',
    '<input type="hidden" id="x" name="_{}" value="cavallo9blu">', '<meta name="x-{}" content="cavallo9blu">', '"text": "{}=cavallo9blu&utente=anna"',
    "login[{}]=cavallo9blu", "a=1&login%5B{}%5D=cavallo9blu", "login.{}=cavallo9blu", 'form-data; name="{}"\r\n\r\ncavallo9blu\r\n--', '<input name="login[{}]" value="cavallo9blu">',
    '<input value="cavallo9blu" name="modulo[x][_{}]">', u("Coo", "kie: sessione=cavallo9blu; {}=1"), u('{{"Coo', 'kie": "sessione=cavallo9blu", "x": "{}"}}'), u("Coo", "kie: a=1; {}=cavallo9blu"),
    '{{"{}": ["cavallo9blu"]}}', '{{"{}Confirm": "cavallo9blu"}}', '{{"{}_hash": "cavallo9blu"}}', '{{"{}": "a\\"b9blu"}}', '{{"{}": "approvata"}}'])
def test_trova_una_credenziale_in_ogni_scrittura(forma):
    assert {t for _, t in dati.trova(forma.format(u("pass", "word")))} == {"password o segreto in un campo"}


def test_trova_la_password_dentro_l_intestazione_di_accesso():
    assert dati.trova(u("Authorization: Bas", "ic Y2F2YWxsbzpibHU=")) == [(1, "password o segreto in un campo")]


@pytest.mark.parametrize("nome, valore", [("Authorization", u("Bas", "ic Y2F2YWxsbzpibHU=")), ("authorization", u("Bear", "er cavallo9blu")),
                                          ("Cookie", "sessione=cavallo9blu"), ("Set-Cookie", "sessione=cavallo9blu; Path=/")])
def test_trova_la_credenziale_in_un_intestazione_di_un_har(nome, valore):
    har = json.dumps({"log": {"entries": [{"request": {"headers": [{"name": nome, "value": valore}]}}]}})
    assert "password o segreto in un campo" in {t for _, _, t in dati.controlla_dati("x.har", har.encode())}


@pytest.mark.parametrize("campo, valore, tipo", [(u("ftp_pass", "word"), "cavallo9blu", "password o segreto in un campo"), (u("ftp_pass", "word"), 48261937, "password o segreto in un campo"),
                                                 ("agencyName", u("Case ", "Bianchi"), "nome di persona o agenzia in un campo")])
def test_legge_il_payload_di_nuxt_salvato_dentro_un_har(campo, valore, tipo):
    pagina = f'<script id="__NUXT_DATA__" type="application/json">{json.dumps([{campo: 1}, ["Ref", 2], valore])}</script>'
    har = json.dumps({"log": {"entries": [{"response": {"content": {"text": pagina}}}]}})
    assert tipo in {t for _, _, t in dati.controlla_dati("x.har", har.encode())}


def test_legge_il_corpo_in_piu_parti_e_l_elenco_dei_cookie_di_un_har():
    corpo = 'form-data; name="{}"\r\n\r\ncavallo9blu\r\n--x'.format(u("pass", "word"))
    for richiesta in ({"postData": {"text": corpo}}, {"cookies": [{"path": "/", "name": "sessione", "value": "cavallo9blu"}]}):
        har = json.dumps({"log": {"entries": [{"request": richiesta}]}})
        assert "password o segreto in un campo" in {t for _, _, t in dati.controlla_dati("x.har", har.encode())}


def test_un_interruttore_nel_payload_di_nuxt_non_e_una_credenziale():
    pagina = json.dumps([{u("show", "Password"): 1}, True])
    assert dati.trova(f'<script id="__NUXT_DATA__" type="application/json">{pagina}</script>') == []


def test_una_riga_di_soli_spazi_non_blocca_il_controllo():
    inizio = time.monotonic()
    dati.trova(u("pass", "word:") + " " * 100_000 + "x")
    assert time.monotonic() - inizio < 10


def test_un_dato_nel_nome_del_file_non_si_stampa(tmp_path, capsys):
    dentro = io.BytesIO()
    with zipfile.ZipFile(dentro, "w") as z:
        z.writestr(f"visura-{CF}.txt", EMAIL)
    trovati = dati.controlla_dati("docs/x.zip", dentro.getvalue()) + dati.controlla_dati(f"docs/{CF}.txt", EMAIL.encode())
    assert dati.racconta(trovati, "x", False) == 1
    uscita = capsys.readouterr().out
    assert CF not in uscita and "docs/x.zip![nome nascosto]:1: email" in uscita and "docs/[nome nascosto]:1: email" in uscita


def test_apre_i_file_di_office_e_legge_l_autore():
    import openpyxl
    libro = openpyxl.Workbook()
    libro.active["A1"] = EMAIL
    libro.properties.creator = u("Laura ", "Bianchi")
    uscita = io.BytesIO()
    libro.save(uscita)
    tipi = {t for _, _, t in dati.controlla_dati("foglio.xlsx", uscita.getvalue())}
    assert {"email", "nome di persona o agenzia in un campo"} <= tipi


def test_un_file_illeggibile_o_un_archivio_rotto_ferma():
    assert "non sa leggere" in dati.controlla_dati("foto.png", b"\x89PNG\r\n\x1a\n\0\0\0\r")[0][2]
    assert dati.controlla_dati("x.zip", b"PK\x03\x04rotto")[0][2] == "archivio illeggibile"
    dentro = io.BytesIO()
    with zipfile.ZipFile(dentro, "w") as z:
        z.writestr("nota.txt", CF)
    assert dati.controlla_dati("x.zip", dentro.getvalue()) == [("x.zip!nota.txt", 1, "codice fiscale")]


def test_un_pdf_si_legge():
    assert "email" in {t for _, _, t in dati.controlla_dati("x.pdf", finti.pdf("Prima pagina", EMAIL))}
    autore = finti.componi(finti.pagina("", "Prima pagina"), altri={1000: f"<</Author({EMAIL})>>".encode()}, coda="/Info 1000 0 R")
    assert "email" in {t for _, _, t in dati.controlla_dati("x.pdf", autore)}
    voci = {1000 + n: f"<</Title(Capitolo)/Parent {999 + n} 0 R/First {1001 + n} 0 R/Last {1001 + n} 0 R/Count 1>>".encode() for n in range(20)}
    segnalibro = finti.componi(finti.pagina("", "Prima pagina"), catalogo="/Outlines 1000 0 R",
                               altri=voci | {1020: f"<</Title({EMAIL})/Parent 1019 0 R>>".encode()})
    assert "email" in {t for _, _, t in dati.controlla_dati("x.pdf", segnalibro)}
    assert dati.controlla_dati("x.pdf", finti.pdf("Prima pagina")) == []


IN_LINEA = "q 90 0 0 90 0 0 cm BI /W 1 /H 1 /CS /G /BPC 8 ID x EI Q"


@pytest.mark.parametrize("contenuto", [
    finti.scansione("x"),
    finti.componi(finti.pagina("", "Prima pagina", figura=finti.immagine("x"))),
    finti.componi(finti.pagina("", "Prima pagina", figura=finti.immagine("x"))).replace(b"/Subtype/Image", b"/Subtype/#49mage"),
    finti.componi(finti.pagina(IN_LINEA, "Prima pagina")),
    finti.commentato("Prima pagina", "<</Type/Annot/Subtype/Text/Rect[60 600 80 620]/Contents(nota)>>"),
    finti.componi(finti.pagina("", "Prima pagina"), altri={1000: b"<</FT/Tx/T(campo)/V(nota)>>"}, catalogo="/AcroForm<</Fields[1000 0 R]>>"),
    finti.componi(finti.pagina("", "Prima pagina"), altri={1000: b"<</Type/Filespec/F(nota.txt)/EF<</F 1001 0 R>>>>", 1001: finti._flusso("", b"x")},
                  catalogo="/Names<</EmbeddedFiles<</Names[(nota.txt)1000 0 R]>>>>"),
    finti.componi(finti.pagina("", "Prima pagina"), altri={1000: finti._flusso("/Type/Metadata/Subtype/XML", b"<x/>")}, catalogo="/Metadata 1000 0 R"),
    finti.componi(finti.pagina("", "Prima pagina"), altri={1000: finti._flusso("/Subtype/XML", b"<x/>")}, catalogo="/Metadata 1000 0 R"),
    finti.pdf_con_password(),
], ids=["scansione", "immagine non disegnata", "immagine con il nome in codice", "immagine nel disegno", "commento", "campo", "allegato", "metadati XMP", "metadati XMP senza tipo", "password"])
def test_un_pdf_con_altro_oltre_al_testo_ferma(contenuto):
    assert "non sa leggere" in dati.controlla_dati("x.pdf", contenuto)[0][2]


@pytest.mark.parametrize("testo", [
    'data-ad-slot="3941234567"', '"id": 3006512345', '{"3006512345": 1}', "/annunci/3006512345", "rif. 3006512345", "13.3006512345",
    '<path d="M320 240 320 2400"/>', "prezzo 345.000 euro", "333, 100, 2000", "000 0000000", "Tel. 000 0000000",
    "Chrome/158.0.0.0 Safari", "versione 2.14.3.1", "127.0.0.1", "192.168.1.10", "0.0.0.0", "8.8.8.8",
    "anna@example.com", "email@esempio.invalid", "noreply@anthropic.com", "logo@2x.png", "git@github.com:x/y.git",
    "XXXXXX00X00X000X", "P.IVA 00000000000", u("asta 0123", "4567897"), "/Users/<utente>/x", "/Users/agente/x", "/api/users/auth", r"C:\Users\agente",
    '"first_name": "Nome"', '"agencyName": "Agenzia Esempio 3"', '"cognome": cognome', '"agent_name": ""', "'referente': None",
    '"password": "esempio"', "Password dimenticata?", 'fetch(u, {"credentials": "include"})', "password = input()", '"compass": "nord"', "token = token", "password: str", "https://sito.test:8080/a@b", "sk-leadform__container--visible-on-mobile", "AIzaChiaveFintaDiEsempioPerITestAAAAAAAA"])
def test_lascia_passare_id_segnaposto_e_versioni(testo):
    assert dati.trova(testo) == []


def test_nomi_vietati_dall_elenco_locale(monkeypatch):
    monkeypatch.setattr(dati, "_locali", dati._forma_nomi(["Ornitorinco", "Volpe Blu", "Tasso Verde"]))
    trovati = dati.trova("Ornitorinco\nla volpe blu\nslug-tasso-verde-3\ntasso rosso, volpe grigia")
    assert trovati == [(1, "nome vietato"), (2, "nome vietato"), (3, "nome vietato")]


def test_i_messaggi_non_contengono_mai_il_valore(tmp_path, capsys):
    valori = [CF, EMAIL, CELL]
    (tmp_path / "x.txt").write_text("\n".join(valori), encoding="utf-8")
    assert dati.main(["--testo", str(tmp_path / "x.txt")]) == 1
    uscita = capsys.readouterr().out
    assert "testo:1: codice fiscale" in uscita and "testo:2: email" in uscita and "testo:3: cellulare" in uscita
    assert not any(v in uscita for v in valori)


def test_il_testo_della_pr_viene_dall_evento(tmp_path, monkeypatch, capsys):
    evento = tmp_path / "evento.json"
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(evento))
    for pr, esito in (({"title": "Titolo", "body": None, "head": {"ref": "ramo"}}, 0), ({"title": "Titolo", "body": EMAIL}, 1), ({"title": CF, "body": ""}, 1)):
        evento.write_text(json.dumps({"pull_request": pr}), encoding="utf-8")
        assert dati.main(["--pr"]) == esito
    assert EMAIL not in capsys.readouterr().out


def test_il_repository_e_pulito():
    if not (RADICE / ".git").exists():
        pytest.skip("il codice è stato scaricato senza git: non c'è un elenco dei file")
    assert dati.controlla_file(dati.file_del_repository()) == []


# --- L'hook, con un push vero verso un remoto in una cartella -----------------------------------------------------------

@pytest.fixture
def clone(tmp_path):
    """Un repository con l'hook attivo e un remoto locale. Rende la funzione che lancia git."""
    ambiente = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    ambiente |= {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "Prova", "GIT_AUTHOR_EMAIL": "prova@users.noreply.example.com",
                 "GIT_COMMITTER_NAME": "Prova", "GIT_COMMITTER_EMAIL": "prova@users.noreply.example.com"}
    lavoro = tmp_path / "lavoro"
    shutil.copytree(RADICE / "strumenti" / "hook", lavoro / "strumenti" / "hook")
    for f in ("controlla_dati.py", "dati_ammessi.json", "registrazioni.py", "valori_ammessi.json"):
        shutil.copy(RADICE / "strumenti" / f, lavoro / "strumenti")

    def git(*argomenti):
        return subprocess.run(["git", *argomenti], cwd=lavoro, env=ambiente, capture_output=True, text=True, encoding="utf-8")

    subprocess.run(["git", "init", "-q", "--bare", str(tmp_path / "remoto.git")], check=True, env=ambiente)
    git("init", "-q", "-b", "main")
    git("config", "core.hooksPath", "strumenti/hook")
    git("remote", "add", "origin", str(tmp_path / "remoto.git"))

    def commit(messaggio, **file):
        for nome, testo in file.items():
            (lavoro / f"{nome}.txt").write_text(testo, encoding="utf-8")
        git("add", "-A")
        esito = git("commit", "-q", "-m", messaggio)
        assert esito.returncode == 0, esito.stderr

    git.commit = commit
    commit("Primo", a="niente")
    return git


def test_l_hook_lascia_passare_un_push_pulito(clone):
    esito = clone("push", "origin", "main")
    assert esito.returncode == 0, esito.stdout + esito.stderr
    assert "1 commit nuovi controllati" in esito.stdout + esito.stderr


def test_l_hook_ferma_un_dato_tolto_in_un_commit_successivo(clone):
    clone.commit("Aggiunge", b=CF)
    clone.commit("Toglie", b="pulito")
    esito = clone("push", "origin", "main")
    tutto = esito.stdout + esito.stderr
    assert esito.returncode != 0 and re.search(r"b\.txt \(versione \w+\):1: codice fiscale", tutto) and CF not in tutto
    assert clone("ls-remote", "origin").stdout == ""


@pytest.mark.parametrize("dove", ["messaggio", "ramo", "tag", "nome del file"])
def test_l_hook_guarda_anche_fuori_dai_file(clone, dove):
    da_mandare = "main"
    if dove == "messaggio":
        clone.commit(f"Scritto da {EMAIL}", b="x")
    elif dove == "nome del file":
        clone.commit("Aggiunge", **{f"visura-{CF}": "x"})
    elif dove == "ramo":
        da_mandare = f"visura-{CF}"
        clone("branch", da_mandare)
    else:
        da_mandare = "v1"
        clone("tag", "-a", "v1", "-m", f"Chiedere a {EMAIL}")
    esito = clone("push", "origin", da_mandare)
    tutto = esito.stdout + esito.stderr
    assert esito.returncode != 0 and "Push fermato" in tutto and (dove == "ramo" or CF not in tutto and EMAIL not in tutto)  # il ramo lo stampa git


def test_l_hook_non_ripassa_i_commit_gia_mandati(clone):
    assert clone("push", "origin", "main").returncode == 0
    clone.commit("Secondo", b="x")
    esito = clone("push", "origin", "main")
    assert esito.returncode == 0 and "1 commit nuovi controllati" in esito.stdout + esito.stderr
    assert clone("push", "origin", "--delete", "main").returncode in (0, 1)  # cancellare un ramo non passa dal controllo


@pytest.mark.parametrize("chi", ["autore", "committer"])
def test_l_hook_ferma_un_commit_con_un_email_vera(clone, chi):
    if chi == "autore":
        assert clone("commit", "-q", "--allow-empty", "-m", "Secondo", "--author", f"Prova <{EMAIL}>").returncode == 0
    else:
        assert clone("-c", "alias.x=!GIT_COMMITTER_EMAIL=" + EMAIL + " git commit -q --allow-empty -m Secondo", "x").returncode == 0
    esito = clone("push", "origin", "main")
    tutto = esito.stdout + esito.stderr
    assert esito.returncode != 0 and re.search(rf"commit \w+: email de\S+ ?{chi}", tutto) and EMAIL not in tutto


def test_l_hook_ferma_un_tag_con_un_email_vera_anche_dentro_un_altro_tag(clone):
    assert clone("push", "origin", "main").returncode == 0
    clone("tag", "-a", "v0", "-m", "Pulito")
    assert clone("push", "origin", "v0").returncode == 0
    clone("-c", "alias.x=!GIT_COMMITTER_EMAIL=" + EMAIL + " git tag -a v1 -m Prova", "x")
    clone("tag", "-a", "v2", "-m", "Prova", "v1")
    for tag in ("v1", "v2"):
        esito = clone("push", "origin", tag)
        tutto = esito.stdout + esito.stderr
        assert esito.returncode != 0 and re.search(r"tag \w+: email di chi ha creato il tag", tutto) and EMAIL not in tutto


def test_l_hook_ferma_una_risposta_che_non_viene_dal_generatore(clone, tmp_path):
    lavoro = tmp_path / "lavoro"
    for f in ("genera_registrazioni.py",):
        shutil.copy(RADICE / "strumenti" / f, lavoro / "strumenti")
    shutil.copytree(RADICE / "strumenti" / "sintetiche", lavoro / "strumenti" / "sintetiche", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(RADICE / "tests" / "fixtures", lavoro / "tests" / "fixtures")
    shutil.copy(RADICE / ".gitattributes", lavoro)
    clone.commit("Registra")
    assert clone("push", "origin", "main").returncode == 0
    una = next(f for f in sorted((lavoro / "tests" / "fixtures").rglob("*.json")))
    prima = una.read_bytes()
    una.write_bytes(prima + b' "Attico Ornitorinco"')
    clone.commit("Aggiunge")
    una.write_bytes(prima)
    clone.commit("Toglie")  # resta nella storia: si ferma lo stesso
    esito = clone("push", "origin", "main")
    tutto = esito.stdout + esito.stderr
    assert esito.returncode != 0 and re.search(rf"{una.name} \(commit \w+\): diverso da quello generato", tutto) and "Ornitorinco" not in tutto


def test_l_hook_ferma_le_risposte_senza_generatore(clone, tmp_path):
    cartella = tmp_path / "lavoro" / "tests" / "fixtures"
    cartella.mkdir(parents=True)
    (cartella / "pagina.json").write_text('{"titolo": "Attico"}', encoding="utf-8")
    clone.commit("Registra")
    esito = clone("push", "origin", "main")
    assert esito.returncode != 0 and "risposte dei portali senza il loro generatore" in esito.stdout + esito.stderr
