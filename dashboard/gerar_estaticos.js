/*
================================================================================
 gerar_estaticos.js  -  monta a versão do dashboard para o GitHub Pages
================================================================================

 POR QUE EXISTE
   O GitHub Pages só hospeda arquivos (HTML, CSS, JS, JSON): não roda o Node
   nem enxerga o MySQL do seu PC. Então este script "fotografa" as respostas
   da API em arquivos .json. A página no Pages lê essas fotos quando o seu PC
   está desligado, e lê a API ao vivo (pelo túnel) quando ele está ligado.

      MySQL ──► servidor.js (rotas) ──► gerar_estaticos.js ──► pages/dados/*.json
                                                              pages/index.html ...

 O QUE GERA (pasta F:\dados\dashboard\pages\  =  o site inteiro do Pages)
   pages/index.html, app.js, estilo.css, logo.png   cópia da pasta publico
   pages/vendor/chart.umd.min.js                     biblioteca dos gráficos
   pages/dados/<rota>_<filtros>.json                 uma resposta por combinação
        ex.: resumo_empresa-GLO_nivel-realista.json
   pages/dados/explorar_cubo.json                    Explorar resumido (cia × mês × aeroporto × faixa)
   pages/dados/manifesto.json                        data em que foi gerado + anos disponíveis
   OUTROS ANOS (bancos anac_projeto_2024...): os mesmos arquivos com "_ano-2024"
        ex.: resumo_ano-2024_empresa-GLO_nivel-realista.json, explorar_cubo_2024.json
        (o ano padrão, 2025, fica sem "ano" no nome, como antes)

 COMO RODAR
   node gerar_estaticos.js              (não precisa do servidor ligado; não pede nada)
   node gerar_estaticos.js --publicar   idem + envia pages/ para dashboard/pages/ no GitHub
   Termina com código 0 se deu certo e 1 se deu erro.
   Chamado todo dia pelo F:\dados\atualizar_dados.py depois de atualizar o banco.

 QUEM CHAMA QUEM
   main()
     |-- lê o config.env (usuário e senha do MySQL)
     |-- criarApp(pool)              as MESMAS rotas do servidor.js
     |-- memoria.carregar(pool)      voos na memória (usa o cache/ se o banco não mudou)
     |-- liga num endereço local temporário e pede cada combinação de filtros
     |-- grava os .json + copia a página
================================================================================
*/

const fs = require("fs");
const path = require("path");

// Lê o config.env mesmo quando chamado só com "node gerar_estaticos.js"
try { process.loadEnvFile(path.join(__dirname, "config.env")); } catch { /* já carregado ou sem arquivo */ }

const { criarPool } = require("./banco");
const { criarApp } = require("./servidor");
const memoria = require("./explorar_memoria");
const anos = require("./anos");

const PASTA_SAIDA = path.join(__dirname, "pages");
const PASTA_DADOS = path.join(PASTA_SAIDA, "dados");

// Valores de cada filtro (os mesmos que a página manda para a API)
const EMPRESAS = ["", "AZU", "GLO", "TAM"];          // "" = todas (e também o Comparar)
const NIVEIS = ["realista", "obrigacao_legal"];
const DIMENSOES = ["aeroporto", "rota", "mes", "dia_semana", "faixa_horaria"];

/**
 * Nome do arquivo de uma resposta. A página (app.js, função arquivoEstatico)
 * usa EXATAMENTE a mesma regra para achar o arquivo:
 *   ("/api/resumo", {empresa:"GLO", nivel:"realista"}) -> "resumo_empresa-GLO_nivel-realista.json"
 *   ("/api/companhias", {})                            -> "companhias.json"
 */
function arquivoEstatico(caminho, params) {
  const partes = Object.entries(params)
    .filter(([, v]) => v !== "" && v != null)
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([k, v]) => `${k}-${String(v).replace(/[^A-Za-z0-9]/g, "")}`);
  return [caminho.replace("/api/", ""), ...partes].join("_") + ".json";
}

/** Todas as combinações que a página pode pedir. */
function pedidos() {
  const lista = [["/api/filtros", {}], ["/api/reclamacoes", {}], ["/api/premissas", {}]];
  for (const nivel of NIVEIS) lista.push(["/api/companhias", { nivel }], ["/api/aeroportos", { nivel }]);
  for (const empresa of EMPRESAS) {
    lista.push(["/api/horarios", { empresa }]);
    for (const nivel of NIVEIS) {
      lista.push(["/api/resumo", { empresa, nivel }], ["/api/economia", { empresa, nivel }]);
      for (const dimensao of DIMENSOES) lista.push(["/api/segmentos", { empresa, dimensao, nivel }]);
    }
  }
  return lista;
}

/** Copia uma pasta inteira (sem subpastas de dados antigos). */
function copiarPasta(origem, destino) {
  fs.mkdirSync(destino, { recursive: true });
  for (const nome of fs.readdirSync(origem)) {
    const de = path.join(origem, nome), para = path.join(destino, nome);
    if (fs.statSync(de).isDirectory()) copiarPasta(de, para);
    else fs.copyFileSync(de, para);
  }
}

async function main() {
  const inicio = Date.now();
  const pool = criarPool();
  const app = criarApp(pool);

  console.log("[1/4] Lendo os voos (cache/ se o banco não mudou; senão MySQL, ~1-2 min)...");
  await memoria.carregar(pool);

  console.log("[2/4] Pedindo cada combinação de filtros à API...");
  const servidor = await new Promise((ok) => { const s = app.listen(0, "127.0.0.1", () => ok(s)); });
  const base = `http://127.0.0.1:${servidor.address().port}`;
  fs.rmSync(PASTA_DADOS, { recursive: true, force: true });
  fs.mkdirSync(PASTA_DADOS, { recursive: true });
  // Um ano de cada vez: o padrão (2025) sem "ano" no nome dos arquivos; os outros com "ano-2024"
  const { padrao, anos: listaAnos } = await anos.listar();
  let total = 0, voos = 0;
  for (const ano of listaAnos) {
    const ctx = await anos.contexto(ano === padrao ? null : ano);
    if (ctx.carga) await ctx.carga;                           // voos do Explorar daquele ano
    const lista = pedidos();
    for (const [caminho, p] of lista) {
      const params = ano === padrao ? p : { ...p, ano };
      const qs = new URLSearchParams(Object.entries(params).filter(([, v]) => v !== ""));
      const resp = await fetch(`${base}${caminho}${qs.size ? "?" + qs : ""}`);
      if (!resp.ok) throw new Error(`${caminho} ${qs} respondeu ${resp.status}`);
      fs.writeFileSync(path.join(PASTA_DADOS, arquivoEstatico(caminho, params)), await resp.text());
    }
    total += lista.length;
    console.log(`      ${ano}: ${lista.length} arquivos .json`);

    console.log(`[3/4] ${ano} - Explorar: cubo companhia × mês × aeroporto × faixa...`);
    if (!ctx.memoria.pronto()) throw new Error(`os voos de ${ano} não foram lidos (veja o erro acima)`);
    const c = ctx.memoria.cubo();
    fs.writeFileSync(path.join(PASTA_DADOS, ano === padrao ? "explorar_cubo.json" : `explorar_cubo_${ano}.json`), JSON.stringify(c));
    console.log(`      ${c.linhas.length.toLocaleString("pt-BR")} linhas (de ${ctx.memoria.situacao.voos.toLocaleString("pt-BR")} voos)`);
    if (ano === padrao) voos = ctx.memoria.situacao.voos;
  }
  servidor.close();
  fs.writeFileSync(path.join(PASTA_DADOS, "manifesto.json"),
    JSON.stringify({ gerado_em: new Date().toISOString(), voos, arquivos: total, ano_padrao: padrao, anos: listaAnos }));

  console.log("[4/4] Copiando a página e a biblioteca de gráficos...");
  copiarPasta(path.join(__dirname, "publico"), PASTA_SAIDA);
  fs.mkdirSync(path.join(PASTA_SAIDA, "vendor"), { recursive: true });
  fs.copyFileSync(path.join(__dirname, "node_modules", "chart.js", "dist", "chart.umd.min.js"),
    path.join(PASTA_SAIDA, "vendor", "chart.umd.min.js"));
  fs.writeFileSync(path.join(PASTA_SAIDA, ".nojekyll"), "");   // Pages entrega os arquivos como estão

  await pool.end();
  console.log(`✔ Pronto em ${((Date.now() - inicio) / 1000).toFixed(0)} s: ${PASTA_SAIDA}`);
}

// ------------------------------------------------------------------------------
// PUBLICAR (opcional):  node gerar_estaticos.js --publicar
// Envia a pasta pages/ para dashboard/pages/ no repositório, num commit só,
// pela API do GitHub (não precisa ter o git instalado). Usa o GITHUB_TOKEN do
// config.env (o mesmo do abrir_tunel.js). O push dispara o workflow do Pages.
//
//   pages/*  ──blobs──► árvore nova (base = main atual) ──► commit ──► main
// ------------------------------------------------------------------------------
const REPO = process.env.GITHUB_REPO || "gustavotoigo-max/acolhe-aero-analise-portifolio";
const DESTINO_REPO = "dashboard/pages";

function listarArquivos(pasta, base = pasta) {
  return fs.readdirSync(pasta).flatMap((nome) => {
    const caminho = path.join(pasta, nome);
    return fs.statSync(caminho).isDirectory() ? listarArquivos(caminho, base) : [path.relative(base, caminho).split(path.sep).join("/")];
  });
}

async function publicar() {
  const token = process.env.GITHUB_TOKEN;
  if (!token) throw new Error("falta GITHUB_TOKEN no config.env (abra o 3_abrir_tunel.bat uma vez para guardar o token)");
  const api = async (metodo, rota, corpo) => {
    const resp = await fetch(`https://api.github.com/repos/${REPO}${rota}`, {
      method: metodo,
      headers: { Authorization: `Bearer ${token}`, Accept: "application/vnd.github+json", "User-Agent": "acolhe-aero-dashboard" },
      body: corpo ? JSON.stringify(corpo) : undefined,
    });
    if (!resp.ok) throw new Error(`GitHub ${metodo} ${rota}: ${resp.status} ${(await resp.text()).slice(0, 150)}`);
    return resp.json();
  };
  const ref = await api("GET", "/git/ref/heads/main");
  const commitAtual = await api("GET", `/git/commits/${ref.object.sha}`);
  const arquivos = listarArquivos(PASTA_SAIDA);
  const arvore = [];
  for (const rel of arquivos) {                     // um "blob" por arquivo
    const blob = await api("POST", "/git/blobs", {
      content: fs.readFileSync(path.join(PASTA_SAIDA, rel)).toString("base64"), encoding: "base64" });
    arvore.push({ path: `${DESTINO_REPO}/${rel}`, mode: "100644", type: "blob", sha: blob.sha });
  }
  const nova = await api("POST", "/git/trees", { base_tree: commitAtual.tree.sha, tree: arvore });
  if (nova.sha === commitAtual.tree.sha) { console.log("      nada mudou: sem commit"); return; }
  const commit = await api("POST", "/git/commits", {
    message: `Dashboard: dados estáticos de ${new Date().toLocaleDateString("pt-BR")}`, tree: nova.sha, parents: [ref.object.sha] });
  await api("PATCH", "/git/refs/heads/main", { sha: commit.sha });
  console.log(`      ✔ ${arquivos.length} arquivos enviados para ${REPO}/${DESTINO_REPO} (o Pages atualiza em ~1-2 min)`);
}

if (require.main === module) {
  const comPublicar = process.argv.includes("--publicar");
  main().then(async () => {
    if (comPublicar) { console.log("[5/5] Publicando no GitHub..."); await publicar(); }
  }).then(() => process.exit(0)).catch((erro) => {
    console.error("✘ Falhou:", erro.message);
    process.exit(1);
  });
}

module.exports = { arquivoEstatico };
