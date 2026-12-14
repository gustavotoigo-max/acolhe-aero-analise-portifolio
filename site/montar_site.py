"""
montar_site.py - monta a pasta _site que vai para o GitHub Pages
==================================================================

Usado pelo robô .github/workflows/pages.yml. Pode rodar no PC também:
    python site/montar_site.py

O que faz:
    1. copia a página inicial (site/), o mapa do projeto (apresentacao/),
       os materiais de cada etapa (visual/) e o dashboard (dashboard/pages/)
    2. em cada página (menos o dashboard, que tem a barra própria) coloca:
         - as fontes Nunito e o arquivo marca.css (identidade Acolhe Aero)
         - a barra do topo com o logo, o botão "← Página inicial" e as abas

    site/index.html ─┐
    apresentacao/  ──┼──► _site/ ──► + barra e marca.css em cada .html ──► Pages
    visual/        ──┤
    dashboard/pages ─┘   (sem barra: o dashboard já tem o link "Portfólio")
"""
import html
import re
import shutil
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
SAIDA = RAIZ / "_site"

FONTES = ('<link rel="preconnect" href="https://fonts.googleapis.com">'
          '<link href="https://fonts.googleapis.com/css2?family=Nunito:wght@700;800'
          '&family=Nunito+Sans:wght@400;600;700&display=swap" rel="stylesheet">')

# Abas da barra: (chave, texto, caminho a partir da raiz do site)
ABAS = [
    ("inicio", "Início", "index.html"),
    ("dashboard", "Dashboard", "dashboard/"),
    ("mapa", "Mapa do projeto", "apresentacao/mapa_projeto_anac.html"),
    ("briefing", "Briefing da cliente", "visual/briefing_cliente.html"),
    ("sobre", "Sobre", "sobre.html"),
    ("sep", "", ""),
    ("limpeza", "1 Limpeza", "visual/mapa_limpeza.html"),
    ("banco", "2 Banco", "visual/modelo_banco.html"),
    ("analises", "3 Análises", "visual/mapa_analises/index.html"),
    ("scripts", "Scripts", "visual/mapa_funcoes_scripts/index.html"),
    ("fusos", "Fusos", "visual/fusos_horarios.html"),
]

# Qual aba fica acesa em cada página
PAGINAS = {
    "index.html": "inicio",
    "sobre.html": "sobre",
    "apresentacao/mapa_projeto_anac.html": "mapa",
    "visual/briefing_cliente.html": "briefing",
    "visual/mapa_limpeza.html": "limpeza",
    "visual/modelo_banco.html": "banco",
    "visual/mapa_analises/index.html": "analises",
    "visual/mapa_funcoes_scripts/index.html": "scripts",
    "visual/fusos_horarios.html": "fusos",
}

# Versões antigas que não vão para o site
FORA = ["visual/antigo", "visual/mapa_mental.html"]


def copiar():
    """Passo 1: copia tudo para _site/."""
    if SAIDA.exists():
        shutil.rmtree(SAIDA)
    SAIDA.mkdir()
    for arq in ["index.html", "sobre.html", "marca.css", "logo.png", "icone.png"]:
        shutil.copy(RAIZ / "site" / arq, SAIDA / arq)
    shutil.copytree(RAIZ / "site" / "sobre", SAIDA / "sobre")
    shutil.copytree(RAIZ / "apresentacao", SAIDA / "apresentacao")
    shutil.copytree(RAIZ / "visual", SAIDA / "visual")
    for item in FORA:
        alvo = SAIDA / item
        if alvo.is_dir():
            shutil.rmtree(alvo)
        elif alvo.exists():
            alvo.unlink()
    painel = RAIZ / "dashboard" / "pages"
    if (painel / "index.html").exists():
        shutil.copytree(painel, SAIDA / "dashboard")
    else:  # ainda não publicado pelo 4_publicar_pages.bat
        (SAIDA / "dashboard").mkdir()
        shutil.copy(RAIZ / "site" / "dashboard_em_breve.html", SAIDA / "dashboard" / "index.html")
    (SAIDA / ".nojekyll").touch()


def barra(pagina, prefixo):
    """HTML da barra do topo. prefixo = caminho até a raiz do site ("", "../", "../../")."""
    abas = []
    for chave, texto, caminho in ABAS:
        if chave == "sep":
            abas.append('<span class="aa-sep"></span>')
            continue
        classe = ' class="ativa" aria-current="page"' if chave == pagina else ""
        abas.append(f'<a href="{prefixo}{caminho}"{classe}>{html.escape(texto)}</a>')
    voltar = "" if pagina == "inicio" else f'<a class="aa-voltar" href="{prefixo}index.html">← Página inicial</a>'
    return (f'<div class="aa-barra">'
            f'<div class="aa-topo"><a class="aa-marca" href="{prefixo}index.html">'
            f'<img src="{prefixo}logo.png" alt="Acolhe Aero"><span><b>Atrasos, cancelamentos e custos com passageiros</b>'
            f'<small>Portfólio · projeto final de Análise de Dados · ANAC 2025</small></span></a>{voltar}</div>'
            f'<nav class="aa-abas" aria-label="Páginas do portfólio">{"".join(abas)}</nav></div>')


def marcar():
    """Passo 2: coloca fontes, marca.css e barra em cada página."""
    for rel, pagina in PAGINAS.items():
        arq = SAIDA / rel
        if not arq.exists():
            print("  (faltou)", rel)
            continue
        prefixo = "../" * rel.count("/")
        s = arq.read_text(encoding="utf-8")
        s = re.sub(r"<html\b", f'<html data-pagina="{pagina}"', s, count=1)
        cabeca = f'{FONTES}<link rel="icon" href="{prefixo}icone.png"><link rel="stylesheet" href="{prefixo}marca.css">'
        s = s.replace("</head>", cabeca + "</head>", 1)
        s = re.sub(r"(<body\b[^>]*>)", lambda m: m.group(1) + barra(pagina, prefixo), s, count=1)
        arq.write_text(s, encoding="utf-8")
        print("  ok", rel)


if __name__ == "__main__":
    copiar()
    marcar()
    print("Site montado em", SAIDA)
