"""Archivio dell'agenzia: indice locale di documenti, calendari e posta, OCR compreso, e ricerca senza AI.

    indice.py      il file SQLite con il testo (FTS5): scrittura, ricerca, lettura
    posto.py       dove sta l'indice; trasloco.py ci porta quello delle prime versioni
    lettori.py     il testo dentro PDF, Office, testo, posta salvata, file firmati
    ocr.py         le pagine senza testo e le immagini, con il motore del sistema (Vision o Windows.Media.Ocr)
    calendari.py   gli eventi da un indirizzo ICS segreto
    imap.py        una casella di posta in sola lettura
    posta.py       la copia locale di una casella
    messaggi.py    testo e allegati di un messaggio
    lettura.py     mail e allegati letti in un processo a parte, con un limite di tempo
    caselle.py     password, prova e rimozione di una casella
    aggiorna.py    un giro di aggiornamento: solo quello che è cambiato, uno alla volta, con il suo stato
    pianifica.py   il giro automatico: LaunchAgent su macOS, Utilità di pianificazione su Windows

    python -m motore.archivio aggiorna | cerca "parole" | stato | pianifica | togli | password | togli-casella | allegato
"""
