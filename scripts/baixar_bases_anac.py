"""
Baixa as bases da ANAC usadas no projeto final
(custo dos atrasos e cancelamentos com passageiros).

Como usar:
    python baixar_bases_anac.py          (ano 2025, o padrão)
    python baixar_bases_anac.py 2024     (outro ano: tudo vai para pastas .../2024)

O que ele faz:
    1. VRA (voo a voo) dos 12 meses do ano configurado.
    2. Dados Estatísticos (todos os anos, arquivo grande).
    3. Reclamações do Consumidor.gov do ano configurado.
    4. Microdados dos Dados Estatísticos (BASICA e COMBINADA de cada mês),
       com passageiros por trecho e por par embarque/desembarque.
    5. Tarifas aéreas domésticas do ano (um arquivo por mês).
    6. Extrai os .txt de dentro dos ZIPs dos microdados.
    7. Cria um recorte menor dos Dados Estatísticos (ano, doméstico, regular).

Arquivos que já existem na pasta são IGNORADOS (não baixa de novo).
Para forçar um novo download, apague o arquivo e rode o script outra vez.

Tudo fica registrado em dados/registro_downloads.csv (data, arquivo, tamanho, link).
Só usa bibliotecas que já vêm com o Python (não precisa instalar nada).
"""

import csv
import http.cookiejar
import io
import os
import re
import shutil
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path

# ---------------------------------------------------------------------------
# CONFIGURAÇÃO (o que você pode mudar)
# ---------------------------------------------------------------------------

# Ano baixado. Padrão 2025; outro ano pela linha de comando
# (python baixar_bases_anac.py 2024) ou pela variável de ambiente ANAC_ANO.
# Quando outro script importa este (vigia_anac, atualizar_dados), vale 2025
# ou o ANAC_ANO: o número da linha de comando só conta se ESTE script for o rodado.
ANO_PADRAO = 2025
if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1].isdigit():
    ANO = int(sys.argv[1])
else:
    ANO = int(os.environ.get("ANAC_ANO") or ANO_PADRAO)

# Ligue/desligue cada etapa (True = faz, False = pula)
BAIXAR_VRA = True
BAIXAR_ESTATISTICOS = True
BAIXAR_CONSUMIDOR = True
BAIXAR_MICRODADOS = True
BAIXAR_TARIFAS = True
EXTRAIR_MICRODADOS = True      # os .txt extraídos podem passar de 1 GB no total
FAZER_RECORTE_ESTATISTICOS = True

# Pasta onde tudo será salvo (fica ao lado deste script)
PASTA_DADOS = Path(__file__).resolve().parent / "dados"

# Endereços da ANAC
URL_BASE = os.environ.get(
    "ANAC_BASE_URL",
    "https://sistemas.anac.gov.br/dadosabertos/Voos%20e%20opera%C3%A7%C3%B5es%20a%C3%A9reas/",
)
URL_DATASAS = os.environ.get(
    "ANAC_DATASAS_URL",
    "https://sas.anac.gov.br/sas/downloads/view/frmDownload",
)

URL_VRA_ANO = URL_BASE + "Voo%20Regular%20Ativo%20(VRA)/{ano}/"
URL_ESTATISTICOS = URL_BASE + "Dados%20Estat%C3%ADsticos%20do%20Transporte%20A%C3%A9reo/Dados_Estatisticos.csv"
URL_CONSUMIDOR = URL_BASE + "Dados%20do%20consumidor.gov/dadosconsumidor{ano}.csv"

TENTATIVAS = 3
TIMEOUT_SEGUNDOS = 180
TAMANHO_BLOCO = 1024 * 256  # 256 KB

# ---------------------------------------------------------------------------
# Pastas
# ---------------------------------------------------------------------------

PASTA_BRUTOS = PASTA_DADOS / "brutos"
PASTA_TRATADOS = PASTA_DADOS / "tratados"
PASTA_VRA = PASTA_BRUTOS / "vra" / str(ANO)
PASTA_ESTATISTICOS = PASTA_BRUTOS / "estatisticos"
PASTA_CONSUMIDOR = PASTA_BRUTOS / "consumidor"
PASTA_MICRO_BASICA = PASTA_BRUTOS / "microdados" / "basica" / str(ANO)
PASTA_MICRO_COMBINADA = PASTA_BRUTOS / "microdados" / "combinada" / str(ANO)
PASTA_TARIFAS = PASTA_BRUTOS / "tarifas" / str(ANO)
ARQUIVO_REGISTRO = PASTA_DADOS / "registro_downloads.csv"

CABECALHO_HTTP = {"User-Agent": "Mozilla/5.0 (projeto academico - download de dados abertos ANAC)"}

# Uma "sessão" com cookies, necessária para o portal DataSAS (que funciona por formulário)
_cookies = http.cookiejar.CookieJar()
SESSAO = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(_cookies))


# ---------------------------------------------------------------------------
# Funções auxiliares
# ---------------------------------------------------------------------------

def titulo(texto):
    print()
    print("=" * 70)
    print(texto)
    print("=" * 70)


def formatar_tamanho(n_bytes):
    if n_bytes is None:
        return "?"
    n = float(n_bytes)
    for unidade in ["B", "KB", "MB", "GB"]:
        if n < 1024:
            return f"{n:.1f} {unidade}"
        n /= 1024
    return f"{n:.1f} TB"


def abrir(url, dados=None):
    """GET (sem dados) ou POST (com dados de formulário), mantendo os cookies."""
    corpo = urllib.parse.urlencode(dados).encode("utf-8") if dados is not None else None
    cabecalhos = dict(CABECALHO_HTTP)
    if corpo is not None:
        cabecalhos["Content-Type"] = "application/x-www-form-urlencoded"
    pedido = urllib.request.Request(url, data=corpo, headers=cabecalhos)
    return SESSAO.open(pedido, timeout=TIMEOUT_SEGUNDOS)


def ja_existe(destino, base, url):
    """Se o arquivo já está na pasta, avisa, registra e devolve True (para pular)."""
    if destino.exists() and destino.stat().st_size > 0:
        print(f"  [já existe, ignorado] {destino.name} ({formatar_tamanho(destino.stat().st_size)})")
        registrar(base, destino, url, destino.stat().st_size, "ja_existia")
        return True
    return False


def registrar(base, arquivo_local, url, tamanho, situacao):
    novo = not ARQUIVO_REGISTRO.exists()
    ARQUIVO_REGISTRO.parent.mkdir(parents=True, exist_ok=True)
    try:
        caminho = str(arquivo_local.relative_to(PASTA_DADOS))
    except ValueError:
        caminho = str(arquivo_local)
    with open(ARQUIVO_REGISTRO, "a", newline="", encoding="utf-8-sig") as f:
        escritor = csv.writer(f, delimiter=";")
        if novo:
            escritor.writerow(["data_hora", "base", "arquivo", "tamanho_bytes", "situacao", "link"])
        escritor.writerow([
            datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            base, caminho,
            tamanho if tamanho is not None else "",
            situacao, url,
        ])


def mostrar_progresso(nome, baixado, total, inicio):
    decorrido = max(time.time() - inicio, 0.001)
    velocidade = baixado / decorrido
    if total:
        pct = baixado / total * 100
        barra = "#" * int(pct // 4)
        texto = (f"  {nome}: [{barra:<25}] {pct:5.1f}%  {formatar_tamanho(baixado)} de "
                 f"{formatar_tamanho(total)}  ({formatar_tamanho(velocidade)}/s)")
    else:
        texto = f"  {nome}: {formatar_tamanho(baixado)}  ({formatar_tamanho(velocidade)}/s)"
    sys.stdout.write("\r" + texto[:110].ljust(110))
    sys.stdout.flush()


def salvar_resposta(resposta, destino, validar=None):
    """Grava a resposta num arquivo temporário e só renomeia no fim (nunca deixa arquivo pela metade)."""
    temporario = destino.with_suffix(destino.suffix + ".parcial")
    total = resposta.headers.get("Content-Length")
    total = int(total) if total else None
    baixado = 0
    inicio = time.time()
    primeiros = b""
    with open(temporario, "wb") as saida:
        while True:
            bloco = resposta.read(TAMANHO_BLOCO)
            if not bloco:
                break
            if len(primeiros) < 64:
                primeiros += bloco[:64]
            saida.write(bloco)
            baixado += len(bloco)
            mostrar_progresso(destino.name, baixado, total, inicio)
    print()
    if total is not None and baixado != total:
        temporario.unlink(missing_ok=True)
        raise IOError(f"download incompleto ({baixado} de {total} bytes)")
    if validar and not validar(primeiros):
        temporario.unlink(missing_ok=True)
        raise IOError("o servidor devolveu uma página em vez do arquivo")
    if destino.exists():
        destino.unlink()
    temporario.rename(destino)
    return baixado


def com_tentativas(funcao, descricao):
    for tentativa in range(1, TENTATIVAS + 1):
        try:
            return funcao()
        except (urllib.error.URLError, IOError, TimeoutError, ConnectionError) as erro:
            print()
            print(f"  [erro] {descricao} - tentativa {tentativa} de {TENTATIVAS}: {erro}")
            if "CERTIFICATE" in str(erro).upper():
                print("  O Python não reconheceu o certificado de segurança do site.")
                print("  Tente atualizar o Python ou fale com o Claude para ajustar.")
                return None
            time.sleep(5 * tentativa)
    return None


def baixar(url, destino, base):
    """Baixa um arquivo por link direto. Pula se ele já existir."""
    destino.parent.mkdir(parents=True, exist_ok=True)
    if ja_existe(destino, base, url):
        return True

    def tarefa():
        with abrir(url) as resposta:
            return salvar_resposta(resposta, destino)

    tamanho = com_tentativas(tarefa, destino.name)
    if tamanho is None:
        registrar(base, destino, url, None, "falhou")
        print(f"  [FALHOU] {destino.name}")
        return False
    registrar(base, destino, url, tamanho, "baixado")
    return True


def listar_links(url_pasta):
    """Lê a listagem de uma pasta do servidor e devolve os links que ela contém."""
    with abrir(url_pasta) as resposta:
        html = resposta.read().decode("utf-8", errors="replace")
    links = re.findall(r'href="([^"]+)"', html)
    return [l for l in links
            if not (l.startswith("?") or l.startswith("/") or l.startswith("..") or "://" in l)]


# ---------------------------------------------------------------------------
# Portal DataSAS (microdados e tarifas) - funciona por formulário
# ---------------------------------------------------------------------------

class LeitorFormulario(HTMLParser):
    """Lê a página do DataSAS: campos ocultos, listas de seleção, botões e linhas da tabela."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.ocultos = {}
        self.selecoes = {}          # nome -> lista de (valor, texto, selecionado)
        self.botoes = []
        self.linhas = []            # lista de (texto da linha, nome do checkbox)
        self._selecao = None
        self._opcao = None
        self._pilha_linhas = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "input":
            tipo = (a.get("type") or "").lower()
            nome = a.get("name")
            if tipo == "hidden" and nome:
                self.ocultos[nome] = a.get("value", "")
            elif tipo == "submit" and nome:
                self.botoes.append(nome)
            elif tipo == "checkbox" and nome and self._pilha_linhas:
                self._pilha_linhas[-1]["checkbox"] = nome
        elif tag == "select":
            self._selecao = a.get("name")
            self.selecoes[self._selecao] = []
        elif tag == "option" and self._selecao:
            self._opcao = {"valor": a.get("value", ""), "texto": "", "selecionado": "selected" in a}
        elif tag == "tr":
            self._pilha_linhas.append({"texto": [], "checkbox": None})

    def handle_endtag(self, tag):
        if tag == "option" and self._opcao is not None and self._selecao:
            o = self._opcao
            self.selecoes[self._selecao].append((o["valor"], o["texto"].strip(), o["selecionado"]))
            self._opcao = None
        elif tag == "select":
            self._selecao = None
        elif tag == "tr" and self._pilha_linhas:
            linha = self._pilha_linhas.pop()
            if linha["checkbox"]:
                self.linhas.append((" ".join(linha["texto"]), linha["checkbox"]))

    def handle_data(self, data):
        if self._opcao is not None:
            self._opcao["texto"] += data
        if self._pilha_linhas:
            self._pilha_linhas[-1]["texto"].append(data.strip())


def ler_pagina(resposta):
    html = resposta.read().decode("utf-8", errors="replace")
    leitor = LeitorFormulario()
    leitor.feed(html)
    return leitor


def campos_formulario(pagina):
    """Monta os dados que o navegador enviaria: campos ocultos + opção marcada de cada lista."""
    dados = dict(pagina.ocultos)
    for nome, opcoes in pagina.selecoes.items():
        if not opcoes:
            continue
        marcada = next((o for o in opcoes if o[2]), opcoes[0])
        dados[nome] = marcada[0]
    return dados


def nome_que_termina(nomes, final):
    return next((n for n in nomes if n.endswith(final)), None)


def datasas_listar(texto_tema, ano):
    """Abre o DataSAS, escolhe o tema e o ano e devolve (dados do formulário, lista de arquivos)."""
    with abrir(URL_DATASAS) as r:
        pagina = ler_pagina(r)

    nome_tema = nome_que_termina(pagina.selecoes, "listTema")
    if not nome_tema:
        raise IOError("não encontrei a lista de temas na página do DataSAS")
    tema = next((v for v, t, _ in pagina.selecoes[nome_tema] if texto_tema.lower() in t.lower()), None)
    if tema is None:
        raise IOError(f"tema '{texto_tema}' não encontrado no DataSAS")

    # 1) troca o tema (a página recarrega sozinha)
    dados = campos_formulario(pagina)
    dados[nome_tema] = tema
    dados["__EVENTTARGET"] = nome_tema
    dados["__EVENTARGUMENT"] = ""
    with abrir(URL_DATASAS, dados) as r:
        pagina = ler_pagina(r)

    # 2) escolhe o ano e clica em "Buscar Arquivos"
    nome_ano = nome_que_termina(pagina.selecoes, "listAno")
    if not nome_ano:
        raise IOError("não encontrei a lista de anos na página do DataSAS")
    anos = [v for v, _, _ in pagina.selecoes[nome_ano]]
    if str(ano) not in anos:
        raise IOError(f"o ano {ano} ainda não está disponível neste tema")
    botao_lista = nome_que_termina(pagina.botoes, "btnListaArquivos") or "ctl00$MainContent$btnListaArquivos"
    dados = campos_formulario(pagina)
    dados[nome_tema] = tema
    dados[nome_ano] = str(ano)
    dados["__EVENTTARGET"] = ""
    dados[botao_lista] = "Buscar Arquivos"
    with abrir(URL_DATASAS, dados) as r:
        pagina = ler_pagina(r)

    arquivos = []
    for texto, checkbox in pagina.linhas:
        achado = re.search(r"[\w\-]+\.(zip|csv|txt)", texto, re.IGNORECASE)
        if achado:
            arquivos.append((achado.group(0), checkbox))

    base = campos_formulario(pagina)
    base[nome_tema] = tema
    base[nome_ano] = str(ano)
    base["__EVENTTARGET"] = ""
    base["_botao_baixar"] = nome_que_termina(pagina.botoes, "btnBaixar") or "ctl00$MainContent$btnBaixar"
    return base, arquivos


def nao_e_pagina_html(primeiros_bytes):
    inicio = primeiros_bytes.lstrip()[:15].lower()
    return not (inicio.startswith(b"<!doctype") or inicio.startswith(b"<html"))


def datasas_baixar(base, checkbox, destino, rotulo):
    """Baixa um arquivo do DataSAS (marca o checkbox e clica em 'Baixar Marcados')."""
    destino.parent.mkdir(parents=True, exist_ok=True)
    if ja_existe(destino, rotulo, URL_DATASAS):
        return True
    dados = {k: v for k, v in base.items() if k != "_botao_baixar"}
    dados[checkbox] = "on"
    dados[base["_botao_baixar"]] = "Baixar Marcados"

    def tarefa():
        with abrir(URL_DATASAS, dados) as resposta:
            return salvar_resposta(resposta, destino, validar=nao_e_pagina_html)

    tamanho = com_tentativas(tarefa, destino.name)
    if tamanho is None:
        registrar(rotulo, destino, URL_DATASAS, None, "falhou")
        print(f"  [FALHOU] {destino.name}")
        return False
    registrar(rotulo, destino, URL_DATASAS, tamanho, "baixado")
    return True


# ---------------------------------------------------------------------------
# Etapas
# ---------------------------------------------------------------------------

def etapa_vra():
    url_ano = URL_VRA_ANO.format(ano=ANO)
    try:
        pastas_mes = [l for l in listar_links(url_ano) if l.endswith("/")]
    except Exception as erro:
        print(f"  [erro] não consegui ler a lista de meses: {erro}")
        return 0, 0
    print(f"  {len(pastas_mes)} meses encontrados no servidor")
    ok = total = 0
    for pasta in sorted(pastas_mes):
        nome_pasta = urllib.parse.unquote(pasta).strip("/")
        numero = re.match(r"(\d{1,2})", nome_pasta)
        numero = int(numero.group(1)) if numero else None
        url_mes = url_ano + pasta
        if numero:
            destino_previsto = PASTA_VRA / f"VRA_{ANO}_{numero:02d}.csv"
            if ja_existe(destino_previsto, "VRA", url_mes):
                ok += 1
                total += 1
                continue
        try:
            arquivos = [l for l in listar_links(url_mes) if l.lower().endswith(".csv")]
        except Exception as erro:
            print(f"  [erro] não consegui abrir {nome_pasta}: {erro}")
            total += 1
            continue
        for arquivo in arquivos:
            total += 1
            nome_local = f"VRA_{ANO}_{numero:02d}.csv" if numero else urllib.parse.unquote(arquivo)
            if baixar(url_mes + arquivo, PASTA_VRA / nome_local, "VRA"):
                ok += 1
    return ok, total


def etapa_estatisticos():
    destino = PASTA_ESTATISTICOS / "Dados_Estatisticos_completo.csv"
    return (1 if baixar(URL_ESTATISTICOS, destino, "Dados Estatisticos") else 0), 1


def etapa_consumidor():
    destino = PASTA_CONSUMIDOR / f"consumidor_{ANO}.csv"
    return (1 if baixar(URL_CONSUMIDOR.format(ano=ANO), destino, "Consumidor.gov") else 0), 1


def etapa_datasas(texto_tema, rotulo, escolher_pasta):
    """Lista os arquivos do tema/ano no DataSAS e baixa os que ainda não existem."""
    try:
        base, arquivos = com_tentativas(lambda: datasas_listar(texto_tema, ANO), "listar arquivos") or (None, [])
    except IOError as erro:
        print(f"  [erro] {erro}")
        return 0, 1
    if base is None or not arquivos:
        print("  [erro] não consegui obter a lista de arquivos do DataSAS")
        return 0, 1
    print(f"  {len(arquivos)} arquivos disponíveis para {ANO}")
    ok = 0
    for nome, checkbox in arquivos:
        pasta = escolher_pasta(nome)
        if pasta is None:
            continue
        if datasas_baixar(base, checkbox, pasta / nome.upper(), rotulo):
            ok += 1
    return ok, len(arquivos)


def etapa_microdados():
    def pasta(nome):
        n = nome.upper()
        if n.startswith("BASICA"):
            return PASTA_MICRO_BASICA
        if n.startswith("COMBINADA"):
            return PASTA_MICRO_COMBINADA
        return None
    return etapa_datasas("Microdados", "Microdados", pasta)


def etapa_tarifas():
    return etapa_datasas("Passageiros Domésticos", "Tarifas domesticas", lambda nome: PASTA_TARIFAS)


def extrair_zip(caminho_zip, pasta_destino):
    """Os ZIPs do DataSAS têm outro ZIP dentro; extrai o(s) .txt/.csv lá de dentro."""
    extraidos = []

    def extrair_de(arquivo_zip):
        for membro in arquivo_zip.infolist():
            nome = Path(membro.filename).name
            if not nome:
                continue
            if nome.lower().endswith(".zip"):
                with arquivo_zip.open(membro) as interno:
                    extrair_de(zipfile.ZipFile(io.BytesIO(interno.read())))
            elif nome.lower().endswith((".txt", ".csv")):
                destino = pasta_destino / nome.lower()
                if destino.exists() and destino.stat().st_size > 0:
                    print(f"  [já existe, ignorado] {destino.name}")
                else:
                    temporario = destino.with_suffix(destino.suffix + ".parcial")
                    with arquivo_zip.open(membro) as origem, open(temporario, "wb") as saida:
                        shutil.copyfileobj(origem, saida, TAMANHO_BLOCO)
                    temporario.rename(destino)
                    print(f"  [extraído] {destino.name} ({formatar_tamanho(destino.stat().st_size)})")
                extraidos.append(destino)

    with zipfile.ZipFile(caminho_zip) as z:
        extrair_de(z)
    return extraidos


def etapa_extrair():
    ok = total = 0
    for pasta in [PASTA_MICRO_BASICA, PASTA_MICRO_COMBINADA]:
        zips = sorted({p for p in pasta.iterdir() if p.is_file() and p.suffix.lower() == ".zip"})
        for caminho in zips:
            total += 1
            try:
                if extrair_zip(caminho, pasta):
                    ok += 1
            except zipfile.BadZipFile:
                print(f"  [erro] {caminho.name} não é um ZIP válido. Apague e rode de novo.")
    if total == 0:
        print("  [pulado] nenhum ZIP de microdados encontrado")
    return ok, total


def detectar_codificacao(caminho):
    with open(caminho, "rb") as f:
        amostra = f.read(2_000_000)
    try:
        amostra.decode("utf-8")
        return "utf-8-sig"
    except UnicodeDecodeError:
        return "latin-1"


def etapa_recorte():
    origem = PASTA_ESTATISTICOS / "Dados_Estatisticos_completo.csv"
    destino = PASTA_TRATADOS / f"estatisticos_{ANO}_domestico_regular.csv"
    if not origem.exists():
        print("  [pulado] o arquivo completo não foi baixado")
        return 0, 1
    if destino.exists() and destino.stat().st_mtime >= origem.stat().st_mtime:
        print(f"  [já existe, ignorado] {destino.name}")
        return 1, 1

    PASTA_TRATADOS.mkdir(parents=True, exist_ok=True)
    codificacao = detectar_codificacao(origem)
    lidas = gravadas = 0
    with open(origem, "r", encoding=codificacao, newline="") as entrada, \
         open(destino, "w", encoding="utf-8-sig", newline="") as saida:
        leitor = csv.reader(entrada, delimiter=";")
        escritor = csv.writer(saida, delimiter=";")
        cabecalho = None
        for linha in leitor:   # a 1ª linha é "Atualizado em: ...", o cabeçalho vem depois
            if "ANO" in [c.strip().upper() for c in linha]:
                cabecalho = [c.strip() for c in linha]
                break
        if cabecalho is None:
            print("  [erro] não encontrei o cabeçalho com a coluna ANO")
            return 0, 1
        nomes = [c.upper() for c in cabecalho]
        i_ano, i_nat, i_grupo = nomes.index("ANO"), nomes.index("NATUREZA"), nomes.index("GRUPO_DE_VOO")
        escritor.writerow(cabecalho)
        for linha in leitor:
            lidas += 1
            if len(linha) <= max(i_ano, i_nat, i_grupo):
                continue
            if (linha[i_ano].strip() == str(ANO)
                    and linha[i_nat].strip().upper().startswith("DOM")
                    and linha[i_grupo].strip().upper() == "REGULAR"):
                escritor.writerow(linha)
                gravadas += 1
            if lidas % 500_000 == 0:
                sys.stdout.write(f"\r  {lidas:,} linhas lidas, {gravadas:,} no recorte".replace(",", "."))
                sys.stdout.flush()
    print()
    print(f"  {lidas:,} linhas lidas, {gravadas:,} gravadas no recorte".replace(",", "."))
    registrar("Recorte estatisticos", destino, "(gerado a partir do arquivo completo)",
              destino.stat().st_size, "gerado")
    return (1 if gravadas > 0 else 0), 1


# ---------------------------------------------------------------------------
# Programa principal
# ---------------------------------------------------------------------------

def main():
    print(f"Download das bases da ANAC - ano {ANO}")
    print(f"Destino: {PASTA_DADOS}")
    print("Arquivos que já existem serão ignorados.")
    inicio = time.time()

    for pasta in [PASTA_VRA, PASTA_ESTATISTICOS, PASTA_CONSUMIDOR, PASTA_MICRO_BASICA,
                  PASTA_MICRO_COMBINADA, PASTA_TARIFAS, PASTA_TRATADOS]:
        pasta.mkdir(parents=True, exist_ok=True)

    etapas = [
        (BAIXAR_VRA, f"VRA (voo a voo) - {ANO}", "VRA", etapa_vra),
        (BAIXAR_ESTATISTICOS, "Dados Estatísticos (todos os anos, ~360 MB)", "Dados Estatísticos", etapa_estatisticos),
        (BAIXAR_CONSUMIDOR, f"Reclamações Consumidor.gov - {ANO}", "Consumidor.gov", etapa_consumidor),
        (BAIXAR_MICRODADOS, f"Microdados BASICA e COMBINADA - {ANO}", "Microdados", etapa_microdados),
        (BAIXAR_TARIFAS, f"Tarifas aéreas domésticas - {ANO}", "Tarifas", etapa_tarifas),
        (EXTRAIR_MICRODADOS, "Extração dos microdados (ZIP -> TXT)", "Extração microdados", etapa_extrair),
        (FAZER_RECORTE_ESTATISTICOS, f"Recorte dos Dados Estatísticos ({ANO}, doméstico, regular)",
         "Recorte estatísticos", etapa_recorte),
    ]
    ativas = [e for e in etapas if e[0]]
    resultados = {}
    for i, (_, descricao, nome, funcao) in enumerate(ativas, 1):
        titulo(f"{i}/{len(ativas)}  {descricao}")
        resultados[nome] = funcao()

    titulo("RESUMO")
    tudo_ok = True
    for nome, (ok, total) in resultados.items():
        certo = ok == total and total > 0
        tudo_ok = tudo_ok and certo
        print(f"  {'OK ' if certo else '!! '} {nome}: {ok} de {total}")
    print(f"\n  Tempo total: {(time.time() - inicio) / 60:.1f} min")
    print(f"  Registro dos downloads: {ARQUIVO_REGISTRO}")
    if not tudo_ok:
        print("\n  Algo falhou. Rode o script de novo: o que já foi baixado é ignorado.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\nInterrompido. Rode de novo para continuar de onde parou.")
