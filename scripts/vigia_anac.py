# -*- coding: utf-8 -*-
"""
VIGIA DA ANAC: descobre se a ANAC publicou arquivo novo ou corrigido
=====================================================================

A ANAC regrava os arquivos com DATA nova quase todo dia, mesmo sem mudar o
conteúdo. Por isso o vigia compara o TAMANHO de cada arquivo:

    tamanho na ANAC  ==  tamanho guardado   ->  nada mudou
    tamanho na ANAC  !=  tamanho guardado   ->  NOVIDADE (baixar de novo)

É usado em dois lugares:
    1. GitHub Actions (nuvem, todo dia às 6h de Brasília)
         python vigia_anac.py --estado ../automacao/estado_fontes.json
       compara com o último levantamento salvo no repositório e, se mudou,
       grava o arquivo novo e abre um aviso (issue) no GitHub.
    2. atualizar_dados.py (no PC, pelo Agendador do Windows)
       compara direto com os arquivos de F:\\dados\\dados\\brutos.

Só usa bibliotecas que vêm com o Python. Reaproveita o baixar_bases_anac.py
(endereços e a leitura do portal DataSAS), que precisa estar na mesma pasta.

------------------------------------------------------------------------------
MAPA "QUEM CHAMA QUEM"
------------------------------------------------------------------------------
levantar_fontes()                 pergunta à ANAC o tamanho de cada arquivo
 |-- fontes_vra()                 12 pastas de mês do VRA (página "Index of")
 |-- fontes_consumidor()          dadosconsumidor2025.csv (página "Index of")
 |-- fonte_por_cabecalho()        Dados Estatísticos e cadastro de aeródromos (HEAD)
 |-- fontes_datasas()             microdados BASICA/COMBINADA e tarifas (DataSAS)
comparar(fontes, referencia)      devolve a lista do que mudou
tamanhos_no_pc(pasta_brutos)      tamanho dos arquivos que já estão no PC

Cada fonte vira um dicionário assim:
    {"chave": "vra/2025/VRA_2025_01.csv",   <- caminho dentro de dados/brutos
     "base": "VRA", "data_anac": "11-Mar-2025 18:11",
     "bytes": 12624287}                      <- ou "mb": 8.05 (DataSAS só dá em Mb)
"""

import argparse
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import baixar_bases_anac as bb  # noqa: E402

ANO = bb.ANO
bb.TIMEOUT_SEGUNDOS = 30   # o vigia só lê páginas pequenas: não precisa esperar 3 min
TENTATIVAS = 2
TOLERANCIA_MB = 0.006   # o DataSAS arredonda o tamanho em 2 casas (Mb)
URL_AERODROMOS = ("https://sistemas.anac.gov.br/dadosabertos/Aerodromos/Aer%C3%B3dromos%20P%C3%BAblicos/"
                  "Lista%20de%20aer%C3%B3dromos%20p%C3%BAblicos/AerodromosPublicos.csv")


# ---------------------------------------------------------------------------
# Leitura das páginas da ANAC
# ---------------------------------------------------------------------------
def ler_listagem(url_pasta):
    """
    Lê uma página "Index of" do portal de dados abertos. Cada linha é assim:
        <a href="dadosconsumidor2025.csv">...</a>     01-Nov-2026 04:02     41894434
    Devolve {nome: (data, bytes)}; pastas têm bytes = None.
    """
    with bb.abrir(url_pasta) as r:
        html = r.read().decode("utf-8", errors="replace")
    itens = {}
    for href, resto in re.findall(r'<a href="([^"]+)">[^<]*</a>[ \t]+([^\n<]+)', html):
        partes = resto.split()
        if len(partes) >= 3:
            tamanho = None if partes[2] == "-" else int(partes[2])
            itens[urllib.parse.unquote(href)] = (f"{partes[0]} {partes[1]}", tamanho)
    return itens


def fontes_vra():
    """Uma fonte por mês: entra na pasta do mês e pega o .csv que está lá."""
    url_ano = bb.URL_VRA_ANO.format(ano=ANO)
    fontes = []
    for pasta, _ in sorted(ler_listagem(url_ano).items()):
        numero = re.match(r"(\d{1,2})", pasta)
        if not pasta.endswith("/") or not numero:
            continue
        mes = int(numero.group(1))
        url_mes = url_ano + urllib.parse.quote(pasta)
        for nome, (data, tamanho) in ler_listagem(url_mes).items():
            if nome.lower().endswith(".csv"):
                fontes.append({"chave": f"vra/{ANO}/VRA_{ANO}_{mes:02d}.csv", "base": "VRA",
                               "data_anac": data, "bytes": tamanho})
    return fontes


def fontes_consumidor():
    pasta = bb.URL_CONSUMIDOR.format(ano=ANO).rsplit("/", 1)[0] + "/"
    nome = f"dadosconsumidor{ANO}.csv"
    data, tamanho = ler_listagem(pasta)[nome]
    return [{"chave": f"consumidor/consumidor_{ANO}.csv", "base": "Consumidor.gov",
             "data_anac": data, "bytes": tamanho}]


def fonte_por_cabecalho(url, chave, base):
    """Pede só o cabeçalho do arquivo (HEAD): data e tamanho, sem baixar nada."""
    pedido = urllib.request.Request(url, method="HEAD", headers=bb.CABECALHO_HTTP)
    with bb.SESSAO.open(pedido, timeout=60) as r:
        tamanho = r.headers.get("Content-Length")
        return [{"chave": chave, "base": base, "data_anac": r.headers.get("Last-Modified", ""),
                 "bytes": int(tamanho) if tamanho else None}]


def fontes_datasas(tema, base, escolher_pasta):
    """
    O DataSAS mostra uma tabela com uma linha por arquivo, por exemplo:
        BASICA2025-01.ZIP 12/11/2026 22:04:44 8,05Mb
    O baixar_bases_anac.py já sabe navegar no formulário; aqui só "espiamos"
    a última página que ele leu para pegar data e tamanho de cada linha.
    """
    espiado = {}
    original = bb.ler_pagina

    def espiar(resposta):
        pagina = original(resposta)
        espiado["linhas"] = pagina.linhas
        return pagina

    bb.ler_pagina = espiar
    try:
        bb.datasas_listar(tema, ANO)
    finally:
        bb.ler_pagina = original

    fontes = []
    linhas = espiado.get("linhas", [])
    if os.environ.get("VIGIA_DEPURAR"):
        print("   linhas do DataSAS:", linhas[:3])
    for texto, _ in linhas:
        nome = re.search(r"[\w\-]+\.(?:zip|csv|txt)", texto, re.IGNORECASE)
        mb = re.search(r"([\d.,]+)\s*Mb", texto, re.IGNORECASE)
        if not nome or not mb:
            continue
        data = re.search(r"\d{1,2}/\d{1,2}/\d{4}[ \d:]*", texto)
        nome, data, mb = nome.group(0).upper(), (data.group(0).strip() if data else ""), mb.group(1)
        pasta = escolher_pasta(nome)
        if pasta is None:
            continue
        fontes.append({"chave": f"{pasta}/{nome}", "base": base, "data_anac": data,
                       "mb": float(mb.replace(".", "").replace(",", ".").rstrip("."))})
    return fontes


def pasta_microdados(nome):
    if nome.startswith("BASICA"):
        return f"microdados/basica/{ANO}"
    if nome.startswith("COMBINADA"):
        return f"microdados/combinada/{ANO}"
    return None


def levantar_fontes():
    """Pergunta tudo à ANAC. Devolve (fontes, erros). Uma fonte fora do ar não derruba as outras."""
    tarefas = [
        ("VRA", fontes_vra),
        ("Consumidor.gov", fontes_consumidor),
        ("Dados Estatísticos", lambda: fonte_por_cabecalho(
            bb.URL_ESTATISTICOS, "estatisticos/Dados_Estatisticos_completo.csv", "Dados Estatísticos")),
        ("Aeródromos", lambda: fonte_por_cabecalho(
            URL_AERODROMOS, "aerodromos/AerodromosPublicos.csv", "Aeródromos")),
        ("Microdados", lambda: fontes_datasas("Microdados", "Microdados", pasta_microdados)),
        ("Tarifas", lambda: fontes_datasas("Passageiros Domésticos", "Tarifas", lambda n: f"tarifas/{ANO}")),
    ]
    fontes, erros = [], []
    for nome, funcao in tarefas:
        for tentativa in range(1, TENTATIVAS + 1):
            try:
                achadas = funcao()
                print(f"  {nome}: {len(achadas)} arquivo(s)", flush=True)
                fontes += achadas
                break
            except Exception as erro:  # site fora do ar, página mudou etc.
                print(f"  {nome}: ERRO na tentativa {tentativa} ({erro})", flush=True)
                if tentativa == TENTATIVAS:
                    erros.append(f"{nome}: {erro}")
    return fontes, erros


# ---------------------------------------------------------------------------
# Comparação
# ---------------------------------------------------------------------------
def tamanhos_no_pc(pasta_brutos):
    """{chave: bytes} dos arquivos que já estão em dados/brutos (para comparar no PC)."""
    pasta_brutos = Path(pasta_brutos)
    return {str(p.relative_to(pasta_brutos)).replace("\\", "/"): p.stat().st_size
            for p in pasta_brutos.rglob("*") if p.is_file()}


def mudou(fonte, bytes_guardado):
    if bytes_guardado is None:
        return True                       # arquivo que ainda não temos
    if fonte.get("bytes") is not None:
        return fonte["bytes"] != bytes_guardado
    if fonte.get("mb") is not None:
        return abs(fonte["mb"] - bytes_guardado / 1048576) > TOLERANCIA_MB
    return False                          # a ANAC não informou tamanho: não dá para dizer


def comparar(fontes, referencia):
    """referencia = {chave: bytes}. Devolve as fontes que mudaram."""
    return [f for f in fontes if mudou(f, referencia.get(f["chave"]))]


# ---------------------------------------------------------------------------
# Modo nuvem (GitHub Actions)
# ---------------------------------------------------------------------------
def modo_estado(arquivo_estado):
    """
    Compara com o estado salvo no repositório e grava o novo.
    No estado, "bytes" guarda o tamanho visto (DataSAS: Mb convertido para bytes).
    Sem novidade não grava nada. Com novidade grava o estado e o novidades.md
    ao lado (texto do aviso). Devolve o nº de novidades.
    """
    arquivo_estado = Path(arquivo_estado)
    anterior = json.loads(arquivo_estado.read_text(encoding="utf-8")) if arquivo_estado.exists() else None
    fontes, erros = levantar_fontes()
    if not fontes:
        # Acontece às vezes: o site da ANAC não aceita conexão de alguns servidores
        # do GitHub. Não é erro nosso; amanhã o vigia tenta de novo.
        aviso = "A ANAC não respondeu hoje. Amanhã o vigia tenta de novo."
        print(aviso)
        if os.environ.get("GITHUB_STEP_SUMMARY"):
            with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
                f.write(aviso + "\n")
        if os.environ.get("GITHUB_OUTPUT"):
            with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
                f.write("novidades=0\n")
        return 0

    if anterior is None:
        novidades = []
        print("Primeira vez: só guardo o levantamento como ponto de partida.")
    else:
        referencia = {c: v["bytes"] for c, v in anterior["arquivos"].items()}
        novidades = comparar(fontes, referencia)

    linhas = [f"# Novidades na ANAC ({datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC)", ""]
    linhas += [f"- **{f['base']}**: `{f['chave']}` (ANAC: {f['data_anac']})" for f in novidades] or ["Nada novo."]
    if erros:
        linhas += ["", "Fontes que não responderam:"] + [f"- {e}" for e in erros]
    print("\n".join(linhas))
    resumo = os.environ.get("GITHUB_STEP_SUMMARY")
    if resumo:
        with open(resumo, "a", encoding="utf-8") as f:
            f.write("\n".join(linhas) + "\n")
    saida = os.environ.get("GITHUB_OUTPUT")
    if saida:
        with open(saida, "a", encoding="utf-8") as f:
            f.write(f"novidades={len(novidades)}\n")

    # Sem novidade: não regrava nada (assim o repositório só ganha commit quando algo muda).
    if anterior is not None and not novidades:
        return 0

    arquivos = dict(anterior["arquivos"]) if anterior else {}
    for f in fontes:
        if anterior is None or f in novidades:
            arquivos[f["chave"]] = {"base": f["base"], "data_anac": f["data_anac"],
                                    "bytes": f.get("bytes") or round(f.get("mb", 0) * 1048576)}
    agora = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    estado = {"atualizado_em": agora, "ano": ANO, "erros": erros,
              "ultima_novidade": agora if novidades else (anterior or {}).get("ultima_novidade"),
              "arquivos": dict(sorted(arquivos.items()))}
    arquivo_estado.parent.mkdir(parents=True, exist_ok=True)
    arquivo_estado.write_text(json.dumps(estado, ensure_ascii=False, indent=2), encoding="utf-8")

    (arquivo_estado.parent / "novidades.md").write_text("\n".join(linhas) + "\n", encoding="utf-8")
    return len(novidades)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Verifica se a ANAC publicou dados novos.")
    parser.add_argument("--estado", help="arquivo JSON do último levantamento (modo nuvem)")
    parser.add_argument("--brutos", help="pasta dados/brutos do PC (só mostra o que mudou)")
    args = parser.parse_args()
    if args.estado:
        modo_estado(args.estado)
    else:
        pasta = args.brutos or (Path(__file__).resolve().parent / "dados" / "brutos")
        fontes, _ = levantar_fontes()
        diferentes = comparar(fontes, tamanhos_no_pc(pasta))
        print(f"\n{len(diferentes)} arquivo(s) diferente(s) do PC:")
        for f in diferentes:
            print(f"  {f['chave']}  (ANAC: {f['data_anac']})")
