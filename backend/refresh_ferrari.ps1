# Sellers of the Ferrari of the demo: Google "world" + read of the pages (TinyFish, Firecrawl) -> demo.  Run it in the backend folder.
#   .\refresh_ferrari.ps1 -Models MX40604-161,MXR40604-022,MX40604-101     (3 models first: a test)
#   .\refresh_ferrari.ps1 -Limit 10                                        (the first 10 that have no Google file yet)
#   .\refresh_ferrari.ps1                                                  (all of them that have no Google file yet; it asks first)
#   -Force  = also the models that already have a Google file (it costs again)
# Cost: Google about US$ 0.066 per model; Firecrawl about 2 credits per model; the readers of TinyFish: about 23 pages per model.
param([string[]]$Models, [int]$Limit = 0, [switch]$Force, [switch]$Yes)

$need = "TINYFISH_API_KEY", "FIRECRAWL_API_KEY", "DATAFORSEO_LOGIN", "DATAFORSEO_PASSWORD"
$missing = $need | Where-Object { -not (Get-Item "Env:$_" -ErrorAction SilentlyContinue) }
if ($missing) { Write-Host "Missing in this terminal: $($missing -join ', '). Set them first with  `$env:NAME = '...'" -ForegroundColor Red; exit 1 }

if (-not $Models) {
  $Models = python s1_query.py summary --mark Ferrari | ForEach-Object { if ($_ -match '^(MX\S+-\d{3})\s') { $Matches[1] } }
}
if (-not $Force) { $Models = $Models | Where-Object { -not (Test-Path "s1_runs\google\$_.json") } }
if ($Limit -gt 0) { $Models = $Models | Select-Object -First $Limit }
$n = @($Models).Count
if ($n -eq 0) { Write-Host "Nothing to do: all these models have a Google file already (use -Force to repeat)."; exit 0 }
Write-Host ("{0} models. Google about US$ {1:N2}; Firecrawl about {2} credits." -f $n, ($n * 0.066), ($n * 2))
if (-not $Yes) { if ((Read-Host "Continue? (y/n)") -ne "y") { exit 0 } }

$i = 0; $failed = @()
foreach ($m in $Models) {
  $i++; Write-Host "[$i/$n] $m" -ForegroundColor Cyan
  python s1_query.py google --mpn $m --from-static --target world --depth 30
  if ($LASTEXITCODE -ne 0) { $failed += "$m (google)"; continue }
  python s1_query.py read --mpn $m --from-static --firecrawl --to-demo
  if ($LASTEXITCODE -ne 0) { $failed += "$m (read)" }
}
Write-Host "`nDone: $($n - $failed.Count) of $n models." -ForegroundColor Green
if ($failed) { Write-Host ("Failed (run them again): " + ($failed -join ", ")) -ForegroundColor Yellow }
python check_demo.py