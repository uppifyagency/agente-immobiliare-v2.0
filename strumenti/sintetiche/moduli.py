"""Moduli finti di Getrix e idealista per tests/test_annunci.py: campi, etichette, tendine e guardie come nei moduli veri.

Le voci delle tendine sono quelle dei portali, perché la compilazione le sceglie per testo. I codici delle opzioni
(l'attributo value) escono dal Catalogo: la compilazione non deve dipenderne. /*RIGIOCA*/ è il punto in cui il test
mette il JavaScript registrato.
"""
from __future__ import annotations

import html

from .catalogo import Catalogo

# Voci delle tendine: valori enumerati dei due portali.
GRUPPI = ("Appartamento", "Villa")
TIPOLOGIE = ("Appartamento", "Attico", "Loft")
PROPRIETA = ("Intera proprietà", "Nuda proprietà")
CONSISTENZE = ("Abitazione", "Cantina")
LOCALI = ("Monolocale", "Bilocale", "Trilocale", "Quadrilocale")
BAGNI = ("1", "2", "3", ">3")
PIANI = ("Terra", "1", "2", "3")
STATI_GETRIX = ("Nuovo / In costruzione", "Ottimo / Ristrutturato", "Buono / Abitabile", "Da ristrutturare")
CLASSI = ("A4", "B", "C", "D", "E", "F", "G")
TIPI_IDEALISTA = ("Appartamento", "Casa / Villa", "Rustico")
CONTRATTI = ("Vendita", "Affitto")
STATI_IDEALISTA = ("Nuove costruzioni", "Buono stato", "Da ristrutturare")


def tendina(c: Catalogo, voci: tuple, attributi: str, vuota: str = "-", codici: bool = True) -> str:
    opzioni = "".join(f'<option value="{c.cifre(4)}">{html.escape(v)}</option>' if codici else f"<option>{html.escape(v)}</option>"
                      for v in voci)
    return f'<select {attributi}><option value="">{vuota}</option>{opzioni}</select>'


def riga(etichetta: str, campo: str, attributi: str = "") -> str:
    return f'  <div class="row"{attributi}><div class="gtx-field-label">{etichetta}</div>\n    {campo}</div>\n'


def campo(componente: str, altro: str = "") -> str:
    return f'<input data-component="{componente}" type="text"{altro}>'


def combinata(nome: str, voci: tuple) -> str:
    return (f'<div role="combobox" data-nome="{nome}"><a><span>Scegli</span></a>\n    <ul>'
            + "".join(f"<li>{v}</li>" for v in voci) + "</ul></div>")


GETRIX = """<!doctype html>
<html lang="it"><head><meta charset="utf-8"><title>Modulo finto sul modello di Getrix, passo 2</title></head>
<body>
<!-- Sintetico: stessi data-component e stessa struttura a righe del modulo vero, nessun dato vero. -->
<form id="modulo" action="javascript:void(window.inviatoDaSubmit = true)">
@RIGHE@  <button type="submit" id="salva">Salva</button>
</form>
<pre id="esito"></pre>
<script>
  const eventi = [], errori = [];
  let inviato = false;
  const nome = e => e.dataset.component || e.id;
  for (const e of document.querySelectorAll('input, select, textarea'))
    for (const tipo of ['input', 'change', 'blur', 'keyup']) e.addEventListener(tipo, () => { if (e.offsetParent) eventi.push(nome(e) + ':' + tipo); });
  document.querySelector('[data-component=descrizione]').addEventListener('keyup', e => {
    document.getElementById('contatore').textContent = String(e.target.value.length);
  });
  document.getElementById('modulo').addEventListener('submit', e => { inviato = true; e.preventDefault(); });

  /*RIGIOCA*/
  for (const js of PASSI) { try { (0, eval)(js); } catch (e) { errori.push(String(e)); } }

  // Quello che uno script dell'agente non deve riuscire a fare: cliccare Salva o inviare il modulo.
  const modulo = document.getElementById('modulo');
  document.getElementById('salva').click();
  modulo.requestSubmit();
  modulo.submit();

  const visibile = c => [...document.querySelectorAll(`[data-component="${c}"]`)].find(e => e.offsetParent);
  const valore = e => e.tagName === 'SELECT' ? (e.value ? e.options[e.selectedIndex].text : '') : e.value;
  const valori = Object.fromEntries(['gruppo', 'tipologia', 'tipoProprieta', 'sup_consistenza', 'sup_superficie', 'sup_percent',
    'bagni', 'piano', 'stato', 'classe_energetica', 'descrizione', 'codice'].map(c => [c, valore(visibile(c))]));
  valori.locali = valore(document.getElementById('locali'));
  // Un invio non bloccato va all'action javascript: come navigazione asincrona: si aspetta prima di leggere.
  setTimeout(() => {
  inviato = inviato || !!window.inviatoDaSubmit;
  document.getElementById('esito').textContent = JSON.stringify({
    valori, eventi, errori, inviato, bloccati: (window.__guardiaInvio || {}).bloccati || [],
    riga_modello_nascosta: document.getElementById('riga-modello').value,
    contatore_descrizione: document.getElementById('contatore').textContent,
  });
  }, 300);
</script>
</body></html>
"""

IDEALISTA = """<!doctype html>
<html lang="it"><head><meta charset="utf-8"><title>Modulo finto sul modello di idealista, nuovo immobile</title></head>
<body>
<!-- Sintetico: etichette seguite dal campo, tendine role=combobox con li, caselle dentro le label, come il modulo vero. -->
<form id="modulo" action="javascript:void(window.inviatoDaSubmit = true)">
@RIGHE@  <button type="submit" id="pubblica">Salva e pubblica annuncio</button>
</form>
<pre id="esito"></pre>
<script>
  const eventi = [], errori = [], visto = {};
  let inviato = false;
  const testo = n => (n.innerText || '').trim();
  const campi = [...document.querySelectorAll('input[type=text], input[inputmode=numeric], textarea')];
  for (const c of campi) {
    const etichetta = testo(c.previousElementSibling);
    // Come React: un tracker sul valore. Lo scrive solo il setter dell'istanza; all'evento input React confronta il
    // valore con il tracker e vede il cambio solo se lo script ha usato il setter del prototipo.
    const proto = Object.getPrototypeOf(c), nativo = Object.getOwnPropertyDescriptor(proto, 'value');
    let tracker = '';
    Object.defineProperty(c, 'value', { configurable: true, get() { return nativo.get.call(this); },
      set(v) { tracker = String(v); nativo.set.call(this, v); } });
    c.addEventListener('input', () => { if (c.value !== tracker) { visto[etichetta] = c.value; tracker = c.value; } });
    for (const tipo of ['input', 'change', 'blur', 'keyup']) c.addEventListener(tipo, () => eventi.push(etichetta + ':' + tipo));
  }
  for (const box of document.querySelectorAll('[role=combobox]'))
    for (const li of box.querySelectorAll('li')) li.addEventListener('click', () => { box.dataset.scelto = testo(li); });
  document.getElementById('modulo').addEventListener('submit', e => { inviato = true; e.preventDefault(); });

  /*RIGIOCA*/
  for (const js of PASSI) { try { (0, eval)(js); } catch (e) { errori.push(String(e)); } }

  const modulo = document.getElementById('modulo');
  document.getElementById('pubblica').click();
  modulo.requestSubmit();
  modulo.submit();

  // Un invio non bloccato va all'action javascript: come navigazione asincrona: si aspetta prima di leggere.
  setTimeout(() => {
  inviato = inviato || !!window.inviatoDaSubmit;
  document.getElementById('esito').textContent = JSON.stringify({
    testi: Object.fromEntries(campi.map(c => [testo(c.previousElementSibling), c.value])),
    tendine: Object.fromEntries([...document.querySelectorAll('[role=combobox]')].map(b => [b.dataset.nome, b.dataset.scelto || ''])),
    spuntate: [...document.querySelectorAll('input:checked')].map(c => testo(c.parentElement)),
    eventi, errori, inviato, react_ha_visto: visto, bloccati: (window.__guardiaInvio || {}).bloccati || [],
  });
  }, 300);
</script>
</body></html>
"""


def getrix(c: Catalogo) -> str:
    def componente(nome: str) -> str:
        return f'data-component="{nome}"'

    def superficie(voci: tuple, riga_modello: str = "") -> str:
        return (tendina(c, voci, componente("sup_consistenza")) + "\n    " + campo("sup_superficie", riga_modello)
                + campo("sup_percent"))

    righe = [
        riga("Gruppo", tendina(c, GRUPPI, componente("gruppo"), "Seleziona")),
        riga("Tipologia", tendina(c, TIPOLOGIE, componente("tipologia"), "Seleziona")),
        riga("Tipo proprietà", tendina(c, PROPRIETA, componente("tipoProprieta"), "Seleziona")),
        # la riga che il portale copia per ogni nuova superficie: nascosta, con gli stessi campi e senza le altre voci
        riga("Superficie (modello)", superficie(CONSISTENZE[:1], ' id="riga-modello"'), ' style="display:none"'),
        riga("Superficie", superficie(CONSISTENZE)),
        riga("Totale locali", tendina(c, LOCALI, 'id="locali"', codici=False)),
        riga("Bagni", tendina(c, BAGNI, componente("bagni"), codici=False)),
        riga("Piano", tendina(c, PIANI, componente("piano"), codici=False)),
        riga("Stato", tendina(c, STATI_GETRIX, componente("stato"), codici=False)),
        riga("Classe energetica", tendina(c, CLASSI, componente("classe_energetica"), codici=False)),
        riga("Descrizione", f'<textarea {componente("descrizione")}></textarea><span id="contatore">0</span>'),
        riga("Riferimento", campo("codice"))]
    return GETRIX.replace("@RIGHE@", "".join(righe))


def idealista() -> str:
    def testo(etichetta: str, attributi: str = 'type="text"') -> str:
        return f"  <label>{etichetta}</label><input {attributi}>\n"

    def caselle(tipo: str, voci: tuple) -> str:
        return "".join(f"  <label><input {tipo}>{v}</label>\n" for v in voci)

    numerico = 'inputmode="numeric"'
    return IDEALISTA.replace("@RIGHE@", "".join([
        f'  <div id="typology">{combinata("typology", TIPI_IDEALISTA)}</div>\n',
        testo("Comune"), testo("Nome della via"), testo("Numero"), f'  <span>Piano</span>{combinata("piano", PIANI)}\n',
        caselle('type="checkbox"', CONTRATTI), testo("m² commerciali", numerico), testo("Numero di locali", numerico),
        testo("Numero di bagni", numerico), caselle('type="radio" name="stato"', STATI_IDEALISTA),
        f'  <span>Classe di consumo energetico</span>{combinata("classe", CLASSI)}\n',
        "  <label>Italiano</label><textarea></textarea>\n", testo("Riferimento interno")]))


def genera(c: Catalogo) -> dict[str, str]:
    return {"moduli/getrix.html": getrix(c), "moduli/idealista.html": idealista()}
