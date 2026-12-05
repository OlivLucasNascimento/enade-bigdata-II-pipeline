$ErrorActionPreference = "Stop"

$raiz = Split-Path -Parent $PSScriptRoot
$certs = Join-Path $raiz "ldap/certs"

function Executar-OpenSSL {
    & openssl @args
    if ($LASTEXITCODE -ne 0) {
        throw "Falha na execucao do OpenSSL."
    }
}

if (-not (Get-Command openssl -ErrorAction SilentlyContinue)) {
    throw "OpenSSL nao encontrado."
}

New-Item -ItemType Directory -Force -Path $certs | Out-Null

$existentes = @(Get-ChildItem $certs -Force)

if ($existentes.Count -gt 0) {
    Write-Host "Diretorio de certificados nao esta vazio."
    Write-Host "Nenhum certificado sera sobrescrito."
    return
}

Push-Location $certs

try {
    Executar-OpenSSL req -x509 -newkey rsa:3072 -nodes `
        -keyout ca.key -out ca.crt `
        -days 365 -sha256 -subj "/CN=ENADE Lab CA"

    Executar-OpenSSL req -new -newkey rsa:2048 -nodes `
        -keyout ldap.key -out ldap.csr `
        -subj "/CN=localhost"

    @"
basicConstraints=critical,CA:FALSE
keyUsage=critical,digitalSignature,keyEncipherment
extendedKeyUsage=serverAuth
subjectAltName=DNS:localhost,DNS:ldap,DNS:enade-ldap,IP:127.0.0.1
"@ | Set-Content ldap.ext -Encoding ascii

    Executar-OpenSSL x509 -req `
        -in ldap.csr `
        -CA ca.crt `
        -CAkey ca.key `
        -CAcreateserial `
        -out ldap.crt `
        -days 365 -sha256 `
        -extfile ldap.ext

    Executar-OpenSSL verify -CAfile ca.crt ldap.crt

    Write-Host "Certificados LDAP gerados com sucesso."
}
finally {
    Pop-Location
}
