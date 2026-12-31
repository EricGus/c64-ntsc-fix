@echo off
rem @TITLE@ - unofficial NTSC patch, for Windows 10 and 11.
rem Drag the original file(s) onto this file. The fixed file is written next to the original,
rem which is not changed. The work is done by the PowerShell part below; read it if you like.
setlocal DisableDelayedExpansion
set "SELF=%~f0"
set "HERE=%~dp0"
if "%~1"=="" echo Drag the original onto this file: @INPUTS@
:next
if "%~1"=="" goto done
set "IN=%~f1"
powershell -NoProfile -Command "$t=[IO.File]::ReadAllText($env:SELF); Invoke-Expression $t.Substring($t.LastIndexOf('#PS-PART')+8)"
shift
goto next
:done
echo.
pause
exit /b
#PS-PART
$ErrorActionPreference = 'Stop'
$T = @(
@TABLE@)
function Sha([byte[]]$b) { $c = [Security.Cryptography.SHA1]::Create(); ([BitConverter]::ToString($c.ComputeHash($b)) -replace '-', '').ToLower() }
function Num { [long]$d = 0; [long]$m = 1; while ($true) { [long]$x = $script:p[$script:i]; $script:i++; $d += ($x -band 127) * $m; if ($x -band 128) { return $d }; $m *= 128; $d += $m } }
function Rel { [long]$n = Num; if ($n -band 1) { return -($n -shr 1) }; return ($n -shr 1) }
try {
  $in = $env:IN; Write-Host $in
  [byte[]]$s = [IO.File]::ReadAllBytes($in); $h = Sha $s
  $e = $T | Where-Object { $_.src -eq $h } | Select-Object -First 1
  if ($T | Where-Object { $_.dst -eq $h }) { Write-Host '  This is already the fixed version.'; return }
  if (-not $e) {
    Write-Host '  NOT the right original, nothing written.'; Write-Host "  its SHA-1:  $h"
    foreach ($x in $T) { Write-Host "  expected:   $($x.src)  ($($x.name))" }; return
  }
  [byte[]]$script:p = [IO.File]::ReadAllBytes((Join-Path $env:HERE $e.patch)); $script:i = 4
  $null = Num; $size = Num; $meta = Num; $script:i += $meta
  $o = New-Object byte[] $size; [long]$n = 0; [long]$a = 0; [long]$b = 0; $end = $script:p.Length - 12
  while ($script:i -lt $end) {
    [long]$v = Num; [long]$l = ($v -shr 2) + 1
    switch ($v -band 3) {
      0 { [Array]::Copy($s, $n, $o, $n, $l); $n += $l }
      1 { [Array]::Copy($script:p, $script:i, $o, $n, $l); $n += $l; $script:i += $l }
      2 { $a += Rel; [Array]::Copy($s, $a, $o, $n, $l); $a += $l; $n += $l }
      3 { $b += Rel; for ([long]$k = 0; $k -lt $l; $k++) { $o[$n] = $o[$b]; $n++; $b++ } }
    }
  }
  if ((Sha $o) -ne $e.dst) { Write-Host '  The result failed its check, nothing written.'; return }
  $out = Join-Path ([IO.Path]::GetDirectoryName($in)) $e.out
  $f = New-Object IO.FileStream($out, [IO.FileMode]::CreateNew); try { $f.Write($o, 0, $o.Length) } finally { $f.Close() }
  Write-Host "  OK: $out"
} catch { Write-Host "  Error, nothing changed: $($_.Exception.Message)" }
