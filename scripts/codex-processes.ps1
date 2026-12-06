function Get-CodexBlockers {
  param([object[]]$Processes = @(Get-CimInstance Win32_Process -Filter "Name='codex.exe' OR Name='ChatGPT.exe' OR Name='Codex Desktop.exe'" -ErrorAction Stop))
  foreach ($process in $Processes) {
    $path = $process.ExecutablePath
    if ($process.Name -eq 'codex.exe') {
      $role = if ($path -match '\\\.vscode(?:-insiders)?\\extensions\\openai\.chatgpt-') {
        'vscode_codex_backend'
      } elseif ($path -match '\\OpenAI\.Codex_[^\\]+\\') {
        'desktop_codex_backend'
      } else {
        'possible_codex_cli'
      }
    } elseif ($process.Name -in 'ChatGPT.exe','Codex Desktop.exe' -and
              $path -match '(\\OpenAI\.Codex_[^\\]+\\|\\Programs\\(?:OpenAI[ .-])?Codex\\)' -and
              $process.CommandLine -notmatch '(?:^|\s)--type=') {
      $role = 'desktop_codex_main'
    } else {
      continue
    }
    [pscustomobject]@{ pid = $process.ProcessId; role = $role }
  }
}
