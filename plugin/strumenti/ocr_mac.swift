// OCR con il motore integrato di macOS (Vision, italiano), sul Mac dell'agenzia: niente servizi esterni.
// È la controparte di ocr_windows.ps1, con gli stessi argomenti e la stessa uscita.
//
//   swift ocr_mac.swift <cartella con i .png> <uscita.json> [filtro]
//   swift ocr_mac.swift --flusso
//
// Con la cartella scrive {"<nome del file>": "<testo>"} per i PNG (filtro predefinito: *-Domanda-p*.png, jolly * e ?).
// Riprende da un'uscita già scritta: rilegge solo i file che mancano.
// Con --flusso resta acceso: stampa {"lingua": "it-IT"}, poi per ogni percorso letto dallo standard input una riga
// {"testo": "..."} oppure {"errore": "..."}. Lo usa motore/archivio/ocr.py.
import Foundation
import Vision

let argomenti = CommandLine.arguments

func leggi(_ immagine: URL) throws -> String {
    let richiesta = VNRecognizeTextRequest()
    richiesta.recognitionLevel = .accurate
    richiesta.recognitionLanguages = ["it-IT"]
    richiesta.usesLanguageCorrection = true
    let gestore = VNImageRequestHandler(url: immagine, options: [:])
    try gestore.perform([richiesta])
    return (richiesta.results ?? []).compactMap { $0.topCandidates(1).first?.string }.joined(separator: "\n")
}

func rispondi(_ voce: [String: String]) throws {
    FileHandle.standardOutput.write(try JSONSerialization.data(withJSONObject: voce) + Data([10]))
}

if argomenti.count == 2 && argomenti[1] == "--flusso" {
    try rispondi(["lingua": "it-IT"])
    while let percorso = readLine() {
        try autoreleasepool {
            do {
                try rispondi(["testo": try leggi(URL(fileURLWithPath: percorso))])
            } catch {
                try rispondi(["errore": "Vision, codice \((error as NSError).code)"])
            }
        }
    }
    exit(0)
}

guard argomenti.count >= 3 else {
    FileHandle.standardError.write("uso: swift ocr_mac.swift <cartella> <uscita.json> [filtro] | --flusso\n".data(using: .utf8)!)
    exit(2)
}
let cartella = URL(fileURLWithPath: argomenti[1], isDirectory: true)
let uscita = URL(fileURLWithPath: argomenti[2])
let filtro = argomenti.count > 3 ? argomenti[3] : "*-Domanda-p*.png"

func corrisponde(_ nome: String, _ modello: String) -> Bool {
    NSPredicate(format: "SELF LIKE %@", modello).evaluate(with: nome)  // * e ? come nel -Filter di PowerShell
}

func salva(_ testi: [String: String]) throws {
    let dati = try JSONSerialization.data(withJSONObject: testi, options: [.prettyPrinted, .sortedKeys])
    try dati.write(to: uscita, options: .atomic)
}

var testi: [String: String] = [:]
if let dati = try? Data(contentsOf: uscita),
   let letti = try? JSONSerialization.jsonObject(with: dati) as? [String: String] {
    testi = letti
}

let nomi = try FileManager.default.contentsOfDirectory(atPath: cartella.path)
    .filter { corrisponde($0, filtro) && testi[$0] == nil }
    .sorted()

var n = 0
for nome in nomi {
    testi[nome] = try leggi(cartella.appendingPathComponent(nome))
    n += 1
    if n % 100 == 0 {
        try salva(testi)
        print("\(n)/\(nomi.count)")
    }
}
try salva(testi)
print("pagine lette ora: \(n), in tutto: \(testi.count)")
