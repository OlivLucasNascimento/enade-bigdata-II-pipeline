"""Executa os cenários T12-T17 contra a API REAL (com Elasticsearch no ar) e registra a evidência.

    py -m uvicorn enade_api.main:app --port 8000      # em outro terminal
    py scripts/testar_api_busca.py --base-url http://localhost:8000

Saída: evidencias/I1_testes_api.json (+ tabela Markdown no terminal para colar no relatório).
Cada verificação vira PASSOU, FALHOU ou NAO_AVALIADO (quando o acervo não tem o dado necessário,
por exemplo competências vazias). Nada é marcado como aprovado sem ter sido observado.
"""
from __future__ import annotations

import argparse
import json
import platform
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
RES: list[dict] = []
LAT: list[float] = []


def reg(teste, cenario, status, observado, detalhe=''):
    RES.append({'teste': teste, 'cenario': cenario, 'status': status, 'observado': observado, 'detalhe': detalhe})
    print(f'[{status:^12}] {teste} {cenario}: {observado}')


def get(cli, caminho, **params):
    t0 = time.perf_counter()
    r = cli.get(caminho, params=params)
    LAT.append((time.perf_counter() - t0) * 1000)
    return r


def passou(cond):
    return 'PASSOU' if cond else 'FALHOU'


def t12_filtros(cli, fac):
    total = fac['total_questoes']
    for campo, chave in [('curso', 'curso'), ('ano', 'ano'), ('area', 'area'), ('tipo_questao', 'tipo_questao')]:
        buckets = fac[chave]
        if not buckets:
            reg('T12', f'filtro {campo}', 'NAO_AVALIADO', 'sem valores no acervo')
            continue
        b = buckets[0]
        r = get(cli, '/questoes', **{campo: b['chave'], 'tamanho': 50}).json()
        itens = r['resultados']
        todos = all(str(i[campo]) == str(b['chave']) for i in itens)
        reg('T12', f'filtro {campo}={b["chave"]}', passou(todos and r['paginacao']['total'] == b['total']),
            f'total API={r["paginacao"]["total"]} vs facetas={b["total"]}; todos os itens conferem={todos}')
    # combinação: primeiro trio curso+ano+tipo que exista
    for c in fac['curso']:
        for a in fac['ano']:
            for t in fac['tipo_questao']:
                r = get(cli, '/questoes', curso=c['chave'], ano=a['chave'], tipo_questao=t['chave'], tamanho=50).json()
                if r['paginacao']['total'] > 0:
                    ok = all(i['curso'] == c['chave'] and i['ano'] == a['chave'] and i['tipo_questao'] == t['chave']
                             for i in r['resultados'])
                    reg('T12', 'combinado curso+ano+tipo', passou(ok),
                        f'{c["chave"]}/{a["chave"]}/{t["chave"]}: {r["paginacao"]["total"]} questões, todas conferem={ok}')
                    break
            else:
                continue
            break
        else:
            continue
        break
    else:
        reg('T12', 'combinado curso+ano+tipo', 'NAO_AVALIADO', 'nenhuma combinação com resultado')
    r = get(cli, '/questoes', ano=2099)
    reg('T12', 'filtro sem resultado', passou(r.status_code == 200 and r.json()['paginacao']['total'] == 0
                                              and r.json()['resultados'] == []), f'HTTP {r.status_code}, total=0')
    comp = fac['competencia']
    if comp:
        r = get(cli, '/questoes', competencia=comp[0]['chave']).json()
        reg('T12', 'filtro competência', passou(r['paginacao']['total'] == comp[0]['total']), f'{r["paginacao"]["total"]}')
    else:
        reg('T12', 'filtro competência', 'NAO_AVALIADO', 'campo competencias vazio em todo o acervo (RF05 pendente)')


def t13_texto(cli, termos):
    achou = False
    for t in termos:
        r = get(cli, '/busca', q=t, tamanho=10).json()
        if r['paginacao']['total'] == 0:
            reg('T13', f'busca "{t}"', 'NAO_AVALIADO', '0 resultados no acervo')
            continue
        achou = True
        sc = [i['relevancia'] for i in r['resultados']]
        ordenado = all(sc[i] >= sc[i + 1] for i in range(len(sc) - 1))
        marcado = any('<mark>' in f for i in r['resultados'] for fr in (i.get('destaques') or {}).values() for f in fr)
        top = r['resultados'][0]
        reg('T13', f'ranking "{t}"', passou(ordenado and marcado),
            f'total={r["paginacao"]["total"]}; scores {sc[0]:.2f}→{sc[-1]:.2f}; highlight={marcado}; '
            f'1º: {top["curso"]} {top["ano"]} q{top["numero_questao"]}')
        break
    if not achou:
        reg('T13', 'ranking', 'NAO_AVALIADO', 'nenhum termo candidato retornou resultados')
    # stemming: singular x plural/variação devem retornar conjuntos que se sobrepõem
    for a, b in [('desigualdade', 'desigualdades'), ('ambiente', 'ambientais'), ('tecnologia', 'tecnológicas')]:
        ra = get(cli, '/busca', q=a, sinonimos='false', tamanho=50).json()
        rb = get(cli, '/busca', q=b, sinonimos='false', tamanho=50).json()
        ia, ib = {i['id'] for i in ra['resultados']}, {i['id'] for i in rb['resultados']}
        if ia and ib:
            reg('T13', f'stemming "{a}" x "{b}"', passou(bool(ia & ib)), f'{len(ia)} x {len(ib)} resultados, {len(ia & ib)} em comum')
            break
    else:
        reg('T13', 'stemming', 'NAO_AVALIADO', 'pares de variações sem resultados no acervo')
    # sinônimos: só avalia com um termo que tenha grupo de sinônimos E resultados no acervo
    for t in ['ética', 'desigualdade', 'tecnologia', 'cidade', 'software']:
        com = get(cli, '/busca', q=t, sinonimos='true').json()
        sem = get(cli, '/busca', q=t, sinonimos='false').json()
        if com['paginacao']['total'] + sem['paginacao']['total'] == 0:
            continue
        exp = com['consulta']['termos_expandidos']
        reg('T13', f'sinônimos "{t}"', passou(com['paginacao']['total'] >= sem['paginacao']['total'] and bool(exp)),
            f'com={com["paginacao"]["total"]} sem={sem["paginacao"]["total"]} expandidos={exp}')
        break
    else:
        reg('T13', 'sinônimos', 'NAO_AVALIADO', 'nenhum termo com grupo de sinônimos retornou resultados')
    ro = get(cli, '/busca', q=' '.join(termos[:2]), operador='or').json()['paginacao']['total']
    rand = get(cli, '/busca', q=' '.join(termos[:2]), operador='and').json()['paginacao']['total']
    reg('T13', 'operador and <= or', passou(rand <= ro), f'and={rand} or={ro} (termos {termos[:2]})')


def t14_inter(cli, termos):
    visto = []
    for t in termos:
        r = get(cli, '/busca/interdisciplinar', q=t).json()
        visto.append((t, r['numero_cursos']))
        if r['interdisciplinar']:
            reg('T14', f'termo "{t}"', 'PASSOU', f'{r["numero_cursos"]} cursos: {[c["curso"] for c in r["cursos"]]}')
            return
    reg('T14', 'interdisciplinar', 'NAO_AVALIADO',
        f'nenhum termo candidato apareceu em 2+ cursos no acervo atual: {visto}')


def t15_agregacoes(cli, fac):
    e = get(cli, '/estatisticas').json()
    somas = {k: sum(b['total'] for b in e[k]) for k in ('por_curso', 'por_ano', 'por_tipo_questao', 'por_tipo_formacao')}
    reg('T15', 'somas das distribuições = total', passou(all(v == e['total_questoes'] for v in somas.values())),
        f'total={e["total_questoes"]}; somas={somas}')
    reg('T15', 'cursos distintos', passou(e['cursos_distintos'] == len(e['por_curso'])),
        f'cardinality={e["cursos_distintos"]} buckets={len(e["por_curso"])}')
    if fac['ano']:
        a = fac['ano'][0]['chave']
        es_ = get(cli, '/estatisticas', ano=a).json()['total_questoes']
        ql = get(cli, '/questoes', ano=a).json()['paginacao']['total']
        reg('T15', 'estatística filtrada = listagem filtrada', passou(es_ == ql), f'ano={a}: {es_} vs {ql}')
    reg('T15', 'histograma competência x ano',
        'PASSOU' if e['competencia_por_ano'] else 'NAO_AVALIADO',
        f'{len(e["competencia_por_ano"])} competências; {e["sem_competencia"]} questões sem competência')
    reg('T15', 'curso x ano', passou(bool(e['curso_por_ano'])), json.dumps(e['curso_por_ano'][:2], ensure_ascii=False))


def t16_paginacao(cli, termo):
    p1 = get(cli, '/busca', q=termo, pagina=1, tamanho=5).json()
    p2 = get(cli, '/busca', q=termo, pagina=2, tamanho=5).json()
    if p1['paginacao']['total'] <= 5:
        reg('T16', 'paginação', 'NAO_AVALIADO', f'termo "{termo}" tem só {p1["paginacao"]["total"]} resultados; escolha outro com --termo')
    else:
        i1, i2 = {i['id'] for i in p1['resultados']}, {i['id'] for i in p2['resultados']}
        reg('T16', 'página 1 x 2', passou(not (i1 & i2) and len(i1) == 5 and p2['paginacao']['pagina'] == 2
                                         and p1['paginacao']['total'] == p2['paginacao']['total']),
            f'disjuntas={not (i1 & i2)}; total={p1["paginacao"]["total"]}; paginas={p1["paginacao"]["total_paginas"]}')
        marc = any('<mark>' in f for i in p2['resultados'] for fr in (i.get('destaques') or {}).values() for f in fr)
        reg('T16', 'highlight na página 2', passou(marc), f'<mark> presente={marc}')
        ultima = p1['paginacao']['total_paginas']
        pu = get(cli, '/busca', q=termo, pagina=ultima, tamanho=5).json()
        reg('T16', 'última página', passou(not pu['paginacao']['tem_proxima'] and len(pu['resultados']) >= 1), f'página {ultima}')
    r = get(cli, '/busca', q=termo, pagina=9999, tamanho=50)
    reg('T16', 'página além da janela', passou(r.status_code == 400), f'HTTP {r.status_code}')


def t17_openapi(cli):
    d = get(cli, '/docs')
    spec = get(cli, '/openapi.json').json()
    reg('T17', 'Swagger /docs', passou(d.status_code == 200), f'HTTP {d.status_code}')
    reg('T17', 'OpenAPI', passou(len(spec['paths']) >= 7), f'{len(spec["paths"])} caminhos: {sorted(spec["paths"])}')
    casos = [('200 listar', '/questoes', {}, 200), ('400 pagina=0', '/questoes', {'pagina': 0}, 400),
             ('400 tamanho=500', '/questoes', {'tamanho': 500}, 400), ('400 busca sem q', '/busca', {}, 400),
             ('404 id inexistente', '/questoes/' + '0' * 64, {}, 404), ('400 id malformado', '/questoes/xyz', {}, 400),
             ('404 rota', '/nao-existe', {}, 404)]
    for nome, caminho, params, esperado in casos:
        r = get(cli, caminho, **params)
        corpo_ok = esperado == 200 or 'erro' in r.json()
        reg('T17', nome, passou(r.status_code == esperado and corpo_ok), f'HTTP {r.status_code}')
    reg('T17', '401/403', 'NAO_AVALIADO', 'autenticação é do RF22-RF25 (outra integração); esta API não implementa')


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--base-url', default='http://localhost:8000')
    ap.add_argument('--termo', default='desigualdade', help='termo para ranking e paginação')
    ap.add_argument('--termos-interdisciplinares', default='ética,sustentabilidade,desigualdade,tecnologia,sociedade')
    ap.add_argument('--saida', default=str(ROOT / 'evidencias' / 'I1_testes_api.json'))
    a = ap.parse_args()
    with httpx.Client(base_url=a.base_url, timeout=30) as cli:
        try:
            s = get(cli, '/saude').json()
        except httpx.HTTPError as e:
            print('API inacessível:', e)
            return 2
        fac = get(cli, '/filtros').json()
        print(f'Índice {s["indice"]} com {s["documentos"]} documentos\n')
        t12_filtros(cli, fac)
        termos = [a.termo] + [t for t in a.termos_interdisciplinares.split(',') if t != a.termo]
        t13_texto(cli, termos)
        t14_inter(cli, a.termos_interdisciplinares.split(','))
        t15_agregacoes(cli, fac)
        t16_paginacao(cli, a.termo)
        t17_openapi(cli)
    resumo = {s: sum(1 for r in RES if r['status'] == s) for s in ('PASSOU', 'FALHOU', 'NAO_AVALIADO')}
    lat = sorted(LAT)
    saida = {'data_utc': datetime.now(timezone.utc).isoformat(timespec='seconds'), 'base_url': a.base_url,
             'maquina': platform.platform(), 'python': platform.python_version(),
             'indice': s['indice'], 'documentos_no_indice': s['documentos'], 'resumo': resumo,
             'latencia_ms_informativa': {'n': len(lat), 'p50': round(statistics.median(lat), 1),
                                         'p95': round(lat[int(0.95 * (len(lat) - 1))], 1),
                                         'aviso': 'amostra pequena, sem aquecimento nem carga; NÃO é o teste T24/RNF01'},
             'resultados': RES}
    Path(a.saida).write_text(json.dumps(saida, ensure_ascii=False, indent=2), encoding='utf-8')
    print('\n| Teste | Cenário | Resultado | Observado |\n|---|---|---|---|')
    for r in RES:
        print(f'| {r["teste"]} | {r["cenario"]} | {r["status"]} | {r["observado"].replace("|", "/")[:140]} |')
    print('\nResumo:', resumo, '| evidência:', a.saida)
    return 1 if resumo['FALHOU'] else 0


if __name__ == '__main__':
    sys.exit(main())
