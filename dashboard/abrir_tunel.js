/*
================================================================================
 abrir_tunel.js  -  abre o túnel e avisa a página do GitHub Pages
================================================================================

 POR QUE EXISTE
   O túnel grátis da Cloudflare ("quick tunnel") ganha um endereço novo
   (https://xxxx.trycloudflare.com) cada vez que abre. A página no GitHub
   Pages precisa saber esse endereço para buscar os dados ao vivo no seu PC.
   Este script abre o túnel, pega o endereço e grava no arquivo
   config_api.json do repositório. A página lê esse arquivo ao abrir.

      3_abrir_tunel.bat
         └─► abrir_tunel.js ──► cloudflared ──► "https://xxxx.trycloudflare.com"
                    │
                    └─► GitHub: config_api.json = { "api": "https://xxxx..." }
                                        ▲
         página no Pages ──lê───────────┘──► busca /api/... nesse endereço

 PRECISA (uma vez só)
   Um token do GitHub com permissão de escrever SÓ neste repositório
   (fine-grained token, "Contents: Read and write"). Na 1ª vez o script pede
   para colar o token e guarda no config.env (GITHUB_TOKEN). O config.env
   nunca vai para o GitHub.
   Sem token o túnel funciona igual, só não avisa a página do Pages.

 AO FECHAR (Ctrl + C)
   Apaga o endereço do config_api.json: a página volta direto aos dados
   estáticos. Se a janela for fechada no X, a página percebe sozinha que o
   endereço não responde (em ~5 s) e usa os dados estáticos.
================================================================================
*/

const { spawn } = require("child_process");
const fs = require("fs");
const path = require("path");
const readline = require("readline");

const PORTA = Number(process.env.PORTA || 3000);
const REPO = process.env.GITHUB_REPO || "gustavotoigo-max/acolhe-aero-analise-portifolio";
const ARQUIVO = "config_api.json";                     // na raiz do repositório, branch main
const CONFIG_ENV = path.join(__dirname, "config.env");

/** Pergunta algo na janela preta. */
function perguntar(texto) {
  const rl = readline.createInterface({ input: process.stdin, output: process.stdout });
  return new Promise((ok) => rl.question(texto, (r) => { rl.close(); ok(r.trim()); }));
}

/** Pega o token do config.env; se não tiver, pede uma vez e guarda. */
async function obterToken() {
  if (process.env.GITHUB_TOKEN) return process.env.GITHUB_TOKEN;
  console.log("\nPara a página do GitHub Pages achar este túnel, cole um token do GitHub");
  console.log("(fine-grained, só este repositório, permissão Contents: Read and write).");
  const token = await perguntar("Token (ou Enter para pular): ");
  if (!token) return "";
  fs.appendFileSync(CONFIG_ENV, `\n# Token do GitHub para avisar a página do Pages (abrir_tunel.js)\nGITHUB_TOKEN=${token}\n`);
  console.log("Token guardado no config.env.\n");
  return token;
}

/** Grava { api: endereco } no config_api.json do repositório (cria ou atualiza). */
async function gravarEndereco(token, endereco) {
  const url = `https://api.github.com/repos/${REPO}/contents/${ARQUIVO}`;
  const cab = { Authorization: `Bearer ${token}`, Accept: "application/vnd.github+json", "User-Agent": "acolhe-aero-dashboard" };
  const atual = await fetch(url + "?ref=main", { headers: cab });
  const sha = atual.ok ? (await atual.json()).sha : undefined;      // precisa do "sha" para atualizar um arquivo que já existe
  const conteudo = JSON.stringify({ api: endereco, atualizado_em: new Date().toISOString() }, null, 2) + "\n";
  const resp = await fetch(url, {
    method: "PUT", headers: cab,
    body: JSON.stringify({
      message: endereco ? "Túnel do dashboard: novo endereço" : "Túnel do dashboard: fechado",
      content: Buffer.from(conteudo).toString("base64"), branch: "main", ...(sha ? { sha } : {}),
    }),
  });
  if (!resp.ok) throw new Error(`GitHub respondeu ${resp.status}: ${(await resp.text()).slice(0, 200)}`);
}

/** Se o cloudflared fechar com erro: mostra o que ele disse e a causa provável, em português. */
function explicarErro(texto) {
  console.log("\n----- o que o cloudflared disse (últimas linhas) -----");
  console.log(texto || "(nada)");
  console.log("------------------------------------------------------\n");
  const casos = [
    [/429|Too Many Requests|rate limit/i, "A Cloudflare limitou pedidos de túnel rápido por alguns minutos. Espere uns 10 minutos e tente de novo."],
    [/no such host|lookup|dial tcp|i\/o timeout|connection refused|failed to request quick Tunnel/i, "O cloudflared não conseguiu falar com a Cloudflare (internet, antivírus/firewall ou rede da empresa bloqueando). Teste em outra rede ou libere o cloudflared no firewall."],
    [/config(uration)? file.*(exists|found)|not supported.*config/i, "Existe um config.yml do cloudflared (pasta C:\\Users\\<você>\\.cloudflared). O túnel rápido não funciona com ele: renomeie esse arquivo para config_antigo.yml e abra de novo."],
    [/flag provided but not defined|unknown flag|Incorrect Usage/i, "Versão antiga do cloudflared. Atualize: winget upgrade Cloudflare.cloudflared"],
  ];
  const caso = casos.find(([re]) => re.test(texto));
  console.log(caso ? "Causa provável: " + caso[1] : "Copie as linhas acima e mande para o Claude.");
}

async function main() {
  const token = await obterToken();
  console.log(`Abrindo o túnel para http://127.0.0.1:${PORTA} (o 2_iniciar_dashboard.bat precisa estar aberto)...\n`);
  const tunel = spawn("cloudflared", ["tunnel", "--url", `http://127.0.0.1:${PORTA}`], { stdio: ["ignore", "pipe", "pipe"] });
  let avisado = false;
  const log = [];          // últimas linhas do cloudflared: mostradas se ele fechar com erro

  // O cloudflared escreve o endereço no meio do log: procuramos https://....trycloudflare.com
  const ler = async (pedaco) => {
    for (const linha of String(pedaco).split(/\r?\n/)) if (linha.trim()) { log.push(linha); if (log.length > 25) log.shift(); }
    const achou = String(pedaco).match(/https:\/\/[a-z0-9-]+\.trycloudflare\.com/);
    if (!achou || avisado) return;
    avisado = true;
    console.log("========================================================");
    console.log(" Link do dashboard (direto):  " + achou[0]);
    console.log("========================================================");
    if (!token) { console.log(" (sem token: a página do Pages continua com os dados estáticos)"); return; }
    try {
      await gravarEndereco(token, achou[0]);
      console.log(" ✔ Página do GitHub Pages avisada: ela vai mostrar os dados AO VIVO.");
    } catch (erro) {
      console.log(" ✘ Não consegui avisar o GitHub: " + erro.message);
    }
    console.log(" Deixe esta janela aberta. Para fechar o túnel: Ctrl + C.\n");
  };
  tunel.stdout.on("data", ler);
  tunel.stderr.on("data", ler);
  tunel.on("error", (e) => { console.error("✘ Não achei o cloudflared:", e.message); process.exit(1); });
  tunel.on("exit", (codigo) => {
    console.log("Túnel fechado (código " + codigo + ").");
    if (codigo) explicarErro(log.join("\n"));
    process.exit(0);
  });

  // Ctrl + C: apaga o endereço no GitHub antes de sair
  process.on("SIGINT", async () => {
    console.log("\nFechando o túnel...");
    if (token && avisado) await gravarEndereco(token, "").catch(() => {});
    tunel.kill();
    process.exit(0);
  });
}

main();
