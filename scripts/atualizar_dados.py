# -*- coding: utf-8 -*-
"""
ATUALIZAÇÃO AUTOMÁTICA: ANAC -> limpeza -> MySQL -> análises -> dashboard
=========================================================================

Roda sozinho todo dia pelo Agendador de Tarefas do Windows (ver
agendar_atualizacao.bat). Também pode ser rodado à mão:

    atualizar_dados.bat               só faz algo se a ANAC tiver novidade
    atualizar_dados.bat --forcar      roda tudo mesmo sem novidade
    atualizar_dados.bat --so-verificar  só mostra o que mudou, não mexe em nada

------------------------------------------------------------------------------
O QUE ACONTECE
------------------------------------------------------------------------------

    1. vigia_anac.py pergunta à ANAC tamanho/data de cada arquivo e compara
       com o que o PC já processou (dados\\automacao\\estado_fontes_pc.json;
       na 1ª vez, com os arquivos de dados\\brutos)
                 │
          nada mudou? ──── sim ──▶ escreve no log "nada novo" e termina
                 │ não
                 ▼
    2. guarda os arquivos que mudaram como *.antigo (rede de segurança)
    3. baixar_bases_anac.py    baixa só o que falta (os que mudaram)
    4. limpar_dados.py         passo 1: filtros e limpeza
    5. carregar_mysql.py       passo 2: banco MySQL
    6. analisar_dados.py       passo 3: respostas das 7 perguntas
    7. regera os JSON estáticos do dashboard e publica no GitHub Pages
       (gerar_estaticos.js --publicar, se existir)
    8. reinicia o dashboard (se estiver ligado), porque ele guarda os
       dados na memória quando liga
    9. apaga os *.antigo e guarda o novo estado

    Se um passo falhar, PARA ali: os *.antigo voltam ao lugar (se o download
    falhou) e o erro fica no log. O banco só muda no passo 5.

Log de cada execução: dados\\automacao\\AAAA-MM-DD_HHMM.log
------------------------------------------------------------------------------
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

PASTA = Path(__file__).resolve().parent              # F:\dados
PASTA_BRUTOS = PASTA / "dados" / "brutos"
PASTA_LOGS = PASTA / "dados" / "automacao"
PASTA_DASHBOARD = PASTA / "dashboard"            # no PC: F:\dados\dashboard
if not PASTA_DASHBOARD.exists():                    # no repositório: ../dashboard
    PASTA_DASHBOARD = PASTA.parent / "dashboard"
PORTA_DASHBOARD = 3000
PASSOS = ["baixar_bases_anac.py", "limpar_dados.py", "carregar_mysql.py", "analisar_dados.py"]
# Depois das análises: regera os JSON estáticos do dashboard (pasta pages/) e, com
# --publicar, envia a pasta para o GitHub (dispara o GitHub Pages; usa o GITHUB_TOKEN
# do config.env). Se o script ainda não existir, o passo é pulado.
GERAR_ESTATICOS = ["node", "gerar_estaticos.js", "--publicar"]   # roda dentro da pasta do dashboard

sys.path.insert(0, str(PASTA))
import vigia_anac  # noqa: E402

ARQUIVO_ESTADO = PASTA_LOGS / "estado_fontes_pc.json"   # o que o PC já processou
LOG = None


def salvar_estado(referencia):
    ARQUIVO_ESTADO.write_text(json.dumps(dict(sorted(referencia.items())), ensure_ascii=False, indent=2),
                              encoding="utf-8")


def anotar(texto=""):
    """Escreve na tela e no arquivo de log ao mesmo tempo."""
    linha = f"[{datetime.now():%H:%M:%S}] {texto}" if texto else ""
    print(linha, flush=True)
    LOG.write(linha + "\n")
    LOG.flush()


# ---------------------------------------------------------------------------
# Passo 2: guardar os arquivos que mudaram (e devolver se algo der errado)
# ---------------------------------------------------------------------------
def arquivos_ligados(chave):
    """
    O arquivo que mudou e o que nasce dele. Ex.: um ZIP dos microdados tem
    um .txt extraído ao lado (BASICA2025-01.ZIP -> basica2025-01.txt), que
    também precisa sair para ser extraído de novo.
    """
    caminho = PASTA_BRUTOS / chave
    ligados = [caminho]
    if caminho.suffix.upper() == ".ZIP":
        ligados.append(caminho.with_name(caminho.stem.lower() + ".txt"))
    return ligados


def guardar_antigos(novidades):
    guardados = []
    for f in novidades:
        for caminho in arquivos_ligados(f["chave"]):
            if caminho.exists():
                antigo = caminho.with_name(caminho.name + ".antigo")
                if antigo.exists():
                    antigo.unlink()
                caminho.rename(antigo)
                guardados.append((caminho, antigo))
                anotar(f"  guardado como .antigo: {caminho.relative_to(PASTA)}")
    return guardados


def devolver_antigos(guardados):
    for caminho, antigo in guardados:
        if not caminho.exists() and antigo.exists():
            antigo.rename(caminho)
            anotar(f"  devolvido: {caminho.relative_to(PASTA)}")


def apagar_antigos(guardados):
    for _, antigo in guardados:
        antigo.unlink(missing_ok=True)


# ---------------------------------------------------------------------------
# Passos 3 a 6: rodar os scripts, um depois do outro
# ---------------------------------------------------------------------------
def rodar(script):
    """Roda um script com o mesmo Python (o da .venv) e copia a saída para o log."""
    anotar(f"▶ {script}")
    inicio = time.time()
    ambiente = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    processo = subprocess.Popen([sys.executable, "-u", str(PASTA / script)], cwd=PASTA, env=ambiente,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, encoding="utf-8", errors="replace")
    for linha in processo.stdout:
        linha = linha.rstrip("\r\n").split("\r")[-1]   # barras de progresso: só o último estado
        LOG.write("    " + linha + "\n")
        print("    " + linha, flush=True)
    processo.wait()
    minutos = (time.time() - inicio) / 60
    if processo.returncode != 0:
        anotar(f"✖ {script} falhou (código {processo.returncode}) depois de {minutos:.1f} min")
        return False
    anotar(f"✔ {script} terminou em {minutos:.1f} min")
    return True


# ---------------------------------------------------------------------------
# Passo 7: JSON estáticos (para a versão do dashboard que não depende do PC)
# ---------------------------------------------------------------------------
def gerar_estaticos():
    script = PASTA_DASHBOARD / GERAR_ESTATICOS[1]
    if not script.exists():
        anotar(f"  (ainda não existe {script.name}: passo pulado)")
        return True
    resultado = subprocess.run(GERAR_ESTATICOS, cwd=PASTA_DASHBOARD, capture_output=True, text=True,
                               encoding="utf-8", errors="replace", shell=(os.name == "nt"))
    for linha in (resultado.stdout + resultado.stderr).splitlines():
        LOG.write("    " + linha + "\n")
    if resultado.returncode != 0:
        anotar(f"  ✖ {script.name} falhou (código {resultado.returncode}); veja o log")
        return False
    anotar(f"  ✔ {script.name} terminou")
    return True


# ---------------------------------------------------------------------------
# Passo 8: reiniciar o dashboard
# ---------------------------------------------------------------------------
def processos_na_porta(porta):
    """Números (PID) dos programas ouvindo na porta (só Windows)."""
    comando = (f"(Get-NetTCPConnection -LocalPort {porta} -State Listen -ErrorAction SilentlyContinue)"
               ".OwningProcess | Sort-Object -Unique")
    saida = subprocess.run(["powershell", "-NoProfile", "-Command", comando],
                           capture_output=True, text=True).stdout
    return [p.strip() for p in saida.split() if p.strip().isdigit() and p.strip() != "0"]


def reiniciar_dashboard():
    if os.name != "nt":
        anotar("  (não é Windows: dashboard não reiniciado)")
        return
    pids = processos_na_porta(PORTA_DASHBOARD)
    if not pids:
        anotar("  dashboard estava desligado: nada a reiniciar (ao ligar, já lê os dados novos)")
        return
    for pid in pids:
        subprocess.run(["taskkill", "/PID", pid, "/T", "/F"], capture_output=True)
    anotar(f"  dashboard desligado (processo {', '.join(pids)})")
    time.sleep(2)
    subprocess.Popen(f'start "Dashboard Acolhe Aero" /min cmd /k "cd /d {PASTA_DASHBOARD} && npm start"',
                     shell=True)
    anotar("  dashboard ligado de novo em http://localhost:3000"
           " (o Explorar refaz o cache em ~2 min)")


# ---------------------------------------------------------------------------
# Programa principal
# ---------------------------------------------------------------------------
def main():
    global LOG
    parser = argparse.ArgumentParser(description="Atualiza os dados da ANAC se houver novidade.")
    parser.add_argument("--forcar", action="store_true", help="roda tudo mesmo sem novidade")
    parser.add_argument("--so-verificar", action="store_true", help="só mostra o que mudou")
    args = parser.parse_args()

    PASTA_LOGS.mkdir(parents=True, exist_ok=True)
    LOG = open(PASTA_LOGS / f"{datetime.now():%Y-%m-%d_%H%M}.log", "w", encoding="utf-8")
    anotar(f"Atualização automática - {datetime.now():%d/%m/%Y %H:%M}")

    # 1. o que mudou na ANAC?
    anotar("1. Perguntando à ANAC o tamanho de cada arquivo...")
    fontes, erros = vigia_anac.levantar_fontes()
    for e in erros:
        anotar(f"  aviso: {e}")
    if not fontes:
        anotar("Nenhuma fonte da ANAC respondeu. Tento de novo amanhã.")
        return 1
    estado_salvo = json.loads(ARQUIVO_ESTADO.read_text(encoding="utf-8")) if ARQUIVO_ESTADO.exists() else None
    referencia = vigia_anac.referencia_do_pc(fontes, PASTA_BRUTOS, estado_salvo)
    novidades = vigia_anac.comparar(fontes, referencia)
    for f in novidades:
        anotar(f"  NOVO: {f['chave']} (ANAC: {f['data_anac']})")
    if not novidades:
        anotar("  nada novo.")
    if args.so_verificar:
        anotar("Fim (só verificação).")
        return 0
    if not novidades and not args.forcar:
        if estado_salvo is None:
            salvar_estado(referencia)        # 1ª vez: guarda o ponto de partida
        anotar("Fim.")
        return 0

    # Guarda o ponto de partida ANTES de mexer: se algo falhar no meio,
    # amanhã a novidade continua aparecendo e tudo roda de novo.
    if estado_salvo is None:
        salvar_estado(referencia)

    # 2 a 6. guardar, baixar, limpar, carregar, analisar
    anotar("2. Guardando os arquivos que mudaram...")
    guardados = guardar_antigos(novidades)
    if not rodar(PASSOS[0]):
        devolver_antigos(guardados)
        return 1
    faltando = [f["chave"] for f in novidades if not (PASTA_BRUTOS / f["chave"]).exists()]
    if faltando:
        anotar(f"✖ não consegui baixar: {', '.join(faltando)}. Devolvendo os antigos e parando.")
        devolver_antigos(guardados)
        return 1
    for script in PASSOS[1:]:
        if not rodar(script):
            anotar("Parei aqui. Veja o erro acima; depois de corrigir, rode atualizar_dados.bat --forcar.")
            return 1

    # 7. JSON estáticos do dashboard
    anotar("7. Regerando os JSON estáticos do dashboard...")
    gerar_estaticos()

    # 8. dashboard
    anotar("8. Reiniciando o dashboard...")
    reiniciar_dashboard()
    apagar_antigos(guardados)
    referencia.update({f["chave"]: vigia_anac.assinatura(f) for f in fontes})
    salvar_estado(referencia)
    anotar("✔ Tudo atualizado.")
    return 0


if __name__ == "__main__":
    try:
        codigo = main()
    except Exception as erro:
        if LOG:
            anotar(f"✖ erro inesperado: {erro}")
        raise
    sys.exit(codigo)
