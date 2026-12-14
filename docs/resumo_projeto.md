# Projeto final – Analista de Dados
## Custos com passageiros causados por atrasos e cancelamentos (dados ANAC, 2025)

Resumo do que foi feito e decidido até 11/12/2026, para continuar o trabalho num projeto do Claude.

---

## 1. Contexto

- Projeto final de um curso de analista de dados: escolher uma base, responder perguntas de negócio e apresentar com storytelling (e, se possível, um dashboard que se atualiza sozinho).
- Base escolhida: **dados abertos da ANAC (aviação civil brasileira)**. Antes também foi cogitado o Backblaze Drive Stats (HDs).
- O projeto **não pode ser só exploração de dados**: precisa resolver um problema de uma empresa.
- O usuário não programa. O Claude escreve os scripts (Python) e explica como rodar.

---

## 2. Problema de negócio

**Cliente (fictício, aprovado pelo professor):** Acolhe Aero, terceirizada contratada pelas companhias para cuidar dos passageiros em atrasos (alimentação, hospedagem, transporte). Diretora: Marina Duarte. Azul, Gol e Latam são os clientes-alvo. Briefing: `visual/briefing_cliente.html`.

**Problema:** a empresa quer reduzir os gastos com passageiros causados por atrasos e cancelamentos.

**Escopo dos gastos (decidido):** só custos com o passageiro.
- Alimentação
- Hospedagem (com transporte de ida e volta)
- Realocação em outra companhia

**Fora do escopo:**
- Custos de aeronave e tripulação (combustível, hora extra etc.)
- Processos judiciais e indenizações (decidido retirar; são difíceis de ligar a um voo específico)
- Efeito cascata na malha aérea e conexões perdidas (vão para "limitações")

### Perguntas definidas pelo usuário
1. Quanto a empresa gasta com atrasos?
2. Onde ocorrem esses gastos, por segmento de gasto?
3. Onde cada segmento pode melhorar?
4. Quanto poderia ser economizado com cada melhoria?
5. Qual o impacto de cada melhoria? (satisfação do cliente)
6. Quais companhias têm mais atrasos? (adicionada 09/12)
7. Quais aeroportos têm mais atrasos, separados por companhia? (adicionada 09/12)

Premissas das perguntas 6 e 7 (definidas pela cliente no briefing):
- Atraso medido em três réguas: > 15 min (padrão ANAC de pontualidade), > 2 h, e cancelamentos.
- Mostrar número absoluto **e** taxa (atrasados ÷ voos programados), porque as companhias têm volumes diferentes.
- Aeroporto = aeroporto de **origem**; top 10 por companhia; só aeroportos com ≥ 1.000 partidas da companhia no ano.
- Ambas são **fato** (medido no VRA).

### Direção (confirmada)
Para não depender demais de estimativas, o **resultado principal** passa a ser a contagem de **eventos que geram obrigação legal** (voos acima de 2h, acima de 4h e cancelamentos), que é um **fato** medido no VRA. O valor em **reais** entra só no fim, num slide de premissas, como ordem de grandeza (piso–teto).

Frase-problema sugerida:
> "A companhia X precisa reduzir o número de voos e passageiros que ultrapassam os limites da Resolução 400, porque cada um deles gera custo obrigatório."

### Níveis de confiança dos dados (para deixar claro na apresentação)
| Nível | Exemplos |
|---|---|
| Fato (medido) | horários previsto/real, atrasos, cancelamentos, justificativas, rotas, reclamações, passageiros por trecho (microdados) |
| Estimativa com base oficial | passageiros de voos cancelados (média da rota) |
| Premissa | custo do voucher e do hotel, se houve pernoite |

---

## 3. Regras legais (Resolução ANAC 400/2016)

Alterada pela **Resolução 813/2026**, em vigor desde **26/10/2026**. Os dados de 2025 seguem a regra **antiga**; citar a mudança no slide de premissas.

| Gatilho | Obrigação |
|---|---|
| Atraso > 1h | Comunicação (valia em 2025; **revogada** pela 813/2026) |
| Atraso > 2h | Alimentação |
| Atraso > 4h | Hospedagem + transporte, **se houver pernoite** |
| Atraso > 4h, cancelamento, interrupção ou preterição | Passageiro escolhe: reacomodação (inclusive em outra companhia), reembolso integral ou outro meio de transporte |

Pontos importantes:
- A assistência é devida **mesmo com mau tempo / força maior**. A divisão "causa evitável × não evitável" **não muda o custo de assistência**, mas mostra **onde a empresa consegue agir**.
- Quem mora na cidade: a empresa pode dar só o transporte (sem hotel).
- Se o passageiro escolhe reembolso ou remarcação para outra data, a empresa pode suspender a assistência.
- Na regra nova, prestar assistência não significa reconhecer responsabilidade (assistência ≠ indenização).
- Conferir o texto oficial (arts. 21, 26 e 27) antes da apresentação. O Claude não é advogado.

**Regras no modelo:**
- Atraso = `Partida Real` − `Partida Prevista` (VRA)
- Atraso > 2h → alimentação
- Atraso > 4h → alimentação + hotel (se pernoite) + possível realocação
- Cancelado → tratado como atraso > 4h
- Pernoite (premissa): voo cancelado ou com mais de 4h de atraso cuja partida (real, ou prevista se cancelado) caiu entre 21h e 6h, na **hora local do aeroporto de origem** (ver seção 4, fusos horários)

---

## 4. Bases de dados

Todas do portal da ANAC. **2025 está completo** nas bases principais.

| Base | Para quê | Onde |
|---|---|---|
| **VRA** (Voo Regular Ativo) | Base central: voo a voo, previsto × real, situação, justificativa | `sistemas.anac.gov.br/dadosabertos/.../Voo Regular Ativo (VRA)/2025/` (uma pasta por mês) |
| **Dados Estatísticos** (mensal) | Passageiros por empresa/rota/mês | `.../Dados Estatísticos do Transporte Aéreo/Dados_Estatisticos.csv` (~360 MB, todos os anos) |
| **Microdados BASICA** | Passageiros **reais por trecho** de cada voo | DataSAS: `sas.anac.gov.br/sas/downloads/`, tema "Microdados" |
| **Microdados COMBINADA** | Passageiros por **par embarque → desembarque** dentro do mesmo voo | DataSAS, tema "Microdados" |
| **Tarifas domésticas** | Custo de realocar em outra companhia (tarifa média da rota/mês) | DataSAS, tema "Tarifas Transporte Aéreo Passageiros Domésticos" |
| **Consumidor.gov** | Reclamações (pergunta 5) | `.../Dados do consumidor.gov/dadosconsumidor2025.csv` |
| **Demonstrações contábeis** | Verificar se há conta de assistência a passageiros, para validar o total | `.../Operador Aéreo/` (pasta de demonstrações contábeis) |
| **Percentuais de atrasos e cancelamentos** | Conferir se os números calculados batem com os da ANAC | `.../Voos e operações aéreas/` |

Referências internacionais (só para validar as premissas de custo):
- Universidade de Westminster, valores de referência de custo de atraso (padrão na Europa)
- Estudo Steer para a Comissão Europeia (2020): divide os custos em assistência, reembolso/realocação e indenização

### Colunas confirmadas (abertas nos arquivos reais)

**VRA:** `ICAO Empresa Aérea`, `Número Voo`, `Código Autorização DI`, `Código Tipo Linha`, `ICAO Aeródromo Origem`, `ICAO Aeródromo Destino`, `Partida Prevista`, `Partida Real`, `Chegada Prevista`, `Chegada Real`, `Situação Voo` (REALIZADO/CANCELADO), `Código Justificativa`.
- Separador `;`; a 1ª linha é "Atualizado em: ...", e o cabeçalho vem na 2ª.
- **Fuso horário (confirmado 11/12 nos metadados da ANAC):** os 4 horários (partida/chegada prevista/real) estão em **horário de Brasília**, mesmo para voos de Manaus, Cuiabá ou Rio Branco. Em 2025 não houve horário de verão.
  - Atraso (real − previsto) e duração do voo **não mudam**: os dois lados estão no mesmo relógio.
  - Hora do dia **muda**: picos, pernoite e "voo mais tarde no mesmo dia" precisam da hora local. Diferença para Brasília: Noronha +1h; AM, MT, MS, RO, RR −1h; AC e oeste do AM (Tabatinga, Eirunepé) −2h.
  - Virada de ano: nenhum voo cai em 2024 no horário local; o recorte de 2025 segue o da ANAC (Brasília).
- Os significados de DI e Tipo Linha estão no documento de descrição de variáveis, na página "Histórico de Voos" da ANAC.

**Dados Estatísticos:** `EMPRESA_SIGLA`, `ANO`, `MES`, `AEROPORTO_DE_ORIGEM_SIGLA`, `AEROPORTO_DE_DESTINO_SIGLA`, `NATUREZA`, `GRUPO_DE_VOO`, `PASSAGEIROS_PAGOS`, `PASSAGEIROS_GRATIS`, `DECOLAGENS`, `ASSENTOS`, entre outras.

**Microdados BASICA (um registro por trecho voado):** `sg_empresa_icao`, `nr_voo`, `dt_referencia`, `ds_grupo_di`, `ds_natureza_etapa`, `hr_partida_real`, `dt_partida_real`, `sg_icao_origem`, `sg_icao_destino`, `nr_etapa`, `nr_assentos_ofertados`, `nr_passag_pagos`, `nr_passag_gratis`, `nr_decolagem`, entre outras. Só traz horários **reais**.

**Microdados COMBINADA (por par embarque/desembarque):** `sg_empresa_icao`, `nr_voo`, `dt_referencia`, `sg_icao_origem`, `sg_icao_destino`, `nr_etapa`, `nr_escala_destino`, `cd_cotran`/`ds_cotran` (ex.: DESEMBARQUE, CONEXÃO DOMÉSTICO, CONEXÃO INTERNACIONAL), `nr_passag_pagos`, `nr_passag_gratis`.
- O significado exato de `ds_cotran` foi deduzido pelo nome e pelos valores. **Confirmar no dicionário da ANAC.**

**Consumidor.gov:** `Nome Fantasia`, `Ano Abertura`, `Mês Abertura`, `Grupo Problema`, `Problema`, `Avaliação Reclamação`, `Nota do Consumidor`, `UF`, `Cidade` (do consumidor, não do aeroporto).
- Problemas relevantes: "Atraso de voo", "Cancelamento de voo", "Falta de acesso a comunicação, alimentação, acomodação e/ou traslado..." e "Falta de informação sobre atraso, cancelamento ou interrupção de voo".
- **Não informa voo nem rota**: a ligação só pode ser feita por empresa + mês.

---

## 5. Junções entre as bases

| Junção | Chave | Resultado |
|---|---|---|
| VRA + Microdados BASICA | empresa + nº do voo + data + origem + destino | passageiros reais de cada trecho (só voos realizados) |
| VRA + Microdados COMBINADA | empresa + nº do voo + data | grupos de passageiros por embarque/desembarque, para evitar dupla contagem |
| VRA + Dados Estatísticos | empresa + origem + destino + ano/mês | média de passageiros por voo = (pagos + grátis) ÷ decolagens; usada para **voos cancelados** |
| VRA + Tarifas | origem + destino + ano/mês | custo estimado de realocação |
| VRA + VRA (com ela mesma) | mesma rota, mesmo dia | após um cancelamento: havia voo próprio (realocação barata) ou só de concorrente (realocação cara)? |
| VRA (agregado) + Consumidor.gov | empresa + ano/mês | taxa de reclamação por mil passageiros afetados |
| Modelo + Demonstrações contábeis | empresa + ano | validar o total estimado (se a conta existir) |

Cuidados:
- O nº do voo no VRA tem zeros à esquerda ("0820"); nos microdados, não ("3223"). Normalizar antes de juntar.
- O Consumidor.gov usa o nome da empresa. Tabela de-para: "Latam Airlines (Tam)" → TAM, "Gol Linhas Aéreas" → GLO, "Azul Linhas Aéreas" → AZU.
- Usar a **partida prevista** para a data (voo cancelado não tem partida real).
- Filtrar voos domésticos e regulares.

---

## 6. Escalas e dupla contagem (discussão resolvida)

- O mesmo número de voo pode aparecer várias vezes no mesmo dia porque **voos com escala** usam um único número, e o VRA registra **cada trecho numa linha**.
- Problema: um passageiro que fica a bordo em dois trechos atrasados seria contado duas vezes. Em geral, o atraso do 2º trecho é o mesmo atraso do 1º, carregado adiante (mesmo avião).
- **Solução:** os microdados COMBINADA dizem quantos passageiros foram de cada origem a cada destino dentro do voo. Contar **por grupo de passageiros** (par embarque/desembarque) e aplicar o **maior atraso** entre os trechos em que estavam a bordo. Assim, cada passageiro entra uma vez só.
- Voos **cancelados** não aparecem nos microdados; para eles continua valendo a média da rota (Dados Estatísticos).
- Conexões perdidas (troca de voo) ficam fora do modelo, como limitação ("custo provavelmente subestimado").

---

## 7. Pergunta 5 (satisfação) via reclamações

1. Filtrar no Consumidor.gov os problemas ligados a atraso, cancelamento e falta de assistência; só Latam, Gol e Azul.
2. Contar reclamações por empresa e mês (3 × 12 = 36 pontos).
3. Calcular os passageiros afetados por empresa e mês no VRA (atraso > 2h ou cancelado).
4. Taxa = reclamações ÷ passageiros afetados × 1.000. Fazer também um gráfico de dispersão e calcular a correlação.
5. Impacto de uma melhoria = passageiros afetados evitados × taxa.

Cuidados: defasagem (a reclamação vem semanas depois; testar o mesmo mês e o mês seguinte); poucos pontos (é correlação, não causa); só uma pequena parte dos afetados reclama.

---

## 8. Scripts criados

Ambiente do usuário: Windows, pasta `F:\dados`, Python 3.14 (há um `.venv`). Os scripts criam a pasta `dados` ao lado deles (`F:\dados\dados\...`).

### `baixar_bases_anac.py` (versão atual)
- Baixa: VRA 2025 (12 meses), Dados Estatísticos completos, Consumidor.gov 2025, Microdados BASICA e COMBINADA 2025 (24 ZIPs, DataSAS), Tarifas domésticas 2025 (DataSAS).
- Extrai os `.txt` dos ZIPs dos microdados (ZIP dentro de ZIP).
- Gera um recorte: `tratados/estatisticos_2025_domestico_regular.csv` (só filtro: ano 2025, doméstico, regular; sem junção).
- **Ignora arquivos que já existem.** Para baixar de novo, apagar o arquivo.
- Registra cada download em `dados/registro_downloads.csv` (data e hora, para o slide de premissas).
- Etapas podem ser ligadas e desligadas no início do script (`BAIXAR_TARIFAS`, `EXTRAIR_MICRODADOS` etc.).
- Só usa bibliotecas que vêm com o Python.

Estrutura de pastas:
```
dados/
├── brutos/          (originais da ANAC, nunca alterados)
│   ├── vra/2025/
│   ├── estatisticos/
│   ├── consumidor/
│   ├── microdados/basica/2025/
│   ├── microdados/combinada/2025/
│   └── tarifas/2025/
├── tratados/        (arquivos filtrados, limpos ou juntados)
├── analises/        (saídas das verificações)
└── registro_downloads.csv
```

### `limpar_dados.py` (passo 1, organizado em funções em 09/12)
- Lê os brutos e grava em `dados/tratados/`: `vra_2025_limpo.csv`, `vra_2025_suspeitos.csv`, `pax_trecho_2025.csv`, `pax_grupos_2025.csv`, `pax_medio_rota_mes.csv`, `tarifa_media_rota_mes.csv`, `reclamacoes_2025.csv`, `relatorio_limpeza.csv` (funil de linhas para o slide).
- Funil do VRA (rodada de 11/12): 1.006.113 linhas → AZU/GLO/TAM 839.467 → domésticos 789.209 → regulares 772.761 → sem duplicatas 772.751 → **771.451 voos válidos** (379 com data corrigida, 1.300 suspeitos fora da análise).
- Eventos: 2h a 4h = 5.176; acima de 4h = 1.394; cancelados = 11.663.
- **11/12 – fusos horários:** nova função `adicionar_fuso_local()`. A UF de cada aeroporto vem do recorte dos Dados Estatísticos; exceções fixas no topo do script (SBFN +1, SBTT −2, SWEI −2, SBUY −1). Colunas novas: `fuso_origem` (0, −1, −2 ou +1), `partida_prevista_local`, `partida_real_local`, `data_local`.
  - Agora em hora/dia **local**: `hora_prevista`, pernoite (`gera_hospedagem`), `ordem_no_dia`, `voos_no_dia_origem`, `tem_voo_proprio_depois`.
  - Continuam em **Brasília**: `partida_prevista`/`partida_real`, `data_ref` (chave com os microdados e o calendário), `mes`, `ano_mes`, `dia_semana`.
  - Resultado: 38.191 voos (5%) saem fora do horário de Brasília (733.260 no fuso 0, 33.894 no −1, 2.504 no −2, 1.793 no +1); 0 voos sem UF. Pernoite passou de 2.446 para **2.443 voos** (14 entraram, 17 saíram).
- **11/12 – tarifas corrigidas:** a partir de março/2025 a ANAC trocou os nomes das colunas das tarifas (`nr_ano_referencia`, `sg_icao_origem`, `nr_tarifa`...) e o formato do número ("1234.56" em vez de "1.234,56"). Antes só jan e fev entravam (645 mil voos sem tarifa). Agora `ler_arquivos_tarifas()` renomeia as colunas e `converter_tarifa()` lê os dois formatos: 65.843 linhas rota × mês, 294 voos sem tarifa no mês.
- Backups: `limpar_dados_original.py` (antes da organização), `limpar_dados_antes_fuso.py` e `limpar_dados_antes_tarifas.py`.

### `carregar_mysql.py` (passo 2)
- Recria o banco `anac_projeto` (MySQL local) a partir dos tratados: `fato_voo` + dimensões empresa, aeroporto (com cidade do cadastro de aeródromos da ANAC, desde 09/12) e calendário, mais tabelas de apoio e a view `vw_evento_completo`.
- **11/12:** `fato_voo` e `vw_evento_completo` ganharam `fuso_origem`, `partida_prevista_local` e `partida_real_local`; `hora_prevista` agora é a hora local. Conferido no banco: contagem por fuso igual à do CSV e pernoite somando 2.443.
- Rodar sempre com a `.venv` ativa (`.venv\Scripts\activate`), senão falta o `mysql.connector`.
- Backups: `carregar_mysql_original.py` e `carregar_mysql_antes_fuso.py`.

### `analisar_dados.py` (passo 3, 11/12)
- Lê o banco `anac_projeto` e responde às 7 perguntas. Ordem para rodar: `limpar_dados.py` → `carregar_mysql.py` → `analisar_dados.py` (~2 min).
- Grava no MySQL: tabelas `res_*` (uma ou duas por pergunta + `res_conferencia_anac` + `res_passageiro_uma_vez`), `premissa` (piso/provável/teto com fonte, companhia sozinha × com Acolhe), `analise_voo` (1 linha por voo: `pax_unico`, passageiros por segmento e custos) e a view `vw_analise_voo` (vw_evento_completo + analise_voo; é a que o dashboard deve ler).
- Grava em `dados/analises/passo3/`: um CSV por tabela (`;` e vírgula decimal) e `respostas_passo3.xlsx`. Cópia da rodada de teste em `/mnt/project-files/analises/passo3/`.
- Custo em dois níveis: `cia_*`/`acolhe_*` = obrigação legal (100% de uso); `cia_real_*`/`acolhe_real_*` = realista (× taxa de uso). Hospedagem: residentes só transporte. `res_q4_economia_empresa` tem a coluna `nivel` (realista / obrigacao_legal); Q2, Q3 e alvos da Q4 usam o realista provável.
- Passageiro conta 1 vez: voos com escala (8.348) comparados com a COMBINADA; nos 6.837 que batem, cada grupo embarque→desembarque vai para o trecho de pior atraso. Diferença pequena: 2.198.648 → 2.198.358 afetados.
- Mapa visual: artifact "Mapa das análises ANAC" (fonte `visual/mapa_analises/index.html`).

### `verificar_voos_repetidos.py`
- Procura empresa + nº do voo + dia repetidos no VRA e classifica:
  - `ESCALAS_ENCADEADAS`: trechos em sequência (normal)
  - `TRECHOS_DIFERENTES`: trechos diferentes, fora de sequência
  - `TRECHO_REPETIDO`: mesmo trecho 2+ vezes (suspeito; ex.: CANCELADO + REALIZADO pode ser um atraso registrado de novo, e não um cancelamento)
- Se a pasta padrão estiver vazia, procura os CSVs do VRA sozinho; também aceita a pasta como argumento.
- Gera `dados/analises/voos_repetidos_mesmo_dia.csv` e `voos_repetidos_resumo.csv`.
- Precisa do pandas (`python -m pip install pandas`, de preferência dentro do `.venv`).

---

## 9. Pendências / próximos passos (atualizado 11/12)

Feito: bases baixadas; limpeza com regra de confiança e fusos; banco MySQL; junção VRA + microdados; passageiro contado 1 vez nas escalas; premissas de custo com fonte; respostas às 7 perguntas; conferência com a ANAC (±2 p.p. ok); direção e cliente fictício aprovados.

- [x] Gustavo rodou os 3 scripts em 11/12; resultados iguais aos da rodada de teste.
- [ ] **Gustavo:** rodar só `analisar_dados.py` de novo (versão com custo realista: taxa de uso e residentes). Para o Excel sair: `python -m pip install openpyxl` com a `.venv` ativa.
- [ ] Passo 4 (14/12): dashboard em Node.js lendo `vw_analise_voo` e as tabelas `res_*` (filtros: companhia, mês, aeroporto, rota, faixa de horário, segmento).
- [ ] Passo 4: slides (≤ 15 min), com uma página por companhia (volume, onde dói, quanto economiza) e o slide de premissas.
- [ ] Opcional: conferir no painel oficial da ANAC os percentuais de 2025 (hoje a comparação usa os números da ANAC publicados pela imprensa).
- [ ] Opcional: verificar no painel de demonstrações contábeis se existe conta de assistência a passageiros.
- [ ] Opcional: confirmar `ds_cotran`/`nr_escala_destino` no dicionário dos microdados (a leitura usada bateu com 6.837 voos com escala).

## 9b. Resultados do passo 3 (rodada de teste de 11/12, dados de 2025)

| | Azul | Gol | Latam | Três |
|---|---|---|---|---|
| Voos programados | 282.230 | 225.475 | 263.746 | 771.451 |
| Atraso > 15 min (% programados) | 13,6% | 12,7% | **17,1%** | |
| Atraso > 2 h | **1,22%** | 0,84% | 0,46% | |
| Cancelados | 1,61% | 1,17% | **1,70%** | |
| Passageiros afetados (> 2 h ou cancelado) | 769 mil | 589 mil | 840 mil | 2,2 mi (2,1%) |
| Custo **realista** da cia sozinha, R$ mi/ano (piso–teto) | 51–207 | 32–126 | 54–217 | 137–550 (provável **312**) |
| Custo se 100% usassem (obrigação legal), provável | 147 | 90 | 154 | 391 |
| Economia provável com a Acolhe (realista) | R$ 57 mi | R$ 37 mi | R$ 67 mi | R$ 161 mi (51%) |

- 67% dos afetados são **estimados** (voos cancelados, média da rota).
- Piores aeroportos (> 15 min): Latam em Guarulhos (27,8%), Gol em Guarulhos (20,4%), Azul em Campinas e Confins (15%).
- Hotel é problema da noite e madrugada; alimentação e realocação, da tarde. Dezembro foi o pior mês.
- Reclamações: correlação 0,81–0,89 com afetados no mesmo mês; Azul tem mais reclamações por afetado (11,2 por mil).
- Conferência ANAC: pontualidade (chegada ≤ 30 min) e regularidade dentro de 0,26 ponto.
- Recomendações (economia realista provável/ano): Latam em Guarulhos R$ 17 mi; Azul em Campinas R$ 12 mi; Latam em Congonhas R$ 10 mi; Gol em Congonhas R$ 7 mi.
- **Lei × prática (11/12, pedido do Gustavo):** a Res. 400 obriga a companhia a oferecer a assistência mesmo sem pedido, mas na prática nem todos usam. Custo realista = obrigação × taxa de uso de alimentação e hotel (30% / 60% / 100%; referências: AirHelp/YouGov 2019, só 5% dos brasileiros conhecem bem os direitos; Eurobarômetro, 49% dos viajantes aéreos da UE). Realocação não muda (a escolha já está nos 10–30%).
- **Residentes:** quem mora na cidade de origem recebe só transporte, sem hotel. Residentes = 50% (metade ida, metade volta) × (1 − % em conexão no aeroporto, da COMBINADA). Ex.: Santos Dumont 50%, Congonhas 36%, Guarulhos 25%, Campinas 23%. De 300 mil passageiros com direito a hospedagem, 183 mil precisam de hotel. Tabela `res_residentes_aeroporto`.
- Premissas (R$/passageiro): refeição 35/50/65 (Kantar 2025; ABBT 2024); hotel 250/350/444 (teto = diária média nacional HotelInvest/FOHB 1º sem/2025); transporte 40/80/120; 10/20/30% pedem realocação × tarifa média ANAC. Acolhe: refeição −25%, hotel −30%, transporte −50%, realocação 0 quando há voo próprio mais tarde no dia.

## 10. Limitações (para o slide)

- Conexões perdidas e efeito cascata na malha não são modelados.
- Voos cancelados usam a média de passageiros da rota.
- Pernoite e custos unitários são premissas.
- Reclamações só se ligam por empresa/mês (não por voo ou rota).
- Datas (`data_ref`, mês, dia da semana) seguem o horário de Brasília, como a ANAC entrega; só a hora do dia e o pernoite usam a hora local. Afeta poucos voos perto da meia-noite (964 mudam de dia no relógio local).
- A ANAC revisa os dados periodicamente; registrar a data do download.
- Regra legal de 2025 ≠ regra atual (Resolução 813/2026).
- Cancelamento avisado com antecedência não gera assistência no aeroporto, mas o VRA não diz quando houve o aviso: o modelo trata todo cancelamento como no dia (custo provavelmente superestimado nos cancelados).
- Economia com a Acolhe é bruta: não desconta o preço do contrato.
- Taxa de uso e fração de residentes são premissas (não há dado público de quantos passageiros recebem a assistência).
- Conferência com a ANAC usa os percentuais publicados pela imprensa (Melhores Destinos, Panrotas), não o arquivo oficial.

## 11. Roteiro da apresentação (rascunho)

Gancho (casos reais: Southwest em dez/2022, cerca de US$ 800 milhões; Delta/CrowdStrike em 2024, cerca de US$ 500 milhões) → problema da companhia X → regras da Resolução 400 → dados e limpeza (problemas encontrados) → onde e por que acontecem os eventos → passageiros afetados → custo estimado (premissas, piso–teto) → reclamações → recomendações (rotas e horários a priorizar) → dashboard → limitações e próximos passos.
