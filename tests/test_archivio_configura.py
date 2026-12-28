"""[archivio] in agenzia.toml, nella configurazione guidata, nel controllo, nel bot e negli strumenti di Claude."""
import datetime as dt
import json
import subprocess
import sys
import types

import pytest

from motore import agenzia, bot, configura
from motore.archivio import aggiorna, calendari, controllo, indice, ocr, pianifica
from motore.portali import segreti
from tests import documenti_finti as finti
from tests.archivio_finto import Archivio
from tests.test_configura import Risposte
from tests.test_guardia import GUARDIA
from tests.test_server import chiama

BUONO, SBAGLIATO = "https://example.org/buono-riservato.ics", "https://example.org/sbagliato-riservato.ics"
DOMANI = dt.datetime.combine(dt.date.today() + dt.timedelta(days=1), dt.time(9))


@pytest.fixture
def ar(monkeypatch, tmp_path):
    ar = Archivio(monkeypatch, tmp_path)
    ar.ics = {BUONO: finti.calendario(finti.evento("a", "Rogito", DOMANI)),
              SBAGLIATO: calendari.ErroreCalendario("l'indirizzo non esiste più")}
    return ar


# --- agenzia.toml ---

def dati(**archivio) -> dict:
    return {"agenzia": {"nome": "X"}, "delera": {"location_id": "x"}, "archivio": archivio}


def test_valori_di_base(tmp_path):
    a = agenzia.da_dizionario(dati(cartelle=[str(tmp_path)])).archivio
    assert (a.cartelle, a.calendari, a.orari, a.escludi, a.solo_online, a.bot) == (
        (tmp_path,), (), agenzia.ORARI_ARCHIVIO, (), "segnala", ())
    assert agenzia.da_dizionario({k: v for k, v in dati().items() if k != "archivio"}).archivio is None
    assert agenzia.da_dizionario(dati(cartelle=["~/x"])).archivio.cartelle[0].is_absolute()


@pytest.mark.parametrize("sezione,errore", [
    ({}, "niente in cui cercare"),
    ({"cartelle": ["Documenti"]}, "percorsi completi"),
    ({"cartelle": ["~/a", "~/a/b"]}, "già dentro"),
    ({"cartelle": ["~/a", "~/a"]}, "già dentro"),
    ({"cartelle": ["~/a"], "orari": ["25:00"]}, "orari"),
    ({"cartelle": ["~/a"], "orari": ["mattina"]}, "orari"),
    ({"cartelle": ["~/a"], "solo_online": "forse"}, "segnala o leggi"),
    ({"cartelle": ["~/a"], "bot": ["fatture"]}, "documenti, calendari, posta"),
    ({"cartelle": ["~/a"], "bot": ["posta"]}, "nessuna \\[\\[caselle"),
    ({"calendari": ["Visite", "visite!"]}, "archivio.calendari"),
    ({"calendari": ["!!!"]}, "archivio.calendari"),
    ({"cartelle": ["~/a"], "indirizzo": "x"}, "chiave sconosciuta"),
])
def test_scritto_male_dice_cosa_correggere(sezione, errore):
    with pytest.raises(agenzia.ErroreConfigurazione, match=errore):
        agenzia.da_dizionario(dati(**sezione))


def test_un_indirizzo_scritto_nel_file_si_rifiuta_senza_ripeterlo():
    with pytest.raises(agenzia.ErroreConfigurazione, match="non gli indirizzi") as preso:
        agenzia.da_dizionario(dati(calendari=[BUONO]))
    assert "riservato" not in str(preso.value)


def test_il_nome_della_voce_segreta():
    assert agenzia.segreto_calendario("Visite & Città 2") == "archivio-ics-visite-citta-2"
    segreti._controlla(agenzia.segreto_calendario("Visite & Città 2"))


@pytest.mark.skipif(sys.platform not in ("darwin", "win32"), reason="la cassaforte c'è solo su macOS e Windows")
def test_vero_un_indirizzo_nella_cassaforte_del_sistema(monkeypatch, tmp_path):
    """Portachiavi su macOS, DPAPI su Windows: quello che si salva si rilegge e si cancella."""
    import uuid
    if sys.platform == "win32":
        monkeypatch.setattr(segreti.host, "cartella", lambda: tmp_path)
    voce = agenzia.segreto_calendario(f"prova {uuid.uuid4().hex[:8]}")
    indirizzo = BUONO + "?a=1&b=" + "x" * 200
    try:
        segreti.salva(voce, indirizzo)
        assert segreti.leggi(voce) == indirizzo
        assert not any(b"riservato" in f.read_bytes() for f in tmp_path.rglob("*") if f.is_file())
    finally:
        segreti.cancella(voce)
    assert segreti.leggi(voce) == ""


# --- configurazione guidata ---

def passo(ar, *risposte, prima=None, con_bot=False):
    domande = Risposte(*risposte)
    esito = configura.passo_archivio(domande, {"archivio": prima} if prima else {}, con_bot, ar.indice)
    assert not domande.risposte
    return esito.get("archivio"), domande


def test_guidata_la_prima_volta(ar):
    nuova, d = passo(ar, "s", f'"{ar.documenti}"', "Personale; Vecchio, 2019", "Visite", "", "", "documenti", BUONO, con_bot=True)
    assert nuova == {"cartelle": [str(ar.documenti)], "escludi": ["Personale", "Vecchio, 2019"], "calendari": ["Visite"],
                     "orari": list(agenzia.ORARI_ARCHIVIO), "bot": ["documenti"]}
    assert ar.cassaforte == {"archivio-ics-visite": BUONO} and any("1 eventi" in m for m in d.messaggi)
    assert "riservato" not in " ".join(d.messaggi + d.domande)


def test_guidata_di_base_e_no(ar):
    assert passo(ar, "")[0] is None


def test_guidata_corregge_cartelle_orari_e_indirizzi(ar):
    nuova, d = passo(ar, "s", str(ar.base / "manca"), str(ar.documenti), "", "Visite", "", "99:99",
                     str(ar.documenti), "", "Visite", "", "07:15", SBAGLIATO, BUONO)
    assert nuova["orari"] == ["07:15"] and ar.cassaforte == {"archivio-ics-visite": BUONO}
    assert any("Non trovo" in m for m in d.messaggi) and any("non esiste più" in m for m in d.messaggi)


def test_guidata_un_disco_staccato_non_fa_perdere_la_cartella(ar):
    staccata = str(ar.base / "staccata")
    nuova, d = passo(ar, "", "", "", "", "", "", prima={"cartelle": [str(ar.documenti), staccata], "orari": ["07:15"]})
    assert nuova["cartelle"] == [str(ar.documenti), staccata] and any("Ora non trovo" in m for m in d.messaggi)


def test_guidata_un_calendario_senza_indirizzo_resta_fuori(ar):
    assert passo(ar, "s", str(ar.documenti), "", "Visite", "", "", "")[0]["calendari"] == []
    assert passo(ar, "s", "", "Visite", "", "", "")[0] is None and ar.cassaforte == {}


def test_guidata_rilanciata_con_invio_non_richiede_gli_indirizzi(ar):
    prima = {"cartelle": [str(ar.documenti)], "calendari": ["Visite"], "orari": ["07:15"], "escludi": ["Personale"],
             "solo_online": "leggi", "bot": ["calendari"]}
    ar.cassaforte["archivio-ics-visite"] = BUONO
    nuova, d = passo(ar, "", "", "", "", "", "", "", prima=prima, con_bot=True)
    assert nuova == prima and not any("Indirizzo" in x for x in d.domande)
    # L'indirizzo salvato non va più: lo richiede, e con Invio lo tiene.
    ar.cassaforte["archivio-ics-visite"] = SBAGLIATO
    nuova, d = passo(ar, "", "", "", "", "", "", "", "", prima=prima, con_bot=True)
    assert nuova == prima and any("Indirizzo" in x for x in d.domande)


@pytest.fixture
def pianificati(monkeypatch):
    fatti = []
    monkeypatch.setattr(pianifica, "installa", lambda a: fatti.append("installa") or "installato")
    monkeypatch.setattr(pianifica, "togli", lambda: fatti.append("togli"))
    monkeypatch.setattr(configura, "sys", types.SimpleNamespace(platform="darwin"))  # solo lì: subprocess guarda quello vero
    return fatti


def test_dopo_la_guidata_installa_e_toglie_gli_indirizzi_non_usati(ar, pianificati):
    ar.cassaforte.update({"archivio-ics-visite": BUONO, "archivio-ics-corsi": BUONO})
    a = ar.configura(calendari=["Visite"])
    configura.dopo_archivio(Risposte("s"), {"archivio": {"calendari": ["Visite", "Corsi"]}}, a)
    assert pianificati == ["installa"] and list(ar.cassaforte) == ["archivio-ics-visite"]
    d = Risposte("n")
    configura.dopo_archivio(d, {}, a)
    assert pianificati == ["installa"] and "motore.archivio aggiorna" in d.messaggi[0]


def test_smettere_di_usarlo_toglie_automatico_indirizzi_e_indice(ar, pianificati, monkeypatch):
    ar.scrivi("a.txt", "x")
    ar.aggiorna()
    ar.cassaforte["archivio-ics-visite"] = BUONO
    from dataclasses import replace
    senza, prima = replace(ar.a, archivio=None), {"archivio": {"calendari": ["Visite"]}}
    configura.dopo_archivio(Risposte("n"), prima, senza)
    assert pianificati == ["togli"] and ar.cassaforte == {} and (ar.indice / indice.NOME).exists()
    configura.dopo_archivio(Risposte("s"), prima, senza)
    assert not (ar.indice / indice.NOME).exists() and (ar.documenti / "a.txt").exists()
    configura.dopo_archivio(Risposte(), {}, senza)
    assert pianificati == ["togli", "togli"]


def test_un_indice_in_uso_si_lascia_e_si_dice_quale_cartella(ar, pianificati):
    from dataclasses import replace
    ar.aggiorna()
    d = Risposte("s")
    with aggiorna.Blocco(ar.indice):
        configura.dopo_archivio(d, {"archivio": {"cartelle": [str(ar.documenti)]}}, replace(ar.a, archivio=None))
    assert (ar.indice / indice.NOME).exists() and any(str(ar.indice) in m for m in d.messaggi)


# --- controllo dell'installazione ---

def test_un_indice_fermo_da_giorni_non_e_pronto(ar, monkeypatch):
    monkeypatch.setattr(pianifica, "installato", lambda piattaforma: True)

    def voce(giorni):
        quando = (dt.datetime.now() - dt.timedelta(days=giorni)).isoformat(timespec="seconds")
        stato = {"esito": "riuscito", "fine": quando, "ultima_riuscita": quando}
        monkeypatch.setattr(aggiorna, "leggi_stato", lambda cartella: stato)
        return next(v for v in controllo.voci(ar.a) if v[0] == "Archivio: indice")
    ar.aggiorna()
    assert voce(controllo.GIORNI_FERMO)[1] and not voce(controllo.GIORNI_FERMO + 1)[1]


def test_controlla_dice_cosa_manca_e_poi_tutto_pronto(ar, monkeypatch):
    acceso = []
    monkeypatch.setattr(pianifica, "installato", lambda piattaforma: bool(acceso))
    monkeypatch.setattr(ocr, "comando", lambda piattaforma: [])
    ar.configura(cartelle=[str(ar.documenti), str(ar.base / "manca")], calendari=["Visite"])
    voci = {n: (pronta, dettaglio, fare) for n, pronta, dettaglio, fare in controllo.voci(ar.a)}
    assert {n: v[0] for n, v in voci.items()} == {
        "Archivio: cartelle": False, "Archivio: calendari": False, "Archivio: OCR": True, "Archivio: indice": False,
        "Archivio: aggiornamento automatico": False}
    assert all(v[2] for v in voci.values() if not v[0]) and "Visite" in voci["Archivio: calendari"][1]
    assert voci["Archivio: indice"][1] == "nessun aggiornamento ancora" and "aspetta qualche minuto" in voci["Archivio: indice"][2]

    def assente(piattaforma):
        raise ocr.OcrAssente("mancano gli strumenti")
    with monkeypatch.context() as m:
        m.setattr(ocr, "comando", assente)
        assert ("Archivio: OCR", False, "mancano gli strumenti") in [v[:3] for v in controllo.voci(ar.a)]
    (ar.base / "manca").mkdir()
    ar.cassaforte["archivio-ics-visite"] = BUONO
    acceso.append(1)
    ar.aggiorna()
    assert all(v[1] for v in controllo.voci(ar.a))
    ar.ics[BUONO] = calendari.ErroreCalendario("il servizio non risponde")
    ar.aggiorna()
    voce = next(v for v in controllo.voci(ar.a) if v[0] == "Archivio: indice")
    assert not voce[1] and "non risponde" in voce[2] and "Ultima riuscita: 20" in voce[2]


# --- bot Telegram ---

BOT = {"telegram": {"responsabile": "Anna Prova"}, "ammessi": [{"nome": "Anna Prova", "telegram_id": "100000001"}]}


def con_bot(ar, monkeypatch, *fonti) -> agenzia.Agenzia:
    from tests.conftest import usa_agenzia
    usa_agenzia(monkeypatch, ar.lavoro, archivio={"cartelle": [str(ar.documenti)], "bot": list(fonti)}, **BOT,
                caselle=[{"indirizzo": "info@example.com", "server": "imap.example.com"}])
    return agenzia.carica()


def test_le_istruzioni_e_la_guardia_del_bot_seguono_la_configurazione(ar, monkeypatch):
    casi = {(): ("non si usa", False), ("documenti",): ("solo in documenti", True),
            ("documenti", "calendari"): ("solo in documenti e calendari", True),
            ("documenti", "calendari", "posta"): ("solo in documenti, calendari e posta", True)}
    for fonti, (frase, skill) in casi.items():
        file = bot.file_del_bot(con_bot(ar, monkeypatch, *fonti), "python", "darwin")
        assert frase in file["CLAUDE.md"] and ("`archivio`" in file["CLAUDE.md"]) == skill
        guardia = json.loads(file["guardia.json"])
        assert guardia["archivio"] == list(fonti) and guardia["indice"] == str(ar.indice.parent)
        assert guardia["indice_vecchio"] == str(ar.lavoro / "archivio") and ar.lavoro not in ar.indice.parents


CERCA, LEGGI, STATO = (f"mcp__plugin_agente-immobiliare_portali__{n}" for n in ("cerca_archivio", "leggi_archivio", "stato_archivio"))


@pytest.mark.parametrize("fonti,tool,dati,atteso", [
    ([], CERCA, {"parole": "x"}, "deny"),
    ([], CERCA, {"parole": "x", "fonte": "documenti"}, "deny"),
    ([], LEGGI, {"id": "documenti:1"}, "deny"),
    ([], STATO, {}, "deny"),
    (["calendari"], CERCA, {"parole": "x", "fonte": "calendari"}, None),
    (["calendari"], CERCA, {"parole": "x"}, "deny"),
    (["calendari"], CERCA, {"parole": "x", "fonte": "documenti"}, "deny"),
    (["calendari"], LEGGI, {"id": "calendari:1"}, None),
    (["calendari"], LEGGI, {"id": "documenti:1"}, "deny"),
    (["calendari"], STATO, {}, "deny"),
    (["documenti", "calendari"], CERCA, {"parole": "x"}, "deny"),  # senza fonte cercherebbe anche nelle fonti future
    (["documenti", "calendari"], CERCA, {"parole": "x", "fonte": "calendari"}, None),
    (["documenti", "calendari"], CERCA, {"parole": "x", "fonte": "posta"}, "deny"),
    (["documenti", "calendari"], LEGGI, {}, "deny"),
    (["documenti", "calendari"], LEGGI, {"id": "posta:3"}, "deny"),
    (["documenti", "calendari"], STATO, {"fonte": "posta"}, "deny"),
    (["posta"], CERCA, {"parole": "x", "fonte": "posta"}, None),
    (["posta"], LEGGI, {"id": "posta:3"}, None),
    (["posta"], STATO, {"fonte": "posta"}, None),
    (["posta"], STATO, {}, "deny"),
    (["posta"], CERCA, {"mittente": "x"}, "deny"),
    (["posta"], "Read", {"file_path": "/x/.agente-immobiliare-archivio/a/posta/casella-info@example.com/messaggi/ab/ab.eml"}, "deny"),
    (["posta"], "Bash", {"command": "security -i x posta-info@example.com"}, "deny"),
    (["posta"], "Bash", {"command": "python -c 'segreti.leggi(x)'"}, "deny"),
    (["posta"], "Bash", {"command": "python -c 'agenzia.segreto_casella(x)'"}, "deny"),
    (["posta"], "Bash", {"command": "python -m motore.archivio password info@example.com"}, "deny"),
    (["posta"], "Bash", {"command": "echo posta-celere"}, None),
    (["documenti", "calendari"], STATO, {}, None),
    (["documenti"], "Bash", {"command": "cd plugin && python -m motore.archivio cerca x"}, "deny"),
    (["documenti"], "Read", {"file_path": "/x/archivio/indice.sqlite"}, "deny"),
    (["documenti"], "Bash", {"command": "cat ponte/archivio-ics-visite.bin"}, "deny"),
    (["documenti"], "Read", {"file_path": "/x/archivio/nota.txt"}, None),
    (["documenti"], "Grep", {"pattern": "x", "path": "/x/lavoro/ricerche"}, None),
    (["documenti"], "Bash", {"command": "python -c 'from motore import agenzia; agenzia.segreto_calendario(1)'"}, "deny"),
])
def test_la_guardia_apre_solo_le_fonti_scelte(tmp_path, fonti, tool, dati, atteso):
    (tmp_path / "guardia.py").write_bytes(GUARDIA.read_bytes())
    (tmp_path / "guardia.json").write_text(json.dumps({"casa": "/x", "bot": "/x/bot", "archivio": fonti}), encoding="utf-8")
    r = subprocess.run([sys.executable, str(tmp_path / "guardia.py")], capture_output=True, text=True, encoding="utf-8", check=True,
                       input=json.dumps({"tool_name": tool, "tool_input": dati, "cwd": "", "hook_event_name": "PreToolUse"}))
    assert (json.loads(r.stdout)["hookSpecificOutput"]["permissionDecision"] if r.stdout.strip() else None) == atteso


# --- strumenti di Claude ---

def test_strumenti_senza_archivio_dicono_cosa_fare(ar, monkeypatch):
    from tests.conftest import usa_agenzia
    usa_agenzia(monkeypatch, ar.lavoro)
    for nome in ("cerca_archivio", "leggi_archivio", "stato_archivio"):
        errore, testo = chiama(nome, {"parole": "x", "id": "documenti:1"})
        assert errore and "configurazione guidata" in testo


def test_strumenti_cerca_leggi_stato(ar):
    errore, testo = chiama("cerca_archivio", {"parole": "x"})
    assert errore and "non c'è ancora" in testo
    ar.configura(cartelle=[str(ar.documenti)], calendari=["Visite"])
    ar.cassaforte["archivio-ics-visite"] = BUONO
    ar.scrivi("Pratiche/a.txt", "primula rossa")
    ar.scrivi("b.doc", "x")
    ar.aggiorna()
    errore, esito = chiama("cerca_archivio", {"parole": "primula", "fonte": "documenti", "dove": "pratiche", "massimo": 3})
    r = esito["risultati"][0]
    assert not errore and esito["trovati"] == 1 and r["percorso"].endswith("a.txt") and r["data"] and "«primula»" in r["estratto"]
    assert esito["indice"]["ultimo_esito"] == "riuscito" and esito["indice"]["ultima_riuscita"][:4].isdigit()
    assert chiama("leggi_archivio", {"id": r["id"], "da": 8})[1]["testo"] == "rossa"
    assert chiama("cerca_archivio", {"dal": DOMANI.date().isoformat(), "fonte": "calendari"})[1]["risultati"][0]["titolo"] == "Rogito"
    stato = chiama("stato_archivio")[1]
    assert stato["voci"] == {"documenti": {"letto": 1, "formato_non_letto": 1}, "calendari": {"letto": 1}}
    assert stato["segnalati"]["formato_non_letto"]["esempi"][0]["percorso"].endswith("b.doc")
    errore, testo = chiama("cerca_archivio", {"parole": "x", "dal": "ieri"})
    assert errore and "AAAA-MM-GG" in testo
