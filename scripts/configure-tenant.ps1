param(
    [Parameter(Mandatory = $true)]
    [string]$OldDomain,
    [Parameter(Mandatory = $true)]
    [string]$TenantDomain,
    [Parameter(Mandatory = $true)]
    [string]$OldOperatorEmail,
    [Parameter(Mandatory = $true)]
    [string]$OperatorEmail,
    [string]$OldProductName = "Inception Access Hub",
    [string]$ProductName = "MBZUAI Access Hub",
    [switch]$IncludeDocs
)

$ErrorActionPreference = "Stop"

$root = Resolve-Path (Join-Path $PSScriptRoot "..")
$excludedDirs = @(
    "\apps\web\node_modules\",
    "\apps\web\.next\",
    "\.git\",
    "\__pycache__\"
)

$allowedExtensions = @(
    ".env",
    ".example",
    ".py",
    ".ts",
    ".tsx",
    ".js",
    ".jsx",
    ".json",
    ".md",
    ".yml",
    ".yaml"
)

function Should-SkipFile {
    param([System.IO.FileInfo]$File)

    $fullName = $File.FullName
    foreach ($dir in $excludedDirs) {
        if ($fullName.Contains($dir)) {
            return $true
        }
    }

    if (-not $IncludeDocs -and $fullName.Contains("\docs\")) {
        return $true
    }

    if ($File.Name -like ".env.bak*") {
        return $true
    }

    $extension = $File.Extension
    if ($File.Name -eq ".env" -or $File.Name -eq ".env.example") {
        return $false
    }

    return -not ($allowedExtensions -contains $extension)
}

$files = Get-ChildItem -LiteralPath $root -Recurse -File | Where-Object { -not (Should-SkipFile $_) }
$changed = @()

function Assert-FileContains {
    param(
        [string]$RelativePath,
        [string]$ExpectedText,
        [string]$FailureMessage
    )

    $path = Join-Path $root $RelativePath
    if (-not (Test-Path -LiteralPath $path)) {
        throw "Required file missing after tenant configuration: $RelativePath"
    }

    $content = Get-Content -LiteralPath $path -Raw
    if (-not $content.Contains($ExpectedText)) {
        throw "$FailureMessage`nFile: $RelativePath`nExpected text: $ExpectedText"
    }
}

foreach ($file in $files) {
    $original = Get-Content -LiteralPath $file.FullName -Raw
    $updated = $original

    $updated = $updated.Replace($OldOperatorEmail, $OperatorEmail)
    $updated = $updated.Replace($OldOperatorEmail.ToLowerInvariant(), $OperatorEmail.ToLowerInvariant())
    $updated = $updated.Replace($OldOperatorEmail.ToUpperInvariant(), $OperatorEmail.ToUpperInvariant())
    $updated = $updated.Replace("@$OldDomain", "@$TenantDomain")
    $updated = $updated.Replace($OldProductName, $ProductName)
    $updated = $updated.Replace("Inception identity", "MBZUAI identity")
    $updated = $updated.Replace("Inception Identity", "MBZUAI Identity")

    if ($updated -ne $original) {
        Set-Content -LiteralPath $file.FullName -Value $updated -NoNewline
        $changed += $file.FullName.Substring($root.Path.Length + 1)
    }
}

# Guardrails for assistant chat consistency during tenant/domain switching.
# These checks protect the VDI flow where older conversations may belong to a
# previous operator domain but should still restore from local session history.
Assert-FileContains `
    -RelativePath "apps\web\app\assistant\page.tsx" `
    -ExpectedText 'const ACTIVE_CONVERSATION_STORAGE_KEY = "iam_conversation_id";' `
    -FailureMessage "Assistant must persist the active app conversation id across page navigation."

Assert-FileContains `
    -RelativePath "apps\web\app\assistant\page.tsx" `
    -ExpectedText "const items = await api.getConversations();" `
    -FailureMessage "Assistant history must load all local VDI conversations so tenant-switched sessions are not hidden."

Assert-FileContains `
    -RelativePath "apps\web\lib\api.ts" `
    -ExpectedText "getConversations: (userEmail?: string) =>" `
    -FailureMessage "Frontend API helper must allow unfiltered conversation history loading."

Assert-FileContains `
    -RelativePath "services\api\app\main.py" `
    -ExpectedText ".order_by(ChatMessage.created_at.desc())" `
    -FailureMessage "Conversation summaries must use the latest user prompt as the session title."

Write-Host "Tenant configuration updated."
Write-Host "OperatorEmail: $OperatorEmail"
Write-Host "TenantDomain:  $TenantDomain"
Write-Host "ProductName:   $ProductName"
Write-Host ""
Write-Host "Changed files:"
if ($changed.Count -eq 0) {
    Write-Host "- none"
} else {
    $changed | Sort-Object | ForEach-Object { Write-Host "- $_" }
}
