<#
  stock.ps1 - 股票项目服务管理脚本 (Windows / PowerShell 5.1+)
  ------------------------------------------------------------------
  用法（命令行方式）：
    powershell -ExecutionPolicy Bypass -File stock.ps1 <动作> [目标]
    动作: start | stop | restart | status
    目标: backend | frontend | lagun   (省略 = 前后端一起)

  用法（双击方式）：
    双击 stock.bat 打开交互菜单，选择「1. 启动全部」启动前后端，
    服务以后台静默方式运行，日志写入 logs/ 目录。

  端口约定：
    后端  http://127.0.0.1:8000   (Swagger 文档: /docs)
    前端  http://127.0.0.1:5173
    数据库 MySQL 3306
#>

$ErrorActionPreference = 'Continue'
$ProjectRoot   = Split-Path -Parent $MyInvocation.MyCommand.Path
$BackendDir    = Join-Path $ProjectRoot 'backend'
$FrontendDir   = Join-Path $ProjectRoot 'frontend'
$PidDir        = Join-Path $ProjectRoot '.pids'
$BackendPidFile  = Join-Path $PidDir 'backend.pid'
$FrontendPidFile = Join-Path $PidDir 'frontend.pid'
$LagunPidFile    = Join-Path $PidDir 'lagun.pid'

$BE_PORT = 8000
$FE_PORT = 5173
$DB_PORT = 3306
$LAGUN_PORT = 8080

$LogDir = Join-Path $ProjectRoot 'logs'

# 运行时：显式使用本机独立环境（D:\program 下），不回退到任何 venv
$PythonExe = if (Test-Path 'D:\program\python\python.exe') { 'D:\program\python\python.exe' } else { 'python' }
$NpmExe    = if (Test-Path 'D:\program\node\npm.cmd')      { 'D:\program\node\npm.cmd' }      else { 'npm' }
$LagunPythonExe = $PythonExe
$LagunScript = Join-Path $ProjectRoot 'tools\lagun\run_lagun.py'

function Ensure-PidDir {
  if (-not (Test-Path $PidDir)) { New-Item -ItemType Directory -Path $PidDir | Out-Null }
}

function Ensure-LogDir {
  if (-not (Test-Path $LogDir)) { New-Item -ItemType Directory -Path $LogDir | Out-Null }
}

function Get-Pid ([string]$file) {
  if (Test-Path $file) {
    $v = (Get-Content $file -ErrorAction SilentlyContinue)
    if ($v -match '^\d+$') { return [int]$v }
  }
  return $null
}

function Is-Alive ([int]$procId) {
  if (-not $procId) { return $false }
  try { return ((Get-Process -Id $procId -ErrorAction SilentlyContinue) -ne $null) } catch { return $false }
}

function Port-Listening ([int]$port) {
  try {
    $c = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
    return ($c -ne $null)
  } catch { return $false }
}

function Wait-Port ([int]$port, [int]$seconds) {
  for ($i = 0; $i -lt $seconds; $i++) {
    if (Port-Listening $port) { return $true }
    Start-Sleep -Seconds 1
  }
  return (Port-Listening $port)
}

function Wait-PortFree ([int]$port, [int]$seconds) {
  for ($i = 0; $i -lt $seconds; $i++) {
    if (-not (Port-Listening $port)) { return $true }
    Start-Sleep -Seconds 1
  }
  return (-not (Port-Listening $port))
}

# 按端口兜底杀进程（pid 文件丢失/失效时也能关干净）
# 优先用 PowerShell 原生 Stop-Process；失败再退化到 taskkill（带 /T 树杀）。
# 返回 @{ Killed; Failed; Errors }，Failed 为未杀掉的 PID 列表，Errors 记录各自失败原因。
function Kill-ByPort ([int]$port) {
  $killed = 0
  $failed = @()
  $errors = @{}
  $targets = @()
  try {
    $conns = Get-NetTCPConnection -LocalPort $port -ErrorAction SilentlyContinue
    $targets = @($conns | ForEach-Object { $_.OwningProcess } |
                 Where-Object { $_ -gt 4 } | Sort-Object -Unique)
  } catch {}
  foreach ($p in $targets) {
    $reason = ''
    try { Stop-Process -Id $p -Force -ErrorAction Stop } catch {
      $reason = $_.Exception.Message
      try { & taskkill /PID $p /T /F 2>$null | Out-Null } catch {}
    }
    Start-Sleep -Milliseconds 300
    if (Get-Process -Id $p -ErrorAction SilentlyContinue) {
      $failed += $p
      $errors[$p] = $reason
    } else {
      $killed++
    }
  }
  return @{ Killed = $killed; Failed = $failed; Errors = $errors }
}

# 端口仍被占用时，明确报出占用进程，便于手动处理
function Report-PortOwner ([int]$port) {
  try {
    $conns = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
    if (-not $conns) { return }
    $pids = @($conns | ForEach-Object { $_.OwningProcess } |
              Where-Object { $_ -gt 4 } | Sort-Object -Unique)
    foreach ($p in $pids) {
      $name = ''
      try { $name = (Get-Process -Id $p -ErrorAction SilentlyContinue).ProcessName } catch {}
      Write-Host ('         占用进程: PID=' + $p + ' (' + $name + ')') -ForegroundColor Yellow
    }
    if ($pids.Count -gt 0) {
      Write-Host '         处理：在任务管理器中结束以上进程，或以管理员身份重跑本脚本。' -ForegroundColor Yellow
    }
  } catch {}
}

# ---- 依赖预检 ----
function Test-BackendReady {
  # 1) 文件系统检查解释器旁的 uvicorn 包目录（最稳，不依赖子进程调用）
  if (Test-Path $PythonExe) {
    $uvDir = Join-Path (Split-Path $PythonExe) 'Lib\site-packages\uvicorn'
    if (Test-Path $uvDir) { return $true }
  }
  # 2) 回退：尝试 import 检测
  try {
    & $PythonExe -c 'import uvicorn' 2>$null
    if ($LASTEXITCODE -eq 0) { return $true }
  } catch {}
  Write-Host ('  [提示] 未检测到 uvicorn（解释器: ' + $PythonExe + '）。') -ForegroundColor Yellow
  Write-Host '         请在菜单选「7. 安装依赖」，或手动执行: cd backend && pip install -e .' -ForegroundColor Yellow
  return $false
}

function Test-FrontendReady {
  if (Test-Path (Join-Path $FrontendDir 'node_modules')) { return $true }
  Write-Host '  [提示] frontend/node_modules 不存在，前端依赖未安装。' -ForegroundColor Yellow
  Write-Host '         请在菜单选「7. 安装依赖」，或手动执行: cd frontend && npm install' -ForegroundColor Yellow
  return $false
}

# MySQL：端口不通时尝试作为 Windows 服务自动拉起（服务名形如 MySQL84）
function Ensure-MySQL {
  if (Port-Listening $DB_PORT) { return $true }
  try {
    $svc = Get-Service -Name 'MySQL*' -ErrorAction SilentlyContinue |
           Where-Object { $_.Status -ne 'Running' } | Select-Object -First 1
    if ($svc) {
      Write-Host ('  [MySQL] 尝试启动服务 ' + $svc.Name + ' ...') -ForegroundColor Cyan
      Start-Service -Name $svc.Name -ErrorAction SilentlyContinue
      Start-Sleep -Seconds 3
      if (Port-Listening $DB_PORT) {
        Write-Host '  [MySQL] 已启动 (3306)。' -ForegroundColor Green
        return $true
      }
      Write-Host ('  [MySQL] 服务 ' + $svc.Name + ' 启动失败，可能需要管理员权限。') -ForegroundColor Yellow
    }
  } catch {}
  Write-Host '  [提示] 未检测到 MySQL (3306)，后端访问数据库时会报错。' -ForegroundColor Yellow
  Write-Host '         请手动启动 MySQL 服务（服务名见「服务」管理器，如 MySQL84）。' -ForegroundColor Yellow
  return $false
}

# ---- 启动 / 关闭 ----
function Start-Backend {
  $oldPid = Get-Pid $BackendPidFile
  if ((Is-Alive $oldPid) -or (Port-Listening $BE_PORT)) {
    Write-Host '  [后端] 已在运行 (端口 8000)。' -ForegroundColor Yellow
    return
  }
  if (-not (Test-BackendReady)) { return }
  Ensure-MySQL | Out-Null
  Write-Host '  [后端] 启动中（后台运行，日志写入 logs/）...' -ForegroundColor Cyan
  $exe = $PythonExe
  # -X utf8：确保日志中文以 UTF-8 写入（否则 Windows 下默认 GBK 可能乱码/报错）
  # --reload：开发热重载（改后端代码自动重启）。调度器已有跨进程单例锁，
  #           不会因 reload 的多进程特性导致定时任务重复触发。
  $argList = @('-X', 'utf8', '-m', 'uvicorn', 'app.main:app', '--reload',
               '--host', '127.0.0.1', '--port', "$BE_PORT")
  Ensure-PidDir
  Ensure-LogDir
  $outLog = Join-Path $LogDir 'backend.log'
  $errLog = Join-Path $LogDir 'backend.err.log'
  # -NoNewWindow：显式禁止为子进程创建新控制台窗口（uvicorn 复用菜单所在控制台，输出进日志文件）
  # -RedirectStandardOutput/-RedirectStandardError：日志写入 logs/，菜单窗口不被子进程输出干扰
  $env:PYTHONUTF8 = '1'
  try {
    $proc = Start-Process -FilePath $exe -ArgumentList $argList -WorkingDirectory $BackendDir `
              -NoNewWindow `
              -RedirectStandardOutput $outLog -RedirectStandardError $errLog `
              -PassThru -ErrorAction Stop
  } finally {
    Remove-Item Env:PYTHONUTF8 -ErrorAction SilentlyContinue
  }
  $proc.Id | Out-File $BackendPidFile -Encoding ascii
  if (Wait-Port $BE_PORT 30) {
    Write-Host ('  [后端] 已就绪: http://127.0.0.1:' + $BE_PORT + '   (API 文档: /docs)') -ForegroundColor Green
  } else {
    Write-Host ('  [后端] 进程已启动但 30 秒内端口未就绪，请查看日志: ' + $outLog) -ForegroundColor Yellow
  }
}

function Start-Frontend {
  $oldPid = Get-Pid $FrontendPidFile
  if ((Is-Alive $oldPid) -or (Port-Listening $FE_PORT)) {
    Write-Host '  [前端] 已在运行 (端口 5173)。' -ForegroundColor Yellow
    return
  }
  if (-not (Test-FrontendReady)) { return }
  Write-Host '  [前端] 启动中（后台运行，日志写入 logs/）...' -ForegroundColor Cyan
  Ensure-PidDir
  Ensure-LogDir
  $outLog = Join-Path $LogDir 'frontend.log'
  $errLog = Join-Path $LogDir 'frontend.err.log'
  # npm.cmd 是批处理，靠 PATH 定位 node.exe。Start-Process 子进程不一定继承
  # D:\program\node 的 PATH（尤其双击场景），必须显式把 node 目录注入 PATH，
  # 否则 cmd 报 “‘node’ 不是内部或外部命令”。
  $nodeDir = Split-Path -Parent $NpmExe
  $oldPath = $env:PATH
  if ($nodeDir -and (Test-Path (Join-Path $nodeDir 'node.exe')) -and ($env:PATH -notlike "*$nodeDir*")) {
    $env:PATH = $nodeDir + ';' + $env:PATH
  }
  try {
    # npm.cmd 经 cmd.exe 包裹启动。-NoNewWindow 显式禁止 cmd 弹出新控制台窗口，
    # 输出经重定向写入日志文件，菜单窗口保持干净。
    $inner = '"' + $NpmExe + '" run dev <NUL'
    $proc = Start-Process -FilePath 'cmd.exe' -ArgumentList '/c', $inner -WorkingDirectory $FrontendDir `
              -NoNewWindow `
              -RedirectStandardOutput $outLog -RedirectStandardError $errLog `
              -PassThru -ErrorAction Stop
  } finally {
    $env:PATH = $oldPath
  }
  $proc.Id | Out-File $FrontendPidFile -Encoding ascii
  if (Wait-Port $FE_PORT 30) {
    Write-Host ('  [前端] 已就绪: http://127.0.0.1:' + $FE_PORT) -ForegroundColor Green
  } else {
    Write-Host ('  [前端] 进程已启动但 30 秒内端口未就绪，请查看日志: ' + $outLog) -ForegroundColor Yellow
  }
}

function Start-Lagun {
  $oldPid = Get-Pid $LagunPidFile
  if ((Is-Alive $oldPid) -or (Port-Listening $LAGUN_PORT)) {
    Write-Host '  [Lagun] 已在运行 (端口 8080)。' -ForegroundColor Yellow
    return
  }
  if (-not (Test-Path $LagunPythonExe)) {
    Write-Host ('  [Lagun] Python 环境不存在: ' + $LagunPythonExe) -ForegroundColor Red
    return
  }
  if (-not (Test-Path $LagunScript)) {
    Write-Host ('  [Lagun] 启动脚本不存在: ' + $LagunScript) -ForegroundColor Red
    return
  }
  Write-Host '  [Lagun] 启动中（后台运行，日志写入 logs/）...' -ForegroundColor Cyan
  Ensure-PidDir
  Ensure-LogDir
  $outLog = Join-Path $LogDir 'lagun.log'
  $errLog = Join-Path $LogDir 'lagun.err.log'
  $argList = @($LagunScript, '--no-open', '--host', '127.0.0.1', '--port', "$LAGUN_PORT")
  try {
    $proc = Start-Process -FilePath $LagunPythonExe -ArgumentList $argList -WorkingDirectory $ProjectRoot `
              -NoNewWindow -RedirectStandardOutput $outLog -RedirectStandardError $errLog `
              -PassThru -ErrorAction Stop
  } catch {
    Write-Host ('  [Lagun] 启动失败: ' + $_.Exception.Message) -ForegroundColor Red
    return
  }
  $proc.Id | Out-File $LagunPidFile -Encoding ascii
  if (Wait-Port $LAGUN_PORT 30) {
    Write-Host ('  [Lagun] 已就绪: http://127.0.0.1:' + $LAGUN_PORT) -ForegroundColor Green
  } else {
    Write-Host ('  [Lagun] 进程已启动但 30 秒内端口未就绪，请查看日志: ' + $outLog) -ForegroundColor Yellow
  }
}

function Stop-Backend {
  $procId = Get-Pid $BackendPidFile
  if ($procId -and (Is-Alive $procId)) {
    Write-Host ('  [后端] 关闭中 (PID=' + $procId + ')...') -ForegroundColor Cyan
    try { Stop-Process -Id $procId -Force -ErrorAction Stop } catch {
      Write-Host ('  [后端] 按 PID 终止失败 (' + $_.Exception.Message + ')，改用端口兜底...') -ForegroundColor Yellow
      try { & taskkill /PID $procId /T /F 2>$null | Out-Null } catch {}
    }
  }
  $r = Kill-ByPort $BE_PORT
  $ok = Wait-PortFree $BE_PORT 8
  if (Test-Path $BackendPidFile) { Remove-Item $BackendPidFile -Force -ErrorAction SilentlyContinue }
  if ($ok) {
    Write-Host '  [后端] 已关闭。' -ForegroundColor Green
  } else {
    Write-Host ('  [后端] 关闭失败：端口 ' + $BE_PORT + ' 仍被占用。') -ForegroundColor Red
    Report-PortOwner $BE_PORT
    foreach ($f in $r.Failed) {
      $reason = $r.Errors[$f]
      Write-Host ('         终止失败原因 (PID=' + $f + '): ' + $reason) -ForegroundColor Yellow
    }
    Write-Host '         提示：占用进程可能是由其他会话/更高权限启动的（如管理员窗口、本工具会话），' -ForegroundColor Yellow
    Write-Host '               普通权限窗口无法强制结束。请在该进程来源会话中关闭，或改用管理员 PowerShell 执行。' -ForegroundColor Yellow
  }
}

function Stop-Frontend {
  $procId = Get-Pid $FrontendPidFile
  if ($procId -and (Is-Alive $procId)) {
    Write-Host ('  [前端] 关闭中 (PID=' + $procId + ')...') -ForegroundColor Cyan
    try { Stop-Process -Id $procId -Force -ErrorAction Stop } catch {
      Write-Host ('  [前端] 按 PID 终止失败 (' + $_.Exception.Message + ')，改用端口兜底...') -ForegroundColor Yellow
      try { & taskkill /PID $procId /T /F 2>$null | Out-Null } catch {}
    }
  }
  $r = Kill-ByPort $FE_PORT
  $ok = Wait-PortFree $FE_PORT 8
  if (Test-Path $FrontendPidFile) { Remove-Item $FrontendPidFile -Force -ErrorAction SilentlyContinue }
  if ($ok) {
    Write-Host '  [前端] 已关闭。' -ForegroundColor Green
  } else {
    Write-Host ('  [前端] 关闭失败：端口 ' + $FE_PORT + ' 仍被占用。') -ForegroundColor Red
    Report-PortOwner $FE_PORT
    foreach ($f in $r.Failed) {
      $reason = $r.Errors[$f]
      Write-Host ('         终止失败原因 (PID=' + $f + '): ' + $reason) -ForegroundColor Yellow
    }
    Write-Host '         提示：占用进程可能是由其他会话/更高权限启动的（如管理员窗口、本工具会话），' -ForegroundColor Yellow
    Write-Host '               普通权限窗口无法强制结束。请在该进程来源会话中关闭，或改用管理员 PowerShell 执行。' -ForegroundColor Yellow
  }
}

function Stop-Lagun {
  $procId = Get-Pid $LagunPidFile
  if ($procId -and (Is-Alive $procId)) {
    Write-Host ('  [Lagun] 关闭中 (PID=' + $procId + ')...') -ForegroundColor Cyan
    try { Stop-Process -Id $procId -Force -ErrorAction Stop } catch {
      Write-Host '  [Lagun] 按 PID 终止失败，改用端口兜底...' -ForegroundColor Yellow
      try { & taskkill /PID $procId /T /F 2>$null | Out-Null } catch {}
    }
  }
  $r = Kill-ByPort $LAGUN_PORT
  $ok = Wait-PortFree $LAGUN_PORT 8
  if (Test-Path $LagunPidFile) { Remove-Item $LagunPidFile -Force -ErrorAction SilentlyContinue }
  if ($ok) {
    Write-Host '  [Lagun] 已关闭。' -ForegroundColor Green
  } else {
    Write-Host ('  [Lagun] 关闭失败：端口 ' + $LAGUN_PORT + ' 仍被占用。') -ForegroundColor Red
    Report-PortOwner $LAGUN_PORT
  }
}

# ---- 安装依赖 ----
function Install-Deps {
  Write-Host '  [安装] 后端依赖 (pip install -e .) ...' -ForegroundColor Cyan
  Push-Location $BackendDir
  try { & $PythonExe -m pip install -e . } finally { Pop-Location }
  Write-Host '  [安装] 前端依赖 (npm install) ...' -ForegroundColor Cyan
  Push-Location $FrontendDir
  try { & $NpmExe install } finally { Pop-Location }
  Write-Host '  [安装] 依赖安装完成，可返回菜单启动服务。' -ForegroundColor Green
}

# ---- 状态 / 菜单 ----
function Show-Status {
  $bPid = Get-Pid $BackendPidFile
  $fPid = Get-Pid $FrontendPidFile
  $lPid = Get-Pid $LagunPidFile
  $bRun = (Is-Alive $bPid) -or (Port-Listening $BE_PORT)
  $fRun = (Is-Alive $fPid) -or (Port-Listening $FE_PORT)
  $lRun = (Is-Alive $lPid) -or (Port-Listening $LAGUN_PORT)
  $dbRun = Port-Listening $DB_PORT
  $bState  = if ($bRun) { '运行中' } else { '已停止' }
  $fState  = if ($fRun) { '运行中' } else { '已停止' }
  $lState  = if ($lRun) { '运行中' } else { '已停止' }
  $dbState = if ($dbRun) { '运行中' } else { '已停止' }
  $bPidStr = if ($bPid) { [string]$bPid } else { '-' }
  $fPidStr = if ($fPid) { [string]$fPid } else { '-' }
  $lPidStr = if ($lPid) { [string]$lPid } else { '-' }
  $bUrl = if ($bRun) { 'http://127.0.0.1:8000' } else { '-' }
  $fUrl = if ($fRun) { 'http://127.0.0.1:5173' } else { '-' }
  $lUrl = if ($lRun) { 'http://127.0.0.1:8080' } else { '-' }
  Write-Host ''
  Write-Host '  ------ 服务状态 ------'
  Write-Host ('  后端  : ' + $bState + '   PID=' + $bPidStr + '   ' + $bUrl)
  Write-Host ('  前端  : ' + $fState + '   PID=' + $fPidStr + '   ' + $fUrl)
  Write-Host ('  Lagun : ' + $lState + '   PID=' + $lPidStr + '   ' + $lUrl)
  Write-Host ('  MySQL : ' + $dbState + '   (3306)')
  Write-Host '  -----------------------'
  Write-Host ''
}

function Show-BriefStatus {
  $b = if (Port-Listening $BE_PORT) { '运行中' } else { '已停止' }
  $f = if (Port-Listening $FE_PORT) { '运行中' } else { '已停止' }
  $l = if (Port-Listening $LAGUN_PORT) { '运行中' } else { '已停止' }
  $d = if (Port-Listening $DB_PORT) { '运行中' } else { '已停止' }
  Write-Host ('    后端           ' + $b + '  http://127.0.0.1:' + $BE_PORT)
  Write-Host ('    前端           ' + $f + '  http://127.0.0.1:' + $FE_PORT)
  Write-Host ('    数据库管理工具 ' + $l + '  http://127.0.0.1:' + $LAGUN_PORT)
  Write-Host ('    MySQL          ' + $d + '  127.0.0.1:' + $DB_PORT)
  Write-Host ('    后端接口文档           http://127.0.0.1:' + $BE_PORT + '/docs')
  Write-Host ''
}

function Show-Menu {
  $exit = $false
  while (-not $exit) {
    Clear-Host
    Write-Host '  ========================================'
    Write-Host '    股票项目 · 服务管理'
    Write-Host '  ========================================'
    Show-BriefStatus
    Write-Host '    1. 启动全部'
    Write-Host '    2. 关闭全部'
    Write-Host '    3. 重启全部'
    Write-Host '    4. 重启后端'
    Write-Host '    5. 重启前端'
    Write-Host '    6. 查看服务状态'
    Write-Host '    8. 开启数据库管理工具'
    Write-Host '    9. 关闭数据库管理工具'
    Write-Host '    0. 退出'
    Write-Host '  ========================================'
    $choice = (Read-Host '    请选择').Trim()
    if ($choice -eq '') { continue }
    switch ($choice) {
      '1' { Start-Backend; Start-Frontend }
      '2' { Stop-Backend; Stop-Frontend }
      '3' { Stop-Backend; Stop-Frontend; Start-Backend; Start-Frontend }
      '4' { Stop-Backend;  Start-Backend }
      '5' { Stop-Frontend; Start-Frontend }
      '6' { Write-Host '  正在查看服务状态...' -ForegroundColor Cyan; Show-Status }
      '8' { Write-Host '  正在开启数据库管理工具...' -ForegroundColor Cyan; Start-Lagun }
      '9' { Stop-Lagun }
      '0' { $exit = $true }
      default { Write-Host '    无效选择，请重试。' -ForegroundColor Yellow }
    }
    if (-not $exit) {
      Write-Host ''
      $null = Read-Host '  操作结束，按回车返回菜单'
    }
  }
  Write-Host ''
  Write-Host '  已退出菜单。注意：服务仍在后台继续运行。' -ForegroundColor Yellow
  Write-Host '  如需关闭，请重新运行 stock.bat 并选择「2. 关闭全部」或单项关闭选项。' -ForegroundColor Yellow
}

# ---- 分发 ----
$action = if ($args.Count -ge 1 -and $args[0]) { $args[0].ToLower() } else { '' }
$target = if ($args.Count -ge 2 -and $args[1]) { $args[1].ToLower() } else { '' }

if ($action -eq '') {
  # 无参数（双击 stock.bat 场景）：直接进入交互菜单，由用户选择动作（不自动启动）
  Show-Menu
} else {
  switch ($action) {
    'start' {
      if ($target -eq 'backend')      { Start-Backend }
      elseif ($target -eq 'frontend') { Start-Frontend }
      elseif ($target -eq 'lagun')    { Start-Lagun }
      else                            { Start-Backend; Start-Frontend }
    }
    'stop' {
      if ($target -eq 'backend')      { Stop-Backend }
      elseif ($target -eq 'frontend') { Stop-Frontend }
      elseif ($target -eq 'lagun')    { Stop-Lagun }
      else                            { Stop-Backend; Stop-Frontend }
    }
    'restart' {
      if ($target -eq 'backend')      { Stop-Backend;  Start-Backend }
      elseif ($target -eq 'frontend') { Stop-Frontend; Start-Frontend }
      elseif ($target -eq 'lagun')    { Stop-Lagun; Start-Lagun }
      else                            { Stop-Backend; Stop-Frontend; Start-Backend; Start-Frontend }
    }
    'status' { Show-Status }
    default  { Write-Host '用法: stock.ps1 start|stop|restart|status [backend|frontend|lagun]' -ForegroundColor Yellow }
  }
}
