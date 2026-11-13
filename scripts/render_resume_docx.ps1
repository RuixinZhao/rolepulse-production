param(
  [Parameter(Mandatory=$true)][string]$InputDirectory,
  [Parameter(Mandatory=$true)][string]$OutputDirectory,
  [int]$Limit = 0,
  [ValidateRange(0,7)][int]$WorkerIndex = 0,
  [ValidateRange(1,8)][int]$WorkerCount = 1
)
$ErrorActionPreference = 'Stop'
$inputRoot = (Resolve-Path -LiteralPath $InputDirectory).Path
$outputRoot = [System.IO.Path]::GetFullPath($OutputDirectory)
$workspace = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
if (-not $outputRoot.StartsWith($workspace + [System.IO.Path]::DirectorySeparatorChar)) {
  throw 'Render output must stay within the workspace.'
}
New-Item -ItemType Directory -Path $outputRoot -Force | Out-Null
$files = @(Get-ChildItem -LiteralPath $inputRoot -Filter '*.docx' -File | Sort-Object Name)
if ($WorkerIndex -ge $WorkerCount) { throw 'WorkerIndex must be below WorkerCount.' }
if ($WorkerCount -gt 1) {
  $files = @(for ($fileIndex=0; $fileIndex -lt $files.Count; $fileIndex++) {
    if (($fileIndex % $WorkerCount) -eq $WorkerIndex) { $files[$fileIndex] }
  })
}
if ($Limit -gt 0) { $files = @($files | Select-Object -First $Limit) }
$word = $null
$report = [System.Collections.Generic.List[object]]::new()
try {
  $word = New-Object -ComObject Word.Application
  $word.Visible = $false
  $word.ScreenUpdating = $false
  $word.DisplayAlerts = 0
  $word.AutomationSecurity = 3
  foreach ($file in $files) {
    $doc = $null
    $pdfPath = Join-Path $outputRoot ($file.BaseName + '.pdf')
    if (Test-Path -LiteralPath $pdfPath) { continue }
    try {
      $doc = $word.Documents.Open($file.FullName, $false, $true, $false)
      $doc.ShowGrammaticalErrors = $false
      $doc.ShowSpellingErrors = $false
      $doc.ExportAsFixedFormat($pdfPath,17)
      $report.Add([pscustomobject]@{file=$file.Name;status='success'})
    } catch {
      $report.Add([pscustomobject]@{file=$file.Name;status='error';error=$_.Exception.GetType().Name})
    } finally {
      if ($null -ne $doc) {
        $doc.Close(0)
        [void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($doc)
      }
    }
    if (($report.Count % 50) -eq 0) { Write-Output ('Rendered ' + $report.Count + '/' + $files.Count) }
  }
} finally {
  if ($null -ne $word) {
    $word.Quit()
    [void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($word)
  }
  $reportName = if ($WorkerCount -gt 1) { 'word_render_report_' + $WorkerIndex + '.json' } else { 'word_render_report.json' }
  $report | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath (Join-Path $outputRoot $reportName) -Encoding utf8
}
Write-Output ('Rendered ' + $report.Count + ' documents')
