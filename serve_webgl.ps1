# WebGLBuild を同じWi-Fiのスマホから開くための簡易サーバー（管理者権限いらず）
# 使い方: 「スマホで開く.bat」(serve_webgl.ps1 を実行)をダブルクリック → 表示された http://192.168.x.x:8080 をスマホのブラウザで開く
# 止めるときはこの黒い画面を閉じる
$ErrorActionPreference = 'Stop'
$root = Join-Path $PSScriptRoot 'WebGLBuild'
$port = 8080
if (-not (Test-Path (Join-Path $root 'index.html'))) { Write-Host "WebGLBuild\index.html がありません。先に Unity でビルドしてください。"; Read-Host; exit }

$types = @{ '.html'='text/html; charset=utf-8'; '.js'='application/javascript'; '.wasm'='application/wasm';
            '.data'='application/octet-stream'; '.css'='text/css'; '.png'='image/png'; '.ico'='image/x-icon';
            '.json'='application/json'; '.br'='application/octet-stream'; '.gz'='application/octet-stream' }

$listener = New-Object System.Net.Sockets.TcpListener([System.Net.IPAddress]::Any, $port)
$listener.Start()
$ips = Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.IPAddress -notlike '127.*' -and $_.IPAddress -notlike '169.254.*' } | Select-Object -ExpandProperty IPAddress
Write-Host ""
Write-Host "=== サーバー起動中（止めるときはこの画面を閉じる） ==="
Write-Host "PC で確認:   http://localhost:$port"
foreach ($ip in $ips) { Write-Host "スマホで開く: http://${ip}:$port   （PCと同じWi-Fiにつなぐこと）" }
Write-Host "※初回に Windows のファイアウォール確認が出たら「プライベート ネットワーク」で許可"
Write-Host ""

while ($true) {
  $client = $listener.AcceptTcpClient()
  try {
    $stream = $client.GetStream()
    $reader = New-Object System.IO.StreamReader($stream)
    $line = $reader.ReadLine()
    while (($h = $reader.ReadLine()) -ne '' -and $h -ne $null) { }
    if (-not $line) { $client.Close(); continue }
    $path = [Uri]::UnescapeDataString(($line.Split(' ')[1]).Split('?')[0])
    if ($path -eq '/') { $path = '/index.html' }
    $file = [System.IO.Path]::GetFullPath((Join-Path $root $path.TrimStart('/')))
    if ($file.StartsWith($root) -and (Test-Path $file -PathType Leaf)) {
      $ext = [System.IO.Path]::GetExtension($file).ToLower()
      $ct = $types[$ext]; if (-not $ct) { $ct = 'application/octet-stream' }
      $len = (Get-Item $file).Length
      $head = "HTTP/1.1 200 OK`r`nContent-Type: $ct`r`nContent-Length: $len`r`nConnection: close`r`n`r`n"
      $hb = [System.Text.Encoding]::ASCII.GetBytes($head); $stream.Write($hb, 0, $hb.Length)
      $fs = [System.IO.File]::OpenRead($file); $fs.CopyTo($stream); $fs.Close()
      Write-Host "200 $path"
    } else {
      $hb = [System.Text.Encoding]::ASCII.GetBytes("HTTP/1.1 404 Not Found`r`nContent-Length: 0`r`nConnection: close`r`n`r`n")
      $stream.Write($hb, 0, $hb.Length); Write-Host "404 $path"
    }
    $stream.Flush()
  } catch { Write-Host "err: $_" } finally { $client.Close() }
}
