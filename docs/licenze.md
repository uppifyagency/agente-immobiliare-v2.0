# Licenze delle librerie

Il plugin è MIT e non contiene copie di queste librerie: le installa `pip` da PyPI, sul computer di chi lo usa.
Verifica del 24/12/2026, sui file di licenza dentro i pacchetti già compilati per macOS e Windows.

| Libreria | Versione letta | Licenza | A cosa serve |
|---|---|---|---|
| [pypdfium2](https://github.com/pypdfium2-team/pypdfium2) | 5.16.0 | BSD-3-Clause e Apache-2.0 | testo e pagine dei PDF |
| [openpyxl](https://foss.heptapod.net/openpyxl/openpyxl) (con et_xmlfile) | 3.1.5 | MIT | fogli Excel |
| [Pillow](https://github.com/python-pillow/Pillow) | 13.0.0, e 12.3.0 su Python 3.10 | MIT-CMU | immagini |
| [python-dateutil](https://github.com/dateutil/dateutil) | 4.0.0, e 3.0.0 su Python 3.10 | BSD-3-Clause, la 3.0.0 anche Apache-2.0 | eventi che si ripetono |
| [six](https://github.com/benjaminp/six) | 1.17.0 | MIT | la chiede python-dateutil 3.0.0 |
| [tzdata](https://github.com/python/tzdata) | 2026.6 | Apache-2.0 | fusi orari, su Windows |
| [psutil](https://github.com/giampaolo/psutil) | 7.2.2 | BSD-3-Clause | processi, su Windows |
| [pywinpty](https://github.com/andfoy/pywinpty) | 3.1.2 | MIT | terminale, su Windows |
| [tomli](https://github.com/hukkin/tomli) | 2.5.0 | MIT | configurazione, su Python 3.10 |

Nessuna è AGPL o GPL. Due file di licenza nominano la GPL, senza che riguardi il plugin:

- **Pillow** include FreeType, che si può usare con la licenza FTL (simile alla BSD) oppure con la GPLv2: qui vale la
  FTL. Il testo di XZ cita la GPL per script e file di compilazione che non stanno nel pacchetto.
- **pypdfium2** include ICU, il cui testo cita la GPL per due file usati solo per compilare, con un'eccezione apposta.

## PDF: pypdfium2 e PDFium

pypdfium2 è il collegamento Python a [PDFium](https://pdfium.googlesource.com/pdfium/), la libreria dei PDF di Chrome,
già compilata dentro il pacchetto. PDFium è BSD-3-Clause. Le librerie che porta con sé (FreeType, HarfBuzz, OpenJPEG,
libjpeg-turbo, libpng, libtiff, Little CMS, zlib, ICU, Abseil e altre) hanno licenze permissive; i testi sono nel
pacchetto installato, in `pypdfium2-*.dist-info/licenses`.

Pacchetti già compilati: Windows a 32 e 64 bit e ARM64, macOS Intel e Apple Silicon. Le versioni recenti chiedono
macOS 13; su macOS 11 e 12 `pip` ne sceglie da solo una meno recente. Il plugin accetta le versioni 5: i test dei PDF
passano con la 5.0.0 e con la 5.16.0, su macOS.

## Prima di aggiungere una libreria

Leggi la licenza nel pacchetto che si installa, comprese le librerie incluse, e aggiungi una riga qui. Niente AGPL o
GPL: chi distribuisce il plugin dovrebbe rispettarne le condizioni su tutto il codice.
