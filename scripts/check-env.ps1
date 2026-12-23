# Verifies required developer tooling for Universal ERP SaaS local development.
$ErrorActionPreference = "Stop"

$tools = @("git", "python", "uv", "node", "npm", "docker")
foreach ($tool in $tools) {
    $cmd = Get-Command $tool -ErrorAction SilentlyContinue
    if ($null -eq $cmd) {
        Write-Host "[MISSING] $tool" -ForegroundColor Red
    } else {
        Write-Host "[OK]      $tool -> $($cmd.Source)" -ForegroundColor Green
    }
}

docker info --format "Docker Server: {{.ServerVersion}}"
