$ErrorActionPreference = 'Stop'
Push-Location (Join-Path $PSScriptRoot '..')
$tag = 'rag-build-check:' + [Guid]::NewGuid().ToString('N')
$project = 'ragverify' + [Guid]::NewGuid().ToString('N')
try {
    docker compose --env-file .env.example -p $project up -d --build --wait parser scanner
    if ($LASTEXITCODE) { throw 'File services failed' }
    docker build --no-cache -t $tag .
    if ($LASTEXITCODE) { throw 'Clean build failed' }
    Get-Content -Raw scripts/check_image.py | docker run --rm -i --network none --read-only --tmpfs /tmp --volume "${project}_parser_ipc:/run/parser:ro" --volume "${project}_scanner_ipc:/run/scanner:ro" --workdir /tmp $tag python -I -B -
    if ($LASTEXITCODE) { throw 'Isolated image check failed' }
} finally {
    docker compose --env-file .env.example -p $project down --volumes --rmi local parser scanner
    docker image rm $tag
    Pop-Location
}
