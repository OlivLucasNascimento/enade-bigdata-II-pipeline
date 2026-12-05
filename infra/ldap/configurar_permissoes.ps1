$ErrorActionPreference = "Stop"

$arquivo = Join-Path $PSScriptRoot "permissoes.ldif"

$regras = docker exec enade-ldap ldapsearch `
    -Q -Y EXTERNAL -H ldapi:/// -LLL `
    -o ldif-wrap=no `
    -b "olcDatabase={1}mdb,cn=config" `
    -s base olcAccess

if ($LASTEXITCODE -ne 0) {
    throw "Falha ao consultar permissoes LDAP."
}

$regra = 'to dn.subtree="ou=grupos,dc=enade,dc=local" attrs=entry,member by users compare by * none'

if (($regras -join "`n").Contains($regra)) {
    Write-Host "Permissoes LDAP ja configuradas."
    return
}

docker cp $arquivo enade-ldap:/tmp/permissoes.ldif

if ($LASTEXITCODE -ne 0) {
    throw "Falha ao copiar arquivo LDIF."
}

docker exec enade-ldap ldapmodify `
    -Q -Y EXTERNAL -H ldapi:/// `
    -f /tmp/permissoes.ldif

if ($LASTEXITCODE -ne 0) {
    throw "Falha ao aplicar permissoes LDAP."
}

Write-Host "Permissoes LDAP configuradas com sucesso."
