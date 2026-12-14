# -*- coding: utf-8 -*-
"""
PASSO 3 - ANÁLISES: responde às 7 perguntas da Acolhe Aero
==========================================================

Lê o banco anac_projeto (criado pelo carregar_mysql.py), calcula as respostas
e grava o resultado em DOIS lugares:
    1. tabelas res_* no próprio MySQL  (o dashboard do passo 4 lê delas)
    2. arquivos CSV em dados/analises/passo3/  (+ um Excel com uma aba por tabela)

Como rodar (no Prompt de Comando, dentro de F:\\dados):
    .venv\\Scripts\\activate
    python analisar_dados.py          (2025, banco anac_projeto)
    python analisar_dados.py 2024     (outro ano, banco anac_projeto_2024)
Leva uns 2 a 4 minutos. Rodar DEPOIS do limpar_dados.py e do carregar_mysql.py.

------------------------------------------------------------------------------
MAPA "QUEM CHAMA QUEM"
------------------------------------------------------------------------------
main()
 |-- A. ler_banco()                     fato_voo + tarifa + grupos + reclamações
 |-- B. contar_passageiro_uma_vez()     escalas: cada passageiro conta 1 vez
 |-- C. calcular_residentes()           quem mora na cidade de origem (só transporte, sem hotel)
 |      calcular_custos()               R$ por voo: obrigação legal × realista (taxa de uso),
 |                                      companhia sozinha × com Acolhe
 |-- D. as perguntas
 |     |-- q1_quanto_gasta()            res_q1_total_empresa
 |     |-- q2_onde_por_segmento()       res_q2_segmento_onde, res_q2_mapa_calor
 |     |-- q3_onde_melhorar()           res_q3_alvos
 |     |-- q4_quanto_economiza()        res_q4_economia_empresa, res_q4_economia_alvos
 |     |-- q5_satisfacao()              res_q5_reclamacoes_mes, res_q5_correlacao
 |     |-- q6_companhias()              res_q6_empresa, res_q6_empresa_mes
 |     |-- q7_aeroportos()              res_q7_top10_aeroportos, res_q7_mapa_calor
 |-- E. conferir_com_anac()             res_conferencia_anac (critério ±2 p.p.)
 |-- F. gravar tudo                     MySQL (res_*, analise_voo, premissa) + CSV + Excel

------------------------------------------------------------------------------
TRÊS NÍVEIS DE CONFIANÇA (aparecem nas colunas "natureza")
------------------------------------------------------------------------------
    fato        medido no VRA / microdados (voos, atrasos, passageiros reais)
    estimativa  passageiros de voo cancelado (média da rota no mês)
    premissa    preço de refeição, hotel, transporte, quem pede realocação
"""

# ------------------------------------------------------------------------------
# BIBLIOTECAS
# ------------------------------------------------------------------------------
import os
import sys
from pathlib import Path

import mysql.connector
import numpy as np
import pandas as pd


# ==============================================================================
# PARÂMETROS (tudo o que pode mudar fica aqui em cima)
# ==============================================================================

# --- Ano analisado (igual ao carregar_mysql.py) -----------------------------------
#   2025 -> banco anac_projeto       e  dados/analises/passo3
#   2024 -> banco anac_projeto_2024  e  dados/analises/passo3_2024
ANO_PADRAO = 2025
if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1].isdigit():
    ANO = int(sys.argv[1])
else:
    ANO = int(os.environ.get("ANAC_ANO") or ANO_PADRAO)
SUFIXO = "" if ANO == ANO_PADRAO else f"_{ANO}"

# Senha do MySQL: não fica escrita aqui. Antes de rodar, informe a SUA senha
# (Prompt de Comando do Windows):  set MYSQL_SENHA=sua_senha
# Usuário: MYSQL_USUARIO (padrão: root).
MYSQL = dict(host="localhost", port=3306,
             user=os.environ.get("MYSQL_USUARIO", "root"),
             password=os.environ.get("MYSQL_SENHA", ""),
             database="anac_projeto" + SUFIXO)
PASTA_SAIDA = Path(__file__).resolve().parent / "dados" / "analises" / ("passo3" + SUFIXO)

# --- Inflação: tudo a PREÇOS DE 2025 ---------------------------------------------
# As premissas abaixo (refeição, hotel, transporte) são preços de 2025 e valem
# para todos os anos: assim a pergunta é "quanto ESSES atrasos custariam hoje",
# e os anos podem ser comparados sem a inflação misturar o resultado.
# A tarifa, ao contrário, vem da ANAC no preço DAQUELE ano; ela é levada para
# o nível de 2025 pelo IPCA (IBGE) dos anos seguintes:
#     tarifa 2024 × (1 + IPCA 2025)                  = tarifa 2024 × 1,0426
#     tarifa 2023 × (1 + IPCA 2024) × (1 + IPCA 2025) = tarifa 2023 × 1,0930
IPCA_ANUAL = {2023: 0.0462, 2024: 0.0483, 2025: 0.0426}   # IBGE, acumulado jan-dez


def fator_inflacao(ano, ate=2025):
    """Quanto multiplicar um preço do ano 'ano' para chegar ao nível de 'ate'."""
    fator = 1.0
    for a in range(ano + 1, ate + 1):
        fator *= 1 + IPCA_ANUAL[a]
    return fator


FATOR_TARIFA = fator_inflacao(ANO)
LOTE = 5000                 # linhas enviadas ao MySQL por vez

ATRASO_PONTUALIDADE = 15    # régua 1 da pergunta 6 (min), padrão de pontualidade
ATRASO_2H = 120             # régua 2 (min), gatilho da alimentação
TOP_N = 10                  # top 10 aeroportos / rotas / horários
MIN_PARTIDAS = 1000         # pergunta 7: só aeroportos com >= 1.000 partidas da cia no ano
MIN_PAX_COMPARAR = 20000    # pergunta 3: só compara cias num lugar com >= 20 mil passageiros/ano

# --- Premissas de custo (R$ por passageiro) -----------------------------------
# Cenário "companhia sozinha": ela compra no varejo, na hora, no balcão.
#   piso / provável / teto = barato / meio / caro
# Fontes:
#   refeição   piso  Kantar 2025: almoço fora de casa custou R$ 35,40 em média (1º tri/2025)
#              prov. ABBT/Mosaiclab 2024: refeição completa ~R$ 50 (média nacional)
#              teto  ABBT/Mosaiclab 2024: capital mais cara R$ 62,54 (Florianópolis) -> R$ 65
#   hotel      teto  HotelInvest/FOHB: diária média nacional R$ 444 (1º sem/2025)
#              piso e provável: hotel econômico perto do aeroporto (premissa do analista)
#   transporte táxi/app aeroporto -> hotel -> aeroporto (premissa do analista)
#   realocação parte dos passageiros de voo >4h/cancelado que vai para OUTRA cia,
#              pagando a tarifa média da rota no mês (tarifa = fato, ANAC)
PREMISSAS = [
    # item,                piso,  provável, teto,  unidade,                    fonte
    ("refeicao",            35.0,  50.0,   65.0,  "R$ por passageiro",        "Kantar 2025 (R$ 35,40); ABBT/Mosaiclab 2024 (~R$ 50; teto Florianópolis R$ 62,54)"),
    ("hotel",              250.0, 350.0,  444.0,  "R$ por passageiro/noite",  "teto: diária média nacional R$ 444, HotelInvest/FOHB 1º sem/2025; piso/provável: premissa"),
    ("transporte_ida_volta", 40.0,  80.0,  120.0,  "R$ por passageiro",        "premissa do analista (táxi/app ida e volta ao hotel)"),
    ("parcela_que_realoca",  0.10,  0.20,   0.30,  "fração dos passageiros",   "premissa do analista; × tarifa média ANAC da rota/mês"),
]

# Cenário "com a Acolhe Aero": compra em escala (contratos fixos com restaurantes,
# hotéis e vans) e reacomodação feita por gente no balcão.
DESCONTO_ACOLHE = {
    "refeicao": 0.25,               # convênio com restaurantes do aeroporto
    "hotel": 0.30,                  # tarifa negociada com hotéis próximos
    "transporte_ida_volta": 0.50,   # van compartilhada em vez de 1 táxi por passageiro
}
# Realocação com a Acolhe: se a MESMA cia tem outro voo na mesma rota mais tarde
# no mesmo dia (tem_voo_proprio_depois = 1), o passageiro vai nele: custo 0.

# --- Premissas de USO (11/12, pedido do Gustavo) -------------------------------
# A Resolução 400 manda OFERECER a assistência, mas na prática nem todo mundo usa:
# muita gente não conhece o direito, não espera o voucher, desiste ou pede reembolso.
# Por isso há dois números de custo:
#     obrigação legal = 100% dos passageiros com direito usam (o "teto" da lei)
#     custo realista  = obrigação × taxa de uso abaixo
# Referências: só 5% dos brasileiros conhecem bem os direitos (AirHelp/YouGov, 2019);
#   49% dos viajantes aéreos da UE conhecem os direitos (Eurobarômetro, citado pelo
#   Tribunal de Contas Europeu, relatório 15/2021). Os valores são premissa.
TAXA_USO = {  # fração dos passageiros com direito que de fato usam/recebem
    "alimentacao": dict(piso=0.30, provavel=0.60, teto=1.00),
    "hospedagem": dict(piso=0.30, provavel=0.60, teto=1.00),
    # realocação: a escolha do passageiro já está na parcela_que_realoca (10/20/30%)
    "realocacao": dict(piso=1.00, provavel=1.00, teto=1.00),
}

# --- Quem mora na cidade de origem não usa hotel --------------------------------
# A Res. 400 permite dar só o TRANSPORTE de ida e volta para casa a quem mora ali.
#   residente = FRACAO_RESIDENTE_LOCAL × (1 − passageiros em conexão naquele aeroporto)
#   FRACAO_RESIDENTE_LOCAL = 50%: de quem começa a viagem no aeroporto, metade está
#   saindo de casa (ida) e metade voltando para casa (volta) -> premissa do analista.
#   Passageiros em conexão (COMBINADA, tipo "CONEXÃO") nunca são residentes.
FRACAO_RESIDENTE_LOCAL = 0.50

# --- Valores publicados da ANAC (para o critério de aceite "±2 p.p.") ---------
# Pontualidade = voos realizados que CHEGARAM com até 30 min de atraso.
# Regularidade = voos realizados ÷ voos previstos.
# Fontes: Melhores Destinos 07/02/2026 (dados ANAC 2025, ano todo) e
#         Panrotas 18/03/2025 (dados ANAC, janeiro/2025).
ANAC_PUBLICADO = [
    # empresa, período, indicador, valor ANAC (%), fonte
    ("AZU", "2025", "pontualidade", 92.20, "ANAC via Melhores Destinos (07/02/2026)"),
    ("GLO", "2025", "pontualidade", 94.58, "ANAC via Melhores Destinos (07/02/2026)"),
    ("TAM", "2025", "pontualidade", 92.58, "ANAC via Melhores Destinos (07/02/2026)"),
    ("AZU", "jan/2025", "pontualidade", 90.15, "ANAC via Panrotas (18/03/2025)"),
    ("GLO", "jan/2025", "pontualidade", 95.54, "ANAC via Panrotas (18/03/2025)"),
    ("TAM", "jan/2025", "pontualidade", 94.07, "ANAC via Panrotas (18/03/2025)"),
    ("AZU", "jan/2025", "regularidade", 96.31, "ANAC via Panrotas (18/03/2025)"),
    ("GLO", "jan/2025", "regularidade", 99.10, "ANAC via Panrotas (18/03/2025)"),
    ("TAM", "jan/2025", "regularidade", 98.15, "ANAC via Panrotas (18/03/2025)"),
]

NOME_EMPRESA = {"AZU": "Azul", "GLO": "Gol", "TAM": "Latam"}
SEGMENTOS = ["alimentacao", "hospedagem", "realocacao"]
NOME_SEGMENTO = {"alimentacao": "Alimentação (> 2 h)",
                 "hospedagem": "Hotel + transporte (> 4 h, à noite)",
                 "realocacao": "Realocação (> 4 h ou cancelado)"}
CENARIOS = ["piso", "provavel", "teto"]
NOME_DIA = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]


# ==============================================================================
# FUNÇÕES DE AJUDA
# ==============================================================================

def consulta(cur, sql):
    """Roda um SELECT e devolve uma tabela pandas."""
    cur.execute(sql)
    return pd.DataFrame(cur.fetchall(), columns=[d[0] for d in cur.description])


def tipo_sql(serie):
    """Escolhe o tipo da coluna no MySQL a partir do tipo no pandas."""
    if pd.api.types.is_bool_dtype(serie) or pd.api.types.is_integer_dtype(serie):
        return "BIGINT"
    if pd.api.types.is_float_dtype(serie):
        return "DOUBLE"
    tamanho = int(serie.astype(str).str.len().max()) if len(serie) else 1   # tabela vazia: 1
    return f"VARCHAR({max(tamanho, 10)})"


def gravar(cur, conn, nome, df, saida):
    """Grava uma tabela de resultado:
        MySQL : DROP + CREATE TABLE <nome> + INSERT em lotes
        CSV   : dados/analises/passo3/<nome>.csv  (separador ";" e vírgula decimal,
                para abrir certo no Excel em português)
    e guarda a tabela no dicionário 'saida' (vira uma aba do Excel no fim)."""
    df = df.reset_index(drop=True)
    cur.execute(f"DROP TABLE IF EXISTS {nome}")
    colunas = ", ".join(f"`{c}` {tipo_sql(df[c])}" for c in df.columns)
    cur.execute(f"CREATE TABLE {nome} ({colunas})")
    marcadores = ", ".join(["%s"] * len(df.columns))
    linhas = df.astype(object).where(df.notna(), None).values.tolist()
    for i in range(0, len(linhas), LOTE):
        cur.executemany(f"INSERT INTO {nome} VALUES ({marcadores})", linhas[i:i + LOTE])
    conn.commit()
    df.to_csv(PASTA_SAIDA / f"{nome}.csv", sep=";", decimal=",", index=False, encoding="utf-8-sig")
    saida[nome] = df
    print(f"  {nome}: {len(df):,} linhas".replace(",", "."))


def taxa(parte, total):
    """Percentual com 2 casas; devolve vazio quando o total é zero."""
    return (100 * parte / total.replace(0, np.nan)).round(2)


# ==============================================================================
# A. LER O BANCO
# ==============================================================================

def ler_banco(cur):
    """Traz do MySQL o que as análises usam.

      fato_voo  ──LEFT JOIN── tarifa_rota_mes   (origem + destino + mes)
                ──JOIN──      dim_aeroporto     (cidade e UF da origem)

    Tarifa que falta (rota sem venda no mês): usa a média da rota no ano;
    se ainda faltar, a mediana geral (são poucos voos; o script avisa quantos).
    """
    print("\nA. Lendo o banco")
    f = consulta(cur, """
        SELECT f.id_voo, f.empresa, f.voo, f.data_ref, f.origem, f.destino, f.rota, f.mes,
               f.dia_semana, f.hora_prevista, f.partida_prevista, f.cancelado, f.atraso_min,
               f.atraso_chegada_min, f.faixa, f.gera_alimentacao, f.gera_hospedagem,
               f.gera_realocacao, f.tem_voo_proprio_depois, f.pax_total, f.pax_estimado,
               a.cidade AS origem_cidade, a.uf AS origem_uf, t.tarifa_media
        FROM fato_voo f
        JOIN dim_aeroporto a ON a.icao = f.origem
        LEFT JOIN tarifa_rota_mes t ON t.origem = f.origem AND t.destino = f.destino AND t.mes = f.mes
    """)
    for c in ["atraso_min", "atraso_chegada_min", "tarifa_media"]:
        f[c] = pd.to_numeric(f[c], errors="coerce").astype(float)
    f["pax_total"] = pd.to_numeric(f.pax_total, errors="coerce").fillna(0).astype(int)
    f["partida_prevista"] = pd.to_datetime(f.partida_prevista)
    sem = f.tarifa_media.isna()
    f["tarifa_media"] = f.tarifa_media.fillna(f.groupby(["origem", "destino"]).tarifa_media.transform("mean"))
    f["tarifa_media"] = f.tarifa_media.fillna(f.tarifa_media.median())
    if FATOR_TARIFA != 1:                     # tarifa do ano -> preço de 2025 (IPCA)
        f["tarifa_media"] = f.tarifa_media * FATOR_TARIFA
        print(f"  tarifas de {ANO} corrigidas pelo IPCA para preços de 2025 (× {FATOR_TARIFA:.4f})")
    print(f"  fato_voo: {len(f):,} voos | sem tarifa no mês (preenchidos): {sem.sum():,}".replace(",", "."))

    g = consulta(cur, "SELECT empresa, voo, data_ref, origem, destino, nr_etapa, nr_escala_destino, "
                      "tipo_grupo, pax_pagos, pax_gratis FROM grupo_passageiros")
    g["pax"] = pd.to_numeric(g.pax_pagos).fillna(0).astype(int) + pd.to_numeric(g.pax_gratis).fillna(0).astype(int)
    g["nr_etapa"] = g.nr_etapa.astype(int)
    g["nr_escala_destino"] = g.nr_escala_destino.astype(int)

    r = consulta(cur, "SELECT empresa, mes, problema FROM reclamacao")
    p = consulta(cur, "SELECT item, valor_piso, valor_teto FROM premissa_custo")
    return f, g, r, p


# ==============================================================================
# B. CADA PASSAGEIRO CONTA UMA VEZ (voos com escala)
# ==============================================================================
#
#   Voo 1253 (mesmo número, 2 trechos no VRA):
#
#        SBEG ───trecho 1 (atraso 42 min)───> SBRB ───trecho 2 (atraso 3 h)───> SBBR
#
#   Grupos da COMBINADA (quem embarcou onde e desceu onde):
#        A: SBEG -> SBRB  (só trecho 1)            140 pax
#        B: SBRB -> SBBR  (só trecho 2)            150 pax
#        C: SBEG -> SBBR  (trecho 1 E trecho 2)      8 pax   <- estava nos dois!
#
#   Contando por trecho, o grupo C apareceria 2 vezes. Aqui cada grupo vai para
#   UM trecho só: o de PIOR atraso do seu percurso (o grupo C fica no trecho 2,
#   com 3 h). Resultado por trecho = pax_unico:
#        trecho 1: 140          trecho 2: 150 + 8 = 158
#
#   Só vale quando o voo bate certinho com a COMBINADA (mesmos trechos, na mesma
#   ordem, todos realizados). Nos outros, fica o número do trecho (pax_total).
# ------------------------------------------------------------------------------

RANK_FAIXA = {"ate_2h": 0, "2h_a_4h": 1, "acima_4h": 2, "cancelado": 3}


def contar_passageiro_uma_vez(f, g):
    """Cria a coluna pax_unico (passageiros que contam UMA vez) e metodo_pax.

      1. acha os voos com mais de 1 trecho no dia (empresa + voo + data_ref)
      2. numera os trechos pela partida prevista: 1, 2, 3...
      3. monta a sequência de trechos da COMBINADA (etapa k = parada k -> parada k+1)
      4. só segue com os voos em que as duas sequências são iguais e nada foi cancelado
      5. "explode" cada grupo nos trechos em que ele estava a bordo
         (do trecho nr_etapa até nr_escala_destino - 1)
      6. pega o PIOR trecho de cada grupo (faixa, depois hospedagem, depois minutos)
      7. soma os grupos por trecho escolhido -> pax_unico
    """
    print("\nB. Contando cada passageiro uma vez (escalas)")
    chave = ["empresa", "voo", "data_ref"]
    f["pax_unico"] = f.pax_total
    f["metodo_pax"] = np.where(f.pax_estimado == 1, "media_rota", "trecho")

    n_trechos = f.groupby(chave).id_voo.transform("size")
    m = f[n_trechos > 1].sort_values(chave + ["partida_prevista"]).copy()
    m["seq"] = m.groupby(chave).cumcount() + 1
    m["algum_cancelado"] = m.groupby(chave).cancelado.transform("max")

    gm = g.merge(m[chave].drop_duplicates(), on=chave)          # grupos só dos voos com escala
    # paradas: parada k = origem do grupo que embarca na etapa k; parada d = destino do grupo que desce em d
    paradas = pd.concat([
        gm[["empresa", "voo", "data_ref", "nr_etapa", "origem"]].rename(columns={"nr_etapa": "k", "origem": "aero"}),
        gm[["empresa", "voo", "data_ref", "nr_escala_destino", "destino"]].rename(columns={"nr_escala_destino": "k", "destino": "aero"}),
    ]).drop_duplicates(chave + ["k"])
    nxt = paradas.copy()
    nxt["k"] = nxt.k - 1
    trechos_comb = paradas.merge(nxt, on=chave + ["k"], suffixes=("_o", "_d"))
    trechos_comb = trechos_comb.rename(columns={"k": "seq", "aero_o": "origem", "aero_d": "destino"})

    # compara a sequência do VRA com a da COMBINADA
    junto = m.merge(trechos_comb, on=chave + ["seq", "origem", "destino"], how="left", indicator=True)
    junto["bateu"] = (junto._merge == "both").astype(int)
    resumo = junto.groupby(chave).agg(bateu=("bateu", "min"), n_vra=("seq", "size"), cancel=("algum_cancelado", "max"))
    n_comb = trechos_comb.groupby(chave).size().rename("n_comb")
    resumo = resumo.join(n_comb)
    ok = resumo[(resumo.bateu == 1) & (resumo.n_vra == resumo.n_comb) & (resumo.cancel == 0)].index
    print(f"  voos com escala: {len(resumo):,} | batem com a COMBINADA: {len(ok):,}".replace(",", "."))

    mo = m.set_index(chave).loc[ok].reset_index()
    go = gm.set_index(chave).loc[ok].reset_index()
    go["id_grupo"] = np.arange(len(go))
    # explode: um grupo da etapa e até a parada d ocupa os trechos e, e+1, ..., d-1
    go["seq"] = [list(range(e, d)) for e, d in zip(go.nr_etapa, go.nr_escala_destino)]
    ex = go[chave + ["id_grupo", "pax", "seq"]].explode("seq")
    ex["seq"] = ex.seq.astype(int)
    ex = ex.merge(mo[chave + ["seq", "id_voo", "faixa", "gera_hospedagem", "atraso_min"]], on=chave + ["seq"])
    ex["r"] = ex.faixa.map(RANK_FAIXA)
    ex = ex.sort_values(["id_grupo", "r", "gera_hospedagem", "atraso_min"], ascending=[True, False, False, False])
    pior = ex.drop_duplicates("id_grupo")                       # 1 linha por grupo: o pior trecho
    pax_novo = pior.groupby("id_voo").pax.sum()

    antes_afetados = (f.pax_unico * f.gera_alimentacao).sum()
    ids = mo.id_voo
    f.loc[f.id_voo.isin(ids), "pax_unico"] = 0
    f.loc[f.id_voo.isin(ids), "metodo_pax"] = "grupo_combinada"
    f = f.set_index("id_voo")
    f.loc[pax_novo.index, "pax_unico"] = pax_novo.values
    f = f.reset_index()
    depois = (f.pax_unico * f.gera_alimentacao).sum()
    print(f"  passageiros afetados (> 2 h ou cancelado): {antes_afetados:,} contando por trecho "
          f"-> {depois:,} contando cada um uma vez ({antes_afetados - depois:+,} de diferença)".replace(",", "."))
    estat = pd.DataFrame([
        ("voos com mais de 1 trecho no dia", len(resumo)),
        ("voos com escala que batem com a COMBINADA", len(ok)),
        ("trechos recontados por grupo", len(mo)),
        ("passageiros afetados contando por trecho", int(antes_afetados)),
        ("passageiros afetados contando cada um 1 vez", int(depois)),
    ], columns=["item", "valor"])
    return f, estat


# ==============================================================================
# C. CUSTOS POR VOO
# ==============================================================================
#
#   pax_<segmento> = gera_<segmento> (0/1) × pax_unico
#
#   COMPANHIA SOZINHA (varejo)                 COM A ACOLHE AERO
#   alimentação = pax × refeição               × (1 − 25%)
#   hospedagem  = pax × (hotel + transporte)   hotel × (1 − 30%) + transporte × (1 − 50%)
#   realocação  = pax × parcela × tarifa       igual, mas 0 se havia voo próprio
#                                              mais tarde no mesmo dia
#   (3 cenários: piso, provável, teto)
# ------------------------------------------------------------------------------

def tabela_premissas():
    """Monta a tabela 'premissa' (vai para o MySQL e para o slide de premissas)."""
    linhas = []
    for item, piso, prov, teto, unid, fonte in PREMISSAS:
        linhas.append(dict(item=item, cenario="companhia sozinha", piso=piso, provavel=prov, teto=teto,
                           unidade=unid, natureza="premissa", fonte=fonte))
        if item in DESCONTO_ACOLHE:
            d = DESCONTO_ACOLHE[item]
            linhas.append(dict(item=item, cenario="com Acolhe Aero", piso=round(piso * (1 - d), 2),
                               provavel=round(prov * (1 - d), 2), teto=round(teto * (1 - d), 2), unidade=unid,
                               natureza="premissa", fonte=f"desconto de compra em escala: {int(d * 100)}%"))
        else:
            linhas.append(dict(item=item, cenario="com Acolhe Aero", piso=piso, provavel=prov, teto=teto,
                               unidade=unid, natureza="premissa",
                               fonte="0 quando há voo próprio mais tarde no mesmo dia"))
    for s, u in TAXA_USO.items():
        if s != "realocacao":
            linhas.append(dict(item=f"taxa_uso_{s}", cenario="custo realista", piso=u["piso"], provavel=u["provavel"],
                               teto=u["teto"], unidade="fração dos passageiros com direito", natureza="premissa",
                               fonte="AirHelp/YouGov 2019 (5% conhecem os direitos); Eurobarômetro (49% na UE); teto = 100% (lei)"))
    linhas.append(dict(item="fator_ipca_tarifa", cenario="todos", piso=round(FATOR_TARIFA, 4),
                       provavel=round(FATOR_TARIFA, 4), teto=round(FATOR_TARIFA, 4),
                       unidade=f"multiplica a tarifa de {ANO} para preços de 2025", natureza="fato",
                       fonte="IPCA/IBGE: 2023 4,62%, 2024 4,83%, 2025 4,26%"))
    linhas.append(dict(item="fracao_residente_local", cenario="todos", piso=FRACAO_RESIDENTE_LOCAL,
                       provavel=FRACAO_RESIDENTE_LOCAL, teto=FRACAO_RESIDENTE_LOCAL, unidade="fração dos que não estão em conexão",
                       natureza="premissa", fonte="metade ida, metade volta; × (1 − conexão no aeroporto, COMBINADA); residente recebe só transporte"))
    return pd.DataFrame(linhas)


def calcular_residentes(g):
    """Parcela dos passageiros de cada aeroporto de ORIGEM que mora na cidade.

        em conexão no aeroporto X = passageiros que CHEGAM a X com tipo "CONEXÃO..."
        embarcando em X           = passageiros dos grupos que saem de X
        pct_conexao   = em conexão ÷ embarcando   (no máximo 100%)
        pct_residente = FRACAO_RESIDENTE_LOCAL × (1 − pct_conexao)

    Ex.: Guarulhos (hub) tem muita conexão -> menos residentes que Congonhas.
    Devolve uma tabela origem | pct_conexao | pct_residente.
    """
    conexao = g[g.tipo_grupo.str.startswith("CONEX")].groupby("destino").pax.sum()
    embarque = g.groupby("origem").pax.sum()
    r = pd.DataFrame({"embarque": embarque, "conexao": conexao}).fillna(0)
    r = r[r.embarque > 0]
    r["pct_conexao"] = (r.conexao / r.embarque).clip(upper=1).round(3)
    r["pct_residente"] = (FRACAO_RESIDENTE_LOCAL * (1 - r.pct_conexao)).round(3)
    return r.rename_axis("origem").reset_index()[["origem", "pct_conexao", "pct_residente"]]


def calcular_custos(f, residentes):
    """Cria as colunas de passageiros por segmento e de custo (R$) por voo.

    Dois níveis:
      cia_* / acolhe_*            OBRIGAÇÃO LEGAL (100% dos passageiros usam)
      cia_real_* / acolhe_real_*  CUSTO REALISTA  (obrigação × TAXA_USO)
    Cada um nos 3 cenários (piso, provável, teto) e nas 2 situações
    (companhia sozinha × com Acolhe).

    Hospedagem: residentes da cidade de origem recebem só o transporte;
                os demais, hotel + transporte.
    """
    print("\nC. Custos por voo")
    v = {item: dict(piso=pi, provavel=pr, teto=te) for item, pi, pr, te, _, _ in PREMISSAS}
    f = f.merge(residentes[["origem", "pct_residente"]], on="origem", how="left")
    f["pct_residente"] = f.pct_residente.fillna(FRACAO_RESIDENTE_LOCAL)
    for s in SEGMENTOS:
        f[f"pax_{s}"] = f[f"gera_{s}"] * f.pax_unico
    f["pax_hotel"] = f.pax_hospedagem * (1 - f.pct_residente)      # não residentes: hotel
    for c in CENARIOS:
        ref, hot, tra, par = (v[i][c] for i in ["refeicao", "hotel", "transporte_ida_volta", "parcela_que_realoca"])
        dh, dt = 1 - DESCONTO_ACOLHE["hotel"], 1 - DESCONTO_ACOLHE["transporte_ida_volta"]
        f[f"cia_alimentacao_{c}"] = f.pax_alimentacao * ref
        f[f"cia_hospedagem_{c}"] = f.pax_hotel * hot + f.pax_hospedagem * tra
        f[f"cia_realocacao_{c}"] = f.pax_realocacao * par * f.tarifa_media
        f[f"acolhe_alimentacao_{c}"] = f.pax_alimentacao * ref * (1 - DESCONTO_ACOLHE["refeicao"])
        f[f"acolhe_hospedagem_{c}"] = f.pax_hotel * hot * dh + f.pax_hospedagem * tra * dt
        f[f"acolhe_realocacao_{c}"] = f[f"cia_realocacao_{c}"] * (1 - f.tem_voo_proprio_depois)
        for quem in ["cia", "acolhe"]:
            for s in SEGMENTOS:
                f[f"{quem}_real_{s}_{c}"] = f[f"{quem}_{s}_{c}"] * TAXA_USO[s][c]
            f[f"{quem}_total_{c}"] = sum(f[f"{quem}_{s}_{c}"] for s in SEGMENTOS)
            f[f"{quem}_real_total_{c}"] = sum(f[f"{quem}_real_{s}_{c}"] for s in SEGMENTOS)
    fmt = lambda x: f"R$ {x / 1e6:,.1f} mi".replace(",", "X").replace(".", ",").replace("X", ".")
    print(f"  companhia sozinha, provável: obrigação legal {fmt(f.cia_total_provavel.sum())} | "
          f"realista {fmt(f.cia_real_total_provavel.sum())}")
    return f


def somar(f, por):
    """Soma voos, eventos, passageiros e custos por qualquer agrupamento."""
    agg = dict(voos_programados=("id_voo", "size"), voos_realizados=("realizado", "sum"),
               pax_transportados=("pax_unico", "sum"),
               voos_2h_4h=("e_2h_4h", "sum"), voos_acima_4h=("e_acima_4h", "sum"), voos_cancelados=("cancelado", "sum"),
               pax_alimentacao=("pax_alimentacao", "sum"), pax_hospedagem=("pax_hospedagem", "sum"),
               pax_realocacao=("pax_realocacao", "sum"), pax_estimados=("pax_estimado_afetado", "sum"))
    agg["pax_hotel"] = ("pax_hotel", "sum")
    for quem in ["cia", "acolhe", "cia_real", "acolhe_real"]:
        for s in SEGMENTOS + ["total"]:
            for c in CENARIOS:
                agg[f"{quem}_{s}_{c}"] = (f"{quem}_{s}_{c}", "sum")
    r = f.groupby(por, as_index=False).agg(**agg)
    for col in r.columns:
        if col.startswith(("cia_", "acolhe_")) or col == "pax_hotel":
            r[col] = r[col].round(0)
    return r


def preparar_colunas(f):
    """Colunas 0/1 de apoio para as contagens."""
    f["realizado"] = 1 - f.cancelado
    f["e_2h_4h"] = (f.faixa == "2h_a_4h").astype(int)
    f["e_acima_4h"] = (f.faixa == "acima_4h").astype(int)
    f["e_15"] = ((f.cancelado == 0) & (f.atraso_min > ATRASO_PONTUALIDADE)).astype(int)
    f["e_2h"] = ((f.cancelado == 0) & (f.atraso_min > ATRASO_2H)).astype(int)
    f["pax_estimado_afetado"] = f.pax_alimentacao * f.pax_estimado
    f["faixa_horaria"] = pd.cut(f.hora_prevista.astype(int), [-1, 5, 11, 17, 23],
                                labels=["madrugada (0-5h)", "manhã (6-11h)", "tarde (12-17h)", "noite (18-23h)"]).astype(str)
    f["nome_dia"] = f.dia_semana.astype(int).map(dict(enumerate(NOME_DIA)))
    f["empresa_nome"] = f.empresa.map(NOME_EMPRESA)
    return f


# ==============================================================================
# D. AS PERGUNTAS
# ==============================================================================

def q1_quanto_gasta(f):
    """P1. Quanto as companhias gastam? Por companhia + linha 'Três companhias'.
    Eventos e passageiros = fato (estimado só nos cancelados); R$ = premissa (faixa)."""
    r = somar(f, ["empresa", "empresa_nome"])
    tot = r.drop(columns=["empresa", "empresa_nome"]).sum().to_frame().T
    tot["empresa"], tot["empresa_nome"] = "TOT", "Três companhias"
    r = pd.concat([r, tot], ignore_index=True)
    r["pax_afetados"] = r.pax_alimentacao                  # todo evento dá direito a alimentação
    r["pct_pax_afetados"] = taxa(r.pax_afetados, r.pax_transportados)
    r["pct_afetados_estimados"] = taxa(r.pax_estimados, r.pax_afetados)
    return r


def q2_onde_por_segmento(f):
    """P2. Onde ocorrem os gastos, por segmento: aeroporto, rota, mês, dia da
    semana e faixa de horário (formato 'longo': uma linha por empresa + dimensão
    + valor + segmento). Mais o mapa de calor dia da semana × hora."""
    blocos = []
    dims = {"aeroporto": "origem", "rota": "rota", "mes": "mes", "dia_semana": "nome_dia", "faixa_horaria": "faixa_horaria"}
    for dim, col in dims.items():
        r = f.groupby(["empresa", col], as_index=False).agg(
            **{f"pax_{s}": (f"pax_{s}", "sum") for s in SEGMENTOS},
            **{f"custo_{s}_provavel": (f"cia_real_{s}_provavel", "sum") for s in SEGMENTOS})
        r = r.rename(columns={col: "valor"})
        r["valor"] = r.valor.astype(str)
        r.insert(1, "dimensao", dim)
        blocos.append(r)
    longo = pd.concat(blocos, ignore_index=True)
    partes = []
    for s in SEGMENTOS:
        p = longo[["empresa", "dimensao", "valor", f"pax_{s}", f"custo_{s}_provavel"]].copy()
        p.columns = ["empresa", "dimensao", "valor", "passageiros", "custo_provavel"]
        p.insert(1, "segmento", s)
        partes.append(p[p.passageiros > 0])
    seg = pd.concat(partes, ignore_index=True)
    seg["custo_provavel"] = seg.custo_provavel.round(0)
    seg["pct_do_segmento_na_cia"] = (100 * seg.passageiros /
                                     seg.groupby(["empresa", "segmento", "dimensao"]).passageiros.transform("sum")).round(2)

    calor = f.groupby(["empresa", "dia_semana", "nome_dia", "hora_prevista"], as_index=False).agg(
        voos=("id_voo", "size"), pax_afetados=("pax_alimentacao", "sum"), voos_afetados=("gera_alimentacao", "sum"))
    calor["pct_voos_afetados"] = taxa(calor.voos_afetados, calor.voos)
    return seg, calor


def q3_onde_melhorar(f):
    """P3. Onde cada segmento pode melhorar.

    Para cada empresa, segmento e dimensão (aeroporto, rota, hora), pega o TOP 10
    em passageiros afetados. Taxa = afetados ÷ transportados naquele lugar.
    Referência = a MENOR taxa entre as 3 cias no mesmo lugar (só cias com
    >= MIN_PAX_COMPARAR passageiros ali). Excesso = transportados × (taxa − referência):
    passageiros que deixariam de ser afetados se a cia fosse tão boa quanto a melhor."""
    linhas = []
    dims = {"aeroporto": "origem", "rota": "rota", "hora": "hora_prevista"}
    for dim, col in dims.items():
        base = f.groupby(["empresa", col], as_index=False).agg(
            pax_transportados=("pax_unico", "sum"),
            **{f"pax_{s}": (f"pax_{s}", "sum") for s in SEGMENTOS},
            **{f"custo_{s}": (f"cia_real_{s}_provavel", "sum") for s in SEGMENTOS})
        for s in SEGMENTOS:
            b = base[["empresa", col, "pax_transportados", f"pax_{s}", f"custo_{s}"]].copy()
            b.columns = ["empresa", "valor", "pax_transportados", "pax_afetados", "custo_provavel"]
            b["taxa_por_mil"] = (1000 * b.pax_afetados / b.pax_transportados.replace(0, np.nan)).round(2)
            elegivel = b[b.pax_transportados >= MIN_PAX_COMPARAR]
            ref = elegivel.sort_values(["taxa_por_mil", "empresa"], kind="mergesort").drop_duplicates("valor")[["valor", "empresa", "taxa_por_mil"]]
            ref.columns = ["valor", "empresa_referencia", "taxa_referencia_por_mil"]
            b = b.merge(ref, on="valor", how="left")
            b["pax_em_excesso"] = (b.pax_transportados * (b.taxa_por_mil - b.taxa_referencia_por_mil) / 1000).clip(lower=0).round(0)
            b.loc[b.pax_transportados < MIN_PAX_COMPARAR, "pax_em_excesso"] = np.nan
            b = b.sort_values(["empresa", "pax_afetados"], ascending=[True, False])
            b["posicao"] = b.groupby("empresa").cumcount() + 1
            b = b[b.posicao <= TOP_N]
            b.insert(1, "segmento", s)
            b.insert(2, "dimensao", dim)
            linhas.append(b)
    r = pd.concat(linhas, ignore_index=True)
    r["valor"] = r.valor.astype(str)
    r["custo_provavel"] = r.custo_provavel.round(0)
    return r


def q4_quanto_economiza(f, alvos):
    """P4. Quanto poderia ser economizado.

    (a) por empresa e segmento: custo da cia sozinha × com a Acolhe, nos 3 cenários
        -> base do gráfico de cascata (atual -> economia por segmento -> com Acolhe)
        nos dois níveis: realista (com TAXA_USO) e obrigação legal (100%)
    (b) por alvo (top 10 aeroportos da P3), custo REALISTA provável: economia com a Acolhe no aeroporto
        + economia se a cia chegasse à taxa da melhor (pax em excesso × custo médio)"""
    linhas = []
    for (emp, nome), g in f.groupby(["empresa", "empresa_nome"]):
        for nivel, pre in [("realista", "_real"), ("obrigacao_legal", "")]:
            for s in SEGMENTOS + ["total"]:
                d = dict(empresa=emp, empresa_nome=nome, nivel=nivel, segmento=s)
                for c in CENARIOS:
                    cia, acolhe = g[f"cia{pre}_{s}_{c}"].sum(), g[f"acolhe{pre}_{s}_{c}"].sum()
                    d[f"custo_cia_{c}"], d[f"custo_acolhe_{c}"], d[f"economia_{c}"] = round(cia), round(acolhe), round(cia - acolhe)
                d["pct_economia_provavel"] = round(100 * d["economia_provavel"] / d["custo_cia_provavel"], 1) if d["custo_cia_provavel"] else None
                linhas.append(d)
    emp = pd.DataFrame(linhas)

    ap = alvos[alvos.dimensao == "aeroporto"].copy()
    por_aero = f.groupby(["empresa", "origem"], as_index=False).agg(
        **{f"cia_{s}": (f"cia_real_{s}_provavel", "sum") for s in SEGMENTOS},
        **{f"acolhe_{s}": (f"acolhe_real_{s}_provavel", "sum") for s in SEGMENTOS})
    linhas = []
    for _, a in ap.iterrows():
        x = por_aero[(por_aero.empresa == a.empresa) & (por_aero.origem == a.valor)].iloc[0]
        cia, acolhe = x[f"cia_{a.segmento}"], x[f"acolhe_{a.segmento}"]
        custo_medio = cia / a.pax_afetados if a.pax_afetados else 0
        linhas.append(dict(empresa=a.empresa, segmento=a.segmento, aeroporto=a.valor, posicao=a.posicao,
                           pax_afetados=a.pax_afetados, custo_cia_provavel=round(cia), custo_acolhe_provavel=round(acolhe),
                           economia_acolhe_provavel=round(cia - acolhe),
                           pax_em_excesso=a.pax_em_excesso, empresa_referencia=a.empresa_referencia,
                           economia_operacional_provavel=round((a.pax_em_excesso or 0) * custo_medio) if pd.notna(a.pax_em_excesso) else None))
    return emp, pd.DataFrame(linhas)


def q5_satisfacao(f, rec):
    """P5. Satisfação: reclamações do Consumidor.gov por mil passageiros afetados,
    por empresa e mês. Testa a correlação no mesmo mês e com 1 mês de atraso
    (a reclamação costuma vir depois). Correlação, não causa."""
    rec = rec.copy()
    rec["tipo"] = np.select(
        [rec.problema.str.startswith("Falta de acesso"), rec.problema.str.startswith("Falta de informa"),
         rec.problema.str.startswith("Atraso"), rec.problema.str.startswith("Cancelamento")],
        ["falta_assistencia", "falta_informacao", "atraso", "cancelamento"], "outro")
    rm = rec.pivot_table(index=["empresa", "mes"], columns="tipo", values="problema", aggfunc="size", fill_value=0).reset_index()
    rm.columns.name = None
    rm["reclamacoes"] = rm[[c for c in rm.columns if c not in ("empresa", "mes")]].sum(axis=1)
    pa = f.groupby(["empresa", "mes"], as_index=False).agg(pax_afetados=("pax_alimentacao", "sum"),
                                                           pax_transportados=("pax_unico", "sum"))
    r = pa.merge(rm, on=["empresa", "mes"], how="left").fillna(0)
    r["mes"] = r.mes.astype(int)
    r["reclamacoes_por_mil_afetados"] = (1000 * r.reclamacoes / r.pax_afetados.replace(0, np.nan)).round(2)
    r["assistencia_info_por_mil_afetados"] = (1000 * (r.falta_assistencia + r.falta_informacao) /
                                              r.pax_afetados.replace(0, np.nan)).round(3)
    r = r.sort_values(["empresa", "mes"])
    r["pax_afetados_mes_anterior"] = r.groupby("empresa").pax_afetados.shift(1)
    cor = []
    for emp, g in list(r.groupby("empresa")) + [("TOT", r)]:
        cor.append(dict(empresa=emp, pontos=len(g),
                        correlacao_mesmo_mes=round(g.pax_afetados.corr(g.reclamacoes), 3),
                        correlacao_mes_seguinte=round(g.pax_afetados_mes_anterior.corr(g.reclamacoes), 3),
                        reclamacoes_por_mil_afetados=round(1000 * g.reclamacoes.sum() / g.pax_afetados.sum(), 2),
                        assistencia_info_por_mil=round(1000 * (g.falta_assistencia.sum() + g.falta_informacao.sum()) / g.pax_afetados.sum(), 3)))
    return r, pd.DataFrame(cor)


def q6_companhias(f):
    """P6. Quais companhias têm mais atrasos: 3 réguas, número absoluto e taxa
    sobre voos PROGRAMADOS (realizados + cancelados). Também mês a mês."""
    def bloco(por):
        r = f.groupby(por, as_index=False).agg(voos_programados=("id_voo", "size"),
                                               atrasados_15min=("e_15", "sum"), atrasados_2h=("e_2h", "sum"),
                                               cancelados=("cancelado", "sum"))
        for c in ["atrasados_15min", "atrasados_2h", "cancelados"]:
            r[f"taxa_{c}"] = taxa(r[c], r.voos_programados)
        return r
    ano = bloco(["empresa", "empresa_nome"])
    ano["posicao_15min"] = ano.taxa_atrasados_15min.rank(ascending=False).astype(int)
    return ano, bloco(["empresa", "empresa_nome", "mes"])


def q7_aeroportos(f):
    """P7. Aeroportos de ORIGEM com mais atrasos, por companhia.
    Só aeroportos com >= MIN_PARTIDAS partidas programadas da cia no ano.
    Top 10 por número de voos atrasados > 15 min (com a taxa ao lado).
    Mapa de calor: taxa > 15 min de cada cia nos aeroportos que aparecem em algum top 10."""
    r = f.groupby(["empresa", "origem", "origem_cidade", "origem_uf"], as_index=False).agg(
        voos_programados=("id_voo", "size"), atrasados_15min=("e_15", "sum"),
        atrasados_2h=("e_2h", "sum"), cancelados=("cancelado", "sum"))
    for c in ["atrasados_15min", "atrasados_2h", "cancelados"]:
        r[f"taxa_{c}"] = taxa(r[c], r.voos_programados)
    r = r[r.voos_programados >= MIN_PARTIDAS]
    r = r.sort_values(["empresa", "atrasados_15min"], ascending=[True, False])
    r["posicao"] = r.groupby("empresa").cumcount() + 1
    top = r[r.posicao <= TOP_N].copy()
    aeros = top.origem.unique()
    calor = r[r.origem.isin(aeros)][["origem", "origem_cidade", "empresa", "voos_programados", "taxa_atrasados_15min",
                                     "taxa_atrasados_2h", "taxa_cancelados"]]
    return top, calor


# ==============================================================================
# E. CONFERÊNCIA COM A ANAC (critério de aceite: diferença de até 2 pontos)
# ==============================================================================

def conferir_com_anac(f):
    """Recalcula pontualidade (chegada até 30 min) e regularidade (realizados ÷
    previstos) do mesmo jeito que a ANAC e compara com os valores publicados."""
    linhas = []
    for emp, periodo, ind, valor, fonte in ANAC_PUBLICADO:
        if not periodo.endswith(str(ANO)):      # só confere com valores publicados do MESMO ano
            continue
        g = f[f.empresa == emp]
        if periodo.startswith("jan"):
            g = g[g.mes == 1]
        real = g[g.cancelado == 0]
        if ind == "pontualidade":
            nosso = 100 * (real.atraso_chegada_min <= 30).sum() / len(real)
        else:
            nosso = 100 * len(real) / len(g)
        dif = round(nosso - valor, 2)
        linhas.append(dict(empresa=emp, periodo=periodo, indicador=ind, valor_anac=valor,
                           valor_calculado=round(nosso, 2), diferenca_pp=dif,
                           dentro_de_2pp="sim" if abs(dif) <= 2 else "NÃO", fonte=fonte))
    colunas = ["empresa", "periodo", "indicador", "valor_anac", "valor_calculado", "diferenca_pp", "dentro_de_2pp", "fonte"]
    return pd.DataFrame(linhas, columns=colunas)


# ==============================================================================
# F. ORDEM DE EXECUÇÃO
# ==============================================================================

def main():
    print(f"Análises do ano {ANO} (banco {MYSQL['database']})")
    PASTA_SAIDA.mkdir(parents=True, exist_ok=True)
    conn = mysql.connector.connect(**MYSQL)
    cur = conn.cursor()

    f, g, rec, _ = ler_banco(cur)                               # A
    f, estat_pax = contar_passageiro_uma_vez(f, g)              # B
    residentes = calcular_residentes(g)
    f = calcular_custos(f, residentes)                          # C
    f = preparar_colunas(f)

    print("\nD. Respondendo às perguntas e gravando (MySQL + CSV)")
    saida = {}
    gravar(cur, conn, "premissa", tabela_premissas(), saida)
    gravar(cur, conn, "res_passageiro_uma_vez", estat_pax, saida)
    gravar(cur, conn, "res_residentes_aeroporto", residentes, saida)
    gravar(cur, conn, "res_q1_total_empresa", q1_quanto_gasta(f), saida)
    seg, calor = q2_onde_por_segmento(f)
    gravar(cur, conn, "res_q2_segmento_onde", seg, saida)
    gravar(cur, conn, "res_q2_mapa_calor", calor, saida)
    alvos = q3_onde_melhorar(f)
    gravar(cur, conn, "res_q3_alvos", alvos, saida)
    emp, alv = q4_quanto_economiza(f, alvos)
    gravar(cur, conn, "res_q4_economia_empresa", emp, saida)
    gravar(cur, conn, "res_q4_economia_alvos", alv, saida)
    mes, cor = q5_satisfacao(f, rec)
    gravar(cur, conn, "res_q5_reclamacoes_mes", mes, saida)
    gravar(cur, conn, "res_q5_correlacao", cor, saida)
    ano, mensal = q6_companhias(f)
    gravar(cur, conn, "res_q6_empresa", ano, saida)
    gravar(cur, conn, "res_q6_empresa_mes", mensal, saida)
    top, calor7 = q7_aeroportos(f)
    gravar(cur, conn, "res_q7_top10_aeroportos", top, saida)
    gravar(cur, conn, "res_q7_mapa_calor", calor7, saida)

    print("\nE. Conferência com a ANAC")
    conf = conferir_com_anac(f)
    gravar(cur, conn, "res_conferencia_anac", conf, saida)
    print(conf[["empresa", "periodo", "indicador", "valor_anac", "valor_calculado", "diferenca_pp", "dentro_de_2pp"]].to_string(index=False))

    # Tabela por voo para o dashboard (filtros: cia, mês, aeroporto, rota, horário, segmento)
    print("\nF. Tabela por voo para o dashboard (analise_voo)")
    cols = ["id_voo", "pax_unico", "metodo_pax", "faixa_horaria"] + [f"pax_{s}" for s in SEGMENTOS] + \
           ["pct_residente", "pax_hotel"] + \
           [f"{q}_{s}_{c}" for q in ["cia", "acolhe", "cia_real", "acolhe_real"] for s in SEGMENTOS + ["total"] for c in CENARIOS]
    av = f[cols].copy()
    for c in av.columns[7:]:
        av[c] = av[c].round(2)
    gravar(cur, conn, "analise_voo", av, {})
    cur.execute("ALTER TABLE analise_voo ADD PRIMARY KEY (id_voo)")
    cur.execute("DROP VIEW IF EXISTS vw_analise_voo")
    cur.execute("CREATE VIEW vw_analise_voo AS SELECT e.*, a.pax_unico, a.metodo_pax, a.faixa_horaria, "
                "a.pax_alimentacao AS pax_alimentacao_unico, a.pax_hospedagem AS pax_hospedagem_unico, "
                "a.pax_realocacao AS pax_realocacao_unico, " +
                ", ".join(f"a.{c}" for c in cols[7:]) +
                " FROM vw_evento_completo e JOIN analise_voo a ON a.id_voo = e.id_voo")
    conn.commit()

    try:                                                        # Excel com uma aba por tabela
        with pd.ExcelWriter(PASTA_SAIDA / "respostas_passo3.xlsx") as xl:
            for nome, df in saida.items():
                df.to_excel(xl, sheet_name=nome[:31], index=False)
        print("  Excel: respostas_passo3.xlsx")
    except ImportError:
        print("  (Excel não gerado: falta o openpyxl -> python -m pip install openpyxl)")

    cur.close()
    conn.close()
    print(f"\nPronto! Resultados em {PASTA_SAIDA} e nas tabelas res_* do banco.")


if __name__ == "__main__":
    main()
