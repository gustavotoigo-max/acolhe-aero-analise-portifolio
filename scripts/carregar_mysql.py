"""
================================================================================
 carregar_mysql.py  -  PASSO 2 do projeto final (ANAC 2025)
================================================================================

O QUE ESTE SCRIPT FAZ
    Cria o banco  anac_projeto  no MySQL, no modelo em ESTRELA do diagrama, e
    carrega nele os CSVs gerados pelo limpar_dados.py (pasta dados/tratados).
    No final cria as VIEWS (consultas prontas) que o dashboard vai usar.

COMO RODAR (no PowerShell, dentro de F:\\dados), DEPOIS do limpar_dados.py
    .venv\\Scripts\\activate
    python -m pip install mysql-connector-python pandas
    python carregar_mysql.py

ATENÇÃO: o script APAGA e recria o banco anac_projeto a cada execução
(os CSVs continuam intactos, então é só rodar de novo).

MAPA DO SCRIPT (quem chama quem)

    main()
     |-- conectar()                       abre a conexão com o MySQL
     |-- recriar_banco(cur)               DROP + CREATE DATABASE + tabelas vazias
     |-- ler("vra_2025_limpo.csv")        e  ler("estatisticos_...csv")
     |
     |-- carregar_dimensoes(...)
     |      |-- carregar_dim_empresa()       3 linhas fixas (AZU, GLO, TAM)
     |      |-- carregar_dim_aeroporto()     aeroportos dos Dados Estatísticos (+ faltantes do VRA)
     |      |      |-- ler_cidades_aerodromos()   cidade de cada aeroporto (cadastro oficial da ANAC)
     |      |             |-- baixar_cadastro_aerodromos()   baixa o cadastro se ainda não existir
     |      |-- carregar_dim_calendario()    1 linha por dia, com feriado e alta temporada
     |
     |-- carregar_fato(...)
     |      |-- montar_fato(vra)             VRA + passageiros (reais ou estimados)
     |
     |-- carregar_outras_tabelas(...)     suspeitos, grupos, médias, tarifas, premissas, reclamações
     |-- criar_views(...)                 vw_reclamacao_empresa_mes, vw_evento_completo, vw_resumo_empresa
     |-- mostrar_resumo(cur)              imprime a vw_resumo_empresa na tela

    Funções de ajuda: ler(), inserir(), inteiro(), executar_varios()

MODELO EM ESTRELA (resumo)

                      dim_empresa
                           |
    dim_calendario ---- fato_voo ---- dim_aeroporto (origem)
                           |     \\--- dim_aeroporto (destino)
                           |
          (ligadas pelas views, sem chave estrangeira)
     tarifa_rota_mes  premissa_custo  pax_medio_rota_mes  reclamacao  grupo_passageiros
"""

# ------------------------------------------------------------------------------
# BIBLIOTECAS
#   urllib.request   -> baixa arquivos da internet (cadastro de aeródromos)
#   date, timedelta  -> datas e "somar dias" (para montar o calendário)
#   Path             -> caminhos de pasta
#   mysql.connector  -> conversa com o MySQL (pip install mysql-connector-python)
#   pandas           -> tabelas
# ------------------------------------------------------------------------------
import os
import sys
import urllib.request
from datetime import date, timedelta
from pathlib import Path

import mysql.connector
import pandas as pd


# ==============================================================================
# PARÂMETROS
# ==============================================================================

# --- Conexão com o MySQL -------------------------------------------------------
# A senha NÃO fica escrita aqui. Antes de rodar, informe a SUA senha do MySQL
# numa variável de ambiente (no Prompt de Comando do Windows):
#     set MYSQL_SENHA=sua_senha
# Também dá para trocar o usuário com MYSQL_USUARIO (padrão: root).
MYSQL = dict(host="localhost", port=3306,
             user=os.environ.get("MYSQL_USUARIO", "root"),
             password=os.environ.get("MYSQL_SENHA", ""))
# --- Ano carregado ---------------------------------------------------------------
# Padrão 2025. Outro ano:  python carregar_mysql.py 2024   (ou variável ANAC_ANO).
# Cada ano vira um BANCO SEPARADO, para um nunca apagar o outro:
#     2025 -> anac_projeto        (o de sempre, que o dashboard já usa)
#     2024 -> anac_projeto_2024
#     2023 -> anac_projeto_2023
# O dashboard lista os bancos anac_projeto* e monta a caixa "Ano" com eles.
ANO_PADRAO = 2025
if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1].isdigit():
    ANO = int(sys.argv[1])
else:
    ANO = int(os.environ.get("ANAC_ANO") or ANO_PADRAO)
SUFIXO = "" if ANO == ANO_PADRAO else f"_{ANO}"   # pax_medio_rota_mes_2024.csv etc.
BANCO = "anac_projeto" + SUFIXO
# Usuário só-leitura do dashboard (criar_usuario_leitura.js). Cada banco novo
# ganha permissão de leitura para ele (se o usuário ainda não existir, só avisa).
USUARIO_DASHBOARD = "dashboard_leitura"
LOTE = 5000          # quantas linhas são enviadas ao MySQL de cada vez

# Pasta onde estão os CSVs do passo 1 (F:\dados\dados\tratados)
TRATADOS = Path(__file__).resolve().parent / "dados" / "tratados"

# --- Cadastro de aeródromos públicos da ANAC (fonte da coluna "cidade") --------
# Lista oficial com 1 linha por aeródromo: código OACI (= ICAO), nome, município
# onde fica e "Município Servido" (a cidade que o aeroporto atende).
# Ex.: SBGR -> Guarulhos | SBSG (fica em São Gonçalo do Amarante) -> Natal
# Se o arquivo ainda não estiver em dados/brutos/aerodromos, o script baixa sozinho.
URL_AERODROMOS = ("https://sistemas.anac.gov.br/dadosabertos/Aerodromos/Aer%C3%B3dromos%20P%C3%BAblicos/"
                  "Lista%20de%20aer%C3%B3dromos%20p%C3%BAblicos/AerodromosPublicos.csv")
ARQUIVO_AERODROMOS = Path(__file__).resolve().parent / "dados" / "brutos" / "aerodromos" / "AerodromosPublicos.csv"

# --- Premissas de custo PROVISÓRIAS (revisadas no passo 3) ----------------------
# Valores por passageiro, em R$. "piso" = cenário barato, "teto" = cenário caro.
# Viram a tabela premissa_custo, e a view vw_evento_completo multiplica:
#     passageiros afetados × valor da premissa = custo estimado
PREMISSAS = [
    # segmento, item, piso, teto, unidade, fonte/observação
    ("alimentacao", "refeicao", 30.0, 60.0, "R$ por passageiro", "provisório - pesquisar preço perto dos aeroportos"),
    ("hospedagem", "hotel", 150.0, 350.0, "R$ por passageiro", "provisório - diária perto dos aeroportos"),
    ("hospedagem", "transporte_ida_volta", 40.0, 120.0, "R$ por passageiro", "provisório - táxi/app aeroporto-hotel"),
    ("realocacao", "parcela_que_realoca", 0.10, 0.30, "fração dos passageiros", "provisório - parte que pede realocação em outra companhia"),
]

# --- Feriados nacionais (para a dim_calendario) ---------------------------------
# Calculados para qualquer ano (antes era uma lista fixa de 2025; o resultado de
# 2025 é o mesmo). Inclui o 1º de janeiro do ano seguinte porque há voo de 31/12
# previsto para depois da meia-noite.
#   fixos:  1/1, 21/4, 1/5, 7/9, 12/10, 2/11, 15/11, 25/12 (+ 20/11 a partir de 2024)
#   móveis (contados a partir da Páscoa):  Carnaval = Páscoa - 48 e - 47 dias,
#           Sexta-feira Santa = Páscoa - 2, Corpus Christi = Páscoa + 60

def pascoa(ano):
    """Data da Páscoa (algoritmo de Meeus/Jones/Butcher, calendário gregoriano)."""
    a, b, c = ano % 19, ano // 100, ano % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    mes = (h + l - 7 * m + 114) // 31
    dia = (h + l - 7 * m + 114) % 31 + 1
    return date(ano, mes, dia)


def feriados_do_ano(ano):
    """Dicionário data -> nome dos feriados nacionais do ano (+ 1/1 do ano seguinte)."""
    p = pascoa(ano)
    f = {
        date(ano, 1, 1): "Confraternização Universal", p - timedelta(48): "Carnaval", p - timedelta(47): "Carnaval",
        p - timedelta(2): "Sexta-feira Santa", date(ano, 4, 21): "Tiradentes", date(ano, 5, 1): "Dia do Trabalho",
        p + timedelta(60): "Corpus Christi", date(ano, 9, 7): "Independência", date(ano, 10, 12): "Nossa Senhora Aparecida",
        date(ano, 11, 2): "Finados", date(ano, 11, 15): "Proclamação da República",
        date(ano, 12, 25): "Natal", date(ano + 1, 1, 1): "Confraternização Universal",
    }
    if ano >= 2024:                         # Lei 14.759/2023: feriado nacional a partir de 2024
        f[date(ano, 11, 20)] = "Consciência Negra"
    return f


FERIADOS = feriados_do_ano(ANO)


# ==============================================================================
# ESTRUTURA DAS TABELAS (SQL)
# ==============================================================================
# Cada CREATE TABLE abaixo cria uma tabela VAZIA. Os comandos são separados por
# ";" e executados um a um (ver executar_varios).
#   PRIMARY KEY  = coluna(s) que identificam a linha (não pode repetir)
#   INDEX        = "índice de livro": deixa as buscas por essas colunas rápidas
#   FOREIGN KEY  = garante que o valor existe na outra tabela (ex.: toda
#                  empresa do fato_voo existe na dim_empresa)
#   Tipos: VARCHAR(n) = texto até n letras | INT/SMALLINT/TINYINT = inteiros
#          DECIMAL(10,2) = número com 2 casas | DATE / DATETIME = data / data e hora
TABELAS = """
-- DIMENSÃO EMPRESA: 1 linha por companhia (AZU, GLO, TAM)
CREATE TABLE dim_empresa (
  empresa VARCHAR(3) PRIMARY KEY,
  nome VARCHAR(60),
  nome_consumidor_gov VARCHAR(60)
);
-- DIMENSÃO AEROPORTO: 1 linha por código ICAO (ex.: SBGR), com nome, UF, região e cidade.
-- nome/uf/regiao vêm dos Dados Estatísticos. cidade vem do cadastro de aeródromos da ANAC.
CREATE TABLE dim_aeroporto (
  icao VARCHAR(4) PRIMARY KEY,
  nome VARCHAR(80),
  uf VARCHAR(2),
  regiao VARCHAR(20),
  cidade VARCHAR(80) COMMENT 'Município Servido, cadastro de aeródromos públicos da ANAC'
);
-- DIMENSÃO CALENDÁRIO: 1 linha por dia, para filtrar por dia da semana, feriado e temporada
CREATE TABLE dim_calendario (
  data DATE PRIMARY KEY,
  ano SMALLINT, mes TINYINT, dia TINYINT,
  dia_semana TINYINT COMMENT '0 = segunda',
  nome_dia_semana VARCHAR(10),
  feriado VARCHAR(40),
  alta_temporada TINYINT COMMENT '1 = janeiro, julho ou dezembro'
);
-- FATO VOO (centro da estrela): 1 linha = 1 trecho voado ou cancelado = 1 evento possível.
-- Vem do vra_2025_limpo.csv + passageiros (montar_fato). id_voo é um número automático.
-- partida/chegada prevista/real estão em HORÁRIO DE BRASÍLIA (como a ANAC entrega);
-- *_local e hora_prevista estão no relógio do aeroporto de origem.
CREATE TABLE fato_voo (
  id_voo INT AUTO_INCREMENT PRIMARY KEY,
  empresa VARCHAR(3) NOT NULL, voo VARCHAR(8) NOT NULL, data_ref DATE NOT NULL,
  origem VARCHAR(4) NOT NULL, destino VARCHAR(4) NOT NULL, rota VARCHAR(9),
  partida_prevista DATETIME, partida_real DATETIME, chegada_prevista DATETIME, chegada_real DATETIME,
  fuso_origem TINYINT COMMENT 'horas em relação a Brasília: 0, -1 (AM/MT/MS/RO/RR), -2 (AC), +1 (Noronha)',
  partida_prevista_local DATETIME COMMENT 'partida prevista no relógio do aeroporto de origem',
  partida_real_local DATETIME COMMENT 'partida real no relógio do aeroporto de origem',
  situacao VARCHAR(10), cancelado TINYINT,
  atraso_min INT, atraso_chegada_min INT,
  faixa VARCHAR(10),
  gera_alimentacao TINYINT, gera_hospedagem TINYINT, gera_realocacao TINYINT,
  tem_voo_proprio_depois TINYINT,
  mes TINYINT, dia_semana TINYINT,
  hora_prevista TINYINT COMMENT 'hora LOCAL da origem (0-23)',
  ordem_no_dia SMALLINT, voos_no_dia_origem SMALLINT,
  pax_pagos INT, pax_gratis INT, assentos INT, pax_total INT,
  pax_estimado TINYINT COMMENT '1 = média da rota no mês, 0 = microdados',
  confianca VARCHAR(10), correcao_dias TINYINT,
  INDEX ix_chave (empresa, voo, data_ref),
  INDEX ix_rota (empresa, origem, destino, mes),
  INDEX ix_faixa (faixa),
  FOREIGN KEY (empresa) REFERENCES dim_empresa(empresa),
  FOREIGN KEY (origem) REFERENCES dim_aeroporto(icao),
  FOREIGN KEY (destino) REFERENCES dim_aeroporto(icao),
  FOREIGN KEY (data_ref) REFERENCES dim_calendario(data)
);
-- VOOS SUSPEITOS: os que ficaram fora da análise, com o motivo (vra_2025_suspeitos.csv)
CREATE TABLE voo_suspeito (
  id INT AUTO_INCREMENT PRIMARY KEY,
  empresa VARCHAR(3), voo VARCHAR(8), origem VARCHAR(4), destino VARCHAR(4),
  partida_prevista DATETIME, partida_real DATETIME, chegada_prevista DATETIME, chegada_real DATETIME,
  situacao VARCHAR(10), atraso_min INT, motivo_suspeito VARCHAR(120)
);
-- GRUPOS DE PASSAGEIROS dentro do voo (embarque -> desembarque), da COMBINADA
CREATE TABLE grupo_passageiros (
  id INT AUTO_INCREMENT PRIMARY KEY,
  empresa VARCHAR(3), voo VARCHAR(8), data_ref DATE, origem VARCHAR(4), destino VARCHAR(4),
  nr_etapa TINYINT, nr_escala_destino TINYINT, tipo_grupo VARCHAR(30),
  pax_pagos INT, pax_gratis INT,
  INDEX ix_chave (empresa, voo, data_ref)
);
-- MÉDIA DE PASSAGEIROS por empresa + rota + mês (estimativa para voos cancelados)
CREATE TABLE pax_medio_rota_mes (
  empresa VARCHAR(3), origem VARCHAR(4), destino VARCHAR(4), mes TINYINT,
  pax_pagos INT, pax_gratis INT, decolagens INT, assentos INT,
  pax_medio_por_voo DECIMAL(8,1), ocupacao DECIMAL(5,3),
  PRIMARY KEY (empresa, origem, destino, mes)
);
-- TARIFA MÉDIA por rota + mês (custo de realocar em outra companhia)
CREATE TABLE tarifa_rota_mes (
  origem VARCHAR(4), destino VARCHAR(4), mes TINYINT,
  assentos_vendidos INT, tarifa_media DECIMAL(10,2),
  PRIMARY KEY (origem, destino, mes)
);
-- PREMISSAS DE CUSTO (valores piso e teto por passageiro, lista PREMISSAS acima)
CREATE TABLE premissa_custo (
  segmento VARCHAR(20), item VARCHAR(30), valor_piso DECIMAL(10,2), valor_teto DECIMAL(10,2),
  unidade VARCHAR(40), observacao VARCHAR(120),
  PRIMARY KEY (segmento, item)
);
-- RECLAMAÇÕES do Consumidor.gov (1 linha = 1 reclamação)
CREATE TABLE reclamacao (
  id INT AUTO_INCREMENT PRIMARY KEY,
  empresa VARCHAR(3), ano SMALLINT, mes TINYINT, data_abertura DATE,
  uf_consumidor VARCHAR(2), cidade_consumidor VARCHAR(80), problema VARCHAR(200),
  situacao VARCHAR(40), avaliacao VARCHAR(40), nota TINYINT,
  INDEX ix_emp_mes (empresa, ano, mes)
);
"""

# ==============================================================================
# VIEWS (consultas salvas no banco; o dashboard lê delas como se fossem tabelas)
# ==============================================================================
#
#   vw_reclamacao_empresa_mes : conta reclamações por empresa + ano + mês + problema
#
#   vw_evento_completo        : fato_voo + nomes (empresa, aeroportos e cidades, calendário)
#                               + tarifa da rota + premissas  ->  passageiros
#                               afetados e custo piso/teto por segmento, voo a voo
#
#        fato_voo ──JOIN── dim_empresa     (empresa)
#                 ──JOIN── dim_aeroporto   (origem)  e  (destino)
#                 ──JOIN── dim_calendario  (data_ref = data)
#                 ──LEFT JOIN── tarifa_rota_mes (origem + destino + mes)
#                               LEFT = mantém o voo mesmo sem tarifa (custo vira 0)
#                 ──CROSS JOIN── premissa_custo (1 linha de cada item, grudada em todo voo)
#
#        Fórmulas (para cada voo):
#          pax_<segmento>    = gera_<segmento> (0/1) × pax_total
#          alimentação       = pax × refeição
#          hospedagem        = pax × (hotel + transporte)
#          realocação teto   = pax × parcela que realoca × tarifa média
#          realocação piso   = igual, mas ZERO se havia voo próprio mais tarde no dia
#
#   vw_resumo_empresa         : soma a vw_evento_completo por empresa
#                               (voos, eventos por faixa, passageiros, custo total piso/teto)
VIEWS = """
-- Reclamações por empresa, ano, mês e problema
CREATE VIEW vw_reclamacao_empresa_mes AS
SELECT empresa, ano, mes, problema, COUNT(*) AS reclamacoes
FROM reclamacao GROUP BY empresa, ano, mes, problema;

-- Cada voo com nomes, tarifa, passageiros afetados e custo estimado por segmento
CREATE VIEW vw_evento_completo AS
SELECT
  f.id_voo, f.empresa, e.nome AS empresa_nome, f.voo, f.data_ref,
  c.nome_dia_semana, c.feriado, c.alta_temporada,
  f.origem, ao.nome AS origem_nome, ao.cidade AS origem_cidade, ao.uf AS origem_uf, ao.regiao AS origem_regiao,
  f.destino, ad.nome AS destino_nome, ad.cidade AS destino_cidade, ad.uf AS destino_uf,
  f.rota, f.mes, f.hora_prevista, f.ordem_no_dia, f.voos_no_dia_origem,
  f.partida_prevista, f.partida_real, f.fuso_origem, f.partida_prevista_local, f.partida_real_local,
  f.situacao, f.cancelado, f.atraso_min, f.faixa,
  f.gera_alimentacao, f.gera_hospedagem, f.gera_realocacao, f.tem_voo_proprio_depois,
  f.pax_total, f.pax_estimado, f.confianca,
  t.tarifa_media,
  f.gera_alimentacao * f.pax_total AS pax_alimentacao,
  f.gera_hospedagem  * f.pax_total AS pax_hospedagem,
  f.gera_realocacao  * f.pax_total AS pax_realocacao,
  f.gera_alimentacao * f.pax_total * pa.valor_piso AS custo_alimentacao_piso,
  f.gera_alimentacao * f.pax_total * pa.valor_teto AS custo_alimentacao_teto,
  f.gera_hospedagem  * f.pax_total * (ph.valor_piso + pt.valor_piso) AS custo_hospedagem_piso,
  f.gera_hospedagem  * f.pax_total * (ph.valor_teto + pt.valor_teto) AS custo_hospedagem_teto,
  -- piso: se havia voo próprio mais tarde no mesmo dia, realoca no próprio (custo 0)
  f.gera_realocacao * f.pax_total * pr.valor_piso * COALESCE(t.tarifa_media, 0) * (1 - f.tem_voo_proprio_depois) AS custo_realocacao_piso,
  f.gera_realocacao * f.pax_total * pr.valor_teto * COALESCE(t.tarifa_media, 0) AS custo_realocacao_teto
FROM fato_voo f
JOIN dim_empresa e     ON e.empresa = f.empresa
JOIN dim_aeroporto ao  ON ao.icao = f.origem
JOIN dim_aeroporto ad  ON ad.icao = f.destino
JOIN dim_calendario c  ON c.data = f.data_ref
LEFT JOIN tarifa_rota_mes t ON t.origem = f.origem AND t.destino = f.destino AND t.mes = f.mes
CROSS JOIN (SELECT * FROM premissa_custo WHERE item = 'refeicao') pa
CROSS JOIN (SELECT * FROM premissa_custo WHERE item = 'hotel') ph
CROSS JOIN (SELECT * FROM premissa_custo WHERE item = 'transporte_ida_volta') pt
CROSS JOIN (SELECT * FROM premissa_custo WHERE item = 'parcela_que_realoca') pr;

-- Totais por empresa (o "placar" final)
CREATE VIEW vw_resumo_empresa AS
SELECT empresa, empresa_nome,
  COUNT(*) AS voos,
  SUM(faixa = '2h_a_4h') AS atrasos_2h_4h, SUM(faixa = 'acima_4h') AS atrasos_acima_4h, SUM(cancelado) AS cancelamentos,
  SUM(pax_alimentacao) AS pax_alimentacao, SUM(pax_hospedagem) AS pax_hospedagem, SUM(pax_realocacao) AS pax_realocacao,
  ROUND(SUM(custo_alimentacao_piso + custo_hospedagem_piso + custo_realocacao_piso)) AS custo_total_piso,
  ROUND(SUM(custo_alimentacao_teto + custo_hospedagem_teto + custo_realocacao_teto)) AS custo_total_teto
FROM vw_evento_completo GROUP BY empresa, empresa_nome;
"""


# ==============================================================================
# FUNÇÕES DE AJUDA
# ==============================================================================

def ler(nome):
    """Lê um CSV de dados/tratados como TEXTO (dtype=str).

    Tudo entra como texto e cada tabela converte só o que precisa; o próprio
    MySQL também converte "123" em número ao inserir numa coluna INT.
    Se o arquivo não existir, para o script com uma mensagem clara.
    """
    caminho = TRATADOS / nome
    if not caminho.exists():
        raise SystemExit(f"Não achei {caminho}. Rode antes o limpar_dados.py.")
    return pd.read_csv(caminho, sep=";", dtype=str, encoding="utf-8-sig", keep_default_na=False)


def inserir(cur, conn, tabela, df):
    """Envia as linhas de uma tabela do pandas para uma tabela do MySQL.

      1. troca tudo que significa "vazio" ("" / "nan" / "NaT" / "null" / "<NA>")
         por None, que o MySQL grava como NULL
      2. monta o comando:  INSERT INTO tabela (col1, col2...) VALUES (%s, %s...)
         (os %s são preenchidos com os valores de cada linha)
      3. envia em lotes de LOTE linhas (5.000), mostrando o progresso na tela
      4. commit = confirma a gravação
    Os nomes das colunas do pandas têm que ser iguais aos nomes no MySQL.
    """
    df = df.astype(object).where(df.notna(), None).replace({"": None, "nan": None, "NaT": None, "null": None, "<NA>": None})
    cols = ", ".join(df.columns)
    marcas = ", ".join(["%s"] * len(df.columns))
    sql = f"INSERT INTO {tabela} ({cols}) VALUES ({marcas})"
    linhas = [tuple(r) for r in df.itertuples(index=False, name=None)]
    for i in range(0, len(linhas), LOTE):
        cur.executemany(sql, linhas[i:i + LOTE])
        print(f"\r  {tabela}: {min(i + LOTE, len(linhas)):,} / {len(linhas):,}".replace(",", "."), end="")
    conn.commit()
    print()


def inteiro(serie):
    """Texto -> número inteiro arredondado. Valor ilegível vira vazio.
    ("Int64" com I maiúsculo é o inteiro do pandas que aceita vazio.)
    Ex.: "125.0" -> 125 | "" -> vazio"""
    return pd.to_numeric(serie, errors="coerce").round().astype("Int64")


def executar_varios(cur, bloco_sql):
    """Executa um texto com vários comandos SQL separados por ";", um de cada vez
    (o conector do MySQL só aceita um comando por chamada)."""
    for comando in bloco_sql.split(";"):
        if comando.strip():
            cur.execute(comando)


# ==============================================================================
# ETAPA A  -  Conexão e banco vazio
# ==============================================================================

def conectar():
    """Abre a conexão com o MySQL (dados em MYSQL) e devolve conexão + cursor.
    O cursor é quem "digita" os comandos SQL."""
    conn = mysql.connector.connect(**MYSQL)
    cur = conn.cursor()
    return conn, cur


def recriar_banco(cur):
    """Apaga o banco antigo (se existir), cria um novo e as tabelas vazias.

    utf8mb4 = aceita qualquer acento/caractere
    utf8mb4_unicode_ci = comparação de texto sem diferenciar maiúscula/minúscula
    """
    print(f"Conectado ao MySQL. Recriando o banco {BANCO}...")
    cur.execute(f"DROP DATABASE IF EXISTS {BANCO}")
    cur.execute(f"CREATE DATABASE {BANCO} CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci")
    cur.execute(f"USE {BANCO}")
    executar_varios(cur, TABELAS)
    liberar_leitura_dashboard(cur)


def liberar_leitura_dashboard(cur):
    """Dá ao usuário só-leitura do dashboard permissão de LER este banco.

    O 2025 (anac_projeto) já tinha essa permissão (criar_usuario_leitura.js).
    Os bancos dos outros anos (anac_projeto_2024...) precisam dela para o
    dashboard enxergá-los. A permissão fica guardada mesmo quando o banco é
    apagado e recriado. Se o usuário não existir, só avisa.
    """
    for host in ("localhost", "127.0.0.1"):
        try:
            cur.execute(f"GRANT SELECT, SHOW VIEW ON `{BANCO}`.* TO %s@%s", (USUARIO_DASHBOARD, host))
        except mysql.connector.Error as erro:
            print(f"  (aviso: não liberei {BANCO} para {USUARIO_DASHBOARD}@{host}: {erro.msg})")


# ==============================================================================
# ETAPA B  -  Dimensões (as "pontas" da estrela)
# ==============================================================================
# As dimensões são carregadas ANTES do fato porque o fato_voo tem chaves
# estrangeiras apontando para elas: o MySQL recusaria um voo de um aeroporto
# que ainda não existe na dim_aeroporto.

def carregar_dim_empresa(cur, conn):
    """3 linhas fixas: código ICAO, nome oficial e o nome usado no Consumidor.gov."""
    inserir(cur, conn, "dim_empresa", pd.DataFrame([
        ("AZU", "Azul Linhas Aéreas", "Azul Linhas Aéreas"),
        ("GLO", "Gol Linhas Aéreas", "Gol Linhas Aéreas"),
        ("TAM", "Latam Airlines Brasil", "Latam Airlines (Tam)")], columns=["empresa", "nome", "nome_consumidor_gov"]))


def baixar_cadastro_aerodromos():
    """Garante que o cadastro de aeródromos públicos da ANAC está no computador.

    Se o arquivo já existe em dados/brutos/aerodromos, não faz nada (igual ao
    baixar_bases_anac.py: arquivo existente não é baixado de novo; para
    atualizar, apague o arquivo). Se não existe, baixa do portal de dados
    abertos da ANAC. Devolve True se o arquivo está disponível.
    Se o download falhar (sem internet, site fora do ar), avisa e devolve
    False: o banco é criado do mesmo jeito, só com a coluna cidade vazia.
    """
    if ARQUIVO_AERODROMOS.exists():
        return True
    print("  baixando o cadastro de aeródromos públicos da ANAC...")
    try:
        pedido = urllib.request.Request(URL_AERODROMOS, headers={
            "User-Agent": "Mozilla/5.0 (projeto academico - download de dados abertos ANAC)"})
        with urllib.request.urlopen(pedido, timeout=60) as resposta:
            conteudo = resposta.read()
    except Exception as erro:
        print(f"  aviso: não consegui baixar o cadastro ({erro}); a coluna cidade fica vazia")
        return False
    ARQUIVO_AERODROMOS.parent.mkdir(parents=True, exist_ok=True)
    ARQUIVO_AERODROMOS.write_bytes(conteudo)
    return True


def ler_cidades_aerodromos():
    """Lê o cadastro de aeródromos e devolve uma tabelinha  icao -> cidade.

    Formato do arquivo da ANAC (igual ao VRA):
      - 1ª linha é "Atualizado em: ..." (skiprows=1); o cabeçalho vem na 2ª
      - separador ";" e codificação latin1
    Colunas usadas:
        Código OACI        -> icao     (mesmo código do VRA, ex.: SBGR)
        Município Servido  -> cidade   (a cidade que o aeroporto atende)
    Por que "Município Servido" e não "Município": alguns aeroportos ficam
    num município vizinho. Ex.: SBSG fica em São Gonçalo do Amarante mas
    atende Natal; SBJP fica em Bayeux mas atende João Pessoa.
    Devolve None se o arquivo não estiver disponível.
    """
    if not baixar_cadastro_aerodromos():
        return None
    cad = pd.read_csv(ARQUIVO_AERODROMOS, sep=";", skiprows=1, dtype=str, encoding="latin1",
                      keep_default_na=False)
    cid = cad[["Código OACI", "Município Servido"]].copy()
    cid.columns = ["icao", "cidade"]
    cid["icao"] = cid.icao.str.strip()
    cid["cidade"] = cid.cidade.str.strip()
    return cid.drop_duplicates("icao")       # garante 1 cidade por aeroporto


def carregar_dim_aeroporto(cur, conn, vra, est):
    """Lista de aeroportos com nome, UF, região e cidade.

    De onde vem: os Dados Estatísticos têm, para cada linha, os dados do
    aeroporto de ORIGEM e do de DESTINO. (Atenção: a coluna "NOME" dos
    Estatísticos traz, na prática, o município onde fica o aeroporto, em
    maiúsculas, ex.: SBGR = GUARULHOS.) O script:
      1. pega as 4 colunas da origem  (sigla, nome, UF, região)
      2. pega as 4 colunas do destino (sigla, nome, UF, região)
      3. dá o mesmo nome às colunas, empilha e tira repetidos (1 linha por ICAO)
      4. se algum aeroporto do VRA não estiver na lista, inclui só com o código
         (sem isso a chave estrangeira do fato_voo daria erro)
      5. acrescenta a coluna cidade, procurando cada ICAO no cadastro de
         aeródromos da ANAC (LEFT JOIN: aeroporto que não está no cadastro
         continua na lista, com cidade vazia)

         aero  icao ──LEFT JOIN── cadastro ANAC  Código OACI
                                  └─> Município Servido = cidade
    """
    a1 = est[["AEROPORTO_DE_ORIGEM_SIGLA", "AEROPORTO_DE_ORIGEM_NOME", "AEROPORTO_DE_ORIGEM_UF", "AEROPORTO_DE_ORIGEM_REGIAO"]]
    a2 = est[["AEROPORTO_DE_DESTINO_SIGLA", "AEROPORTO_DE_DESTINO_NOME", "AEROPORTO_DE_DESTINO_UF", "AEROPORTO_DE_DESTINO_REGIAO"]]
    a1.columns = a2.columns = ["icao", "nome", "uf", "regiao"]
    aero = pd.concat([a1, a2]).drop_duplicates("icao")
    faltam = set(vra.origem) | set(vra.destino)      # todos os aeroportos do VRA
    faltam -= set(aero.icao)                         # menos os que já temos
    if faltam:
        aero = pd.concat([aero, pd.DataFrame({"icao": sorted(faltam)})])
    cidades = ler_cidades_aerodromos()
    if cidades is None:
        aero = aero.assign(cidade=None)
    else:
        aero = aero.merge(cidades, on="icao", how="left")
        sem = aero.cidade.isna().sum()
        print(f"  cidade encontrada no cadastro ANAC: {len(aero) - sem} de {len(aero)} aeroportos")
    inserir(cur, conn, "dim_aeroporto", aero)


def carregar_dim_calendario(cur, conn, vra):
    """1 linha para cada dia entre a menor e a maior data_ref do VRA.
    (cobre também 01/01/2026: há voo de 31/12 previsto para depois da meia-noite)

    Colunas: data, ano, mes, dia, dia_semana (0 = segunda), nome_dia_semana,
             feriado (nome, ou vazio), alta_temporada (1 em jan, jul e dez)
    """
    ini, fim = date.fromisoformat(vra.data_ref.min()), date.fromisoformat(vra.data_ref.max())
    dias = [ini + timedelta(d) for d in range((fim - ini).days + 1)]
    nomes = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]
    inserir(cur, conn, "dim_calendario", pd.DataFrame({
        "data": dias, "ano": [d.year for d in dias], "mes": [d.month for d in dias], "dia": [d.day for d in dias],
        "dia_semana": [d.weekday() for d in dias], "nome_dia_semana": [nomes[d.weekday()] for d in dias],
        "feriado": [FERIADOS.get(d) for d in dias],
        "alta_temporada": [int(d.month in (1, 7, 12)) for d in dias]}))


def carregar_dimensoes(cur, conn, vra, est):
    """Carrega as 3 dimensões, nesta ordem."""
    print("\nDimensões")
    carregar_dim_empresa(cur, conn)
    carregar_dim_aeroporto(cur, conn, vra, est)
    carregar_dim_calendario(cur, conn, vra)


# ==============================================================================
# ETAPA C  -  Fato (o centro da estrela)
# ==============================================================================
#
#   vra_2025_limpo ──LEFT JOIN── pax_trecho_2025      (empresa+voo+data_ref+origem+destino)
#                  ──LEFT JOIN── pax_medio_rota_mes   (empresa+origem+destino+mes)
#
#   Voo REALIZADO e achou passageiros nos microdados -> pax REAL     (pax_estimado = 0)
#   Senão (cancelado, ou não achou)                  -> MÉDIA da rota (pax_estimado = 1)
# ------------------------------------------------------------------------------

def montar_fato(vra):
    """Junta passageiros ao VRA: reais (microdados) ou estimados (média da rota).

      1. lê pax_trecho_2025 e converte pagos/grátis/assentos em inteiros
      2. LEFT JOIN com o VRA pela chave de 5 colunas
         (LEFT = nenhum voo some, mesmo sem passageiros encontrados)
      3. LEFT JOIN com a média da rota no mês (só a coluna pax_medio_por_voo)
      4. real = achou passageiros E não é cancelado
      5. pax_total = pagos + grátis (reais)
         para os NÃO reais: pax_total = média da rota arredondada, e
         pagos/grátis/assentos ficam vazios (não são dados medidos)
      6. avisa se algum voo ficou sem passageiros (rota sem média no mês)
    """
    pax = ler(f"pax_trecho_{ANO}.csv")
    for c in ["pax_pagos", "pax_gratis", "assentos"]:
        pax[c] = inteiro(pax[c])
    f = vra.merge(pax, on=["empresa", "voo", "data_ref", "origem", "destino"], how="left")
    media = ler(f"pax_medio_rota_mes{SUFIXO}.csv")[["empresa", "origem", "destino", "mes", "pax_medio_por_voo"]]
    f = f.merge(media, on=["empresa", "origem", "destino", "mes"], how="left")
    # "cancelado" aqui é texto ("0"/"1") porque ler() lê tudo como texto
    real = f.pax_pagos.notna() & (f.cancelado == "0")
    f["pax_estimado"] = (~real).astype(int)
    f["pax_total"] = (f.pax_pagos.fillna(0) + f.pax_gratis.fillna(0)).astype("Int64")
    est = pd.to_numeric(f.pax_medio_por_voo, errors="coerce").round().astype("Int64")
    f.loc[~real, "pax_total"] = est[~real]
    f.loc[~real, ["pax_pagos", "pax_gratis", "assentos"]] = None
    print(f"  passageiros reais: {real.sum():,} voos | estimados: {(~real).sum():,} voos".replace(",", "."))
    sem = f.pax_total.isna().sum()
    if sem:
        print(f"  aviso: {sem} voos sem passageiros (rota sem média no mês); ficam com pax_total vazio")
    return f.drop(columns=["pax_medio_por_voo"])


def carregar_fato(cur, conn, vra):
    """Monta o fato, escolhe as 34 colunas que existem na tabela fato_voo
    (as outras colunas do CSV, como ano_mes e data, ficam de fora), arredonda
    os atrasos para minutos inteiros e insere no MySQL."""
    print("\nFato (cada voo = um evento)")
    f = montar_fato(vra)
    cols = ["empresa", "voo", "data_ref", "origem", "destino", "rota", "partida_prevista", "partida_real",
            "chegada_prevista", "chegada_real", "fuso_origem", "partida_prevista_local",
            "partida_real_local", "situacao", "cancelado", "atraso_min", "atraso_chegada_min", "faixa",
            "gera_alimentacao", "gera_hospedagem", "gera_realocacao", "tem_voo_proprio_depois", "mes", "dia_semana",
            "hora_prevista", "ordem_no_dia", "voos_no_dia_origem", "pax_pagos", "pax_gratis", "assentos", "pax_total",
            "pax_estimado", "confianca", "correcao_dias"]
    f = f[cols].copy()
    for c in ["atraso_min", "atraso_chegada_min"]:
        f[c] = inteiro(f[c])
    inserir(cur, conn, "fato_voo", f)


# ==============================================================================
# ETAPA D  -  Tabelas de apoio (cada CSV vai quase direto para uma tabela)
# ==============================================================================
#
#   vra_2025_suspeitos.csv     -> voo_suspeito       (só 11 colunas, atraso inteiro)
#   pax_grupos_2025.csv        -> grupo_passageiros
#   pax_medio_rota_mes.csv     -> pax_medio_rota_mes
#   tarifa_media_rota_mes.csv  -> tarifa_rota_mes
#   lista PREMISSAS            -> premissa_custo
#   reclamacoes_2025.csv       -> reclamacao
# ------------------------------------------------------------------------------

def carregar_outras_tabelas(cur, conn):
    print("\nOutras tabelas")
    s = ler(f"vra_{ANO}_suspeitos.csv")
    s["atraso_min"] = inteiro(s["atraso_min"])
    inserir(cur, conn, "voo_suspeito", s[["empresa", "voo", "origem", "destino", "partida_prevista", "partida_real",
                                          "chegada_prevista", "chegada_real", "situacao", "atraso_min", "motivo_suspeito"]])
    inserir(cur, conn, "grupo_passageiros", ler(f"pax_grupos_{ANO}.csv"))
    inserir(cur, conn, "pax_medio_rota_mes", ler(f"pax_medio_rota_mes{SUFIXO}.csv"))
    inserir(cur, conn, "tarifa_rota_mes", ler(f"tarifa_media_rota_mes{SUFIXO}.csv"))
    inserir(cur, conn, "premissa_custo", pd.DataFrame(PREMISSAS, columns=["segmento", "item", "valor_piso", "valor_teto", "unidade", "observacao"]))
    inserir(cur, conn, "reclamacao", ler(f"reclamacoes_{ANO}.csv"))


# ==============================================================================
# ETAPA E  -  Views e resumo final
# ==============================================================================

def criar_views(cur, conn):
    """Cria as 3 views (ver explicação junto do texto VIEWS, lá em cima)."""
    print("\nViews")
    executar_varios(cur, VIEWS)
    conn.commit()


def mostrar_resumo(cur):
    """Consulta a vw_resumo_empresa e imprime na tela como tabela
    (serve de conferência rápida de que tudo deu certo)."""
    print("\nResumo por empresa (vw_resumo_empresa):")
    cur.execute("SELECT * FROM vw_resumo_empresa")
    nomes_cols = [d[0] for d in cur.description]
    print(pd.DataFrame(cur.fetchall(), columns=nomes_cols).to_string(index=False))


# ==============================================================================
# ORDEM DE EXECUÇÃO
# ==============================================================================

def main():
    conn, cur = conectar()                       # A. conexão
    recriar_banco(cur)                           #    banco + tabelas vazias

    vra = ler(f"vra_{ANO}_limpo.csv")            # CSVs usados em mais de uma etapa
    est = ler(f"estatisticos_{ANO}_domestico_regular.csv")

    carregar_dimensoes(cur, conn, vra, est)      # B. dimensões
    carregar_fato(cur, conn, vra)                # C. fato
    carregar_outras_tabelas(cur, conn)           # D. tabelas de apoio
    criar_views(cur, conn)                       # E. views
    mostrar_resumo(cur)                          #    conferência

    cur.close()
    conn.close()
    print(f"\nPronto! Banco {BANCO} criado.")


# Roda o main() só quando o script é chamado direto (python carregar_mysql.py)
if __name__ == "__main__":
    main()
