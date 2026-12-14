"""
================================================================================
 limpar_dados.py  -  PASSO 1 do projeto final (ANAC; ano 2025 ou o informado)
================================================================================

O QUE ESTE SCRIPT FAZ
    Lê os arquivos BRUTOS baixados pelo baixar_bases_anac.py, filtra, corrige e
    resume cada base, e grava arquivos LIMPOS em  dados/tratados/ .
    Esses arquivos limpos são a entrada do passo 2 (carregar_mysql.py).
    Os arquivos brutos NUNCA são alterados.

COMO RODAR (no PowerShell, dentro de F:\\dados)
    .venv\\Scripts\\activate
    python limpar_dados.py

    Precisa do pandas (python -m pip install pandas).
    Tempo esperado: alguns minutos (os microdados são grandes).

MAPA DO SCRIPT (quem chama quem)

    executar_tudo()
     |
     |-- [1/6] limpar_vra() ................. vra_2025_limpo.csv + vra_2025_suspeitos.csv
     |        |-- ler_arquivos_vra()             junta os 12 meses
     |        |-- filtrar_recorte_vra()          Azul/Gol/Latam, doméstico, regular
     |        |-- converter_colunas_vra()        texto -> data/hora, calcula atraso
     |        |-- remover_duplicatas_vra()       mesmo trecho registrado 2 vezes
     |        |-- corrigir_datas_erradas()       erro de dias inteiros -> CORRIGIDO
     |        |-- separar_suspeitos()            erros sem conserto -> SUSPEITO
     |        |-- adicionar_fuso_local()         horário de Brasília -> hora LOCAL da origem
     |        |       |-- ler_uf_aeroportos()        UF de cada aeroporto (Dados Estatísticos)
     |        |-- classificar_resolucao_400()    faixa de atraso e gatilhos de custo
     |        |-- criar_colunas_de_apoio()       mês, hora, rota, ordem no dia...
     |
     |-- [2/6] limpar_basica(vra) ........... pax_trecho_2025.csv
     |        |-- ler_microdados("basica")
     |        |-- conferir_casamento_vra_basica()
     |
     |-- [3/6] limpar_combinada() ........... pax_grupos_2025.csv
     |        |-- ler_microdados("combinada")
     |
     |-- [4/6] limpar_estatisticos() ........ pax_medio_rota_mes.csv
     |-- [5/6] limpar_tarifas() ............. tarifa_media_rota_mes.csv
     |        |-- ler_arquivos_tarifas()
     |-- [6/6] limpar_reclamacoes() ......... reclamacoes_2025.csv
     |
     |-- salvar_relatorio() ................. relatorio_limpeza.csv

    Funções de ajuda usadas em vários lugares: anotar(), salvar(), normalizar_voo()

ARQUIVOS GERADOS EM dados/tratados/
    vra_2025_limpo.csv           um voo (trecho) por linha, com atraso, faixa e marcações
    vra_2025_suspeitos.csv       voos deixados de fora por erro de data/horário
    pax_trecho_2025.csv          passageiros reais por trecho (microdados BASICA)
    pax_grupos_2025.csv          passageiros por grupo dentro do voo (microdados COMBINADA)
    pax_medio_rota_mes.csv       média de passageiros por voo (para voos cancelados)
    tarifa_media_rota_mes.csv    tarifa média por rota e mês (custo de realocação)
    reclamacoes_2025.csv         reclamações ligadas a atraso/cancelamento/assistência
    relatorio_limpeza.csv        quantas linhas sobraram em cada filtro (para o slide)
"""

# ------------------------------------------------------------------------------
# BIBLIOTECAS
#   glob     -> lista arquivos de uma pasta usando curingas (ex.: "*.csv")
#   io       -> permite abrir um arquivo que está na memória (usado nas tarifas)
#   zipfile  -> abre arquivos .zip
#   Path     -> monta caminhos de pasta de um jeito que funciona no Windows
#   pandas   -> a biblioteca de tabelas (DataFrame) usada em todo o script
# ------------------------------------------------------------------------------
import glob
import io
import os
import sys
import zipfile
from pathlib import Path

import pandas as pd


# ==============================================================================
# PARÂMETROS  (mude aqui se quiser outro recorte; o resto do script se adapta)
# ==============================================================================

# --- Ano analisado ---------------------------------------------------------------
# Padrão 2025. Outro ano:  python limpar_dados.py 2024   (ou variável ANAC_ANO).
# Os arquivos de cada ano têm o ano no nome (vra_2024_limpo.csv, ...), então
# rodar 2024 NÃO apaga nada de 2025. SUFIXO só existe nos 3 arquivos que, em 2025,
# não tinham o ano no nome (pax_medio_rota_mes, tarifa_media_rota_mes,
# relatorio_limpeza): em 2025 continuam iguais; nos outros anos ganham "_2024".
ANO_PADRAO = 2025
if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1].isdigit():
    ANO = int(sys.argv[1])
else:
    ANO = int(os.environ.get("ANAC_ANO") or ANO_PADRAO)
SUFIXO = "" if ANO == ANO_PADRAO else f"_{ANO}"

# --- Recorte do VRA ------------------------------------------------------------
EMPRESAS = ["AZU", "GLO", "TAM"]          # código ICAO: Azul, Gol, Latam
TIPOS_LINHA = ["N", "C"]                  # N = nacional, C = regional (ambos domésticos)
DI_REGULAR = ["0"]                        # Código DI 0 = voo regular (com HOTRAN)

# --- Gatilhos da Resolução ANAC 400 (em minutos de atraso na partida) ----------
LIMITE_ALIMENTACAO_MIN = 120              # atraso > 2h  -> alimentação
LIMITE_HOSPEDAGEM_MIN = 240               # atraso > 4h  -> hospedagem/realocação

# --- Limites para considerar um horário "impossível" (erro de registro) --------
# Atraso maior que 20h, ou partida mais de 1h ANTES do previsto, é tratado como
# erro de registro de data (ex.: voo marcado no dia errado).
ATRASO_MAX_VALIDO_MIN = 20 * 60
ADIANTAMENTO_MAX_MIN = 60

# --- Regra de correção de data --------------------------------------------------
# Se o atraso estiver errado por um número inteiro de dias (ex.: a partida real
# foi registrada 1 dia antes), o que sobra depois de tirar os dias for pequeno
# e a duração do voo bater com a prevista, os horários reais são deslocados.
CORRECAO_RESTO_MAX_MIN = 60     # depois de tirar os dias, o "atraso" tem que ficar entre -60 e +60 min
CORRECAO_DURACAO_MAX_MIN = 60   # duração real x prevista não pode diferir mais que isso

# --- Premissa de pernoite -------------------------------------------------------
# Um evento > 4h ou cancelamento "gera hospedagem" se o horário de referência
# (partida real, ou prevista se cancelado) cair entre 21h e 6h.
PERNOITE_HORA_INICIO = 21
PERNOITE_HORA_FIM = 6
# A hora usada no pernoite é a hora LOCAL do aeroporto de origem (ver abaixo).

# --- Fusos horários ---------------------------------------------------------------
# A ANAC grava TODOS os horários do VRA em HORÁRIO DE BRASÍLIA (metadados do VRA:
# "Data e horário da partida prevista ..., em horário de Brasília"), mesmo para
# voos que saem de Manaus ou Rio Branco. Em 2025 não houve horário de verão.
#
#   Fernando de Noronha  UTC-2   +1h em relação a Brasília
#   Brasília (maioria)   UTC-3    0
#   AM, MT, MS, RO, RR   UTC-4   -1h
#   AC + oeste do AM     UTC-5   -2h
#
# O que isso muda:
#   - atraso (real - previsto) e duração do voo: NADA (os dois lados estão no
#     mesmo relógio, então a diferença é a mesma)
#   - hora do dia (picos, pernoite 21h-6h, "voo mais tarde no mesmo dia"):
#     precisa da hora LOCAL -> hora_local = hora de Brasília + diferença do fuso
#
# Diferença em HORAS em relação a Brasília, por UF (UF que não está aqui = 0).
FUSO_POR_UF = {"AM": -1, "MT": -1, "MS": -1, "RO": -1, "RR": -1, "AC": -2}
# Aeroportos que fogem da regra da UF (código ICAO -> diferença em horas)
FUSO_EXCECOES = {
    "SBFN": +1,   # Fernando de Noronha (PE, mas UTC-2)
    "SBTT": -2,   # Tabatinga (AM, mas usa o fuso do Acre, Lei 12.876/2013)
    "SWEI": -2,   # Eirunepé  (AM, mas usa o fuso do Acre, Lei 12.876/2013)
    "SBUY": -1,   # Urucu, Coari (AM); não aparece nos Dados Estatísticos (sem UF)
}

# --- Consumidor.gov ---------------------------------------------------------------
# O Consumidor.gov usa o nome comercial; este "de-para" troca pelo código ICAO
# para conseguir juntar com o VRA.
NOMES_RECLAMACAO = {
    "Azul Linhas Aéreas": "AZU",
    "Gol Linhas Aéreas": "GLO",
    "Latam Airlines (Tam)": "TAM",
}
# Só estes problemas interessam (atraso, cancelamento e falta de assistência)
PROBLEMAS_RECLAMACAO = [
    "Atraso de voo",
    "Cancelamento de voo",
    "Falta de acesso a comunicação, alimentação, acomodação e/ou traslado em caso de atraso, cancelamento ou interrupção de voo",
    "Falta de informação sobre atraso, cancelamento ou interrupção de voo",
]

# --- Pastas -----------------------------------------------------------------------
# __file__ é o próprio script; .parent é a pasta onde ele está (F:\dados).
#   F:\dados\dados\brutos    -> arquivos originais da ANAC
#   F:\dados\dados\tratados  -> arquivos que este script gera
PASTA = Path(__file__).resolve().parent / "dados"
BRUTOS = PASTA / "brutos"
TRATADOS = PASTA / "tratados"
TRATADOS.mkdir(parents=True, exist_ok=True)   # cria a pasta se ainda não existir

# Lista que vai acumulando "etapa -> nº de linhas" ao longo do script.
# No final vira o arquivo relatorio_limpeza.csv (o funil para o slide).
relatorio = []


# ==============================================================================
# FUNÇÕES DE AJUDA  (pequenas, usadas por várias etapas)
# ==============================================================================

def anotar(etapa, linhas):
    """Guarda no relatório quantas linhas sobraram numa etapa e mostra na tela.

    Exemplo na tela:   Só Azul, Gol e Latam: 780.123
    (o replace troca a vírgula do milhar por ponto, no formato brasileiro)
    """
    relatorio.append({"etapa": etapa, "linhas": int(linhas)})
    print(f"  {etapa}: " + f"{int(linhas):,}".replace(",", "."))


def salvar(df, nome):
    """Grava uma tabela em dados/tratados/<nome>.

    Padrão de todos os arquivos tratados:
      - separador ";"  (o Excel em português abre direto)
      - sem a coluna de índice do pandas
      - codificação utf-8-sig (acentos aparecem certos no Excel)
    """
    caminho = TRATADOS / nome
    df.to_csv(caminho, sep=";", index=False, encoding="utf-8-sig")
    print(f"  -> salvo {caminho.name} ({len(df):,} linhas)".replace(",", "."))


def normalizar_voo(serie):
    """Padroniza o número do voo para as bases conseguirem se encontrar.

    O VRA escreve "0820" e os microdados escrevem "820". Aqui:
      1. vira texto e tira espaços          " 0820 " -> "0820"
      2. tira os zeros à esquerda           "0820"   -> "820"
      3. se sobrou vazio (o voo era "0000"), volta a ser "0"
    """
    voo = serie.astype(str).str.strip().str.lstrip("0")
    return voo.where(voo != "", "0")


# ==============================================================================
# [1/6]  VRA  (Voo Regular Ativo)  -  a base central: 1 linha = 1 trecho voado
# ==============================================================================
#
#   12 CSVs mensais
#        |  ler_arquivos_vra
#        v
#   tabela única ── filtrar_recorte_vra ──> só AZU/GLO/TAM, doméstico, regular
#        |  converter_colunas_vra   (datas, voo sem zeros, cancelado, atraso)
#        |  remover_duplicatas_vra  (CANCELADO + REALIZADO do mesmo trecho)
#        |  corrigir_datas_erradas  (ALTA / CORRIGIDO)
#        |  separar_suspeitos ─────────────> vra_2025_suspeitos.csv
#        |  adicionar_fuso_local       (fuso_origem, partida_prevista_local...)
#        |  classificar_resolucao_400  (faixa, gera_alimentacao/hospedagem/realocacao)
#        |  criar_colunas_de_apoio     (ano_mes, hora, rota, ordem_no_dia...)
#        v
#   vra_2025_limpo.csv
# ------------------------------------------------------------------------------

def ler_arquivos_vra():
    """Lê os 12 CSVs mensais do VRA 2025 e empilha tudo numa tabela só.

    Detalhes da leitura:
      - sep=";"            o VRA usa ponto e vírgula
      - skiprows=1         a 1ª linha é "Atualizado em: ..."; o cabeçalho vem na 2ª
      - dtype=str          lê tudo como texto (evita o pandas "adivinhar" e
                           estragar números de voo como "0820")
      - keep_default_na=False  células vazias ficam "" (e não NaN)
    Depois troca os nomes longos das colunas por nomes curtos, na mesma ordem
    em que aparecem no arquivo.
    """
    arquivos = sorted(glob.glob(str(BRUTOS / "vra" / str(ANO) / "*.csv")))
    if not arquivos:
        raise SystemExit(f"Não achei os CSVs do VRA em dados/brutos/vra/{ANO}")
    partes = [pd.read_csv(a, sep=";", skiprows=1, dtype=str, encoding="utf-8-sig",
                          keep_default_na=False) for a in arquivos]
    v = pd.concat(partes, ignore_index=True)     # empilha os meses um embaixo do outro
    #             nome original no VRA          -> nome novo
    v.columns = ["empresa",           # ICAO Empresa Aérea
                 "voo",               # Número Voo
                 "codigo_di",         # Código Autorização DI
                 "tipo_linha",        # Código Tipo Linha
                 "origem",            # ICAO Aeródromo Origem
                 "destino",           # ICAO Aeródromo Destino
                 "partida_prevista",  # Partida Prevista
                 "partida_real",      # Partida Real
                 "chegada_prevista",  # Chegada Prevista
                 "chegada_real",      # Chegada Real
                 "situacao",          # Situação Voo (REALIZADO / CANCELADO)
                 "justificativa"]     # Código Justificativa
    anotar(f"VRA {ANO} - todas as linhas", len(v))
    return v


def filtrar_recorte_vra(v):
    """Mantém só os voos que fazem parte do estudo. Três filtros em sequência,
    e cada um é anotado no relatório (vira o funil do slide):

      todas as linhas
        └─ empresa em AZU/GLO/TAM
             └─ tipo_linha em N/C   (doméstico)
                  └─ codigo_di = 0  (regular)
    """
    v = v[v.empresa.isin(EMPRESAS)]
    anotar("Só Azul, Gol e Latam", len(v))
    v = v[v.tipo_linha.isin(TIPOS_LINHA)]
    anotar("Só domésticos (tipo de linha N e C)", len(v))
    # .copy() cria uma tabela independente, para as próximas alterações não
    # mexerem na tabela original (evita um aviso do pandas)
    v = v[v.codigo_di.isin(DI_REGULAR)].copy()
    anotar("Só regulares (DI 0)", len(v))
    return v


def calcular_atrasos(v):
    """Calcula (ou recalcula) as duas colunas de atraso, em minutos:

      atraso_min         = partida_real  - partida_prevista
      atraso_chegada_min = chegada_real  - chegada_prevista

    Positivo = atrasou; negativo = adiantou; vazio = sem horário real
    (ex.: voo cancelado).
    """
    v["atraso_min"] = (v.partida_real - v.partida_prevista).dt.total_seconds() / 60
    v["atraso_chegada_min"] = (v.chegada_real - v.chegada_prevista).dt.total_seconds() / 60


def converter_colunas_vra(v):
    """Transforma texto em tipos úteis e cria as primeiras colunas calculadas.

      - os 4 horários: texto -> data/hora. O VRA escreve "null" quando não há
        horário; "null" e "" viram vazio. Valor que não dá para ler também
        vira vazio (errors="coerce").
      - voo: tira os zeros à esquerda (ver normalizar_voo)
      - cancelado: 1 se situacao == "CANCELADO", senão 0
      - atraso_min e atraso_chegada_min (ver calcular_atrasos)
    """
    for c in ["partida_prevista", "partida_real", "chegada_prevista", "chegada_real"]:
        v[c] = pd.to_datetime(v[c].replace({"null": None, "": None}), errors="coerce")
    v["voo"] = normalizar_voo(v["voo"])
    v["cancelado"] = (v.situacao == "CANCELADO").astype(int)
    calcular_atrasos(v)
    return v


def remover_duplicatas_vra(v):
    """Tira registros repetidos do MESMO trecho no MESMO dia.

    Problema: às vezes o VRA tem o mesmo voo duas vezes, uma CANCELADO e outra
    REALIZADO. O cancelamento era um registro antigo do mesmo voo.

    Como resolve:
      1. cria data_ref = dia da partida prevista (é a data usada em todo o
         projeto, porque voo cancelado não tem partida real)
      2. chave do trecho = empresa + voo + data_ref + origem + destino
      3. ordena pela chave e por "cancelado" (0 antes de 1), assim o REALIZADO
         fica em cima
      4. entre linhas com a mesma chave E o mesmo horário previsto, fica só a
         primeira (o REALIZADO)
      Linhas SEM partida prevista não entram nessa comparação: são guardadas
      como estão (depois serão marcadas como suspeitas).
    """
    v["data_ref"] = v.partida_prevista.dt.date
    chave = ["empresa", "voo", "data_ref", "origem", "destino"]
    v = v.sort_values(chave + ["cancelado"])
    antes = len(v)
    tem_prevista = v.partida_prevista.notna()
    v = pd.concat([v[tem_prevista].drop_duplicates(chave + ["partida_prevista"], keep="first"),
                   v[~tem_prevista]])
    anotar(f"Sem registros duplicados do mesmo trecho (removidos {antes - len(v)})", len(v))
    return v


def corrigir_datas_erradas(v):
    """REGRA DE CONFIANÇA, parte 1: conserta datas erradas por dias inteiros.

    Toda linha começa com confianca = "ALTA" e correcao_dias = 0.

    Um voo REALIZADO é candidato a conserto quando o atraso é impossível:
        atraso > 20h   ou   adiantou mais de 1h
    Ele é CORRIGIDO se as 3 condições valem:
      a) o erro é de pelo menos 1 dia inteiro    (dias = atraso ÷ 1440, arredondado)
      b) tirando os dias, sobra no máximo ±60 min (resto)
      c) a duração real do voo difere da prevista em no máximo 60 min
         (se faltar algum horário para medir a duração, a condição passa)

    Exemplo:  previsto 10/03 08:00 | real 09/03 08:20  -> atraso = -1420 min
              dias = -1, resto = +20 min  -> desloca o real +1 dia
              novo atraso = +20 min, correcao_dias = 1, confianca = CORRIGIDO

    Depois do conserto os atrasos são recalculados com os horários novos.
    """
    v["confianca"] = "ALTA"
    v["correcao_dias"] = 0
    # (a) candidatos: realizados com atraso fora do intervalo aceitável
    fora = (v.cancelado == 0) & ((v.atraso_min > ATRASO_MAX_VALIDO_MIN) |
                                 (v.atraso_min < -ADIANTAMENTO_MAX_MIN))
    # quantos dias inteiros (1440 min = 1 dia) e o que sobra depois de tirá-los
    dias = (v.atraso_min / 1440).round()
    resto = v.atraso_min - dias * 1440
    # diferença (em minutos, sem sinal) entre a duração real e a prevista do voo
    dif_duracao = ((v.chegada_real - v.partida_real) - (v.chegada_prevista - v.partida_prevista)).dt.total_seconds().abs() / 60
    corrigivel = fora & (dias != 0) & (resto.abs() <= CORRECAO_RESTO_MAX_MIN) & \
        (dif_duracao.fillna(0) <= CORRECAO_DURACAO_MAX_MIN)
    # desloca partida_real e chegada_real pelo número de dias (sinal invertido)
    desloc = pd.to_timedelta(-dias[corrigivel] * 1440, unit="min")
    v.loc[corrigivel, "partida_real"] = v.loc[corrigivel, "partida_real"] + desloc
    v.loc[corrigivel, "chegada_real"] = v.loc[corrigivel, "chegada_real"] + desloc
    v.loc[corrigivel, "correcao_dias"] = (-dias[corrigivel]).astype(int)
    v.loc[corrigivel, "confianca"] = "CORRIGIDO"
    calcular_atrasos(v)          # recalcula com os horários já corrigidos
    anotar("Voos com data corrigida (dias inteiros)", corrigivel.sum())
    return v


def separar_suspeitos(v):
    """REGRA DE CONFIANÇA, parte 2: separa os erros que não têm conserto.

    Cada linha recebe um motivo_suspeito (vazio = linha boa). Se uma linha
    tiver mais de um problema, vale o ÚLTIMO da lista abaixo (ele sobrescreve):
      1. realizado com atraso > 20h que não fechou em dias inteiros
      2. realizado que partiu mais de 1h antes do previsto
      3. realizado sem partida real
      4. sem partida prevista (não dá para medir atraso)

    As linhas com motivo viram confianca = "SUSPEITO", são gravadas em
    vra_2025_suspeitos.csv (sem a coluna justificativa) e SAEM da análise.
    Devolve a tabela só com as linhas boas (ALTA e CORRIGIDO).
    """
    sem_prevista = v.partida_prevista.isna()
    realizado_sem_real = (v.cancelado == 0) & v.partida_real.isna()
    atraso_alto = (v.cancelado == 0) & (v.atraso_min > ATRASO_MAX_VALIDO_MIN)
    adiantado = (v.cancelado == 0) & (v.atraso_min < -ADIANTAMENTO_MAX_MIN)
    v["motivo_suspeito"] = ""
    v.loc[atraso_alto, "motivo_suspeito"] = "atraso acima de 20h que não fecha em dias inteiros"
    v.loc[adiantado, "motivo_suspeito"] = "partiu mais de 1h antes do previsto (horário previsto não confiável)"
    v.loc[realizado_sem_real, "motivo_suspeito"] = "realizado sem partida real"
    v.loc[sem_prevista, "motivo_suspeito"] = "sem horário previsto (impossível medir o atraso)"
    v.loc[v.motivo_suspeito != "", "confianca"] = "SUSPEITO"
    suspeitos = v[v.motivo_suspeito != ""]
    v = v[v.motivo_suspeito == ""].copy()
    anotar("Sem erros de data/horário (voos válidos)", len(v))
    salvar(suspeitos.drop(columns=["justificativa"]), f"vra_{ANO}_suspeitos.csv")
    return v


def ler_uf_aeroportos():
    """Devolve um dicionário  código ICAO -> UF  (ex.: "SBEG" -> "AM").

    Fonte: o recorte dos Dados Estatísticos (estatisticos_2025_domestico_regular.csv),
    que tem a UF da origem e do destino de cada rota. Junta as duas listas
    (origem + destino) para cobrir o máximo de aeroportos.
    Se o arquivo não existir, devolve um dicionário vazio (todos ficam no
    horário de Brasília, como era antes).
    """
    arq = TRATADOS / f"estatisticos_{ANO}_domestico_regular.csv"
    if not arq.exists():
        print(f"  (sem estatisticos_{ANO}_domestico_regular.csv: todos os voos ficam no horário de Brasília)")
        return {}
    e = pd.read_csv(arq, sep=";", dtype=str, encoding="utf-8-sig", keep_default_na=False,
                    usecols=["AEROPORTO_DE_ORIGEM_SIGLA", "AEROPORTO_DE_ORIGEM_UF",
                             "AEROPORTO_DE_DESTINO_SIGLA", "AEROPORTO_DE_DESTINO_UF"])
    a1 = e[["AEROPORTO_DE_ORIGEM_SIGLA", "AEROPORTO_DE_ORIGEM_UF"]]
    a2 = e[["AEROPORTO_DE_DESTINO_SIGLA", "AEROPORTO_DE_DESTINO_UF"]]
    a1.columns = a2.columns = ["icao", "uf"]
    a = pd.concat([a1, a2])
    a["uf"] = a.uf.str.strip().str.upper()
    a = a[a.uf != ""].drop_duplicates("icao")
    return dict(zip(a.icao.str.strip(), a.uf))


def adicionar_fuso_local(v):
    """Converte a hora de partida de BRASÍLIA para a hora LOCAL da origem.

    Por quê: a ANAC grava tudo em horário de Brasília. Um voo que sai de
    Manaus às 21h30 (Brasília) sai às 20h30 no relógio de Manaus. Para
    pernoite, picos de horário e "voo mais tarde no mesmo dia", o que importa
    é o relógio do aeroporto onde o passageiro está.

        partida_prevista (Brasília)   21:30  ─┐
        fuso_origem (SBEG, AM)          -1   ─┼─>  partida_prevista_local 20:30
                                              ┘

    Colunas criadas:
      fuso_origem             diferença em horas da ORIGEM para Brasília
                              (0, -1, -2 ou +1). Vem da UF do aeroporto
                              (FUSO_POR_UF) ou da lista FUSO_EXCECOES.
      partida_prevista_local  partida prevista no relógio da origem
      partida_real_local      partida real no relógio da origem
      data_local              dia da partida prevista no relógio da origem

    NÃO muda: partida_prevista/partida_real (continuam em Brasília), atrasos,
    data_ref (continua em Brasília, porque é a chave que casa com os
    microdados e o filtro de 2025 da própria ANAC).
    """
    uf = v.origem.map(ler_uf_aeroportos())
    v["fuso_origem"] = uf.map(FUSO_POR_UF).fillna(0)
    excecao = v.origem.map(FUSO_EXCECOES)
    v["fuso_origem"] = excecao.fillna(v.fuso_origem).astype(int)
    desloc = pd.to_timedelta(v.fuso_origem, unit="h")
    v["partida_prevista_local"] = v.partida_prevista + desloc
    v["partida_real_local"] = v.partida_real + desloc
    v["data_local"] = v.partida_prevista_local.dt.date
    anotar("Voos sem UF da origem (ficaram no horário de Brasília)",
           (uf.isna() & excecao.isna()).sum())
    anotar("Voos saindo de aeroporto fora do horário de Brasília", (v.fuso_origem != 0).sum())
    return v


def classificar_resolucao_400(v):
    """Aplica os gatilhos da Resolução ANAC 400 a cada voo.

    faixa (cada voo cai em UMA):
        atraso <= 2h           -> "ate_2h"
        2h < atraso <= 4h      -> "2h_a_4h"
        atraso > 4h            -> "acima_4h"
        cancelado (qualquer)   -> "cancelado"   (vale mais que o atraso)

    Colunas 0/1 que dizem que tipo de gasto o voo gera:
        gera_alimentacao = faixa é 2h_a_4h, acima_4h ou cancelado
        gera_realocacao  = faixa é acima_4h ou cancelado
        gera_hospedagem  = gera_realocacao E horário de referência à noite
                           (partida real, ou prevista se não houver real,
                            entre 21h e 5h59 na HORA LOCAL da origem)
    """
    a = v.atraso_min
    v["faixa"] = "ate_2h"
    v.loc[a > LIMITE_ALIMENTACAO_MIN, "faixa"] = "2h_a_4h"
    v.loc[a > LIMITE_HOSPEDAGEM_MIN, "faixa"] = "acima_4h"
    v.loc[v.cancelado == 1, "faixa"] = "cancelado"
    v["gera_alimentacao"] = v.faixa.isin(["2h_a_4h", "acima_4h", "cancelado"]).astype(int)
    v["gera_realocacao"] = v.faixa.isin(["acima_4h", "cancelado"]).astype(int)
    hora_ref = v.partida_real_local.fillna(v.partida_prevista_local).dt.hour  # hora LOCAL
    noite = (hora_ref >= PERNOITE_HORA_INICIO) | (hora_ref < PERNOITE_HORA_FIM)
    v["gera_hospedagem"] = (v.gera_realocacao.astype(bool) & noite).astype(int)
    return v


def criar_colunas_de_apoio(v):
    """Cria colunas para responder "ONDE e QUANDO" acontecem os eventos.

    Tiradas da partida prevista em horário de Brasília (o "calendário" da ANAC):
        ano_mes ("2025-03"), mes (1-12), dia_semana (0 = segunda)
    Tirada da partida prevista em HORA LOCAL da origem:
        hora_prevista (0-23)  -> para os picos de horário serem do relógio do aeroporto
    rota = origem + "-" + destino            ex.: "SBGR-SBRJ"

    ordem_no_dia: posição do voo entre todos os voos da MESMA empresa saindo do
        MESMO aeroporto no MESMO dia LOCAL (data_local), pela hora prevista
        (1 = primeiro do dia).
        O último voo do dia tem mais risco de pernoite.
    voos_no_dia_origem: quantos voos essa empresa tem nesse aeroporto nesse dia.

    tem_voo_proprio_depois: 1 se a MESMA empresa tem outro voo na MESMA rota,
        MAIS TARDE no MESMO dia LOCAL (então dá para realocar no próprio voo, barato).
        Como faz: ordena por empresa+rota+horário e olha a linha de baixo
        (shift(-1)) dentro de cada empresa+rota+dia; se existe, é 1.

    Por fim apaga a coluna justificativa (vem "N/A" em 100% das linhas de 2025).
    """
    v["ano_mes"] = v.partida_prevista.dt.strftime("%Y-%m")
    v["mes"] = v.partida_prevista.dt.month
    v["dia_semana"] = v.partida_prevista.dt.day_of_week  # 0 = segunda
    v["hora_prevista"] = v.partida_prevista_local.dt.hour  # hora LOCAL da origem
    v["rota"] = v.origem + "-" + v.destino
    # Ordem do voo no dia, por empresa e aeroporto de origem
    # (data_local: o "dia" é o do relógio do aeroporto de origem)
    v["ordem_no_dia"] = v.groupby(["empresa", "origem", "data_local"]).partida_prevista.rank(method="first").astype(int)
    v["voos_no_dia_origem"] = v.groupby(["empresa", "origem", "data_local"]).voo.transform("size")
    # Outro voo da mesma empresa na mesma rota, mais tarde no mesmo dia
    v = v.sort_values(["empresa", "origem", "destino", "partida_prevista"])
    prox = v.groupby(["empresa", "origem", "destino", "data_local"]).partida_prevista.shift(-1)
    v["tem_voo_proprio_depois"] = prox.notna().astype(int)

    v = v.drop(columns=["justificativa"])  # vem "N/A" em 100% das linhas de 2025
    return v


def limpar_vra():
    """ETAPA 1 completa: chama as funções do VRA na ordem e grava o resultado.

    Devolve a tabela limpa, porque a etapa 2 (BASICA) usa o VRA para conferir
    quantos voos encontraram passageiros.
    """
    print("\n[1/6] VRA")
    v = ler_arquivos_vra()
    v = filtrar_recorte_vra(v)
    v = converter_colunas_vra(v)
    v = remover_duplicatas_vra(v)
    v = corrigir_datas_erradas(v)
    v = separar_suspeitos(v)
    v = adicionar_fuso_local(v)
    v = classificar_resolucao_400(v)
    v = criar_colunas_de_apoio(v)
    # contagem de eventos por faixa, para o relatório
    for f in ["2h_a_4h", "acima_4h", "cancelado"]:
        anotar(f"Eventos - {f}", (v.faixa == f).sum())
    salvar(v, f"vra_{ANO}_limpo.csv")
    return v


# ==============================================================================
# [2/6] e [3/6]  MICRODADOS  -  quantos passageiros estavam em cada voo
# ==============================================================================
#
#   BASICA    (1 linha = 1 trecho)         -> pax_trecho_2025.csv
#   COMBINADA (1 linha = 1 grupo de pax    -> pax_grupos_2025.csv
#              embarque -> desembarque)
#
#   Junção com o VRA (feita no passo 2):
#     VRA  empresa + voo + data_ref + origem + destino
#     BAS  sg_empresa_icao + nr_voo + dt_referencia + sg_icao_origem + sg_icao_destino
# ------------------------------------------------------------------------------

def ler_microdados(tipo, colunas):
    """Lê todos os .txt de um tipo de microdados ("basica" ou "combinada").

    Os arquivos são enormes, então a leitura é feita em BLOCOS de 500 mil
    linhas (chunksize). De cada bloco:
      - só as colunas listadas em `colunas` são lidas (usecols)
      - só as empresas AZU/GLO/TAM são mantidas
    Depois:
      - nr_voo é normalizado (sem zeros à esquerda), igual ao VRA
      - passageiros e assentos viram números inteiros (vazio vira 0)
    Devolve None se não achar nenhum arquivo (a etapa é pulada).
    Codificação latin1: é a usada pela ANAC nesses arquivos.
    """
    arquivos = sorted(glob.glob(str(BRUTOS / "microdados" / tipo / str(ANO) / "*.txt")))
    if not arquivos:
        print(f"  (nenhum .txt de {tipo} encontrado - pulei)")
        return None
    partes = []
    for a in arquivos:
        print(f"  lendo {Path(a).name}")
        for bloco in pd.read_csv(a, sep=";", dtype=str, encoding="latin1",
                                 usecols=colunas, chunksize=500_000, keep_default_na=False):
            bloco = bloco[bloco.sg_empresa_icao.isin(EMPRESAS)]
            partes.append(bloco)
    m = pd.concat(partes, ignore_index=True)
    m["nr_voo"] = normalizar_voo(m["nr_voo"])
    for c in ["nr_passag_pagos", "nr_passag_gratis", "nr_assentos_ofertados"]:
        if c in m:          # a COMBINADA não tem assentos, por isso o "if"
            m[c] = pd.to_numeric(m[c], errors="coerce").fillna(0).astype(int)
    return m


def conferir_casamento_vra_basica(vra, m):
    """Só uma CONFERÊNCIA (não grava nada): quantos voos REALIZADOS do VRA
    encontraram passageiros nos microdados, pela chave de 5 colunas.

    data_ref vira texto porque nos microdados a data também está como texto
    ("2025-03-10"), e as duas precisam ser do mesmo tipo para casar.
    O número vai para o relatório (no teste de 08/12 deu ~99,6%).
    """
    r = vra[vra.cancelado == 0][["empresa", "voo", "data_ref", "origem", "destino"]].copy()
    r["data_ref"] = r.data_ref.astype(str)
    casou = r.merge(m, on=["empresa", "voo", "data_ref", "origem", "destino"], how="inner")
    anotar("Voos realizados com passageiros encontrados nos microdados", len(casou))


def limpar_basica(vra):
    """ETAPA 2: passageiros REAIS por trecho (microdados BASICA).

      1. lê as colunas necessárias
      2. mantém só etapas domésticas (ds_natureza_etapa == "DOMÉSTICA")
         -> NÃO filtra por grupo DI: a classificação dos microdados difere da
            do VRA (ex.: voo regular no VRA aparece como "EXTRA SEM HOTRAN").
            Quem define o recorte é o VRA.
      3. SOMA pagos, grátis e assentos por empresa + voo + data + origem + destino
         (garante 1 linha por trecho)
      4. renomeia para os mesmos nomes do VRA e grava pax_trecho_2025.csv
      5. confere quantos voos do VRA casaram
    """
    print("\n[2/6] Microdados BASICA (passageiros por trecho)")
    cols = ["sg_empresa_icao", "nr_voo", "dt_referencia", "sg_icao_origem", "sg_icao_destino",
            "nr_etapa", "ds_natureza_etapa", "ds_grupo_di",
            "nr_passag_pagos", "nr_passag_gratis", "nr_assentos_ofertados"]
    m = ler_microdados("basica", cols)
    if m is None:
        return
    m = m[m.ds_natureza_etapa == "DOMÉSTICA"]
    m = (m.groupby(["sg_empresa_icao", "nr_voo", "dt_referencia", "sg_icao_origem", "sg_icao_destino"],
                   as_index=False)[["nr_passag_pagos", "nr_passag_gratis", "nr_assentos_ofertados"]].sum())
    m.columns = ["empresa", "voo", "data_ref", "origem", "destino", "pax_pagos", "pax_gratis", "assentos"]
    salvar(m, f"pax_trecho_{ANO}.csv")
    conferir_casamento_vra_basica(vra, m)


def limpar_combinada():
    """ETAPA 3: grupos de passageiros DENTRO de cada voo (microdados COMBINADA).

    Cada linha diz quantos passageiros embarcaram numa origem e desceram num
    destino do mesmo voo. Serve para não contar duas vezes quem fica a bordo
    em dois trechos atrasados (ver resumo, item 6).

      1. lê as colunas necessárias
      2. só etapas domésticas
      3. tira grupos vazios (pagos + grátis = 0)
      4. fixa a ordem das colunas e renomeia:
           ds_cotran -> tipo_grupo (DESEMBARQUE, CONEXÃO DOMÉSTICO...)
      5. grava pax_grupos_2025.csv (sem somar: 1 linha = 1 grupo)
    """
    print("\n[3/6] Microdados COMBINADA (grupos de passageiros dentro do voo)")
    cols = ["sg_empresa_icao", "nr_voo", "dt_referencia", "sg_icao_origem", "sg_icao_destino",
            "nr_etapa", "nr_escala_destino", "ds_natureza_etapa", "ds_grupo_di", "ds_cotran",
            "nr_passag_pagos", "nr_passag_gratis"]
    m = ler_microdados("combinada", cols)
    if m is None:
        return
    m = m[m.ds_natureza_etapa == "DOMÉSTICA"]
    m = m[(m.nr_passag_pagos + m.nr_passag_gratis) > 0]
    # o pandas devolve as colunas na ordem do arquivo; aqui fixo a ordem antes de renomear
    m = m[["sg_empresa_icao", "nr_voo", "dt_referencia", "sg_icao_origem", "sg_icao_destino", "nr_etapa",
           "nr_escala_destino", "ds_cotran", "nr_passag_pagos", "nr_passag_gratis"]]
    m.columns = ["empresa", "voo", "data_ref", "origem", "destino", "nr_etapa",
                 "nr_escala_destino", "tipo_grupo", "pax_pagos", "pax_gratis"]
    salvar(m, f"pax_grupos_{ANO}.csv")


# ==============================================================================
# [4/6]  DADOS ESTATÍSTICOS  ->  média de passageiros por voo (para cancelados)
# ==============================================================================
#
#   Voo cancelado não aparece nos microdados (ninguém voou). Para estimar
#   quantos passageiros ele teria, usa-se a média da rota no mês:
#
#       pax_medio_por_voo = (pagos + grátis) ÷ decolagens
#       ocupacao          = (pagos + grátis) ÷ assentos
#
#   Junção (passo 2): empresa + origem + destino + mes
# ------------------------------------------------------------------------------

def limpar_estatisticos():
    """ETAPA 4: média de passageiros por voo, por empresa + rota + mês.

    Entrada: o recorte estatisticos_2025_domestico_regular.csv, já gerado pelo
    baixar_bases_anac.py (ano 2025, doméstico, regular).
      1. mantém só AZU/GLO/TAM
      2. converte os números (a ANAC usa vírgula decimal; vazio vira 0)
      3. soma por empresa + origem + destino + mês
      4. descarta rotas sem decolagem (evita divisão por zero)
      5. calcula pax_medio_por_voo (1 casa) e ocupacao (3 casas; vazio se
         não houver assentos)
      6. renomeia e grava pax_medio_rota_mes.csv
    """
    print("\n[4/6] Dados Estatísticos (média de passageiros por voo)")
    arq = TRATADOS / f"estatisticos_{ANO}_domestico_regular.csv"
    if not arq.exists():
        print(f"  (não achei estatisticos_{ANO}_domestico_regular.csv - rode o baixar_bases_anac.py {ANO})")
        return
    e = pd.read_csv(arq, sep=";", dtype=str, encoding="utf-8-sig", keep_default_na=False)
    e = e[e.EMPRESA_SIGLA.isin(EMPRESAS)].copy()
    for c in ["PASSAGEIROS_PAGOS", "PASSAGEIROS_GRATIS", "DECOLAGENS", "ASSENTOS"]:
        e[c] = pd.to_numeric(e[c].str.replace(",", "."), errors="coerce").fillna(0)
    g = (e.groupby(["EMPRESA_SIGLA", "AEROPORTO_DE_ORIGEM_SIGLA", "AEROPORTO_DE_DESTINO_SIGLA", "MES"],
                   as_index=False)[["PASSAGEIROS_PAGOS", "PASSAGEIROS_GRATIS", "DECOLAGENS", "ASSENTOS"]].sum())
    g = g[g.DECOLAGENS > 0]
    g["pax_medio_por_voo"] = ((g.PASSAGEIROS_PAGOS + g.PASSAGEIROS_GRATIS) / g.DECOLAGENS).round(1)
    g["ocupacao"] = ((g.PASSAGEIROS_PAGOS + g.PASSAGEIROS_GRATIS) / g.ASSENTOS.where(g.ASSENTOS > 0)).round(3)
    g.columns = ["empresa", "origem", "destino", "mes", "pax_pagos", "pax_gratis", "decolagens",
                 "assentos", "pax_medio_por_voo", "ocupacao"]
    salvar(g, f"pax_medio_rota_mes{SUFIXO}.csv")


# ==============================================================================
# [5/6]  TARIFAS  ->  tarifa média por rota e mês (todas as empresas)
# ==============================================================================
#
#   Base para o custo de REALOCAR um passageiro em outra companhia.
#   Cada linha da ANAC = "X assentos vendidos a R$ Y" numa rota/mês.
#   Média ponderada:  tarifa_media = Σ(tarifa × assentos) ÷ Σ assentos
#
#   Junção (passo 2): origem + destino + mes   (sem empresa: qualquer cia.)
# ------------------------------------------------------------------------------

# 11/12: a partir de março/2025 a ANAC trocou os NOMES das colunas e o formato
# do número. Sem este de-para, só janeiro e fevereiro entravam na tabela.
#     jan-fev: ANO;MES;EMPRESA;ORIGEM;DESTINO;TARIFA;ASSENTOS        "1.234,56"
#     mar-dez: nr_ano_referencia;nr_mes_referencia;sg_empresa_icao;
#              sg_icao_origem;sg_icao_destino;nr_tarifa;nr_assentos   "1234.56"
COLUNAS_TARIFA_NOVAS = {
    "nr_ano_referencia": "ANO", "nr_mes_referencia": "MES", "sg_empresa_icao": "EMPRESA",
    "sg_icao_origem": "ORIGEM", "sg_icao_destino": "DESTINO",
    "nr_tarifa": "TARIFA", "nr_assentos": "ASSENTOS",
}


def converter_tarifa(serie):
    """Converte a tarifa de texto para número, nos dois formatos da ANAC.

        "1.234,56" (tem vírgula)  -> tira o ponto do milhar, vírgula vira ponto
        "1234.56"  (sem vírgula)  -> já está no formato do Python
    """
    serie = serie.astype(str).str.strip()
    tem_virgula = serie.str.contains(",", regex=False)
    br = serie.str.replace(".", "", regex=False).str.replace(",", ".", regex=False)
    return pd.to_numeric(br.where(tem_virgula, serie), errors="coerce")


def ler_arquivos_tarifas():
    """Lê os arquivos de tarifas de 2025 e devolve uma lista de tabelas.

    Pegadinha 1: os arquivos .CSV da ANAC são, na verdade, ZIPs. O script olha os
    2 primeiros bytes: "PK" é a assinatura de um ZIP. Se for ZIP, abre e lê o
    CSV de dentro; se não, lê como CSV normal.
    Pegadinha 2: de março em diante os nomes das colunas mudaram; cada arquivo
    é renomeado com COLUNAS_TARIFA_NOVAS para todos ficarem iguais.
    """
    arquivos = sorted(glob.glob(str(BRUTOS / "tarifas" / str(ANO) / "*")))
    partes = []
    for a in arquivos:
        dados = Path(a).read_bytes()
        if dados[:2] == b"PK":  # o arquivo .CSV da ANAC é, na verdade, um ZIP
            with zipfile.ZipFile(io.BytesIO(dados)) as z:
                for nome in z.namelist():
                    partes.append(pd.read_csv(z.open(nome), sep=";", dtype=str, encoding="latin1"))
        else:
            partes.append(pd.read_csv(a, sep=";", dtype=str, encoding="latin1"))
    partes = [p.rename(columns=COLUNAS_TARIFA_NOVAS) for p in partes]
    for a, p in zip(arquivos, partes):
        print(f"  {Path(a).name}: {len(p):,} linhas".replace(",", "."))
    return partes


def limpar_tarifas():
    """ETAPA 5: tarifa média ponderada por origem + destino + mês.

      1. junta todos os arquivos (ler_arquivos_tarifas já deixa os nomes das
         colunas iguais nos 12 meses)
      2. TARIFA vem em dois formatos (ver converter_tarifa):
         jan-fev "1.234,56"  |  mar-dez "1234.56"   -> 1234.56
      3. descarta linhas sem tarifa ou sem assentos
      4. receita = tarifa × assentos  (por linha)
      5. soma receita e assentos por origem + destino + mês
      6. tarifa_media = receita ÷ assentos (2 casas)
      7. grava tarifa_media_rota_mes.csv
    """
    print("\n[5/6] Tarifas domésticas")
    partes = ler_arquivos_tarifas()
    if not partes:
        print("  (nenhum arquivo de tarifas - pulei)")
        return
    t = pd.concat(partes, ignore_index=True)
    t["TARIFA"] = converter_tarifa(t.TARIFA)
    t["ASSENTOS"] = pd.to_numeric(t.ASSENTOS, errors="coerce")
    t = t.dropna(subset=["TARIFA", "ASSENTOS"])
    t["receita"] = t.TARIFA * t.ASSENTOS
    g = t.groupby(["ORIGEM", "DESTINO", "MES"], as_index=False)[["receita", "ASSENTOS"]].sum()
    g["tarifa_media"] = (g.receita / g.ASSENTOS).round(2)
    g = g.drop(columns=["receita"])
    g.columns = ["origem", "destino", "mes", "assentos_vendidos", "tarifa_media"]
    salvar(g, f"tarifa_media_rota_mes{SUFIXO}.csv")


# ==============================================================================
# [6/6]  CONSUMIDOR.GOV  ->  reclamações ligadas a atraso e cancelamento
# ==============================================================================
#
#   Não informa voo nem rota: a ligação com o VRA só pode ser por
#   empresa + ano + mês (feita no banco, view vw_reclamacao_empresa_mes).
# ------------------------------------------------------------------------------

def limpar_reclamacoes():
    """ETAPA 6: filtra as reclamações que interessam ao projeto.

      1. lê o primeiro CSV da pasta consumidor (1ª linha é título -> skiprows=1)
      2. mantém só Azul, Gol e Latam (pelo Nome Fantasia)
      3. mantém só os 4 problemas de PROBLEMAS_RECLAMACAO
      4. cria a coluna empresa (AZU/GLO/TAM) pelo de-para NOMES_RECLAMACAO
      5. escolhe 10 colunas, dá nomes curtos e grava reclamacoes_2025.csv
         (UF e Cidade são do CONSUMIDOR, não do aeroporto)
    """
    print("\n[6/6] Consumidor.gov (reclamações)")
    # Um arquivo por ano (consumidor_2025.csv, consumidor_2024.csv...): pega o do ANO.
    # (Antes pegava "o primeiro CSV da pasta", o que daria errado com vários anos.)
    arq = BRUTOS / "consumidor" / f"consumidor_{ANO}.csv"
    if not arq.exists():
        print(f"  (não achei {arq.name} - pulei)")
        return
    c = pd.read_csv(arq, sep=";", skiprows=1, dtype=str, encoding="utf-8-sig", keep_default_na=False)
    anotar(f"Reclamações {ANO} - todas", len(c))
    c = c[c["Nome Fantasia"].isin(NOMES_RECLAMACAO)].copy()
    anotar("Reclamações de Azul, Gol e Latam", len(c))
    c = c[c["Problema"].isin(PROBLEMAS_RECLAMACAO)]
    anotar("Ligadas a atraso, cancelamento ou falta de assistência", len(c))
    c["empresa"] = c["Nome Fantasia"].map(NOMES_RECLAMACAO)
    c = c[["empresa", "Ano Abertura", "Mês Abertura", "Data Abertura", "UF", "Cidade",
           "Problema", "Situação", "Avaliação Reclamação", "Nota do Consumidor"]]
    c.columns = ["empresa", "ano", "mes", "data_abertura", "uf_consumidor", "cidade_consumidor",
                 "problema", "situacao", "avaliacao", "nota"]
    salvar(c, f"reclamacoes_{ANO}.csv")


# ==============================================================================
# FINAL: relatório do funil e ordem de execução
# ==============================================================================

def salvar_relatorio():
    """Grava relatorio_limpeza.csv: todas as anotações feitas por anotar(),
    na ordem em que aconteceram (etapa ; linhas)."""
    pd.DataFrame(relatorio).to_csv(TRATADOS / f"relatorio_limpeza{SUFIXO}.csv", sep=";", index=False, encoding="utf-8-sig")


def executar_tudo():
    """Roda as 6 etapas na ordem. O VRA vem primeiro porque a etapa 2 usa ele."""
    print(f"Limpeza do ano {ANO}")
    if ANO <= 2019:
        print("  ATENÇÃO: até fev/2019 havia horário de verão; os fusos deste script")
        print("  não tratam isso (a hora local pode ficar 1 h errada em parte do ano).")
    vra = limpar_vra()
    limpar_basica(vra)
    limpar_combinada()
    limpar_estatisticos()
    limpar_tarifas()
    limpar_reclamacoes()
    salvar_relatorio()
    print("\nPronto! Arquivos em", TRATADOS)


# Este "if" faz o script rodar só quando é chamado direto (python limpar_dados.py),
# e não quando outro script apenas importa as funções dele.
if __name__ == "__main__":
    executar_tudo()
