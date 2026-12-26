$ErrorActionPreference = "Stop"
$root = (Resolve-Path (Join-Path $PSScriptRoot "../../../..")).Path
$manifestPath = Join-Path $PSScriptRoot "manifest.json"
$manifest = Get-Content -Raw -Path $manifestPath | ConvertFrom-Json
$baseUrl = "http://127.0.0.1:8000/api/policies"

foreach ($doc in $manifest) {
    $filePath = Join-Path $root ($doc.file_path -replace '/', '\')
    if (-not (Test-Path -LiteralPath $filePath)) {
        throw "Policy source file not found: $filePath"
    }
    Write-Host "Ingesting $($doc.document_id) v$($doc.version) ..."
    & curl.exe --silent --show-error --fail `
        -F "file=@$filePath;type=text/markdown" `
        -F "document_code=$($doc.ingestion_document_code)" `
        -F "title=$($doc.title)" `
        -F "version_label=$($doc.ingestion_version)" `
        $baseUrl
    if ($LASTEXITCODE -ne 0) {
        throw "Ingestion failed for $($doc.document_id) v$($doc.version). Stop and inspect API logs before retrying."
    }
}
Write-Host "All policy source files were submitted. Verify MySQL policy_documents/policy_chunks and Chroma before activation."
