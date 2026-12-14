/*
================================================================================
 explorar_memoria.js  -  deixa o "Explorar voos" rápido
================================================================================

 POR QUE EXISTE
   A aba Explorar soma os ~771 mil voos de 2025 a cada clique. No MySQL isso
   passa pela view vw_analise_voo, que junta 6 tabelas voo a voo: alguns
   segundos por clique.

 O QUE FAZ
   Quando o servidor liga, lê a view UMA vez (numa passada, em segundo plano) e
   guarda só as colunas que o Explorar usa, em listas compactas na memória.
   Depois cada clique soma essas listas no próprio Node: milissegundos.

      MySQL (vw_analise_voo)                Node (memória, ~60 MB)
      ┌──────────────────────┐  1 vez       ┌─────────────────────────────┐
      │ 771 mil voos × 6 JOIN│ ───────────▶ │ empresa  mes  origem  ...   │
      └──────────────────────┘  ao ligar    │ cancelado  pax  custos ...  │
                                            └──────────────┬──────────────┘
                                         cada clique:      │ filtra + soma
                                                           ▼
                                                 mesmo JSON de antes

   Depois da 1ª leitura, guarda uma cópia em arquivo (pasta cache/). Nas
   próximas vezes que o servidor ligar, lê o arquivo (1-2 s) em vez do MySQL,
   desde que as tabelas não tenham sido recriadas (o analisar_dados.py recria;
   aí o servidor percebe pela data de criação e lê o MySQL de novo).

      1ª vez:   MySQL ──(~1-2 min)──▶ memória ──▶ cache/explorar.bin
      depois:   cache/explorar.bin ──(1-2 s)──▶ memória

   Enquanto a leitura não termina, a rota /api/explorar responde
   { carregando: true, pct } e a aba mostra o progresso. Se a leitura
   falhar, a rota volta a somar direto no MySQL (lento, mas funciona). Rodou o analisar_dados.py de novo? Reinicie o
   servidor para ler os dados novos.

 QUEM CHAMA QUEM
   servidor.js ── iniciar() ──▶ carregar(pool)          (ao ligar)
   servidor.js ── /api/explorar ──▶ pronto() ? consultar(filtros) : SQL

 VÁRIOS ANOS
   Cada ano tem a sua "memória" e o seu arquivo de cache:
     2025 (padrão)  cache/explorar.bin       (o módulo em si: require("./explorar_memoria"))
     2024           cache/explorar_2024.bin  (criarMemoria("explorar_2024"), feito pelo anos.js)
   Os outros anos só são lidos quando alguém escolhe o ano na página.
================================================================================
*/

const fs = require("fs");
const path = require("path");

const EMPRESAS = ["AZU", "GLO", "TAM"];
const PASTA_CACHE = path.join(__dirname, "cache");
const VERSAO_CACHE = 3;                                       // subir se mudar o formato do arquivo
const CENARIOS = ["piso", "provavel", "teto"];
const NIVEIS = { realista: "_real", obrigacao_legal: "" };   // nível -> pedaço do nome da coluna

// Colunas de custo guardadas: total da cia e total com Acolhe, 2 níveis × 3 cenários
const COLUNAS_CUSTO = [];
for (const pre of Object.values(NIVEIS))
  for (const c of CENARIOS) COLUNAS_CUSTO.push(`cia${pre}_total_${c}`, `acolhe${pre}_total_${c}`);

// Custo por tipo de gasto (cenário provável), nos 2 níveis: usado nas abas 4 e 6
// quando o filtro "Custo" está em "Obrigação legal" (as tabelas res_* só têm o realista)
const SEGMENTOS = ["alimentacao", "hospedagem", "realocacao"];
const COLUNAS_SEGMENTO = [];
for (const pre of Object.values(NIVEIS))
  for (const q of ["cia", "acolhe"])
    for (const sg of SEGMENTOS) COLUNAS_SEGMENTO.push(`${q}${pre}_${sg}_provavel`);

// Colunas de texto viram números (índice numa lista de nomes) para ocupar pouco
const DIMENSOES = ["empresa", "origem", "destino", "rota", "faixa_horaria", "nome_dia_semana"];

/**
 * Cria uma "memória" do Explorar (uma por ano). Tudo o que vem abaixo, até o
 * fim da função, é a mesma lógica de antes; só que cada ano tem a sua cópia.
 *   nome = "explorar" (2025) ou "explorar_2024" ... (nome do arquivo de cache)
 */
function criarMemoria(nome = "explorar") {
const ARQ_DADOS = path.join(PASTA_CACHE, `${nome}.bin`);     // números (todas as colunas, uma após a outra)
const ARQ_INFO = path.join(PASTA_CACHE, `${nome}.json`);     // assinatura, nº de voos, nomes, ordem das colunas

let dados = null;   // preenchido por carregar(); null = ainda não pronto
// Situação da leitura, mostrada na aba enquanto carrega:
//   { fase: "carregando" | "pronto" | "erro", voos lidos, total esperado, erro }
const situacao = { fase: "carregando", voos: 0, total: 0, erro: null };

/** Lista que cresce sozinha e guarda números compactos (Float64Array). */
function novaColuna() { return { v: new Float64Array(1 << 16), n: 0 }; }
function empurrar(col, x) {
  if (col.n === col.v.length) { const maior = new Float64Array(col.v.length * 2); maior.set(col.v); col.v = maior; }
  col.v[col.n++] = x;
}

/**
 * "Assinatura" do banco: data de criação das tabelas que alimentam a view.
 * O analisar_dados.py e o carregar_mysql.py fazem DROP + CREATE, então se
 * algum deles rodou de novo a assinatura muda e o arquivo de cache é ignorado.
 */
async function assinaturaDoBanco(pool) {
  const [linhas] = await pool.query(
    `SELECT table_name AS t, create_time AS c FROM information_schema.tables
      WHERE table_schema = DATABASE()
        AND table_name IN ('analise_voo', 'fato_voo', 'dim_aeroporto', 'dim_calendario', 'dim_empresa')
      ORDER BY table_name`);
  // Conferência extra (o MySQL 8 pode guardar a data de criação em cache por até 24 h):
  // quantidade de voos e soma de duas colunas de custo da analise_voo (tabela simples, ~1 s)
  let conferencia = null;
  try {
    const [[c]] = await pool.query(
      "SELECT COUNT(*) AS n, ROUND(SUM(cia_real_total_provavel)) AS a, ROUND(SUM(acolhe_total_teto)) AS b FROM analise_voo");
    conferencia = [Number(c.n), Number(c.a), Number(c.b)];
  } catch { /* sem analise_voo (teste): fica só a data */ }
  return JSON.stringify({ v: VERSAO_CACHE, tabelas: linhas.map((l) => [l.t, String(l.c)]), conferencia });
}

/** Tenta ler o cache em arquivo. Devolve true se serviu (assinatura igual). */
function lerCache(assinatura) {
  try {
    const info = JSON.parse(fs.readFileSync(ARQ_INFO, "utf8"));
    if (info.assinatura !== assinatura) return false;
    const bruto = fs.readFileSync(ARQ_DADOS);
    // copia para um bloco novo de memória (Float64Array exige posição múltipla de 8)
    const bloco = bruto.buffer.slice(bruto.byteOffset, bruto.byteOffset + bruto.byteLength);
    if (bloco.byteLength !== info.n * 8 * info.colunas.length) return false;
    const cols = {};
    info.colunas.forEach((k, j) => { cols[k] = new Float64Array(bloco, j * info.n * 8, info.n); });
    const nomes = {};
    for (const [d, lista] of Object.entries(info.nomes)) nomes[d] = { lista, indice: new Map(lista.map((v, i) => [v, i])) };
    dados = { n: info.n, cols, nomes };
    return true;
  } catch {
    return false;                                // sem arquivo ou arquivo estragado: lê do MySQL
  }
}

/** Grava o cache em arquivo (se falhar, só avisa: o dashboard segue funcionando). */
function gravarCache(assinatura) {
  try {
    fs.mkdirSync(PASTA_CACHE, { recursive: true });
    const colunas = Object.keys(dados.cols);
    const saida = fs.openSync(ARQ_DADOS, "w");
    for (const k of colunas) fs.writeSync(saida, new Uint8Array(dados.cols[k].buffer, dados.cols[k].byteOffset, dados.cols[k].byteLength));
    fs.closeSync(saida);
    const nomes = Object.fromEntries(Object.entries(dados.nomes).map(([d, t]) => [d, t.lista]));
    fs.writeFileSync(ARQ_INFO, JSON.stringify({ assinatura, n: dados.n, colunas, nomes }));
    console.log("  Explorar voos: cópia salva em cache/ (da próxima vez liga em poucos segundos).");
  } catch (erro) {
    console.error("  (não consegui salvar o cache do Explorar:", erro.message + ")");
  }
}

/**
 * Lê a view numa passada só e monta as colunas na memória.
 * Não trava o servidor: roda em segundo plano depois que ele liga.
 */
async function carregar(pool) {
  const inicio = Date.now();
  // 1) tenta o arquivo de cache
  let assinatura = null;
  try { assinatura = await assinaturaDoBanco(pool); } catch { /* sem assinatura: não usa nem grava cache */ }
  if (assinatura && lerCache(assinatura)) {
    situacao.fase = "pronto"; situacao.voos = dados.n;
    console.log(`✔ Explorar voos: ${dados.n.toLocaleString("pt-BR")} voos lidos do cache em ${((Date.now() - inicio) / 1000).toFixed(1)} s.`);
    return;
  }
  console.log("  Explorar voos: lendo os voos do MySQL (só na 1ª vez ou após rodar o analisar_dados.py; ~1-2 min)...");
  // 2) não deu: lê do MySQL
  const nomes = Object.fromEntries(DIMENSOES.map((d) => [d, { lista: [], indice: new Map() }]));
  const codigo = (d, valor) => {
    const t = nomes[d];
    if (!t.indice.has(valor)) { t.indice.set(valor, t.lista.length); t.lista.push(valor); }
    return t.indice.get(valor);
  };
  const cols = {};
  for (const k of ["mes", ...DIMENSOES, "cancelado", "atrasado_15", "atrasado_2h",
    "pax_transportados", "pax_alimentacao", "pax_hospedagem", "pax_realocacao", ...COLUNAS_CUSTO, ...COLUNAS_SEGMENTO]) cols[k] = novaColuna();

  const sql = `
    SELECT mes, empresa, origem, destino, rota, faixa_horaria, nome_dia_semana, cancelado,
           (cancelado = 0 AND atraso_min > 15)  AS atrasado_15,
           (faixa IN ('2h_a_4h', 'acima_4h'))   AS atrasado_2h,
           pax_unico AS pax_transportados, pax_alimentacao_unico AS pax_alimentacao, pax_hospedagem_unico AS pax_hospedagem,
           pax_realocacao_unico  AS pax_realocacao, ${[...COLUNAS_CUSTO, ...COLUNAS_SEGMENTO].join(", ")}
      FROM vw_analise_voo
     WHERE empresa IN ('AZU', 'GLO', 'TAM')`;

  try {
    // Quantos voos esperar (só para mostrar a % na tela)
    try {
      const [[{ total }]] = await pool.query("SELECT COUNT(*) AS total FROM analise_voo");
      situacao.total = Number(total);
    } catch { situacao.total = 0; }               // sem a contagem, a tela só não mostra a %
    // Lê a view numa passada só, linha a linha ("stream"): não precisa caber tudo
    // de uma vez na memória e o MySQL percorre os voos uma única vez.
    const conexao = await pool.getConnection();
    try {
      const fluxo = conexao.connection.query(sql).stream({ highWaterMark: 5000 });
      for await (const l of fluxo) {
        empurrar(cols.mes, l.mes);
        for (const d of DIMENSOES) empurrar(cols[d], codigo(d, l[d]));
        for (const k of ["cancelado", "atrasado_15", "atrasado_2h", "pax_transportados", "pax_alimentacao", "pax_hospedagem", "pax_realocacao", ...COLUNAS_CUSTO, ...COLUNAS_SEGMENTO])
          empurrar(cols[k], Number(l[k]) || 0);
        situacao.voos = cols.mes.n;
        if (situacao.voos % 100000 === 0) console.log(`  Explorar voos: ${situacao.voos.toLocaleString("pt-BR")} voos lidos...`);
      }
    } finally {
      conexao.release();
    }
  } catch (erro) {
    situacao.fase = "erro"; situacao.erro = erro.message;
    throw erro;
  }
  const n = cols.mes.n;
  const final = {};
  for (const [k, c] of Object.entries(cols)) final[k] = c.v.subarray(0, n);
  dados = { n, cols: final, nomes };
  situacao.fase = "pronto";
  if (assinatura) gravarCache(assinatura);
  console.log(`✔ Explorar voos: ${n.toLocaleString("pt-BR")} voos na memória em ${((Date.now() - inicio) / 1000).toFixed(0)} s (cliques agora são instantâneos).`);
}

/** true quando a leitura terminou. */
function pronto() { return dados !== null; }

/**
 * Mesmo resultado da consulta SQL da rota /api/explorar.
 *   f = { empresa, mes, origem, destino, faixa_horaria, por, nivel, cenario, comparar }
 *   por = nome da coluna de agrupamento (mes, empresa, origem, destino, rota, faixa_horaria, nome_dia_semana)
 */
function consultar(f) {
  const { n, cols, nomes } = dados;
  // filtros de texto -> código numérico (-2 = valor que não existe: nenhum voo passa)
  const cod = (d, valor) => (valor == null ? -1 : nomes[d].indice.has(valor) ? nomes[d].indice.get(valor) : -2);
  const fEmp = cod("empresa", f.empresa), fOri = cod("origem", f.origem), fDes = cod("destino", f.destino);
  const fFaixa = cod("faixa_horaria", f.faixa_horaria);
  const fMes = f.mes || -1;
  const pre = NIVEIS[f.nivel] ?? "_real";
  const custoCia = cols[`cia${pre}_total_${f.cenario}`], custoAcolhe = cols[`acolhe${pre}_total_${f.cenario}`];
  const colPor = cols[f.por];
  const emp = cols.empresa;

  const novo = () => ({ voos: 0, cancelados: 0, atrasados_15min: 0, atrasados_2h: 0,
    pax_transportados: 0, pax_afetados: 0, pax_hospedagem: 0, pax_realocacao: 0, custo_cia: 0, custo_acolhe: 0 });
  const somar = (a, i) => {
    a.voos++; a.cancelados += cols.cancelado[i]; a.atrasados_15min += cols.atrasado_15[i];
    a.atrasados_2h += cols.atrasado_2h[i]; a.pax_transportados += cols.pax_transportados[i];
    a.pax_afetados += cols.pax_alimentacao[i];
    a.pax_hospedagem += cols.pax_hospedagem[i]; a.pax_realocacao += cols.pax_realocacao[i];
    a.custo_cia += custoCia[i]; a.custo_acolhe += custoAcolhe[i];
  };
  const total = novo();
  const grupos = new Map();            // código do grupo -> somas
  const gruposEmp = new Map();         // "grupo|empresa" -> somas (só no Comparar)

  for (let i = 0; i < n; i++) {
    if (fEmp !== -1 && emp[i] !== fEmp) continue;
    if (fMes !== -1 && cols.mes[i] !== fMes) continue;
    if (fOri !== -1 && cols.origem[i] !== fOri) continue;
    if (fDes !== -1 && cols.destino[i] !== fDes) continue;
    if (fFaixa !== -1 && cols.faixa_horaria[i] !== fFaixa) continue;
    somar(total, i);
    const g = colPor[i];
    if (!grupos.has(g)) grupos.set(g, novo());
    somar(grupos.get(g), i);
    if (f.comparar) {
      const k = g + "|" + emp[i];
      if (!gruposEmp.has(k)) gruposEmp.set(k, novo());
      somar(gruposEmp.get(k), i);
    }
  }

  // código -> nome original (mes já é número)
  const nomeGrupo = (g) => (f.por === "mes" ? g : nomes[f.por].lista[g]);
  const arred = (o) => { o.custo_cia = Math.round(o.custo_cia * 100) / 100; o.custo_acolhe = Math.round(o.custo_acolhe * 100) / 100; return o; };
  let lista = [...grupos.entries()].map(([g, s]) => ({ grupo: nomeGrupo(g), ...arred(s), _g: g }));
  lista.sort(f.por === "mes" ? (a, b) => a.grupo - b.grupo : (a, b) => b.custo_cia - a.custo_cia);
  lista = lista.slice(0, 31);
  let gruposEmpresa = [];
  if (f.comparar) {
    const escolhidos = new Set(lista.map((l) => l._g));
    gruposEmpresa = [...gruposEmp.entries()]
      .map(([k, s]) => { const [g, e] = k.split("|").map(Number); return { g, grupo: nomeGrupo(g), empresa: nomes.empresa.lista[e], ...arred(s) }; })
      .filter((x) => escolhidos.has(x.g))
      .map(({ g, ...resto }) => resto);
  }
  lista = lista.map(({ _g, ...resto }) => resto);
  return { total: arred(total), grupos: lista, grupos_empresa: gruposEmpresa };
}

/**
 * Soma colunas por companhia + uma dimensão (usado nas abas 4 e 6, nível obrigação legal).
 *   empresa : "AZU" | "GLO" | "TAM" | null (= as três)
 *   dim     : "origem" | "rota" | "mes" | "nome_dia_semana" | "faixa_horaria"
 *   colunas : nomes das colunas a somar (ex.: "cia_alimentacao_provavel"); "voos" conta os voos
 * Devolve lista de { empresa, valor, <coluna>: soma, ... }.
 */
function agrupar(empresa, dim, colunas) {
  const { n, cols, nomes } = dados;
  const fEmp = empresa == null ? -1 : nomes.empresa.indice.has(empresa) ? nomes.empresa.indice.get(empresa) : -2;
  const colDim = cols[dim], emp = cols.empresa;
  const somas = new Map();
  for (let i = 0; i < n; i++) {
    if (fEmp !== -1 && emp[i] !== fEmp) continue;
    const k = emp[i] * 1e6 + colDim[i];
    let a = somas.get(k);
    if (!a) { a = new Float64Array(colunas.length); somas.set(k, a); }
    for (let j = 0; j < colunas.length; j++) a[j] += colunas[j] === "voos" ? 1 : cols[colunas[j]][i];   // "voos" = contagem
  }
  return [...somas.entries()].map(([k, a]) => {
    const e = Math.floor(k / 1e6), v = k % 1e6;
    const linha = { empresa: nomes.empresa.lista[e], valor: dim === "mes" ? String(v) : String(nomes[dim].lista[v]) };
    colunas.forEach((c, j) => { linha[c] = a[j]; });
    return linha;
  });
}

/**
 * "Cubo" leve do Explorar para a versão estática (GitHub Pages).
 * Soma os voos por companhia × mês × aeroporto de origem × faixa horária
 * (~16 mil linhas em vez de 771 mil voos). Destino, rota e dia da semana
 * ficam de fora para o arquivo continuar pequeno.
 *   { colunas: [...medidas], empresas: [...], origens: [...], faixas: [...],
 *     linhas: [[empresa, mes, origem, faixa, ...medidas], ...] }   (texto -> índice)
 */
function cubo() {
  const { n, cols, nomes } = dados;
  const medidas = [
    ["voos", null], ["cancelados", "cancelado"], ["atrasados_15min", "atrasado_15"], ["atrasados_2h", "atrasado_2h"],
    ["pax_transportados", "pax_transportados"], ["pax_afetados", "pax_alimentacao"],
    ["pax_hospedagem", "pax_hospedagem"], ["pax_realocacao", "pax_realocacao"],
    ...COLUNAS_CUSTO.map((c) => [c, c]),
  ];
  const somas = new Map();
  for (let i = 0; i < n; i++) {
    const k = ((cols.empresa[i] * 13 + cols.mes[i]) * 4096 + cols.origem[i]) * 16 + cols.faixa_horaria[i];
    let a = somas.get(k);
    if (!a) { a = new Float64Array(medidas.length); somas.set(k, a); }
    a[0]++;
    for (let j = 1; j < medidas.length; j++) a[j] += cols[medidas[j][1]][i];
  }
  const linhas = [];
  for (const [k, a] of somas) {
    const f = k % 16, o = Math.floor(k / 16) % 4096, m = Math.floor(k / 16 / 4096) % 13, e = Math.floor(k / 16 / 4096 / 13);
    linhas.push([e, m, o, f, ...Array.from(a, (x) => Math.round(x))]);
  }
  return { colunas: medidas.map((x) => x[0]), empresas: nomes.empresa.lista, origens: nomes.origem.lista,
    faixas: nomes.faixa_horaria.lista, linhas };
}

return { carregar, pronto, consultar, agrupar, cubo, situacao };
}

// O módulo em si continua sendo a memória do ano padrão (2025), como antes:
//   const memoria = require("./explorar_memoria");  memoria.carregar(pool) ...
module.exports = { ...criarMemoria("explorar"), criarMemoria, EMPRESAS };
