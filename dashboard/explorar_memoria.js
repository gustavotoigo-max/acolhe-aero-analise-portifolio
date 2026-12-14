/*
================================================================================
 explorar_memoria.js  -  deixa o "Explorar voos" rápido
================================================================================

 POR QUE EXISTE
   A aba Explorar soma os ~771 mil voos de 2025 a cada clique. No MySQL isso
   passa pela view vw_analise_voo, que junta 6 tabelas voo a voo: alguns
   segundos por clique.

 O QUE FAZ
   Quando o servidor liga, lê a view UMA vez (mês a mês, em segundo plano) e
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

   Enquanto a leitura não termina, a rota /api/explorar continua usando o SQL
   (lento, mas funciona). Rodou o analisar_dados.py de novo? Reinicie o
   servidor para ler os dados novos.

 QUEM CHAMA QUEM
   servidor.js ── iniciar() ──▶ carregar(pool)          (ao ligar)
   servidor.js ── /api/explorar ──▶ pronto() ? consultar(filtros) : SQL
================================================================================
*/

const EMPRESAS = ["AZU", "GLO", "TAM"];
const CENARIOS = ["piso", "provavel", "teto"];
const NIVEIS = { realista: "_real", obrigacao_legal: "" };   // nível -> pedaço do nome da coluna

// Colunas de custo guardadas: total da cia e total com Acolhe, 2 níveis × 3 cenários
const COLUNAS_CUSTO = [];
for (const pre of Object.values(NIVEIS))
  for (const c of CENARIOS) COLUNAS_CUSTO.push(`cia${pre}_total_${c}`, `acolhe${pre}_total_${c}`);

// Colunas de texto viram números (índice numa lista de nomes) para ocupar pouco
const DIMENSOES = ["empresa", "origem", "destino", "rota", "faixa_horaria", "nome_dia_semana"];

let dados = null;   // preenchido por carregar(); null = ainda não pronto

/** Lista que cresce sozinha e guarda números compactos (Float64Array). */
function novaColuna() { return { v: new Float64Array(1 << 16), n: 0 }; }
function empurrar(col, x) {
  if (col.n === col.v.length) { const maior = new Float64Array(col.v.length * 2); maior.set(col.v); col.v = maior; }
  col.v[col.n++] = x;
}

/**
 * Lê a view mês a mês e monta as colunas na memória.
 * Não trava o servidor: roda em segundo plano depois que ele liga.
 */
async function carregar(pool) {
  const inicio = Date.now();
  const nomes = Object.fromEntries(DIMENSOES.map((d) => [d, { lista: [], indice: new Map() }]));
  const codigo = (d, valor) => {
    const t = nomes[d];
    if (!t.indice.has(valor)) { t.indice.set(valor, t.lista.length); t.lista.push(valor); }
    return t.indice.get(valor);
  };
  const cols = {};
  for (const k of ["mes", ...DIMENSOES, "cancelado", "atrasado_15", "atrasado_2h",
    "pax_alimentacao", "pax_hospedagem", "pax_realocacao", ...COLUNAS_CUSTO]) cols[k] = novaColuna();

  const sql = `
    SELECT mes, empresa, origem, destino, rota, faixa_horaria, nome_dia_semana, cancelado,
           (cancelado = 0 AND atraso_min > 15)  AS atrasado_15,
           (faixa IN ('2h_a_4h', 'acima_4h'))   AS atrasado_2h,
           pax_alimentacao_unico AS pax_alimentacao, pax_hospedagem_unico AS pax_hospedagem,
           pax_realocacao_unico  AS pax_realocacao, ${COLUNAS_CUSTO.join(", ")}
      FROM vw_analise_voo
     WHERE mes = ? AND empresa IN ('AZU', 'GLO', 'TAM')`;

  for (let mes = 1; mes <= 12; mes++) {          // um mês por vez = pouca memória de passagem
    const [linhas] = await pool.query(sql, [mes]);
    for (const l of linhas) {
      empurrar(cols.mes, mes);
      for (const d of DIMENSOES) empurrar(cols[d], codigo(d, l[d]));
      for (const k of ["cancelado", "atrasado_15", "atrasado_2h", "pax_alimentacao", "pax_hospedagem", "pax_realocacao", ...COLUNAS_CUSTO])
        empurrar(cols[k], Number(l[k]) || 0);
    }
  }
  const n = cols.mes.n;
  const final = {};
  for (const [k, c] of Object.entries(cols)) final[k] = c.v.subarray(0, n);
  dados = { n, cols: final, nomes };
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
    pax_afetados: 0, pax_hospedagem: 0, pax_realocacao: 0, custo_cia: 0, custo_acolhe: 0 });
  const somar = (a, i) => {
    a.voos++; a.cancelados += cols.cancelado[i]; a.atrasados_15min += cols.atrasado_15[i];
    a.atrasados_2h += cols.atrasado_2h[i]; a.pax_afetados += cols.pax_alimentacao[i];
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

module.exports = { carregar, pronto, consultar, EMPRESAS };
