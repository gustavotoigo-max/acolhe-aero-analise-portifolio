/*
================================================================================
 servidor.js  -  API + dashboard da Acolhe Aero (passo 4 do projeto ANAC)
================================================================================

 O QUE ESTE ARQUIVO FAZ
 ----------------------
 Liga um pequeno servidor web no seu PC. Ele faz duas coisas:

   1. Entrega o dashboard (os arquivos da pasta "publico": HTML, CSS, JS, logo).
   2. Responde às perguntas do dashboard lendo o MySQL (a "API").

   Navegador ──pede /api/companhias──►  servidor.js  ──SELECT──►  MySQL (anac_projeto)
   Navegador ◄────── JSON ────────────  servidor.js  ◄─linhas───  MySQL

 O MySQL continua só no seu PC (porta 3306 fechada para a internet).
 Quem vê o dashboard de fora (pelo túnel) só fala com este servidor, nunca
 com o banco. E o servidor entra no banco com um usuário que só pode LER.

 MAPA DO ARQUIVO (quem chama quem)
 ---------------------------------
   iniciar()
     |-- abre o "pool" de conexões com o MySQL (banco.js)
     |-- criarApp()              monta rotas + página (também usado pelo gerar_estaticos.js)
     |-- liberarPages()          deixa a página do GitHub Pages ler a API (CORS)
     |-- memoria.carregar()      lê os voos do Explorar para a memória (explorar_memoria.js)
     |-- protegerComSenha()      senha opcional para quem vem de fora
     |-- rotas /api/...          cada uma chama consultar() do banco.js
     |-- express.static          entrega a pasta "publico"

 ROTAS DA API (todas devolvem JSON; ?empresa=AZU|GLO|TAM filtra a companhia)
 ---------------------------------------------------------------------------
   ?ano=2024 em QUALQUER rota lê o banco daquele ano (sem ?ano = 2025, o padrão).
   Cada ano é um banco: anac_projeto (2025), anac_projeto_2024... (ver anos.js)
   /api/anos            anos disponíveis para a caixa "Ano"
   /api/saude           o banco respondeu?  (teste rápido)
   /api/filtros         listas para os menus: companhias, meses, aeroportos
   /api/resumo          números grandes do topo        (res_q1, res_q4, res_q6)
   /api/companhias      pergunta 6: atrasos por cia e por mês (res_q6_*)
   /api/aeroportos      pergunta 7: top 10 aeroportos e mapa de calor (res_q7_*)
   /api/horarios        pergunta 2: mapa de calor dia × hora (res_q2_mapa_calor)
   /api/segmentos       perguntas 2 e 3: onde cada segmento dói (res_q2/res_q3)
   /api/economia        pergunta 4: quanto a Acolhe economiza (res_q4_*)
   /api/reclamacoes     pergunta 5: reclamações × afetados (res_q5_*)
   /api/premissas       premissas de custo e conferência com a ANAC
   /api/explorar        filtros livres voo a voo (vw_analise_voo)
================================================================================
*/

const express = require("express");
const path = require("path");
const { criarPool, consultar } = require("./banco");
const memoria = require("./explorar_memoria");
const anos = require("./anos");

// ------------------------------------------------------------------------------
// PARÂMETROS (vêm do arquivo config.env; se faltar algo, usa o valor da direita)
// ------------------------------------------------------------------------------
const PORTA = Number(process.env.PORTA || 3000);
const SENHA_DASHBOARD = process.env.DASHBOARD_SENHA || ""; // vazio = sem senha
// Endereço da página no GitHub Pages: só ela pode ler a API de outro site (CORS)
const ORIGEM_PAGES = (process.env.ORIGEM_PAGES || "https://gustavotoigo-max.github.io").replace(/\/$/, "");

// Listas fixas usadas para conferir o que chega na URL.
// Nunca colamos texto da URL direto no SQL: ou ele está nestas listas,
// ou vai como parâmetro "?" (o mysql2 trata e impede "SQL injection").
const EMPRESAS = ["AZU", "GLO", "TAM"];
const SEGMENTOS = ["alimentacao", "hospedagem", "realocacao"];
const CENARIOS = ["piso", "provavel", "teto"];
const FAIXAS_HORARIAS = ["madrugada (0-5h)", "manhã (6-11h)", "tarde (12-17h)", "noite (18-23h)"];

// Agrupamentos permitidos na rota /api/explorar  (nome na URL -> coluna da view)
const AGRUPAR_POR = {
  mes: "mes",
  empresa: "empresa",
  origem: "origem",
  destino: "destino",
  rota: "rota",
  faixa_horaria: "faixa_horaria",
  dia_semana: "nome_dia_semana",
};

// ------------------------------------------------------------------------------
// FUNÇÕES DE APOIO
// ------------------------------------------------------------------------------

/** Lê ?empresa= da URL. Devolve "AZU", "GLO", "TAM" ou null (= todas). */
function lerEmpresa(req) {
  const e = String(req.query.empresa || "").toUpperCase();
  return EMPRESAS.includes(e) ? e : null;
}

/** Lê ?nivel= : "realista" (padrão) ou "obrigacao_legal". */
function lerNivel(req) {
  return req.query.nivel === "obrigacao_legal" ? "obrigacao_legal" : "realista";
}

/** Lê ?cenario= : piso, provavel (padrão) ou teto. */
function lerCenario(req) {
  return CENARIOS.includes(req.query.cenario) ? req.query.cenario : "provavel";
}

/**
 * Monta o filtro de companhia.
 *   filtroEmpresa("AZU") -> { sql: "WHERE empresa = ?", valores: ["AZU"] }
 *   filtroEmpresa(null)  -> { sql: "WHERE empresa IN (?, ?, ?)", valores: ["AZU","GLO","TAM"] }
 * Com "Todas" também filtramos as três, porque algumas tabelas res_* têm
 * uma linha extra de total (empresa = "TOT") que somaria em dobro.
 */
function filtroEmpresa(empresa, coluna = "empresa") {
  return empresa
    ? { sql: `WHERE ${coluna} = ?`, valores: [empresa] }
    : { sql: `WHERE ${coluna} IN (?, ?, ?)`, valores: [...EMPRESAS] };
}

/**
 * Embrulha cada rota:
 *   - escolhe o banco do ano pedido (?ano=2024; sem ?ano = 2025) e entrega à
 *     rota o "q" (consulta nesse banco) e a "memoria" (Explorar desse ano);
 *   - se der erro no banco, responde 500 com uma mensagem curta em vez de
 *     derrubar o servidor (e mostra o detalhe na janela preta).
 */
function rota(fn) {
  return async (req, res) => {
    try {
      const ctx = await anos.contexto(req.query.ano);
      const q = (sql, valores) => consultar(ctx.pool, sql, valores);
      res.json(await fn(req, { q, memoria: ctx.memoria, ano: ctx.ano }));
    } catch (erro) {
      console.error(`[erro] ${req.originalUrl}:`, erro.message);
      if (erro.status === 404) return res.status(404).json({ erro: erro.message });
      res.status(500).json({ erro: "Falha ao consultar o banco. Veja a janela do servidor." });
    }
  };
}

/**
 * Libera a página do GitHub Pages a ler esta API (e só ela).
 * O navegador bloqueia um site de ler dados de outro, a menos que o outro
 * responda "Access-Control-Allow-Origin: <site>". Aqui respondemos isso só
 * para o endereço do Pages (ORIGEM_PAGES no config.env).
 *
 *   github.io (página) ──fetch──► túnel ──► servidor.js ──► MySQL
 *                      ◄── JSON + "pode, github.io" ──
 */
function liberarPages(req, res, next) {
  if (req.headers.origin === ORIGEM_PAGES) {
    res.set("Access-Control-Allow-Origin", ORIGEM_PAGES);
    res.set("Vary", "Origin");
    if (req.method === "OPTIONS") return res.sendStatus(204);
  }
  next();
}

/**
 * Senha opcional. Se DASHBOARD_SENHA estiver preenchida no config.env,
 * o navegador pede usuário e senha (qualquer usuário, a senha tem de bater).
 * Útil quando o túnel está ligado e o link fica público.
 */
function protegerComSenha(req, res, next) {
  if (!SENHA_DASHBOARD) return next();
  const cabecalho = req.headers.authorization || "";
  const [, base64] = cabecalho.split(" ");
  const senha = Buffer.from(base64 || "", "base64").toString().split(":").slice(1).join(":");
  if (senha === SENHA_DASHBOARD) return next();
  res.set("WWW-Authenticate", 'Basic realm="Dashboard Acolhe Aero"');
  res.status(401).send("Senha necessária");
}

// ------------------------------------------------------------------------------
// ROTAS DA API
// ------------------------------------------------------------------------------
function registrarRotas(app) {
  // Anos disponíveis (caixa "Ano" da página)
  app.get("/api/anos", rota(async () => anos.listar()));

  // Teste: o banco está de pé?
  app.get("/api/saude", rota(async (req, { q }) => {
    const [linha] = await q("SELECT COUNT(*) AS tabelas FROM information_schema.tables WHERE table_schema = DATABASE()");
    return { ok: true, tabelas: linha.tabelas };
  }));

  // Listas para os menus de filtro do dashboard
  app.get("/api/filtros", rota(async (req, { q }) => {
    const empresas = await q("SELECT empresa, empresa_nome FROM res_q6_empresa ORDER BY empresa_nome");
    const aeroportos = await q(
      "SELECT origem, MAX(origem_cidade) AS cidade, MAX(origem_uf) AS uf, SUM(voos_programados) AS voos " +
      "FROM res_q7_top10_aeroportos GROUP BY origem ORDER BY voos DESC");
    // cidade e UF de todos os aeroportos (o dashboard monta "Nome do aeroporto (ICAO)")
    let cadastro = [];
    try {
      cadastro = await q("SELECT icao, COALESCE(cidade, nome) AS cidade, uf FROM dim_aeroporto");
    } catch (erro) {
      console.error("[aviso] dim_aeroporto não encontrada:", erro.message);
    }
    return { empresas, aeroportos, cadastro, faixas_horarias: FAIXAS_HORARIAS, segmentos: SEGMENTOS };
  }));

  // Números grandes do topo: voos, afetados, custo da cia, economia com a Acolhe
  //   nivel = realista (cia_real_*) ou obrigacao_legal (cia_*)
  app.get("/api/resumo", rota(async (req, { q, memoria }) => {
    const empresa = lerEmpresa(req);
    const nivel = lerNivel(req);
    const pre = nivel === "realista" ? "_real" : "";   // cia_real_total_provavel × cia_total_provavel
    const f = filtroEmpresa(empresa);
    const [t] = await q(
      `SELECT SUM(voos_programados) AS voos_programados, SUM(voos_realizados) AS voos_realizados, SUM(pax_transportados) AS pax_transportados,
              SUM(pax_afetados) AS pax_afetados, SUM(pax_estimados) AS pax_estimados,
              SUM(voos_2h_4h) AS voos_2h_4h, SUM(voos_acima_4h) AS voos_acima_4h, SUM(voos_cancelados) AS voos_cancelados,
              SUM(cia${pre}_total_piso) AS custo_piso, SUM(cia${pre}_total_provavel) AS custo_provavel,
              SUM(cia${pre}_total_teto) AS custo_teto,
              SUM(acolhe${pre}_total_provavel) AS acolhe_provavel
         FROM res_q1_total_empresa ${f.sql}`, f.valores);
    // custo por segmento (alimentação, hospedagem, realocação), cia sozinha × com Acolhe
    const segmentos = await q(
      `SELECT segmento, SUM(custo_cia_piso) AS cia_piso, SUM(custo_cia_provavel) AS cia_provavel,
              SUM(custo_cia_teto) AS cia_teto, SUM(custo_acolhe_provavel) AS acolhe_provavel,
              SUM(economia_provavel) AS economia_provavel
         FROM res_q4_economia_empresa
        ${f.sql} AND nivel = ?
        GROUP BY segmento`, [...f.valores, nivel]);
    // As mesmas contas separadas por companhia (modo "Comparar" do dashboard)
    const porEmpresa = await q(
      `SELECT empresa, empresa_nome, voos_programados, voos_realizados, pax_transportados, pax_afetados, pax_estimados,
              voos_2h_4h, voos_acima_4h, voos_cancelados,
              cia${pre}_total_piso AS custo_piso, cia${pre}_total_provavel AS custo_provavel,
              cia${pre}_total_teto AS custo_teto, acolhe${pre}_total_provavel AS acolhe_provavel
         FROM res_q1_total_empresa ${f.sql} ORDER BY empresa`, f.valores);
    const segmentosEmpresa = await q(
      `SELECT empresa, segmento, custo_cia_provavel AS cia_provavel, custo_acolhe_provavel AS acolhe_provavel,
              economia_provavel
         FROM res_q4_economia_empresa ${f.sql} AND nivel = ? AND segmento <> 'total'`, [...f.valores, nivel]);
    return { empresa, nivel, total: t, segmentos, por_empresa: porEmpresa, segmentos_empresa: segmentosEmpresa };
  }));

  // Pergunta 6: quais companhias atrasam mais (ano e mês a mês)
  // Pergunta 2 (quem gera o custo): MESMA régua da aba 1, por companhia.
  //   faixas : voos 2-4 h, > 4 h e cancelados + custo (res_q1_total_empresa, nível escolhido)
  //   mes    : % dos voos com atraso > 2 h ou cancelados, mês a mês (res_q6_empresa_mes)
  //   ano    : res_q6_empresa (traz também o > 15 min, usado só como nota de pontualidade)
  app.get("/api/companhias", rota(async (req, { q }) => {
    const f = filtroEmpresa(null);   // sempre as três, para comparar
    const pre = lerNivel(req) === "realista" ? "_real" : "";
    return {
      faixas: await q(
        `SELECT empresa, empresa_nome, voos_programados, voos_2h_4h, voos_acima_4h, voos_cancelados,
                pax_transportados, pax_afetados, cia${pre}_total_provavel AS custo_provavel
           FROM res_q1_total_empresa ${f.sql} ORDER BY empresa`, f.valores),
      ano: await q(`SELECT * FROM res_q6_empresa ${f.sql} ORDER BY empresa_nome`, f.valores),
      mes: await q(`SELECT * FROM res_q6_empresa_mes ${f.sql} ORDER BY empresa, mes`, f.valores),
    };
  }));

  // Pergunta 7: top 10 aeroportos por companhia + comparação entre companhias
  // Pergunta 3 (onde): MESMA régua da aba 1, por companhia × aeroporto de origem,
  // somada voo a voo na memória: voos, atrasos > 2 h, cancelados, passageiros afetados e custo.
  // Sempre as três companhias (a página filtra/compara); custo no nível escolhido.
  app.get("/api/aeroportos", rota(async (req, { memoria }) => {
    if (!memoria.pronto()) return { carregando: true, lista: [] };
    const custo = `cia${lerNivel(req) === "realista" ? "_real" : ""}_total_provavel`;
    const lista = memoria.agrupar(null, "origem", ["voos", "atrasado_2h", "cancelado", "pax_alimentacao", custo])
      .map((g) => ({ empresa: g.empresa, origem: g.valor, voos: g.voos, atrasados_2h: g.atrasado_2h, cancelados: g.cancelado,
        pax_afetados: Math.round(g.pax_alimentacao), custo_provavel: Math.round(g[custo]) }));
    return { lista };
  }));

  // Pergunta 2: em que dia da semana e hora (local) os passageiros são afetados
  app.get("/api/horarios", rota(async (req, { q, memoria }) => {
    const f = filtroEmpresa(lerEmpresa(req));
    return q(
      `SELECT dia_semana, MAX(nome_dia) AS nome_dia, hora_prevista,
              SUM(voos) AS voos, SUM(voos_afetados) AS voos_afetados, SUM(pax_afetados) AS pax_afetados
         FROM res_q2_mapa_calor ${f.sql}
        GROUP BY dia_semana, hora_prevista ORDER BY dia_semana, hora_prevista`, f.valores);
  }));

  // Perguntas 2 e 3: onde cada segmento de gasto se concentra e os alvos de melhoria
  //   ?dimensao = aeroporto | rota | mes | dia_semana | faixa_horaria
  // Dimensão da aba 4 -> coluna dos voos na memória (explorar_memoria.js)
  const DIM_MEMORIA = { aeroporto: "origem", rota: "rota", mes: "mes", dia_semana: "nome_dia_semana", faixa_horaria: "faixa_horaria" };

  app.get("/api/segmentos", rota(async (req, { q, memoria }) => {
    const empresa = lerEmpresa(req);
    const f = filtroEmpresa(empresa);
    const dims = ["aeroporto", "rota", "mes", "dia_semana", "faixa_horaria"];
    const dimensao = dims.includes(req.query.dimensao) ? req.query.dimensao : "aeroporto";
    const valores = [...f.valores, dimensao];
    // Obrigação legal: a tabela res_q2_segmento_onde só tem o custo realista,
    // então somamos os voos na memória com as colunas de obrigação legal (cia_<gasto>_provavel)
    if (lerNivel(req) === "obrigacao_legal") {
      if (!memoria.pronto()) return { dimensao, carregando: true, onde: [], onde_empresa: [] };
      const colunas = SEGMENTOS.flatMap((sg) => [`pax_${sg}`, `cia_${sg}_provavel`]);
      const grupos = memoria.agrupar(empresa, DIM_MEMORIA[dimensao], colunas);
      const ondeEmpresa = [];
      for (const g of grupos)
        for (const sg of SEGMENTOS)
          if (g[`pax_${sg}`] > 0)
            ondeEmpresa.push({ empresa: g.empresa, segmento: sg, valor: g.valor,
              passageiros: Math.round(g[`pax_${sg}`]), custo_provavel: Math.round(g[`cia_${sg}_provavel`]) });
      const somado = new Map();                  // soma das cias: segmento + valor
      for (const l of ondeEmpresa) {
        const k = l.segmento + "|" + l.valor;
        const a = somado.get(k) || { segmento: l.segmento, valor: l.valor, passageiros: 0, custo_provavel: 0 };
        a.passageiros += l.passageiros; a.custo_provavel += l.custo_provavel;
        somado.set(k, a);
      }
      const onde = [...somado.values()].sort((a, b) => a.segmento.localeCompare(b.segmento) || b.custo_provavel - a.custo_provavel);
      return { dimensao, nivel: "obrigacao_legal", onde, onde_empresa: ondeEmpresa };
    }
    const onde = await q(
      `SELECT segmento, valor, SUM(passageiros) AS passageiros, SUM(custo_provavel) AS custo_provavel
         FROM res_q2_segmento_onde ${f.sql} AND dimensao = ?
        GROUP BY segmento, valor ORDER BY segmento, custo_provavel DESC`, valores);
    const alvos = await q(
      `SELECT * FROM res_q3_alvos ${f.sql} AND dimensao = ?
        ORDER BY empresa, segmento, posicao`, valores);
    // por companhia (modo "Comparar")
    const ondeEmpresa = await q(
      `SELECT empresa, segmento, valor, passageiros, custo_provavel
         FROM res_q2_segmento_onde ${f.sql} AND dimensao = ?`, valores);
    return { dimensao, onde, onde_empresa: ondeEmpresa, alvos };
  }));

  // Pergunta 4: economia com a Acolhe, por segmento e nos aeroportos-alvo
  app.get("/api/economia", rota(async (req, { q, memoria }) => {
    const empresa = lerEmpresa(req);
    const f = filtroEmpresa(empresa);
    const resultado = {
      empresa: await q(`SELECT * FROM res_q4_economia_empresa ${f.sql} ORDER BY empresa, nivel, segmento`, f.valores),
    };
    if (lerNivel(req) !== "obrigacao_legal") {
      resultado.alvos = await q(`SELECT * FROM res_q4_economia_alvos ${f.sql} ORDER BY economia_acolhe_provavel DESC LIMIT 15`, f.valores);
      return resultado;
    }
    // Obrigação legal: mesmos aeroportos-alvo (escolhidos por passageiros afetados),
    // mas o custo vem das colunas de obrigação legal somadas na memória
    if (!memoria.pronto()) return { ...resultado, alvos: [], carregando: true };
    const alvos = await q(`SELECT * FROM res_q4_economia_alvos ${f.sql}`, f.valores);
    const colunas = SEGMENTOS.flatMap((sg) => [`cia_${sg}_provavel`, `acolhe_${sg}_provavel`]);
    const porAero = new Map(memoria.agrupar(empresa, "origem", colunas).map((g) => [g.empresa + "|" + g.valor, g]));
    resultado.alvos = alvos.map((a) => {
      const g = porAero.get(a.empresa + "|" + a.aeroporto) || {};
      const cia = g[`cia_${a.segmento}_provavel`] || 0, acolhe = g[`acolhe_${a.segmento}_provavel`] || 0;
      const custoMedio = a.pax_afetados ? cia / a.pax_afetados : 0;
      return { ...a, custo_cia_provavel: Math.round(cia), custo_acolhe_provavel: Math.round(acolhe),
        economia_acolhe_provavel: Math.round(cia - acolhe),
        economia_operacional_provavel: a.pax_em_excesso == null ? null : Math.round(a.pax_em_excesso * custoMedio) };
    }).sort((x, y) => y.economia_acolhe_provavel - x.economia_acolhe_provavel).slice(0, 15);
    resultado.nivel = "obrigacao_legal";
    return resultado;
  }));

  // Pergunta 5: reclamações no Consumidor.gov × passageiros afetados
  app.get("/api/reclamacoes", rota(async (req, { q }) => {
    const f = filtroEmpresa(null);
    return {
      mes: await q(`SELECT * FROM res_q5_reclamacoes_mes ${f.sql} ORDER BY empresa, mes`, f.valores),
      correlacao: await q(`SELECT * FROM res_q5_correlacao ${f.sql} ORDER BY empresa`, f.valores),
    };
  }));

  // Premissas de custo e conferência com os números publicados pela ANAC
  app.get("/api/premissas", rota(async (req, { q }) => ({
    premissas: await q("SELECT * FROM premissa"),
    conferencia: await q("SELECT * FROM res_conferencia_anac"),
  })));

  // Explorar voo a voo (lê a view vw_analise_voo, ~770 mil linhas).
  //   Filtros: empresa, mes (1-12), origem, destino (ICAO), faixa_horaria
  //   Agrupar: ?por = mes | empresa | origem | destino | rota | faixa_horaria | dia_semana
  //   Custo:   ?nivel e ?cenario (mesma lógica do resumo)
  app.get("/api/explorar", rota(async (req, { q, memoria }) => {
    // Caminho rápido: voos já lidos na memória (explorar_memoria.js)
    if (memoria.pronto()) {
      const mesM = Number(req.query.mes);
      const icao = (campo) => { const x = String(req.query[campo] || "").toUpperCase(); return /^[A-Z0-9]{4}$/.test(x) ? x : null; };
      const porM = AGRUPAR_POR[req.query.por] || "mes";
      const r = memoria.consultar({
        empresa: lerEmpresa(req), mes: mesM >= 1 && mesM <= 12 ? mesM : null,
        origem: icao("origem"), destino: icao("destino"),
        faixa_horaria: FAIXAS_HORARIAS.includes(req.query.faixa_horaria) ? req.query.faixa_horaria : null,
        por: porM, nivel: lerNivel(req), cenario: lerCenario(req),
        comparar: req.query.comparar === "1" && porM !== "empresa",
      });
      return { filtros: { empresa: lerEmpresa(req), mes: mesM || null, por: req.query.por || "mes" }, ...r };
    }
    // Ainda lendo: avisa a página (ela mostra o progresso e tenta de novo)
    if (memoria.situacao.fase === "carregando") return { carregando: true, voos: memoria.situacao.voos, pct: memoria.situacao.total ? Math.floor(100 * memoria.situacao.voos / memoria.situacao.total) : null };
    // Caminho lento (só se a leitura na memória falhou): soma direto no MySQL
    const onde = [];
    const valores = [];
    const empresa = lerEmpresa(req);
    if (empresa) { onde.push("empresa = ?"); valores.push(empresa); }
    const mes = Number(req.query.mes);
    if (mes >= 1 && mes <= 12) { onde.push("mes = ?"); valores.push(mes); }
    for (const campo of ["origem", "destino"]) {
      const icao = String(req.query[campo] || "").toUpperCase();
      if (/^[A-Z0-9]{4}$/.test(icao)) { onde.push(`${campo} = ?`); valores.push(icao); }
    }
    if (FAIXAS_HORARIAS.includes(req.query.faixa_horaria)) {
      onde.push("faixa_horaria = ?"); valores.push(req.query.faixa_horaria);
    }
    const por = AGRUPAR_POR[req.query.por] || "mes";
    const pre = lerNivel(req) === "realista" ? "_real" : "";
    const c = lerCenario(req);
    const where = onde.length ? `WHERE ${onde.join(" AND ")}` : "";

    // Colunas somadas (as mesmas no total e no agrupado)
    const somas = `
      COUNT(*)                                            AS voos,
      SUM(cancelado)                                      AS cancelados,
      SUM(cancelado = 0 AND atraso_min > 15)              AS atrasados_15min,
      SUM(faixa IN ('2h_a_4h', 'acima_4h'))               AS atrasados_2h,
      SUM(pax_unico)                                      AS pax_transportados,
      SUM(pax_alimentacao_unico)                          AS pax_afetados,
      SUM(pax_hospedagem_unico)                           AS pax_hospedagem,
      SUM(pax_realocacao_unico)                           AS pax_realocacao,
      SUM(cia${pre}_alimentacao_${c})                     AS custo_alimentacao,
      SUM(cia${pre}_hospedagem_${c})                      AS custo_hospedagem,
      SUM(cia${pre}_realocacao_${c})                      AS custo_realocacao,
      SUM(cia${pre}_total_${c})                           AS custo_cia,
      SUM(acolhe${pre}_total_${c})                        AS custo_acolhe`;

    const [total] = await q(`SELECT ${somas} FROM vw_analise_voo ${where}`, valores);
    const grupos = await q(
      `SELECT ${por} AS grupo, ${somas} FROM vw_analise_voo ${where}
        GROUP BY ${por} ORDER BY ${por === "mes" ? "grupo" : "custo_cia DESC"} LIMIT 31`, valores);
    // ?comparar=1 : as mesmas somas separadas por companhia, para os grupos acima
    let gruposEmpresa = [];
    if (req.query.comparar === "1" && por !== "empresa") {
      gruposEmpresa = await q(
        `SELECT ${por} AS grupo, empresa, ${somas} FROM vw_analise_voo ${where}
          GROUP BY ${por}, empresa`, valores);
      const escolhidos = new Set(grupos.map((g) => String(g.grupo)));
      gruposEmpresa = gruposEmpresa.filter((g) => escolhidos.has(String(g.grupo)));
    }
    return { filtros: { empresa, mes: mes || null, por: req.query.por || "mes" }, total, grupos, grupos_empresa: gruposEmpresa };
  }));
}

// ------------------------------------------------------------------------------
// INÍCIO
// ------------------------------------------------------------------------------
/**
 * Monta o servidor (rotas + arquivos da página) sem ligá-lo.
 * Usado aqui embaixo e também pelo gerar_estaticos.js.
 */
function criarApp(pool) {
  const app = express();
  app.use(liberarPages);
  app.use(protegerComSenha);
  anos.iniciar(pool);              // o banco do config.env = ano padrão (2025)
  registrarRotas(app);
  app.use("/vendor", express.static(path.join(__dirname, "node_modules", "chart.js", "dist")));
  // no-cache: o navegador sempre confere se a página/app.js mudaram (evita ver versão velha após atualizar)
  app.use(express.static(path.join(__dirname, "publico"), { setHeaders: (res) => res.set("Cache-Control", "no-cache") }));
  return app;
}

async function iniciar() {
  const pool = criarPool();
  const app = criarApp(pool);

  // Confere o banco antes de anunciar que está tudo certo
  try {
    await consultar(pool, "SELECT 1");
    console.log("✔ MySQL respondeu (banco " + (process.env.DB_BANCO || "anac_projeto") + ").");
  } catch (erro) {
    console.error("✘ Não consegui entrar no MySQL:", erro.message);
    console.error("  Confira usuário e senha no config.env e se o MySQL está ligado.");
  }

  // Explorar voos: lê os voos para a memória em segundo plano (não atrasa o início)
  memoria.carregar(pool).catch((erro) =>
    console.error("  (Explorar seguirá usando o MySQL direto; falha ao carregar na memória:", erro.message + ")"));

  // "127.0.0.1" = só este PC acessa direto. O túnel (cloudflared) roda no
  // mesmo PC, então ele alcança o servidor e leva o dashboard para fora.
  app.listen(PORTA, "127.0.0.1", () => {
    console.log(`✔ Dashboard no ar: http://localhost:${PORTA}`);
    console.log("  Para desligar, feche esta janela (ou Ctrl + C).");
  });
}

module.exports = { criarApp, EMPRESAS, SEGMENTOS };

// Só liga o servidor quando este arquivo é rodado direto (npm start),
// não quando o gerar_estaticos.js o usa como peça.
if (require.main === module) iniciar();
