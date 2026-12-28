# OCR con il motore integrato di Windows (Windows.Media.Ocr, italiano), sul PC dell'agenzia: niente servizi esterni.
#
#   powershell -NoProfile -ExecutionPolicy Bypass -File ocr_windows.ps1 <cartella con i .png> <uscita.json> [filtro]
#   powershell -NoProfile -ExecutionPolicy Bypass -File ocr_windows.ps1 -Flusso
#
# Con la cartella scrive {"<nome del file>": "<testo>"} per i PNG (filtro predefinito: *-Domanda-p*.png). Riprende da
# un'uscita gia' scritta: rilegge solo i file che mancano. Vuole la lingua italiana.
# Con -Flusso resta acceso: stampa {"lingua": "it-IT"}, poi per ogni percorso letto dallo standard input una riga
# {"testo": "..."} oppure {"errore": "..."}. Senza l'italiano usa la lingua dell'utente e lo dice nella prima riga.
# Lo usa motore/archivio/ocr.py.
[CmdletBinding(DefaultParameterSetName = "Cartella")]
param(
  [Parameter(Mandatory, Position = 0, ParameterSetName = "Cartella")][string]$Cartella,
  [Parameter(Mandatory, Position = 1, ParameterSetName = "Cartella")][string]$Uscita,
  [Parameter(Position = 2, ParameterSetName = "Cartella")][string]$Filtro = "*-Domanda-p*.png",
  [Parameter(Mandatory, ParameterSetName = "Flusso")][switch]$Flusso
)
$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Runtime.WindowsRuntime
[void][Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]
[void][Windows.Graphics.Imaging.BitmapDecoder, Windows.Foundation, ContentType = WindowsRuntime]

$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq "AsTask" -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Attendi($op, [Type]$tipo) {
  $t = $asTask.MakeGenericMethod($tipo).Invoke($null, @($op)); $t.Wait(-1) | Out-Null; $t.Result
}

$italiano = [Windows.Media.Ocr.OcrEngine]::AvailableRecognizerLanguages | Where-Object { $_.LanguageTag -eq "it-IT" }
$motore = if ($italiano) { [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($italiano) }

function Leggi([string]$percorso) {
  $aperto = $null
  $bmp = $null
  try {
    # Dalla memoria: aperto dal decodificatore, il file resta occupato per un po' e la pagina dopo non si può scrivere.
    $byte = New-Object IO.MemoryStream (, [IO.File]::ReadAllBytes($percorso))
    $aperto = [System.IO.WindowsRuntimeStreamExtensions]::AsRandomAccessStream($byte)
    $dec = Attendi ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($aperto)) ([Windows.Graphics.Imaging.BitmapDecoder])
    $bmp = Attendi ($dec.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
    $ris = Attendi ($motore.RecognizeAsync($bmp)) ([Windows.Media.Ocr.OcrResult])
    ($ris.Lines | ForEach-Object { $_.Text }) -join "`n"
  } finally {
    if ($bmp) { $bmp.Dispose() }
    if ($aperto) { $aperto.Dispose() }
  }
}

if ($Flusso) {
  if (-not $motore) { $motore = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages() }
  # UTF-8 senza BOM nei due versi, qualunque sia la code page della console.
  $utf8 = New-Object Text.UTF8Encoding $false
  $entrata = New-Object IO.StreamReader ([Console]::OpenStandardInput()), $utf8
  $esce = New-Object IO.StreamWriter ([Console]::OpenStandardOutput()), $utf8
  $esce.AutoFlush = $true
  if (-not $motore) { $esce.WriteLine('{"errore":"OCR di Windows non disponibile"}'); exit 3 }
  $esce.WriteLine((@{ lingua = [string]$motore.RecognizerLanguage.LanguageTag } | ConvertTo-Json -Compress))
  while ($null -ne ($percorso = $entrata.ReadLine())) {
    try { $voce = @{ testo = [string](Leggi $percorso) } }
    catch { $voce = @{ errore = "OCR di Windows, " + $_.Exception.GetBaseException().GetType().Name } }
    $esce.WriteLine(($voce | ConvertTo-Json -Compress))
  }
  exit 0
}

if (-not $motore) { throw "OCR italiano di Windows non disponibile" }
$testi = @{}
if (Test-Path $Uscita) { (Get-Content $Uscita -Raw -Encoding UTF8 | ConvertFrom-Json).PSObject.Properties | ForEach-Object { $testi[$_.Name] = $_.Value } }
$file = Get-ChildItem $Cartella -Filter $Filtro | Where-Object { -not $testi.ContainsKey($_.Name) } | Sort-Object Name
$n = 0
foreach ($f in $file) {
  $testi[$f.Name] = [string](Leggi $f.FullName)
  $n++
  if ($n % 100 -eq 0) {
    $testi | ConvertTo-Json -Depth 2 | Set-Content -Encoding UTF8 $Uscita
    "$n/$($file.Count)"
  }
}
$testi | ConvertTo-Json -Depth 2 | Set-Content -Encoding UTF8 $Uscita
"pagine lette ora: $n, in tutto: $($testi.Count)"
