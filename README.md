<p align="center">
  <img src="visual/logo_acolhe_aero.png" alt="Logo Acolhe Aero" width="260">
</p>

# Quanto custa um passageiro esperando no aeroporto?

**Projeto final do curso de Análise de Dados** · dados abertos da ANAC, ano de 2025

Quando um voo atrasa mais de 2 horas ou é cancelado, a **Resolução ANAC 400** obriga a companhia aérea a cuidar do passageiro: comida, hotel, transporte e um novo voo. Este projeto mede, voo a voo, quantas vezes isso aconteceu em 2025 na **Azul, Gol e Latam**, onde e quando acontece, quanto custa e quanto daria para economizar.

**Ver on-line:** [gustavotoigo-max.github.io/acolhe-aero-analise-portifolio](https://gustavotoigo-max.github.io/acolhe-aero-analise-portifolio/) (dashboard, mapa do projeto e briefing da cliente)

![Tela inicial do dashboard](docs/imagens/previa_inicio.png)

---

## O cliente (fictício)

A **Acolhe Aero** é uma empresa inventada para o projeto (aprovada pelo professor). Ela seria contratada pelas companhias aéreas para atender os passageiros nos atrasos, com uma equipe em cada aeroporto. Para vender o serviço, a diretora de Operações precisa saber:

| # | Pergunta |
|---|---|
| P1 | Quanto as companhias gastam com passageiros por causa de atrasos e cancelamentos? |
| P2 | Quais companhias atrasam mais? |
| P3 | Quais aeroportos atrasam mais, por companhia? |
| P4 | Onde e em que horário aparece cada tipo de gasto (alimentação, hotel, realocação)? |
| P5 | Mais passageiros afetados geram mais reclamações? |
| P6 | Onde cada tipo de gasto pode melhorar? |
| P7 | Quanto se economiza com cada melhoria? |

O briefing completo do cliente está em [`visual/briefing_cliente.html`](visual/briefing_cliente.html).

---

## Principais resultados

| | Azul | Gol | Latam | Total |
|---|---|---|---|---|
| Voos programados | 282 mil | 225 mil | 264 mil | **771 mil** |
| Atraso acima de 15 min | 13,6% | 12,7% | **17,1%** | |
| Atraso acima de 2 h | **1,22%** | 0,84% | 0,46% | |
| Cancelados | 1,61% | 1,17% | **1,70%** | |
| Passageiros afetados (> 2 h ou cancelado) | 769 mil | 589 mil | 840 mil | **2,2 milhões** |
| Custo provável por ano (estimativa) | R$ 117 mi | R$ 72 mi | R$ 123 mi | **R$ 312 mi** |
| Economia provável com a Acolhe Aero | R$ 57 mi | R$ 37 mi | R$ 67 mi | **R$ 161 mi (51%)** |

- **A Latam atrasa mais, mas a Azul tem mais atrasos longos**, que são os que geram custo.
- **Guarulhos é o ponto mais crítico**: 27,8% dos voos da Latam e 20,4% dos da Gol saem com mais de 15 min de atraso.
- **Hotel é problema da noite e da madrugada**; alimentação e realocação, da tarde. Dezembro foi o pior mês.
- **Reclamações acompanham os atrasos**: correlação de 0,81 a 0,89 entre passageiros afetados e reclamações no Consumidor.gov no mesmo mês.
- **Onde agir primeiro** (economia provável por ano): Latam em Guarulhos (R$ 17 mi), Azul em Campinas (R$ 12 mi), Latam em Congonhas (R$ 10 mi), Gol em Congonhas (R$ 7 mi).
- **Conferência**: as taxas de pontualidade e regularidade calculadas ficaram a menos de 0,3 ponto dos números divulgados pela ANAC.

> **Fato x estimativa.** Atrasos, cancelamentos e passageiros vêm medidos nos dados da ANAC (fato). Os valores em reais usam premissas de preço (refeição, diária de hotel, tarifa) e mostram uma faixa de piso a teto. As premissas e as fontes estão na tabela [`analises/passo3/premissa.csv`](analises/passo3/premissa.csv) e na aba "Premissas" do dashboard.

![Dashboard comparando as três companhias](docs/imagens/previa_comparar.png)

---

## Como o projeto funciona

Os dados passam por quatro etapas, cada uma com uma ferramenta:

```mermaid
flowchart LR
    A["Portal da ANAC<br/>voos, passageiros,<br/>tarifas, reclamações"] --> B["1. Limpeza<br/>Python<br/>limpar_dados.py"]
    B --> C["2. Banco de dados<br/>MySQL<br/>carregar_mysql.py"]
    C --> D["3. Análises<br/>Python<br/>analisar_dados.py"]
    D --> C
    C --> E["4. API<br/>Node.js<br/>servidor.js"]
    E --> F["Dashboard<br/>no navegador"]
```

| Etapa | O que faz, em palavras simples |
|---|---|
| **1. Limpeza** | Lê os arquivos da ANAC (cerca de 1 milhão de voos), fica só com voos domésticos regulares da Azul, Gol e Latam, corrige datas erradas, separa os suspeitos, ajusta o fuso horário de cada aeroporto e junta com o número real de passageiros de cada voo. |
| **2. Banco de dados** | Guarda tudo num banco MySQL organizado: uma tabela de voos ligada a tabelas de companhias, aeroportos e calendário. |
| **3. Análises** | Responde às 7 perguntas e grava as respostas no banco (tabelas `res_*`) e em CSV/Excel. Conta cada passageiro uma vez só, mesmo em voos com escala. |
| **4. API + dashboard** | Um pequeno servidor em Node.js lê o banco e entrega os números para uma página web com gráficos, organizada como uma história em 6 capítulos. |

Mapas visuais de cada etapa (abra no navegador):

- [`visual/mapa_limpeza.html`](visual/mapa_limpeza.html): como os dados foram limpos
- [`visual/modelo_banco.html`](visual/modelo_banco.html): como o banco está organizado
- [`visual/mapa_analises/index.html`](visual/mapa_analises/index.html): como cada pergunta foi respondida
- [`visual/mapa_funcoes_scripts/index.html`](visual/mapa_funcoes_scripts/index.html): o que cada parte dos scripts faz
- [`visual/fusos_horarios.html`](visual/fusos_horarios.html): por que o fuso horário importa
- [`apresentacao/mapa_projeto_anac.html`](apresentacao/mapa_projeto_anac.html): o projeto inteiro num mapa

### Bases da ANAC usadas

| Base | Para quê |
|---|---|
| VRA (Voo Regular Ativo) | Cada voo: horário previsto e real, cancelado ou não |
| Microdados (BASICA e COMBINADA) | Passageiros reais de cada trecho, inclusive em escalas |
| Dados Estatísticos | Média de passageiros por rota (para voos cancelados) |
| Tarifas domésticas | Preço médio da passagem, para estimar a realocação |
| Consumidor.gov | Reclamações de passageiros |

---

## O que tem em cada pasta

```
├── scripts/        Python: download, limpeza, carga no MySQL, análises e atualização automática
├── analises/       Respostas das 7 perguntas (CSV e Excel)
├── dashboard/      API em Node.js + página do dashboard
├── visual/         Logo, identidade visual, briefing e mapas de cada etapa
├── apresentacao/   Mapa do projeto e roteiro em PDF
├── docs/           Resumo completo do projeto e imagens deste README
├── site/           Página inicial do site no GitHub Pages
└── .github/        Robôs do GitHub: publicam o site e vigiam a ANAC
```

Os dados brutos da ANAC não estão aqui porque ocupam vários GB; eles são públicos no portal de dados abertos da ANAC.

---

## Como rodar no seu computador (Windows)

**Você vai precisar de:** Python 3, MySQL 8 e Node.js 22 ou mais novo.

1. **Prepare o Python.** Na pasta do projeto, crie o ambiente e instale as bibliotecas:
   ```
   python -m venv .venv
   .venv\Scripts\activate
   python -m pip install pandas numpy mysql-connector-python openpyxl
   ```
2. **Instale o MySQL** seguindo [`scripts/instalar_mysql.md`](scripts/instalar_mysql.md). Os scripts não guardam senha: antes de rodá-los, informe a sua senha do MySQL no mesmo Prompt de Comando com `set MYSQL_SENHA=sua_senha` (o usuário padrão é `root`; para outro, use `set MYSQL_USUARIO=nome`).
3. **Coloque os dados da ANAC** em `scripts/dados/brutos/` (os scripts procuram a pasta `dados` ao lado deles) (estrutura descrita em [`docs/resumo_projeto.md`](docs/resumo_projeto.md)).
4. **Rode os três scripts, nesta ordem:**
   ```
   python scripts/limpar_dados.py
   python scripts/carregar_mysql.py
   python scripts/analisar_dados.py
   ```
5. **Configure o dashboard.** Na pasta `dashboard`, copie `config.env.exemplo` para `config.env` e escreva uma senha qualquer em `DB_SENHA=` (será a senha do usuário só de leitura que o dashboard usa).
6. **Ligue o dashboard** com dois cliques:
   - `1_preparar.bat` (só na primeira vez): baixa as bibliotecas e cria o usuário só de leitura no MySQL
   - `2_iniciar_dashboard.bat`: abre o dashboard em http://localhost:3000
   - `3_abrir_tunel.bat` (opcional): gera um link temporário para outras pessoas verem pela internet

O passo a passo com desenhos está em [`dashboard/COMO_USAR.html`](dashboard/COMO_USAR.html).

---

## Atualização automática (todo dia)

```mermaid
flowchart LR
    A[ANAC] -->|tamanho e data de cada arquivo| V["☁ Vigia no GitHub Actions<br/>13h, todo dia"]
    V -->|mudou algo| I[Aviso no GitHub<br/>+ automacao/estado_fontes.json]
    A -->|mesma conferência| P["🖥 Agendador do Windows<br/>14h, todo dia"]
    P -->|mudou algo| S[baixar → limpar → carregar → analisar]
    S --> D[Dashboard reiniciado]
```

- **Na nuvem:** [`.github/workflows/vigia_anac.yml`](.github/workflows/vigia_anac.yml) roda [`scripts/vigia_anac.py`](scripts/vigia_anac.py), que pergunta à ANAC o tamanho (portal de dados abertos) ou a data e o tamanho (DataSAS) dos 51 arquivos de 2025. Se algo mudou, guarda o levantamento em `automacao/` e abre um aviso (issue).
- **No PC:** o MySQL não fica na internet, então a carga roda no próprio computador. `scripts/agendar_atualizacao.bat` (uma vez) cria a tarefa no Agendador do Windows, que chama `scripts/atualizar_dados.bat` todo dia. Ele confere a ANAC, baixa só o que mudou, roda os três scripts e reinicia o dashboard. Log em `dados/automacao/`.
- `atualizar_dados.bat --so-verificar` só mostra o que mudou; `--forcar` roda tudo mesmo sem novidade.

![Aba Explorar voos do dashboard](docs/imagens/previa_explorar.png)

---

## Limitações

- Conexões perdidas e o efeito cascata na malha aérea não entram no cálculo.
- Passageiros de voos cancelados são estimados pela média da rota (67% dos afetados).
- Preços, pernoite e a parte dos passageiros que de fato usa a assistência são premissas.
- Reclamações só podem ser ligadas por companhia e mês, não por voo.
- A economia com a Acolhe Aero é bruta: não desconta o preço do contrato.
- Os dados de 2025 seguem a Resolução 400 antiga; a Resolução 813/2026 mudou algumas regras.

---

*A Acolhe Aero é uma empresa fictícia criada para este projeto. Fonte dos dados: Agência Nacional de Aviação Civil (ANAC), dados abertos.*
