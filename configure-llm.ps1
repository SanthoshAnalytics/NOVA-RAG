<#
  Sets up the AI model for NOVA by writing backend\.env for you. Your key is typed hidden and stays on this PC.
  Run from the NOVA folder:   powershell -ExecutionPolicy Bypass -File .\configure-llm.ps1
#>
$envFile = Join-Path $PSScriptRoot "backend\.env"
$example = Join-Path $PSScriptRoot "backend\.env.example"
if (-not (Test-Path $envFile)) { Copy-Item $example $envFile }

function Set-EnvValue($lines, $key, $value) {
    $found = $false
    $out = foreach ($l in $lines) {
        if ($l -match "^\s*$key\s*=") { $found = $true; "$key=$value" } else { $l }
    }
    if (-not $found) { $out = @($out) + "$key=$value" }
    return $out
}

Write-Host ""
Write-Host "Choose how NOVA should write answers:"
Write-Host "  1) Groq - free cloud AI (recommended). Get a key at https://console.groq.com/keys"
Write-Host "  2) Ollama - free, runs on this PC (install from https://ollama.com first)"
Write-Host "  3) No AI - just show matching passages from my documents"
$choice = Read-Host "Type 1, 2 or 3"

$lines = Get-Content $envFile
switch ($choice) {
    "1" {
        $secure = Read-Host "Paste your Groq key (it will not be shown)" -AsSecureString
        $key = [Runtime.InteropServices.Marshal]::PtrToStringBigUni([Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)).Trim()
        if (-not $key) { Write-Host "No key entered. Nothing changed." -ForegroundColor Yellow; exit 1 }
        $lines = Set-EnvValue $lines "NOVA_LLM_PROVIDER" "openai"
        $lines = Set-EnvValue $lines "NOVA_LLM_MODEL" "llama-3.3-70b-versatile"
        $lines = Set-EnvValue $lines "NOVA_LLM_BASE_URL" "https://api.groq.com/openai/v1"
        $lines = Set-EnvValue $lines "NOVA_LLM_API_KEY" $key
    }
    "2" {
        $lines = Set-EnvValue $lines "NOVA_LLM_PROVIDER" "ollama"
        $lines = Set-EnvValue $lines "NOVA_LLM_MODEL" "llama3.2:3b"
        $lines = Set-EnvValue $lines "NOVA_LLM_BASE_URL" ""
        $lines = Set-EnvValue $lines "NOVA_LLM_API_KEY" ""
        Write-Host "Now run:  ollama pull llama3.2:3b" -ForegroundColor Cyan
    }
    "3" {
        $lines = Set-EnvValue $lines "NOVA_LLM_PROVIDER" "extractive"
    }
    default { Write-Host "Please run again and type 1, 2 or 3." -ForegroundColor Yellow; exit 1 }
}
[System.IO.File]::WriteAllLines($envFile, [string[]]$lines)
Write-Host ""
Write-Host "Saved to backend\.env. Restart the NOVA backend window (Ctrl+C, then run it again), or close both NOVA windows and run start-nova.ps1." -ForegroundColor Green
