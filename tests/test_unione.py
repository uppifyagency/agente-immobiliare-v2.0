"""Casi sintetici per gli annunci pubblicati su più portali."""
import unittest
from dataclasses import replace

from motore.portali.modello import Dettaglio
from motore.portali.unione import Regola, avvisi_gruppo, da_verificare, indirizzo_di, motivo_coppia, raggruppa
from tests.conftest import annuncio_sintetico


class TestAffitti(unittest.TestCase):
    testo = "Rif. ZZ900 Casetta di prova con due stanze gialle una veranda di legno il forno a volta e una dispensa grande"
    base = replace(annuncio_sintetico(), portale="primo", indirizzo="Viale Prova 14", piano="1", mq=61,
                   titolo="Casetta", agenzia="Agenzia Prova Case", descrizione=testo,
                   dettaglio=None, comune="Bologna", prezzo=710, ribasso_pct=None)
    copia = replace(base, portale="secondo", indirizzo="Viale Prova s.n.c.", mq=None)

    def test_senza_mq_con_descrizione_o_dettaglio(self):
        breve = replace(self.base, descrizione="Casetta")
        self.assertIsNone(motivo_coppia(breve, self.copia))
        dettaglio = Dettaglio(descrizione=self.testo, caratteristiche=[], letto_il="oggi")
        terzo = replace(self.base, portale="terzo", indirizzo="Viale Prova")
        gruppo, = raggruppa([replace(breve, dettaglio=dettaglio), self.copia, terzo])
        self.assertEqual(len(gruppo.annunci), 3)

    def test_riferimento_con_agenzia(self):
        breve = replace(self.copia, descrizione="RIF ZZ900", agenzia="Case Agenzia Prova")
        self.assertEqual(motivo_coppia(self.base, breve).regola, Regola.RIFERIMENTO)
        self.assertIsNone(motivo_coppia(self.base, replace(breve, agenzia="Altra")))

    def test_contraddizioni_non_superate_dal_testo(self):
        for dati in [dict(comune="Imola"), dict(indirizzo="Viale Prova 15"),
                     dict(indirizzo="Via Rose"), dict(piano="2"), dict(mq=99),
                     dict(descrizione=self.testo.replace("ZZ900", "ZZ901"))]:
            with self.subTest(dati=dati):
                self.assertIsNone(motivo_coppia(self.base, replace(self.copia, **dati)))

    def test_testo_modello_e_piani_diversi(self):
        altro = replace(self.base, id="altra", piano="2")
        self.assertEqual(len(raggruppa([self.base, altro, self.copia])), 3)
        self.assertIsNone(motivo_coppia(self.base, replace(self.copia, mq=61, piano="2")))

    def test_indirizzi(self):
        a = replace(self.base, indirizzo="Strada Prova 9", titolo="Casetta strada Prova 9 14, Imola")
        self.assertEqual(indirizzo_di(a), indirizzo_di(replace(a, indirizzo="Strada Prova 9, 14")))
        self.assertEqual(indirizzo_di(replace(a, indirizzo="Vicolo S. Prova, ")),
                         indirizzo_di(replace(a, indirizzo="Vicolo San Prova")))

    def test_denominazioni_regionali(self):
        for tipo in ("Androna", "Calle", "Campiello", "Carrer", "Carruggio", "Salizada", "Trazzera"):
            with self.subTest(tipo=tipo):
                a = replace(self.base, indirizzo=f"{tipo} Ada Prova 14")
                coda = replace(self.copia, mq=61, indirizzo=f"{tipo} Prova, 14")
                self.assertEqual(motivo_coppia(a, coda).regola, Regola.VIA_E_CIVICO)
                self.assertIsNone(motivo_coppia(a, replace(coda, indirizzo="Via Prova, 14")))
                self.assertIsNone(motivo_coppia(a, replace(coda, indirizzo=f"{tipo} Prova, 15")))

    def test_un_nome_senza_tipo_resta_un_nome(self):
        for nome in ("Costa", "Corte", "Ruga"):
            with self.subTest(nome=nome):
                self.assertEqual(indirizzo_di(replace(self.base, indirizzo=f"{nome}, 14")).nome, (nome.lower(),))

    def test_strade_numerate_con_lo_stesso_nome_restano_divise(self):
        for tipo in ("Vico", "Traversa"):
            a = replace(self.base, indirizzo=f"{tipo} I Prova 14")
            for altra in (f"{tipo} II Prova, 14", f"{tipo} III Prova, 14"):
                with self.subTest(altra=altra):
                    self.assertIsNone(motivo_coppia(a, replace(self.copia, mq=61, indirizzo=altra)))

    def test_la_frazione_scritta_da_un_portale_solo_non_divide(self):
        a = replace(self.base, indirizzo="Frazione Prova")
        self.assertIsNotNone(motivo_coppia(a, replace(self.copia, mq=61, indirizzo="Prova")))

    def test_civico_dal_titolo_con_san_abbreviato(self):
        a = replace(self.base, indirizzo="Vicolo S. Prova, ", titolo="Casetta vicolo San Prova, 14, Imola")
        self.assertEqual(indirizzo_di(a).civico, 14)

    def test_avvisi_sui_gruppi_uniti(self):
        gruppo, = raggruppa([replace(self.base, piano="R"), self.copia])
        self.assertIn("primo R", avvisi_gruppo(gruppo)[0])
        gruppo, = raggruppa([replace(a, indirizzo=None) for a in (self.base, self.copia)])
        self.assertIn("Indirizzo assente", avvisi_gruppo(gruppo)[0])

    def test_conflitto_mq_segnalato_anche_con_terzo_senza_mq(self):
        terzo = replace(self.base, portale="terzo", mq=40)
        gruppi = raggruppa([self.base, self.copia, terzo])
        self.assertEqual(len(gruppi), 2)
        caso, = da_verificare(gruppi)
        self.assertIn("superfici diverse", caso["motivo"])

    def test_non_preferisce_la_superficie_minore_quando_mancano_i_mq(self):
        # Due versioni della stessa offerta, più una con superficie discordante.
        terzo = replace(self.base, portale="terzo", mq=40, descrizione="Rif ZZ900 " + self.testo + " e giardino")
        gruppi = raggruppa([terzo, self.copia, self.base])
        self.assertIn({"primo", "secondo"}, [set(g.portali) for g in gruppi])
        self.assertIn("zz900", da_verificare(gruppi)[0]["motivo"])

    def test_foto_e_coordinate_sono_solo_indizi(self):
        a = replace(self.base, agenzia=None, foto="foto.jpg", lat=44.0, lon=11.0)
        b = replace(a, portale="altro", mq=None, descrizione=None)
        for copia in (b, replace(b, foto=None)):
            gruppi = raggruppa([a, copia])
            self.assertEqual(len(gruppi), 2)
            self.assertEqual(len(da_verificare(gruppi)), 1)
