/* ==========================================================================
   app.js - lógica do dashboard (roda no navegador)
   ==========================================================================

   Fluxo:
     usuário clica num filtro ──► estado muda ──► atualizarTudo()
                                                    │
                     para cada bloco: buscar("/api/...") ──► desenhar gráfico/tabela

   Cada bloco tem uma função "desenharX". Os gráficos usam o Chart.js
   (servido pelo próprio servidor em /vendor, sem depender de internet).
   ========================================================================== */

// ---------------------------------------------------------------------------
// CORES (paleta conferida para daltonismo; ver identidade_acolhe_aero.md)
// ---------------------------------------------------------------------------
// cores oficiais das companhias (enviadas pelo Gustavo em 14/12). Azul e Latam
// são dois azuis, mas com luminosidade bem diferente (claro × quase preto).
const COR_EMPRESA = { AZU: "#026CB6", GLO: "#FF7020", TAM: "#10004F" };
const NOME_EMPRESA = { AZU: "Azul", GLO: "Gol", TAM: "Latam" };
const COR_CIA = "#8A9BB0";      // custo da companhia sozinha
const COR_ACOLHE = "#069CA7";   // custo com a Acolhe Aero (teal da marca)
const COR_BARRA = "#0B3A6E";    // barras de uma série só (marinho)
const NOME_SEGMENTO = { alimentacao: "Alimentação (> 2 h)", hospedagem: "Hospedagem + transporte (> 4 h, pernoite)", realocacao: "Realocação (> 4 h ou cancelado)" };
const MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"];
const DIAS = ["seg", "ter", "qua", "qui", "sex", "sáb", "dom"];

// ---------------------------------------------------------------------------
// NOMES DOS AEROPORTOS: "Nome do aeroporto (ICAO)"
// Os mais conhecidos pelo nome do aeroporto; os demais pela cidade (dim_aeroporto).
// ---------------------------------------------------------------------------
const NOME_AEROPORTO = {
  // cidades com mais de um aeroporto: nome do aeroporto
  SBGR: "Guarulhos", SBSP: "Congonhas", SBKP: "Viracopos", SBGL: "Galeão", SBRJ: "Santos Dumont",
  SBCF: "Confins", SBBH: "Pampulha",
  // demais: nome pelo qual o aeroporto é conhecido (a cidade)
  SBBR: "Brasília", SBRF: "Recife", SBSV: "Salvador", SBFZ: "Fortaleza", SBPA: "Porto Alegre",
  SBCT: "Curitiba", SBFL: "Florianópolis", SBBE: "Belém", SBEG: "Manaus", SBGO: "Goiânia", SBVT: "Vitória",
  SBSG: "Natal", SBMO: "Maceió", SBCY: "Cuiabá", SBCG: "Campo Grande", SBSL: "São Luís", SBTE: "Teresina",
  SBJP: "João Pessoa", SBAR: "Aracaju", SBPS: "Porto Seguro", SBNF: "Navegantes", SBJV: "Joinville",
  SBLO: "Londrina", SBMG: "Maringá", SBFI: "Foz do Iguaçu", SBUL: "Uberlândia", SBRP: "Ribeirão Preto",
  SBPV: "Porto Velho", SBRB: "Rio Branco", SBMQ: "Macapá", SBBV: "Boa Vista", SBPJ: "Palmas",
  SBIL: "Ilhéus", SBJU: "Juazeiro do Norte", SBPL: "Petrolina", SBCX: "Caxias do Sul", SBCH: "Chapecó",
  SBMK: "Montes Claros", SBSN: "Santarém", SBMA: "Marabá", SBIZ: "Imperatriz", SBFN: "Fernando de Noronha",
  SBJE: "Jericoacoara", SBVC: "Vitória da Conquista", SBSJ: "São José dos Campos", SBDN: "Presidente Prudente",
};
const CIDADE_AEROPORTO = {};     // preenchido com a dim_aeroporto ao abrir a página
const nomeAero = (icao) => NOME_AEROPORTO[icao] || CIDADE_AEROPORTO[icao] || icao;
const rotuloAero = (icao) => `${nomeAero(icao)} (${icao})`;
/** Para eixos de gráfico: nome em cima, sigla embaixo (2 linhas). */
const rotuloAero2 = (icao) => {
  const n = nomeAero(icao);
  // nomes compostos viram 2 linhas para não encavalar no eixo (ex.: "Santos" / "Dumont")
  const partes = n.length > 9 && n.includes(" ") ? [n.slice(0, n.indexOf(" ")), n.slice(n.indexOf(" ") + 1)] : [n];
  return [...partes, `(${icao})`];
};
/** "SBGR-SBSP" -> "Guarulhos (SBGR) → Congonhas (SBSP)" */
const rotuloRota = (rota) => String(rota).split("-").map(rotuloAero).join(" → ");
const rotuloRota2 = (rota) => { const [o, d] = String(rota).split("-"); return [nomeAero(o), `(${o}) →`, nomeAero(d), `(${d})`]; };

// Estado dos filtros do topo
// Padrão ao abrir: "Comparar" (as 3 cias lado a lado), pedido do Gustavo em 14/12
const EMPRESA_PADRAO = "comparar";
const estado = { empresa: "", comparar: true, nivel: "realista", dimensao: "aeroporto", ano: null };
// Ano: cada ano é um banco no MySQL (anac_projeto = 2025, anac_projeto_2024...).
// estado.ano = null quer dizer o ano padrão (2025); a API só recebe ?ano= nos outros.
const anos = { padrao: 2025, lista: [2025] };
const anoAtual = () => estado.ano || anos.padrao;
const EMPRESAS = ["AZU", "GLO", "TAM"];
const graficos = {};  // guarda cada gráfico para destruir antes de redesenhar

// ---------------------------------------------------------------------------
// FORMATAÇÃO DE NÚMEROS (padrão brasileiro)
// ---------------------------------------------------------------------------
const fmtInt = (v) => (v == null ? "–" : Math.round(v).toLocaleString("pt-BR"));
const fmtPct = (v, casas = 1) => (v == null ? "–" : v.toLocaleString("pt-BR", { minimumFractionDigits: casas, maximumFractionDigits: casas }) + "%");
function fmtReais(v) {
  if (v == null) return "–";
  if (Math.abs(v) >= 1e6) return "R$ " + (v / 1e6).toLocaleString("pt-BR", { maximumFractionDigits: 1 }) + " mi";
  if (Math.abs(v) >= 1e3) return "R$ " + (v / 1e3).toLocaleString("pt-BR", { maximumFractionDigits: 0 }) + " mil";
  return "R$ " + fmtInt(v);
}
function fmtCurto(v) {
  if (Math.abs(v) >= 1e6) return (v / 1e6).toLocaleString("pt-BR", { maximumFractionDigits: 1 }) + " mi";
  if (Math.abs(v) >= 1e3) return (v / 1e3).toLocaleString("pt-BR", { maximumFractionDigits: Math.abs(v) < 1e4 ? 1 : 0 }) + " mil";
  return fmtInt(v);
}
const esc = (t) => String(t ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

// ---------------------------------------------------------------------------
// CONVERSA COM A API
// ---------------------------------------------------------------------------
//
// A página funciona de 3 jeitos (decidido em decidirModo(), ao abrir):
//
//   aberta no PC (localhost) ou pelo link do túnel  ──► API na mesma origem (ao vivo)
//   aberta no GitHub Pages, PC ligado + túnel       ──► API do PC pelo túnel (ao vivo)
//   aberta no GitHub Pages, PC desligado            ──► arquivos dados/*.json (estático)
//
// O endereço do túnel muda a cada vez: o abrir_tunel.js grava o endereço novo
// no arquivo config_api.json do repositório, e a página lê esse arquivo.
const REPO_CONFIG = "gustavotoigo-max/acolhe-aero-analise-portifolio";
const modo = { base: "", estatico: false, remoto: false, manifesto: null };

/** fetch que desiste depois de "ms" milissegundos. */
function buscarComPrazo(url, opcoes = {}, ms = 4000) {
  const ctrl = new AbortController();
  const t = setTimeout(() => ctrl.abort(), ms);
  return fetch(url, { ...opcoes, signal: ctrl.signal }).finally(() => clearTimeout(t));
}

async function decidirModo() {
  const h = location.hostname;
  if (h === "localhost" || h === "127.0.0.1" || h.endsWith(".trycloudflare.com")) return;   // API aqui mesmo
  try {
    const cfg = await buscarComPrazo(`https://api.github.com/repos/${REPO_CONFIG}/contents/config_api.json?ref=main`,
      { headers: { Accept: "application/vnd.github.raw+json" } }).then((r) => (r.ok ? r.json() : null));
    const api = cfg && cfg.api ? String(cfg.api).replace(/\/$/, "") : "";
    if (api && (await buscarComPrazo(api + "/api/saude", {}, 5000).then((r) => r.ok).catch(() => false))) {
      modo.base = api; modo.remoto = true; return;
    }
  } catch { /* sem config ou PC desligado: segue para o estático */ }
  modo.estatico = true;
  modo.manifesto = await fetch("dados/manifesto.json").then((r) => r.json()).catch(() => null);
}

/**
 * Nome do arquivo estático de uma resposta. MESMA regra do gerar_estaticos.js:
 *   ("/api/resumo", {empresa:"GLO", nivel:"realista"}) -> "resumo_empresa-GLO_nivel-realista.json"
 */
function arquivoEstatico(caminho, params) {
  const partes = Object.entries(params)
    .filter(([, v]) => v !== "" && v != null)
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([k, v]) => `${k}-${String(v).replace(/[^A-Za-z0-9]/g, "")}`);
  return [caminho.replace("/api/", ""), ...partes].join("_") + ".json";
}

async function buscar(caminho, params = {}) {
  // Todas as perguntas levam o ano escolhido (menos o padrão, que não precisa)
  if (estado.ano && estado.ano !== anos.padrao) params = { ...params, ano: estado.ano };
  if (modo.estatico) {
    if (caminho === "/api/explorar") return explorarEstatico(params);
    const resp = await fetch("dados/" + arquivoEstatico(caminho, params));
    if (!resp.ok) throw new Error("arquivo estático não encontrado");
    return resp.json();
  }
  const qs = new URLSearchParams(Object.entries(params).filter(([, v]) => v !== "" && v != null));
  const resp = await fetch(modo.base + caminho + (qs.toString() ? "?" + qs : ""));
  if (!resp.ok) throw new Error((await resp.json().catch(() => ({}))).erro || resp.statusText);
  return resp.json();
}

/**
 * Explorar sem o PC: soma o "cubo" dados/explorar_cubo.json
 * (companhia × mês × aeroporto de origem × faixa horária). Devolve o mesmo
 * formato da rota /api/explorar. Destino, rota e dia da semana não estão no cubo.
 */
const cubos = {};   // um cubo por ano (explorar_cubo.json = ano padrão; explorar_cubo_2024.json ...)
async function explorarEstatico(p) {
  const arq = p.ano ? `dados/explorar_cubo_${p.ano}.json` : "dados/explorar_cubo.json";
  if (!cubos[arq]) cubos[arq] = await fetch(arq).then((r) => r.json());
  const cubo = cubos[arq];
  const col = Object.fromEntries(cubo.colunas.map((k, i) => [k, 4 + i]));
  const pre = p.nivel === "obrigacao_legal" ? "" : "_real";
  const cen = ["piso", "provavel", "teto"].includes(p.cenario) ? p.cenario : "provavel";
  const iCia = col[`cia${pre}_total_${cen}`], iAco = col[`acolhe${pre}_total_${cen}`];
  const fE = p.empresa ? cubo.empresas.indexOf(p.empresa) : -1;
  const fO = p.origem ? cubo.origens.indexOf(p.origem) : -1;
  const fF = p.faixa_horaria ? cubo.faixas.indexOf(p.faixa_horaria) : -1;
  const fM = Number(p.mes) || -1;
  const por = ["mes", "empresa", "origem", "faixa_horaria"].includes(p.por) ? p.por : "mes";
  const medidas = ["voos", "cancelados", "atrasados_15min", "atrasados_2h", "pax_transportados", "pax_afetados", "pax_hospedagem", "pax_realocacao"];
  const novo = () => ({ ...Object.fromEntries(medidas.map((m) => [m, 0])), custo_cia: 0, custo_acolhe: 0 });
  const somar = (a, l) => { for (const m of medidas) a[m] += l[col[m]]; a.custo_cia += l[iCia]; a.custo_acolhe += l[iAco]; };
  const total = novo(), grupos = new Map(), gruposEmp = new Map();
  for (const l of cubo.linhas) {
    const [e, m, o, f] = l;
    if ((fE !== -1 && e !== fE) || (fM !== -1 && m !== fM) || (fO !== -1 && o !== fO) || (fF !== -1 && f !== fF)) continue;
    const g = por === "mes" ? m : por === "empresa" ? cubo.empresas[e] : por === "origem" ? cubo.origens[o] : cubo.faixas[f];
    somar(total, l);
    if (!grupos.has(g)) grupos.set(g, novo());
    somar(grupos.get(g), l);
    if (p.comparar) {
      const k = g + "|" + cubo.empresas[e];
      if (!gruposEmp.has(k)) gruposEmp.set(k, { grupo: g, empresa: cubo.empresas[e], ...novo() });
      somar(gruposEmp.get(k), l);
    }
  }
  let lista = [...grupos.entries()].map(([grupo, s]) => ({ grupo, ...s }));
  lista.sort(por === "mes" ? (a, b) => a.grupo - b.grupo : (a, b) => b.custo_cia - a.custo_cia);
  lista = lista.slice(0, 31);
  const escolhidos = new Set(lista.map((l) => String(l.grupo)));
  return { total, grupos: lista, grupos_empresa: [...gruposEmp.values()].filter((g) => escolhidos.has(String(g.grupo))) };
}

// ---------------------------------------------------------------------------
// AJUDANTES DE GRÁFICO
// ---------------------------------------------------------------------------
Chart.defaults.font.family = "'Nunito Sans', Calibri, Arial, sans-serif";
Chart.defaults.color = "#4F647C";
Chart.defaults.plugins.legend.display = false;          // legendas em HTML, acima do gráfico
Chart.defaults.plugins.tooltip.backgroundColor = "#0B2440";
Chart.defaults.plugins.tooltip.padding = 9;
Chart.defaults.maintainAspectRatio = false;
Chart.defaults.animation = false;                        // redesenha na hora ao trocar filtro

/** Plugin que escreve o valor na ponta de cada barra (rótulo direto). */
const rotulosNaBarra = {
  id: "rotulosNaBarra",
  afterDatasetsDraw(chart, _args, opts) {
    if (!opts || !opts.formatar) return;
    const { ctx } = chart;
    ctx.save();
    ctx.font = "600 11px 'Nunito Sans', Arial";
    ctx.fillStyle = "#0B2440";
    chart.data.datasets.forEach((ds, i) => {
      const meta = chart.getDatasetMeta(i);
      if (meta.hidden) return;
      meta.data.forEach((barra, j) => {
        const v = ds.data[j];
        if (v == null) return;
        const horizontal = chart.options.indexAxis === "y";
        ctx.textAlign = horizontal ? "left" : "center";
        ctx.textBaseline = horizontal ? "middle" : "bottom";
        ctx.fillText(opts.formatar(v), horizontal ? barra.x + 5 : barra.x, horizontal ? barra.y : barra.y - 3);
      });
    });
    ctx.restore();
  },
};
Chart.register(rotulosNaBarra);

/** Cria (ou recria) um gráfico no <canvas id=...>. */
const configs = {};   // última configuração de cada gráfico (para redesenhar girado)
const girado = {};    // id do gráfico -> true se o usuário girou

function grafico(id, config) {
  configs[id] = config;
  if (graficos[id]) graficos[id].destroy();
  const cfg = config.type === "bar" && girado[id] ? girar(config) : config;
  graficos[id] = new Chart(document.getElementById(id), cfg);
  if (config.type === "bar") botaoGirar(id);
}

/** Troca barras em pé por deitadas (e vice-versa): inverte os eixos x e y. */
function girar(config) {
  const deitado = config.options.indexAxis === "y";
  const sc = config.options.scales || {};
  return {
    ...config,
    data: { ...config.data, datasets: config.data.datasets.map((d) => ({ ...d, maxBarThickness: deitado ? 110 : 26 })) },
    options: {
      ...config.options,
      indexAxis: deitado ? "x" : "y",
      scales: { x: sc.y, y: sc.x },
      layout: { padding: deitado ? { top: 20 } : { right: 64 } },
    },
  };
}

/** Coloca o botãozinho de girar no canto do gráfico (uma vez por canvas). */
function botaoGirar(id) {
  const caixa = document.getElementById(id).parentElement;
  if (caixa.querySelector(".girar")) return;
  const b = document.createElement("button");
  b.className = "girar";
  b.title = "Girar o gráfico (barras em pé / deitadas)";
  b.setAttribute("aria-label", b.title);
  b.innerHTML = '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12a9 9 0 1 1-3-6.7"/><path d="M21 3v6h-6"/></svg>';
  b.addEventListener("click", () => { girado[id] = !girado[id]; grafico(id, configs[id]); });
  caixa.appendChild(b);
}

/** Estilo de barra: fina, cantos arredondados só na ponta. */
const estiloBarra = (cor) => ({ backgroundColor: cor, borderRadius: 4, borderSkipped: "start", maxBarThickness: 110, categoryPercentage: .72, barPercentage: .92 });
const estiloBarraH = (cor) => ({ backgroundColor: cor, borderRadius: 4, borderSkipped: "start", maxBarThickness: 22, categoryPercentage: .8, barPercentage: .9 });

/**
 * Barras verticais: uma série (cor única) ou as 3 companhias lado a lado (modo Comparar).
 *   rotulos : lista das categorias do eixo x
 *   valorDe : (rotulo, empresa|null) -> número
 */
function seriesBarras(rotulos, valorDe, corUnica) {
  if (!estado.comparar) return [{ label: "", data: rotulos.map((r) => valorDe(r, null)), ...estiloBarra(corUnica) }];
  return EMPRESAS.map((e) => ({ label: NOME_EMPRESA[e], data: rotulos.map((r) => valorDe(r, e)), ...estiloBarra(COR_EMPRESA[e]) }));
}
const legendaCias = (id) => legenda(id, estado.comparar ? EMPRESAS.map((e) => [NOME_EMPRESA[e], COR_EMPRESA[e]]) : []);
const corDaVez = () => (estado.empresa ? COR_EMPRESA[estado.empresa] : COR_BARRA);

/** Legenda em HTML: [[nome, cor], ...] */
function legenda(id, itens) {
  document.getElementById(id).innerHTML = itens.map(([n, c]) => `<span><i style="background:${c}"></i>${esc(n)}</span>`).join("");
}

/** Escala sequencial (1 cor: teal), de claro a escuro, para mapas de calor. */
function corCalor(t) {
  t = Math.max(0, Math.min(1, t));
  const a = [234, 246, 247], b = [3, 78, 92];         // quase branco -> teal escuro
  const c = a.map((x, i) => Math.round(x + (b[i] - x) * t));
  return { fundo: `rgb(${c})`, texto: t > .55 ? "#fff" : "#0B2440" };
}

/** Tabela HTML simples. colunas: [{ t: título, k: chave | fn, n: numérica? }] */
function tabela(colunas, linhas) {
  const th = colunas.map((c) => `<th class="${c.n ? "n" : ""}">${esc(c.t)}</th>`).join("");
  const tr = linhas.map((l) => "<tr>" + colunas.map((c) => {
    const v = typeof c.k === "function" ? c.k(l) : l[c.k];
    return `<td class="${c.n ? "n" : ""}">${c.html ? v : esc(v)}</td>`;
  }).join("") + "</tr>").join("");
  return `<table><thead><tr>${th}</tr></thead><tbody>${tr}</tbody></table>`;
}

/** Escreve o título-conclusão de uma aba (aceita <em> para destacar). */
// Cada frase-conclusão também vira a resposta da pergunta na aba Conclusão
const RESPOSTA_DE = { "h-problema": "r-1", "h-companhias": "r-2", "h-aeroportos": "r-3", "h-horarios": "r-4", "h-reclamacoes": "r-5", "h-economia": "r-7" };
const titulo = (id, html) => {
  document.getElementById(id).innerHTML = html;
  if (RESPOSTA_DE[id]) document.getElementById(RESPOSTA_DE[id]).innerHTML = html;
};
const nomeCia = () => (estado.empresa ? "a " + NOME_EMPRESA[estado.empresa] : "as três companhias");
// Frases-conclusão: pedaços que mudam com os filtros
const nivelCurto = () => (estado.nivel === "realista" ? "realista" : "obrigação legal");
const prefixoCia = () => (estado.empresa ? `Na <em>${NOME_EMPRESA[estado.empresa]}</em>, v` : "V");   // "Na Gol, voos..." / "Voos..."
/** Força de uma correlação, em palavras (|r| ≥ 0,7 forte; ≥ 0,4 moderada; senão fraca). */
const forca = (r) => (Math.abs(r) >= 0.7 ? "forte" : Math.abs(r) >= 0.4 ? "moderada" : "fraca");
/** Posição de uma cia entre as 3, por uma coluna (0 = maior valor). */
const posicao = (linhas, chave, emp) => [...linhas].sort((a, b) => b[chave] - a[chave]).findIndex((l) => l.empresa === emp);

/** Dica (tooltip) que segue o mouse, usada nos mapas de calor. */
const dica = document.getElementById("dica");
document.addEventListener("mousemove", (e) => {
  const alvo = e.target.closest("[data-dica]");
  if (!alvo) { dica.hidden = true; return; }
  dica.innerHTML = alvo.dataset.dica;
  dica.hidden = false;
  dica.style.left = Math.min(e.clientX + 14, innerWidth - 270) + "px";
  dica.style.top = e.clientY + 14 + "px";
});

// ---------------------------------------------------------------------------
// BLOCO 1 - números grandes (pergunta 1)
// ---------------------------------------------------------------------------
async function desenharResumo() {
  const r = await buscar("/api/resumo", { empresa: estado.empresa, nivel: estado.nivel });
  const t = r.total;
  const economia = t.custo_provavel - t.acolhe_provavel;
  const nivelTxt = estado.nivel === "realista" ? "realista (quem de fato usa)" : "obrigação legal (100% usam)";
  document.getElementById("kpis").innerHTML = `
    <div class="kpi"><div class="titulo">Voos programados</div><div class="valor">${fmtInt(t.voos_programados)}</div>
      <div class="detalhe">${fmtInt(t.voos_2h_4h)} de 2 a 4 h · ${fmtInt(t.voos_acima_4h)} acima de 4 h · ${fmtInt(t.voos_cancelados)} cancelados</div></div>
    <div class="kpi"><div class="titulo">Passageiros afetados (&gt; 2 h ou cancelado)</div><div class="valor">${fmtCurto(t.pax_afetados)}</div>
      <div class="detalhe">${fmtPct(100 * t.pax_afetados / t.pax_transportados, 2)} dos ${fmtCurto(t.pax_transportados)} transportados ·
      <span class="selo-est">${fmtPct(100 * t.pax_estimados / t.pax_afetados, 0)} estimados</span></div></div>
    <div class="kpi estimado"><div class="titulo">Custo da companhia por ano <span class="selo-est">estimativa</span></div>
      <div class="valor">${fmtReais(t.custo_provavel)}</div>
      <div class="detalhe">faixa ${fmtReais(t.custo_piso)} a ${fmtReais(t.custo_teto)} · ${nivelTxt}</div></div>
    <div class="kpi destaque"><div class="titulo">Economia com a Acolhe Aero (provável)</div>
      <div class="valor">${fmtReais(economia)}</div>
      <div class="detalhe">${fmtPct(100 * economia / t.custo_provavel, 0)} do custo · antes de descontar o contrato</div></div>`;
  // Frases-conclusão: mudam com companhia, Comparar e nível (realista × obrigação legal)
  const pe = r.por_empresa || [];
  const maior = (f) => pe.reduce((a, b) => (f(b) > f(a) ? b : a), pe[0] || {});
  const gastaMais = maior((l) => l.custo_provavel);
  const economizaMais = maior((l) => l.custo_provavel - l.acolhe_provavel);
  titulo("h-problema", `${fmtCurto(t.pax_afetados)} passageiros afetados em ${anoAtual()}: custo provável de <em>${fmtReais(t.custo_provavel)} por ano</em> para ${nomeCia()} (${nivelCurto()})`
    + (estado.comparar && pe.length ? `; a <em>${NOME_EMPRESA[gastaMais.empresa]}</em> é a que mais gasta (${fmtReais(gastaMais.custo_provavel)})` : ""));
  titulo("h-economia", `Com a Acolhe Aero, ${nomeCia()} ${estado.empresa ? "economiza" : "economizam"}<em> ${fmtReais(economia)} por ano</em> (${fmtPct(100 * economia / t.custo_provavel, 0)} do custo provável, ${nivelCurto()})`
    + (estado.comparar && pe.length ? `; a maior economia é na <em>${NOME_EMPRESA[economizaMais.empresa]}</em> (${fmtReais(economizaMais.custo_provavel - economizaMais.acolhe_provavel)})` : ""));
  titulo("h-conclusao", `${estado.empresa ? "A " + NOME_EMPRESA[estado.empresa] + " gasta" : "As três companhias gastam"} <em>${fmtReais(t.custo_provavel)} por ano</em> com passageiros afetados; com a Acolhe Aero, a economia é de <em>${fmtReais(economia)}</em> (${fmtPct(100 * economia / t.custo_provavel, 0)}, ${nivelCurto()})`);

  // No modo Comparar, cada número grande ganha a linha "Azul · Gol · Latam"
  if (estado.comparar) {
    const linha = (fn) => `<div class="por-cia">${r.por_empresa.map((p) => `<span><i style="background:${COR_EMPRESA[p.empresa]}"></i>${NOME_EMPRESA[p.empresa]} ${fn(p)}</span>`).join("")}</div>`;
    const caixas = document.querySelectorAll("#kpis .kpi");
    caixas[0].insertAdjacentHTML("beforeend", linha((p) => fmtCurto(p.voos_programados)));
    caixas[1].insertAdjacentHTML("beforeend", linha((p) => fmtPct(100 * p.pax_afetados / p.pax_transportados, 2)));
    caixas[2].insertAdjacentHTML("beforeend", linha((p) => fmtReais(p.custo_provavel)));
    caixas[3].insertAdjacentHTML("beforeend", linha((p) => fmtReais(p.custo_provavel - p.acolhe_provavel)));
  }

  // Voos que geraram obrigação (fato medido no VRA): colunas verticais
  const ev = [["Atraso de 2 a 4 h", "voos_2h_4h", "alimentação"], ["Atraso acima de 4 h", "voos_acima_4h", "alimentação + hotel + realocação"], ["Cancelados", "voos_cancelados", "alimentação + hotel + realocação"]];
  const linhaCia = (e) => r.por_empresa.find((p) => p.empresa === e) || {};
  legendaCias("leg-eventos");
  grafico("g-eventos", {
    type: "bar",
    data: { labels: ev.map((e) => e[0]), datasets: seriesBarras(ev, (e, cia) => (cia ? linhaCia(cia)[e[1]] : t[e[1]]), corDaVez()) },
    options: {
      layout: { padding: { top: 22 } },
      scales: { y: { beginAtZero: true, grid: { color: "#EEF1F5" }, ticks: { callback: (v) => fmtCurto(v) } }, x: { grid: { display: false }, ticks: { font: { size: 13, weight: 600 } } } },
      plugins: {
        rotulosNaBarra: { formatar: (v) => fmtInt(v) + (estado.comparar ? "" : " voos") },
        tooltip: { callbacks: { label: (c) => ` ${c.dataset.label ? c.dataset.label + ": " : ""}${fmtInt(c.raw)} voos · obriga: ${ev[c.dataIndex][2]}` } },
      },
    },
  });
  desenharEconomiaSegmentos(r);
}

// ---------------------------------------------------------------------------
// BLOCO 2 - companhias (pergunta 6)
// ---------------------------------------------------------------------------
async function desenharCompanhias() {
  const r = await buscar("/api/companhias");
  const ano = r.ano;
  const barras = (id, chave) => grafico(id, {
    type: "bar",
    data: { labels: ano.map((l) => l.empresa_nome), datasets: [{ data: ano.map((l) => l[chave]), ...estiloBarra(ano.map((l) => COR_EMPRESA[l.empresa] + (estado.empresa && estado.empresa !== l.empresa ? "40" : ""))) }] },
    options: {
      layout: { padding: { top: 18 } },
      scales: { y: { beginAtZero: true, grid: { color: "#EEF1F5" }, ticks: { callback: (v) => v + "%" } }, x: { grid: { display: false } } },
      plugins: { rotulosNaBarra: { formatar: (v) => fmtPct(v, 2) }, tooltip: { callbacks: { label: (c) => `${fmtPct(c.raw, 2)} dos voos programados` } } },
    },
  });
  const pior = (k) => ano.reduce((a, b) => (b[k] > a[k] ? b : a));
  const p15 = pior("taxa_atrasados_15min"), p2h = pior("taxa_atrasados_2h"), pc = pior("taxa_cancelados");
  if (estado.empresa) {
    // Uma cia escolhida: a frase fala dela e da posição dela entre as três
    const eu = ano.find((l) => l.empresa === estado.empresa);
    const r15 = posicao(ano, "taxa_atrasados_15min", estado.empresa), r2h = posicao(ano, "taxa_atrasados_2h", estado.empresa);
    const lugar15 = ["é a que mais atrasa", "fica no meio entre as três", "é a que menos atrasa"][r15];
    const lugar2h = ["é a pior", "fica no meio", "é a melhor"][r2h];
    titulo("h-companhias", `<em>${eu.empresa_nome}</em> ${lugar15}: ${fmtPct(eu.taxa_atrasados_15min, 1)} dos voos com mais de 15 min; nos atrasos longos (&gt; 2 h), que geram custo, ${lugar2h} (${fmtPct(eu.taxa_atrasados_2h, 2)})`);
  } else titulo("h-companhias", p15.empresa === p2h.empresa
    ? `<em>${p15.empresa_nome}</em> atrasa mais: ${fmtPct(p15.taxa_atrasados_15min, 1)} dos voos com mais de 15 min e ${fmtPct(p2h.taxa_atrasados_2h, 2)} com mais de 2 h`
    : `<em>${p15.empresa_nome}</em> atrasa mais (${fmtPct(p15.taxa_atrasados_15min, 1)} &gt; 15 min), mas <em>${p2h.empresa_nome}</em> tem mais atrasos longos, os que geram custo (${fmtPct(p2h.taxa_atrasados_2h, 2)} &gt; 2 h)`);
  barras("g-q6-15", "taxa_atrasados_15min");
  barras("g-q6-2h", "taxa_atrasados_2h");
  barras("g-q6-canc", "taxa_cancelados");

  // Linhas: uma por companhia; a escolhida no filtro fica em destaque
  const empresas = ["AZU", "GLO", "TAM"];
  legenda("leg-q6", empresas.map((e) => [NOME_EMPRESA[e], COR_EMPRESA[e]]));
  grafico("g-q6-mes", {
    type: "line",
    data: {
      labels: MESES,
      datasets: empresas.map((e) => {
        const apagada = estado.empresa && estado.empresa !== e;
        return {
          label: NOME_EMPRESA[e],
          data: r.mes.filter((l) => l.empresa === e).sort((a, b) => a.mes - b.mes).map((l) => l.taxa_atrasados_15min),
          borderColor: COR_EMPRESA[e] + (apagada ? "40" : ""), backgroundColor: COR_EMPRESA[e],
          borderWidth: 2, pointRadius: 0, pointHoverRadius: 5, tension: .25,
        };
      }),
    },
    options: {
      interaction: { mode: "index", intersect: false },
      scales: { y: { beginAtZero: true, grid: { color: "#EEF1F5" }, ticks: { callback: (v) => v + "%" } }, x: { grid: { display: false } } },
      plugins: { tooltip: { callbacks: { label: (c) => ` ${c.dataset.label}: ${fmtPct(c.raw, 1)}` } } },
    },
  });
}

// ---------------------------------------------------------------------------
// BLOCO 3 - aeroportos (pergunta 7)
// ---------------------------------------------------------------------------
async function desenharAeroportos() {
  const r = await buscar("/api/aeroportos", { empresa: estado.empresa });
  // Top 10: com "Todas", mostra a Latam (pior taxa) e avisa no título
  if (estado.comparar) desenharTop10Comparado(r.comparacao);
  const emp = estado.empresa || "TAM";
  const top = r.top10.filter((l) => l.empresa === emp).sort((a, b) => b.taxa_atrasados_15min - a.taxa_atrasados_15min);
  if (!estado.comparar) {
  legenda("leg-q7", []);
  document.getElementById("tit-top10").textContent =
    `Top 10 aeroportos da ${NOME_EMPRESA[emp]}: % de voos com atraso > 15 min` + (estado.empresa ? "" : " (escolha a companhia ou Comparar no topo)");
  grafico("g-q7", {
    type: "bar",
    data: { labels: top.map((l) => rotuloAero2(l.origem)), datasets: [{ data: top.map((l) => l.taxa_atrasados_15min), ...estiloBarra(COR_EMPRESA[emp]) }] },
    options: {
      layout: { padding: { top: 20 } },
      scales: { y: { beginAtZero: true, grid: { color: "#EEF1F5" }, ticks: { callback: (v) => v + "%" } }, x: { grid: { display: false }, ticks: { autoSkip: false, maxRotation: 0, font: { size: 11 } } } },
      plugins: {
        rotulosNaBarra: { formatar: (v) => fmtPct(v, 1) },
        tooltip: { callbacks: { label: (c) => { const l = top[c.dataIndex]; return [` > 15 min: ${fmtPct(l.taxa_atrasados_15min, 1)}`, ` > 2 h: ${fmtPct(l.taxa_atrasados_2h, 2)}`, ` cancelados: ${fmtPct(l.taxa_cancelados, 2)}`, ` ${fmtInt(l.voos_programados)} voos programados`]; } } },
      },
    },
  });
  }

  const fonte = estado.empresa ? top : r.comparacao;
  const pa = fonte.reduce((a, b) => (b.taxa_atrasados_15min > a.taxa_atrasados_15min ? b : a));
  titulo("h-aeroportos", `Pior ponto: <em>${NOME_EMPRESA[pa.empresa]} em ${nomeAero(pa.origem)}</em>, com ${fmtPct(pa.taxa_atrasados_15min, 1)} dos voos atrasando mais de 15 min`);

  // Mapa de calor: aeroporto (linha) × companhia (coluna)
  const porAero = {};
  r.comparacao.forEach((l) => { (porAero[l.origem] ||= { cidade: l.origem_cidade, v: {} }).v[l.empresa] = l; });
  const max = Math.max(...r.comparacao.map((l) => l.taxa_atrasados_15min));
  const linhas = Object.entries(porAero).sort((a, b) => Math.max(...Object.values(b[1].v).map((x) => x.taxa_atrasados_15min)) - Math.max(...Object.values(a[1].v).map((x) => x.taxa_atrasados_15min)));
  let html = `<table class="calor"><thead><tr><th>Aeroporto</th>${["AZU", "GLO", "TAM"].map((e) => `<th class="n">${NOME_EMPRESA[e]}</th>`).join("")}</tr></thead><tbody>`;
  for (const [icao, a] of linhas) {
    html += `<tr><td>${esc(nomeAero(icao))} <span class="nota">(${icao})</span></td>`;
    for (const e of ["AZU", "GLO", "TAM"]) {
      const l = a.v[e];
      if (!l) { html += `<td class="cel" style="background:#F4F6F8;color:#9AA7B6">–</td>`; continue; }
      const c = corCalor(l.taxa_atrasados_15min / max);
      const realce = estado.empresa && estado.empresa !== e ? "opacity:.35;" : "";
      html += `<td class="cel" style="background:${c.fundo};color:${c.texto};${realce}" data-dica="<b>${esc(rotuloAero(icao))} · ${NOME_EMPRESA[e]}</b><br>&gt; 15 min: ${fmtPct(l.taxa_atrasados_15min, 1)}<br>&gt; 2 h: ${fmtPct(l.taxa_atrasados_2h, 2)}<br>cancelados: ${fmtPct(l.taxa_cancelados, 2)}<br>${fmtInt(l.voos_programados)} voos">${fmtPct(l.taxa_atrasados_15min, 1)}</td>`;
    }
    html += "</tr>";
  }
  html += `</tbody></table><div class="escala">0% <span class="barra" style="background:linear-gradient(90deg,${corCalor(0).fundo},${corCalor(1).fundo})"></span> ${fmtPct(max, 0)} · "–" = menos de 1.000 partidas</div>`;
  document.getElementById("calor-q7").innerHTML = html;
}

/** Modo Comparar: os 10 aeroportos com pior taxa (em qualquer cia), as 3 cias lado a lado. */
function desenharTop10Comparado(comp) {
  const porAero = {};
  comp.forEach((l) => { (porAero[l.origem] ||= { cidade: l.origem_cidade, v: {} }).v[l.empresa] = l; });
  const top = Object.entries(porAero)
    .sort((a, b) => Math.max(...Object.values(b[1].v).map((x) => x.taxa_atrasados_15min)) - Math.max(...Object.values(a[1].v).map((x) => x.taxa_atrasados_15min)))
    .slice(0, 10);
  document.getElementById("tit-top10").textContent = "10 aeroportos com maior % de voos com atraso > 15 min, por companhia";
  legendaCias("leg-q7");
  grafico("g-q7", {
    type: "bar",
    data: {
      labels: top.map(([icao]) => rotuloAero2(icao)),
      datasets: EMPRESAS.map((e) => ({ label: NOME_EMPRESA[e], data: top.map(([, a]) => (a.v[e] ? a.v[e].taxa_atrasados_15min : null)), ...estiloBarra(COR_EMPRESA[e]) })),
    },
    options: {
      scales: { y: { beginAtZero: true, grid: { color: "#EEF1F5" }, ticks: { callback: (v) => v + "%" } }, x: { grid: { display: false }, ticks: { autoSkip: false, maxRotation: 0, font: { size: 11 } } } },
      plugins: { tooltip: { callbacks: { label: (c) => (c.raw == null ? ` ${c.dataset.label}: menos de 1.000 partidas` : ` ${c.dataset.label}: ${fmtPct(c.raw, 1)}`) } } },
    },
  });
}

// ---------------------------------------------------------------------------
// BLOCO 4 - horários (pergunta 2): mapa de calor dia × hora + segmentos
// ---------------------------------------------------------------------------
async function desenharHorarios() {
  const linhas = await buscar("/api/horarios", { empresa: estado.empresa });
  const pct = (l) => (l.voos ? (100 * l.voos_afetados) / l.voos : 0);
  const max = Math.max(...linhas.filter((l) => l.voos >= 50).map(pct));   // ignora horas quase sem voo na escala
  // conclusão: qual faixa do dia tem a maior % de voos afetados
  const faixas = [["madrugada (0-5h)", 0, 5], ["manhã (6-11h)", 6, 11], ["tarde (12-17h)", 12, 17], ["noite (18-23h)", 18, 23]].map(([n, a, b]) => {
    const ls = linhas.filter((l) => l.hora_prevista >= a && l.hora_prevista <= b);
    const v = ls.reduce((s, l) => s + l.voos, 0), af = ls.reduce((s, l) => s + l.voos_afetados, 0);
    return { n, pct: v ? (100 * af) / v : 0 };
  }).sort((a, b) => b.pct - a.pct);
  titulo("h-horarios", `${prefixoCia()}oos da <em>${faixas[0].n}</em> são os mais afetados: ${fmtPct(faixas[0].pct, 1)} com atraso &gt; 2 h ou cancelados; a menor taxa é a da ${faixas[3].n}, com ${fmtPct(faixas[3].pct, 1)}`);
  let html = `<table class="calor horas"><thead><tr><th></th>${[...Array(24).keys()].map((h) => `<th>${h}h</th>`).join("")}</tr></thead><tbody>`;
  for (let d = 0; d < 7; d++) {
    html += `<tr><th style="text-align:left;font-size:.8rem">${DIAS[d]}</th>`;
    for (let h = 0; h < 24; h++) {
      const l = linhas.find((x) => x.dia_semana === d && x.hora_prevista === h);
      if (!l || !l.voos) { html += `<td class="cel" style="background:#F4F6F8"></td>`; continue; }
      const c = corCalor(pct(l) / max);
      html += `<td class="cel" style="background:${c.fundo}" data-dica="<b>${DIAS[d]}, ${h}h</b><br>${fmtPct(pct(l), 1)} dos voos afetados<br>${fmtInt(l.voos_afetados)} de ${fmtInt(l.voos)} voos<br>${fmtInt(l.pax_afetados)} passageiros afetados"></td>`;
    }
    html += "</tr>";
  }
  html += `</tbody></table><div class="escala">0% <span class="barra" style="background:linear-gradient(90deg,${corCalor(0).fundo},${corCalor(1).fundo})"></span> ${fmtPct(max, 1)} ou mais · passe o mouse para ver os números</div>`;
  document.getElementById("calor-q2").innerHTML = html;
  await desenharSegmentos();
}

async function desenharSegmentos() {
  const r = await buscar("/api/segmentos", { empresa: estado.empresa, dimensao: estado.dimensao, nivel: estado.nivel });
  if (r.carregando) { setTimeout(() => seguro(desenharSegmentos), 3000); return; }   // voos ainda carregando no servidor
  document.getElementById("tit-seg").textContent = `Onde cada tipo de gasto se concentra (custo provável, ${estado.nivel === "realista" ? "realista" : "obrigação legal"}, top 6)`;
  const nomeValor = (v) => (estado.dimensao === "mes" ? MESES[Number(v) - 1]
    : estado.dimensao === "aeroporto" ? rotuloAero2(v)
    : estado.dimensao === "rota" ? rotuloRota2(v) : v);
  legendaCias("leg-seg");
  const caixa = document.getElementById("seg-onde");
  caixa.innerHTML = ["alimentacao", "hospedagem", "realocacao"].map((s) =>
    `<div><div class="nota" style="font-weight:700;color:#0B3A6E;margin:0 0 2px">${NOME_SEGMENTO[s]}</div><div class="grafico"><canvas id="g-seg-${s}"></canvas></div></div>`).join("");
  for (const s of ["alimentacao", "hospedagem", "realocacao"]) {
    // top 6 pelo total (soma das cias escolhidas)
    const top = r.onde.filter((l) => l.segmento === s).sort((a, b) => b.custo_provavel - a.custo_provavel).slice(0, 6);
    const valor = (l, cia) => (cia ? (r.onde_empresa.find((x) => x.segmento === s && x.empresa === cia && String(x.valor) === String(l.valor)) || {}).custo_provavel ?? null : l.custo_provavel);
    grafico(`g-seg-${s}`, ({
      type: "bar",
      data: { labels: top.map((l) => nomeValor(l.valor)), datasets: seriesBarras(top, valor, corDaVez()) },
      options: {
        layout: { padding: { top: 16 } },
        scales: {
          y: { beginAtZero: true, grid: { color: "#EEF1F5" }, ticks: { callback: (v) => fmtCurto(v), maxTicksLimit: 5 } },
          x: { grid: { display: false }, ticks: { autoSkip: false, maxRotation: ["rota", "aeroporto"].includes(estado.dimensao) ? 0 : 40, font: { size: 10 } } },
        },
        plugins: {
          rotulosNaBarra: estado.comparar ? {} : { formatar: (v) => fmtCurto(v) },   // no Comparar, valores no tooltip
          tooltip: { callbacks: { label: (c) => ` ${c.dataset.label ? c.dataset.label + ": " : ""}custo provável ${fmtReais(c.raw)}` } },
        },
      },
    }));
  }
}

// ---------------------------------------------------------------------------
// BLOCO 5 - economia (perguntas 3 e 4)
// ---------------------------------------------------------------------------
function desenharEconomiaSegmentos(r) {
  const ordem = ["alimentacao", "hospedagem", "realocacao"];
  const rot = ["Alimentação", "Hospedagem", "Realocação"];
  if (estado.comparar) {
    // as 3 companhias lado a lado: economia provável com a Acolhe em cada tipo de gasto
    document.getElementById("tit-q4").innerHTML = 'Economia com a Acolhe por tipo de gasto, cenário provável <span class="selo-est">estimativa</span>';
    legendaCias("leg-q4");
    const valor = (k, e) => (r.segmentos_empresa.find((x) => x.empresa === e && x.segmento === k) || {}).economia_provavel;
    grafico("g-q4", {
      type: "bar",
      data: { labels: rot, datasets: seriesBarras(ordem, valor) },
      options: {
        layout: { padding: { top: 18 } },
        scales: { y: { beginAtZero: true, grid: { color: "#EEF1F5" }, ticks: { callback: (v) => fmtCurto(v) } }, x: { grid: { display: false } } },
        plugins: {
          rotulosNaBarra: { formatar: (v) => fmtCurto(v) },
          tooltip: { callbacks: { label: (c) => { const e = EMPRESAS[c.datasetIndex]; const x = r.segmentos_empresa.find((y) => y.empresa === e && y.segmento === ordem[c.dataIndex]); return [` ${NOME_EMPRESA[e]}: economia ${fmtReais(c.raw)}`, ` custo sozinha ${fmtReais(x.cia_provavel)} → com Acolhe ${fmtReais(x.acolhe_provavel)}`]; } } },
        },
      },
    });
    return;
  }
  // Com uma cia escolhida, a barra "sozinha" ganha a cor e o nome dela (igual ao Explorar)
  const cia = estado.empresa ? NOME_EMPRESA[estado.empresa] : "Companhia";
  const corCia = estado.empresa ? COR_EMPRESA[estado.empresa] : COR_CIA;
  document.getElementById("tit-q4").innerHTML = `Custo ${estado.empresa ? "da " + cia : "das três companhias"} por tipo de gasto, cenário provável <span class="selo-est">estimativa</span>`;
  const s = ordem.map((k) => r.segmentos.find((x) => x.segmento === k) || {});
  legenda("leg-q4", [[`${cia} sozinha`, corCia], ["Com a Acolhe Aero", COR_ACOLHE]]);
  grafico("g-q4", {
    type: "bar",
    data: {
      labels: rot,
      datasets: [
        { label: `${cia} sozinha`, data: s.map((x) => x.cia_provavel), ...estiloBarra(corCia) },
        { label: "Com a Acolhe Aero", data: s.map((x) => x.acolhe_provavel), ...estiloBarra(COR_ACOLHE) },
      ],
    },
    options: {
      layout: { padding: { top: 18 } },
      scales: { y: { beginAtZero: true, grid: { color: "#EEF1F5" }, ticks: { callback: (v) => fmtCurto(v) } }, x: { grid: { display: false } } },
      plugins: {
        rotulosNaBarra: { formatar: (v) => fmtReais(v) },
        tooltip: { callbacks: { label: (c) => ` ${c.dataset.label}: ${fmtReais(c.raw)} (faixa da cia: ${fmtReais(s[c.dataIndex].cia_piso)} a ${fmtReais(s[c.dataIndex].cia_teto)})` } },
      },
    },
  });
}

/** Perguntas 6 e "Recomendação" da aba Conclusão, a partir da tabela "Onde agir primeiro". */
function respostasAlvos(alvos) {
  if (!alvos || !alvos.length) return;
  const NOME_GASTO = { alimentacao: "alimentação", hospedagem: "hospedagem", realocacao: "realocação" };
  const conta = {};
  alvos.forEach((a) => { conta[a.segmento] = (conta[a.segmento] || 0) + 1; });
  const gasto = Object.keys(conta).sort((a, b) => conta[b] - conta[a])[0];
  const p = alvos[0];
  document.getElementById("r-6").innerHTML = `O maior ganho está na <em>${NOME_GASTO[gasto]}</em> (${conta[gasto]} dos ${alvos.length} maiores alvos); o primeiro é <em>${NOME_EMPRESA[p.empresa]} em ${nomeAero(p.aeroporto)}</em>, com ${fmtReais(p.economia_acolhe_provavel)} de economia por ano`;
  // os 3 primeiros aeroportos diferentes e a economia somada neles
  const aeros = [...new Set(alvos.map((a) => a.aeroporto))].slice(0, 3);
  const soma = alvos.filter((a) => aeros.includes(a.aeroporto)).reduce((s, a) => s + a.economia_acolhe_provavel, 0);
  document.getElementById("r-8").innerHTML = `Começar por <em>${aeros.map(nomeAero).join(", ").replace(/, ([^,]*)$/, " e $1")}</em>, com foco em ${NOME_GASTO[gasto]}: só esses alvos somam <em>${fmtReais(soma)} por ano</em> de economia (${nivelCurto()})`;
}

async function desenharAlvos() {
  const r = await buscar("/api/economia", { empresa: estado.empresa, nivel: estado.nivel });
  if (r.carregando) { setTimeout(() => seguro(desenharAlvos), 3000); return; }   // voos ainda carregando no servidor
  respostasAlvos(r.alvos);
  document.getElementById("tit-alvos").textContent = `Onde agir primeiro: maiores economias por aeroporto (${estado.nivel === "realista" ? "realista" : "obrigação legal"})`;
  document.getElementById("tab-alvos").innerHTML = tabela([
    { t: "Cia", k: (l) => `<i style="display:inline-block;width:10px;height:10px;border-radius:2px;background:${COR_EMPRESA[l.empresa]}"></i> ${NOME_EMPRESA[l.empresa]}`, html: true },
    { t: "Aeroporto", k: (l) => rotuloAero(l.aeroporto) },
    { t: "Gasto", k: (l) => ({ alimentacao: "Alimentação", hospedagem: "Hospedagem", realocacao: "Realocação" }[l.segmento]) },
    { t: "Afetados", k: (l) => fmtInt(l.pax_afetados), n: true },
    { t: "Custo da cia", k: (l) => fmtReais(l.custo_cia_provavel), n: true },
    { t: "Econ. Acolhe", k: (l) => `<b style="color:#037A83">${fmtReais(l.economia_acolhe_provavel)}</b>`, n: true, html: true },
    { t: "Igualar a melhor cia", k: (l) => fmtReais(l.economia_operacional_provavel), n: true },
  ], r.alvos);
}

// ---------------------------------------------------------------------------
// BLOCO 6 - reclamações (pergunta 5)
// ---------------------------------------------------------------------------
async function desenharReclamacoes() {
  const r = await buscar("/api/reclamacoes");
  const empresas = ["AZU", "GLO", "TAM"];
  document.getElementById("kpis-q5").innerHTML = r.correlacao.map((c) => `
    <div class="kpi" style="border-top-color:${COR_EMPRESA[c.empresa]}"><div class="titulo">${NOME_EMPRESA[c.empresa]}</div>
      <div class="valor">${c.reclamacoes_por_mil_afetados.toLocaleString("pt-BR")}</div>
      <div class="detalhe">reclamações por mil afetados · correlação no mesmo mês: <b>${c.correlacao_mesmo_mes.toLocaleString("pt-BR")}</b></div></div>`).join("");
  const cors = r.correlacao.map((c) => c.correlacao_mesmo_mes);
  const maisRec = r.correlacao.reduce((a, b) => (b.reclamacoes_por_mil_afetados > a.reclamacoes_por_mil_afetados ? b : a));
  const num = (x) => x.toLocaleString("pt-BR");
  if (estado.empresa) {
    // Uma cia escolhida: correlação dela (com a força em palavras) e posição em reclamações por afetado
    const eu = r.correlacao.find((c) => c.empresa === estado.empresa);
    const rk = posicao(r.correlacao, "reclamacoes_por_mil_afetados", estado.empresa);
    const lugar = ["a que mais recebe", "a segunda que mais recebe", "a que menos recebe"][rk];
    titulo("h-reclamacoes", `Na <em>${NOME_EMPRESA[eu.empresa]}</em>, ${eu.correlacao_mesmo_mes >= 0.4 ? "mais passageiros afetados, mais reclamações" : "a ligação entre afetados e reclamações é fraca"}: correlação <em>${forca(eu.correlacao_mesmo_mes)} (${num(eu.correlacao_mesmo_mes)})</em> no mesmo mês; é ${lugar} reclamações por afetado (${num(eu.reclamacoes_por_mil_afetados)} por mil)`);
  } else {
    const minC = Math.min(...cors), maxC = Math.max(...cors);
    titulo("h-reclamacoes", `${minC >= 0.4 ? "Mais passageiros afetados, mais reclamações" : "A ligação entre afetados e reclamações muda de uma companhia para outra"}: correlação de <em>${num(minC)} a ${num(maxC)}</em> no mesmo mês (${forca(minC) === forca(maxC) ? forca(minC) : forca(minC) + " a " + forca(maxC)}); ${NOME_EMPRESA[maisRec.empresa]} é a que mais recebe reclamações por afetado`);
  }
  legenda("leg-q5", empresas.map((e) => [NOME_EMPRESA[e], COR_EMPRESA[e]]));
  grafico("g-q5", {
    type: "line",
    data: {
      labels: MESES,
      datasets: empresas.map((e) => ({
        label: NOME_EMPRESA[e],
        data: r.mes.filter((l) => l.empresa === e).sort((a, b) => a.mes - b.mes).map((l) => l.reclamacoes_por_mil_afetados),
        borderColor: COR_EMPRESA[e] + (estado.empresa && estado.empresa !== e ? "40" : ""), backgroundColor: COR_EMPRESA[e],
        borderWidth: 2, pointRadius: 0, pointHoverRadius: 5, tension: .25,
      })),
    },
    options: {
      interaction: { mode: "index", intersect: false },
      scales: { y: { beginAtZero: true, grid: { color: "#EEF1F5" } }, x: { grid: { display: false } } },
      plugins: { tooltip: { callbacks: { label: (c) => { const l = r.mes.find((x) => x.empresa === empresas[c.datasetIndex] && x.mes === c.dataIndex + 1); return ` ${c.dataset.label}: ${c.raw.toLocaleString("pt-BR")} por mil (${fmtInt(l.reclamacoes)} reclamações, ${fmtCurto(l.pax_afetados)} afetados)`; } } } },
    },
  });
}

// ---------------------------------------------------------------------------
// BLOCO 7 - explorar voo a voo (vw_analise_voo)
// ---------------------------------------------------------------------------
let pedidoExplorar = 0;   // número do último pedido: respostas antigas que chegam atrasadas são ignoradas
async function desenharExplorar() {
  const v = (id) => document.getElementById(id).value;
  const por = v("x-por");
  const comparar = estado.comparar && por !== "empresa";
  const meu = ++pedidoExplorar;
  const painel = document.querySelector("#aba-explorar .corpo");
  painel.classList.add("carregando");          // apaga o painel enquanto o banco responde
  let r;
  try {
    r = await buscar("/api/explorar", {
      empresa: estado.empresa, nivel: estado.nivel, mes: v("x-mes"), origem: v("x-origem"),
      destino: v("x-destino"), faixa_horaria: v("x-faixa"), cenario: v("x-cenario"), por, comparar: comparar ? 1 : "",
    });
  } finally {
    if (meu === pedidoExplorar) painel.classList.remove("carregando");
  }
  if (meu !== pedidoExplorar) return;          // chegou outra escolha depois desta: não desenha
  if (r.carregando) {
    // Servidor ainda lendo os voos para a memória: mostra o progresso e tenta de novo em 3 s
    document.getElementById("kpis-x").innerHTML =
      `<div class="kpi" style="grid-column:1/-1"><div class="titulo">Preparando os voos</div>
        <div class="valor">${r.pct != null ? r.pct + "%" : fmtCurto(r.voos) + " voos"}</div>
        <div class="detalhe">só na primeira vez depois de ligar o servidor</div></div>`;
    document.getElementById("tit-x").textContent = `Carregando os voos de ${anoAtual()}…`;
    setTimeout(() => { if (meu === pedidoExplorar) seguro(desenharExplorar); }, 3000);
    return;
  }
  const t = r.total;
  const cenarioTxt = document.getElementById("x-cenario").selectedOptions[0].text;
  document.getElementById("kpis-x").innerHTML = `
    <div class="kpi"><div class="titulo">Voos</div><div class="valor">${fmtInt(t.voos)}</div>
      <div class="detalhe">${fmtPct(100 * t.atrasados_15min / (t.voos || 1), 1)} &gt; 15 min · ${fmtPct(100 * t.cancelados / (t.voos || 1), 2)} cancelados</div></div>
    <div class="kpi"><div class="titulo">Passageiros afetados</div><div class="valor">${fmtCurto(t.pax_afetados || 0)}</div>
      <div class="detalhe">de ${fmtCurto(t.pax_transportados || 0)} transportados (${fmtPct(100 * (t.pax_afetados || 0) / (t.pax_transportados || 1), 2)})</div>
      <div class="detalhe" title="Atraso > 4 h ou cancelamento com partida entre 21h e 6h (hora local). Inclui moradores da cidade, que recebem só transporte.">${fmtCurto(t.pax_hospedagem || 0)} com pernoite (${fmtPct(100 * (t.pax_hospedagem || 0) / (t.pax_transportados || 1), 2)})</div></div>
    <div class="kpi estimado"><div class="titulo">Custo da companhia <span class="selo-est">estimativa</span></div><div class="valor">${fmtReais(t.custo_cia || 0)}</div>
      <div class="detalhe">cenário ${cenarioTxt} · ${estado.nivel === "realista" ? "realista" : "obrigação legal"}</div></div>
    <div class="kpi destaque"><div class="titulo">Economia com a Acolhe</div><div class="valor">${fmtReais((t.custo_cia || 0) - (t.custo_acolhe || 0))}</div>
      <div class="detalhe">custo com Acolhe: ${fmtReais(t.custo_acolhe || 0)}</div></div>`;

  const nome = (g) => (por === "mes" ? MESES[g - 1] : por === "empresa" ? NOME_EMPRESA[g]
    : por === "origem" ? rotuloAero(g) : por === "rota" ? rotuloRota(g) : g);
  const nomeEixo = (g) => (por === "origem" ? rotuloAero2(g) : por === "rota" ? rotuloRota2(g) : nome(g));
  const grupos = r.grupos.slice(0, por === "mes" ? 12 : 12);
  const porTexto = document.getElementById("x-por").selectedOptions[0].text;
  let datasets;
  if (comparar) {
    document.getElementById("tit-x").textContent = `Custo de cada companhia por ${porTexto} (sem a Acolhe)`;
    legendaCias("leg-x");
    datasets = EMPRESAS.map((e) => ({
      label: NOME_EMPRESA[e],
      data: grupos.map((g) => (r.grupos_empresa.find((x) => x.empresa === e && String(x.grupo) === String(g.grupo)) || {}).custo_cia ?? null),
      ...estiloBarra(COR_EMPRESA[e]),
    }));
  } else {
    // Com uma cia escolhida, a barra "sozinha" ganha a cor e o nome dela
    const cia = estado.empresa ? NOME_EMPRESA[estado.empresa] : "Companhia";
    const corCia = estado.empresa ? COR_EMPRESA[estado.empresa] : COR_CIA;
    document.getElementById("tit-x").textContent =
      `Custo ${estado.empresa ? "da " + cia : "das três companhias"} × com a Acolhe, por ${porTexto}`;
    legenda("leg-x", [[`${cia} sozinha`, corCia], ["Com a Acolhe Aero", COR_ACOLHE]]);
    datasets = [
      { label: `${cia} sozinha`, data: grupos.map((l) => l.custo_cia), ...estiloBarra(corCia) },
      { label: "Com a Acolhe Aero", data: grupos.map((l) => l.custo_acolhe), ...estiloBarra(COR_ACOLHE) },
    ];
  }
  grafico("g-x", {
    type: "bar",
    data: { labels: grupos.map((l) => nomeEixo(l.grupo)), datasets },
    options: {
      scales: {
        y: { beginAtZero: true, grid: { color: "#EEF1F5" }, ticks: { callback: (x) => fmtCurto(x), maxTicksLimit: 5 } },
        x: { grid: { display: false }, ticks: { autoSkip: false, maxRotation: por === "rota" || por === "origem" ? 0 : 30, font: { size: por === "rota" ? 10 : 11 } } },
      },
      plugins: { tooltip: { callbacks: { label: (c) => ` ${c.dataset.label}: ${fmtReais(c.raw)}` } } },
    },
  });

  // Tabela: no Comparar, uma linha por grupo × companhia
  const linhas = comparar
    ? grupos.flatMap((g) => EMPRESAS.map((e) => r.grupos_empresa.find((x) => x.empresa === e && String(x.grupo) === String(g.grupo))).filter(Boolean))
    : r.grupos;
  const colunas = [
    { t: "Grupo", k: (l) => nome(l.grupo) },
    ...(comparar ? [{ t: "Cia", k: (l) => `<i style="display:inline-block;width:10px;height:10px;border-radius:2px;background:${COR_EMPRESA[l.empresa]}"></i> ${NOME_EMPRESA[l.empresa]}`, html: true }] : []),
    { t: "Voos", k: (l) => fmtInt(l.voos), n: true },
    { t: "> 15 min", k: (l) => fmtPct(100 * l.atrasados_15min / l.voos, 1), n: true },
    { t: "Cancel.", k: (l) => fmtPct(100 * l.cancelados / l.voos, 2), n: true },
    { t: "Afetados", k: (l) => fmtInt(l.pax_afetados), n: true },
    { t: "Custo cia", k: (l) => fmtReais(l.custo_cia), n: true },
    { t: "Com Acolhe", k: (l) => fmtReais(l.custo_acolhe), n: true },
  ];
  document.getElementById("tab-x").innerHTML = tabela(colunas, linhas);
}

// ---------------------------------------------------------------------------
// BLOCO 8 - premissas e conferência
// ---------------------------------------------------------------------------
async function desenharPremissas() {
  const r = await buscar("/api/premissas");
  const num = (v) => (v == null ? "–" : v.toLocaleString("pt-BR"));
  document.getElementById("tab-premissas").innerHTML = tabela([
    { t: "Item", k: (l) => `<b>${esc(l.item.replaceAll("_", " "))}</b><br><span class="nota">${esc(l.unidade)}</span>`, html: true },
    { t: "Cenário", k: "cenario" },
    { t: "Piso", k: (l) => num(l.piso), n: true }, { t: "Provável", k: (l) => num(l.provavel), n: true }, { t: "Teto", k: (l) => num(l.teto), n: true },
    { t: "Fonte", k: (l) => `<span class="nota">${esc(l.fonte)}</span>`, html: true },
  ], r.premissas);
  document.getElementById("tab-conferencia").innerHTML = tabela([
    { t: "Cia", k: (l) => NOME_EMPRESA[l.empresa] || l.empresa }, { t: "Período", k: "periodo" }, { t: "Indicador", k: "indicador" },
    { t: "ANAC", k: (l) => fmtPct(l.valor_anac, 2), n: true }, { t: "Calculado", k: (l) => fmtPct(l.valor_calculado, 2), n: true },
    { t: "Dif. (p.p.)", k: (l) => num(l.diferenca_pp), n: true },
    { t: "Fonte", k: (l) => `<span class="nota">${esc(l.fonte)}</span>`, html: true },
  ], r.conferencia);
  // Só 2025 tem números publicados da ANAC copiados no script (critério ±2 p.p.)
  if (!r.conferencia.length)
    document.getElementById("tab-conferencia").innerHTML =
      `<p class="nota">Sem valores publicados da ANAC cadastrados para ${anoAtual()}: a conferência (±2 p.p.) foi feita com 2025.</p>`;
}

// ---------------------------------------------------------------------------
// FILTROS E INÍCIO
// ---------------------------------------------------------------------------
/** Liga um grupo de botões "segmentados" a uma chave do estado. */
function ligarSegmentado(id, chave, aoMudar) {
  document.getElementById(id).addEventListener("click", (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    document.querySelectorAll(`#${id} button`).forEach((x) => x.classList.toggle("ativo", x === b));
    estado[chave] = b.dataset.v;
    aoMudar();
  });
}

/** Roda uma função de desenho e, se falhar, avisa no topo sem travar o resto. */
async function seguro(fn) {
  try { await fn(); } catch (e) {
    console.error(e);
    const s = document.getElementById("status");
    s.className = "status erro"; s.textContent = "erro: " + e.message;
  }
}

/**
 * Troca a companhia em todo o painel.
 *   v = "" (todas) | "AZU" | "GLO" | "TAM" | "comparar" (as 3 lado a lado)
 * Deixa o botão do topo e o menu do Explorar mostrando a mesma escolha.
 */
function escolherEmpresa(v) {
  document.querySelectorAll("#f-empresa button").forEach((x) => x.classList.toggle("ativo", x.dataset.v === v));
  document.getElementById("x-empresa").value = v;
  // "Comparar" = API recebe todas as cias, e os gráficos separam por companhia
  estado.comparar = v === "comparar";
  estado.empresa = estado.comparar ? "" : v;
  return atualizarTudo();
}

/**
 * Troca o ano em todo o painel (caixa "Ano" do topo).
 *   Cada ano é um banco; os menus do Explorar (aeroportos) também mudam.
 *   Em ano novo, o servidor lê os voos do Explorar na 1ª vez (~1 min).
 */
async function escolherAno(v) {
  estado.ano = Number(v) || null;
  document.querySelectorAll(".ano-atual").forEach((el) => { el.textContent = anoAtual(); });
  try { preencherMenusExplorar(await buscar("/api/filtros")); } catch (e) { console.error(e); }
  await Promise.all([atualizarTudo(), seguro(desenharPremissas)]);
}

/** Preenche os menus do Explorar com os aeroportos do ano (mantém a escolha se ainda existir). */
function preencherMenusExplorar(f) {
  (f.cadastro || []).forEach((a) => { if (a.cidade) CIDADE_AEROPORTO[a.icao] = a.cidade; });
  const opAero = f.aeroportos.map((a) => `<option value="${esc(a.origem)}">${esc(rotuloAero(a.origem))}</option>`).join("");
  for (const id of ["x-origem", "x-destino"]) {
    const sel = document.getElementById(id), antes = sel.value;
    sel.innerHTML = `<option value="">${id === "x-origem" ? "todas" : "todos"}</option>` + opAero;
    sel.value = [...sel.options].some((o) => o.value === antes) ? antes : "";
  }
}

async function atualizarTudo() {
  await Promise.all([desenharResumo, desenharCompanhias, desenharAeroportos, desenharHorarios, desenharAlvos, desenharReclamacoes, desenharExplorar].map(seguro));
}

// ---------------------------------------------------------------------------
// ABAS (um capítulo da história por vez, sem rolagem)
// ---------------------------------------------------------------------------
// Link "← Portfólio": só no GitHub Pages (no PC ou pelo túnel o "../" não existe)
{
  const h = location.hostname;
  document.getElementById("voltar-portfolio").hidden = h === "localhost" || h === "127.0.0.1" || h.endsWith(".trycloudflare.com");
}
const ORDEM_ABAS = [...document.querySelectorAll("#abas button")].map((b) => b.dataset.aba);
let abaAtual = ORDEM_ABAS.includes(location.hash.slice(1)) ? location.hash.slice(1) : "inicio";
// cartões do roteiro (página inicial) levam ao capítulo
document.querySelectorAll("[data-ir]").forEach((el) => el.addEventListener("click", () => mostrarAba(el.dataset.ir)));
document.querySelectorAll(".lateral-perguntas li").forEach((li) => li.addEventListener("click", () => mostrarAba(li.dataset.aba)));

function mostrarAba(nome) {
  abaAtual = nome;
  document.querySelectorAll("#abas button").forEach((b) => b.classList.toggle("ativa", b.dataset.aba === nome));
  document.querySelectorAll(".aba").forEach((s) => s.classList.toggle("ativa", s.id === "aba-" + nome));
  // barra lateral: destaca a(s) pergunta(s) que esta aba responde (nenhuma no Início/Explorar/Premissas)
  // (a Conclusão responde todas: destaca as 7)
  document.querySelectorAll(".lateral-perguntas li").forEach((li) => li.classList.toggle("ativa", li.dataset.aba === nome || nome === "conclusao"));
  history.replaceState(null, "", "#" + nome);
  const i = ORDEM_ABAS.indexOf(nome);
  document.getElementById("anterior").disabled = i === 0;
  document.getElementById("proximo").disabled = i === ORDEM_ABAS.length - 1;
  // gráficos criados com a aba escondida têm tamanho zero: ajusta ao aparecer
  Object.values(graficos).forEach((g) => { g.resize(); g.update("none"); });
}
const passarAba = (passo) => {
  const i = ORDEM_ABAS.indexOf(abaAtual) + passo;
  if (i >= 0 && i < ORDEM_ABAS.length) mostrarAba(ORDEM_ABAS[i]);
};
document.getElementById("abas").addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) mostrarAba(b.dataset.aba); });
document.getElementById("anterior").addEventListener("click", () => passarAba(-1));
document.getElementById("proximo").addEventListener("click", () => passarAba(1));
document.addEventListener("keydown", (e) => {
  if (e.target.closest("select, input")) return;          // não atrapalha os menus do "Explorar"
  if (e.key === "ArrowRight") passarAba(1);
  if (e.key === "ArrowLeft") passarAba(-1);
});
mostrarAba(abaAtual);

async function iniciar() {
  // espera a fonte Nunito Sans (até 2 s): o Chart.js mede os rótulos com ela.
  // Sem internet, segue com Calibri/Arial.
  await Promise.race([
    Promise.all(["400 12px 'Nunito Sans'", "600 11px 'Nunito Sans'"].map((f) => document.fonts.load(f))),
    new Promise((ok) => setTimeout(ok, 2000)),
  ]).catch(() => {});
  const status = document.getElementById("status");
  try {
    await decidirModo();
    // Anos disponíveis: ao vivo pergunta à API; no estático vem no manifesto
    try {
      const a = modo.estatico ? { padrao: modo.manifesto?.ano_padrao, anos: modo.manifesto?.anos } : await buscar("/api/anos");
      if (a && a.padrao && a.anos?.length) { anos.padrao = a.padrao; anos.lista = a.anos; }
    } catch { /* servidor antigo sem /api/anos: fica só o ano padrão */ }
    const selAno = document.getElementById("f-ano");
    selAno.innerHTML = anos.lista.map((a) => `<option value="${a === anos.padrao ? "" : a}">${a}</option>`).join("");
    selAno.disabled = anos.lista.length < 2;
    document.querySelectorAll(".ano-atual").forEach((el) => { el.textContent = anoAtual(); });
    const f = await buscar("/api/filtros");
    if (modo.estatico) {
      const quando = modo.manifesto ? new Date(modo.manifesto.gerado_em).toLocaleDateString("pt-BR") : "";
      status.className = "status estatico"; status.textContent = `dados estáticos${quando ? " de " + quando : ""}`;
      status.title = "O PC com o banco está desligado: a página mostra a última cópia dos resultados.";
      // o cubo estático não tem destino, rota nem dia da semana
      const xd = document.getElementById("x-destino");
      xd.disabled = true; xd.title = "disponível quando o PC com o banco está ligado";
      document.querySelectorAll('#x-por option[value="rota"], #x-por option[value="dia_semana"]').forEach((o) => {
        o.disabled = true; o.textContent += " (só ao vivo)";
      });
    } else {
      status.className = "status ok";
      status.textContent = modo.remoto ? "ao vivo (banco no PC)" : "banco conectado";
    }
    // preenche os menus do "explorar"
    document.getElementById("x-mes").insertAdjacentHTML("beforeend", MESES.map((m, i) => `<option value="${i + 1}">${m}</option>`).join(""));
    preencherMenusExplorar(f);
    document.getElementById("x-faixa").insertAdjacentHTML("beforeend", f.faixas_horarias.map((x) => `<option>${esc(x)}</option>`).join(""));
  } catch (e) {
    status.className = "status erro"; status.textContent = "sem conexão com o banco";
    return;
  }
  // Companhia: o filtro do topo e o menu "Companhia" do Explorar são o MESMO filtro.
  // Mudar um atualiza o outro e redesenha todas as abas.
  document.getElementById("f-empresa").addEventListener("click", (e) => {
    const b = e.target.closest("button");
    if (b) escolherEmpresa(b.dataset.v);
  });
  document.getElementById("x-empresa").addEventListener("change", (e) => escolherEmpresa(e.target.value));
  // Ano: troca o banco lido por todas as abas
  document.getElementById("f-ano").addEventListener("change", (e) => escolherAno(e.target.value));
  // Realista × Obrigação legal: redesenha tudo que mostra custo (abas 1, 4, 6 e Explorar)
  ligarSegmentado("f-nivel", "nivel", () => Promise.all([desenharResumo, desenharSegmentos, desenharAlvos, desenharExplorar].map(seguro)));
  ligarSegmentado("f-dimensao", "dimensao", () => seguro(desenharSegmentos));
  // Limpar filtros do Explorar: volta cada menu ao padrão e redesenha
  document.getElementById("x-limpar").addEventListener("click", () => {
    escolherEmpresa(EMPRESA_PADRAO);
    const padrao = { "x-mes": "", "x-origem": "", "x-destino": "", "x-faixa": "", "x-cenario": "provavel", "x-por": "mes" };
    Object.entries(padrao).forEach(([id, v]) => { document.getElementById(id).value = v; });
    seguro(desenharExplorar);
  });
  ["x-mes", "x-origem", "x-destino", "x-faixa", "x-cenario", "x-por"].forEach((id) =>
    document.getElementById(id).addEventListener("change", () => seguro(desenharExplorar)));
  await Promise.all([atualizarTudo(), seguro(desenharPremissas)]);
  mostrarAba(abaAtual);
}

iniciar();
