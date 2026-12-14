/*
================================================================================
 anos.js  -  um banco por ano (caixa "Ano" do dashboard)
================================================================================

 POR QUE EXISTE
   Cada ano analisado é um banco separado no MySQL, criado pelos scripts
   Python com o ano na linha de comando (python carregar_mysql.py 2024):

      anac_projeto        ->  2025 (o padrão; é o banco de sempre)
      anac_projeto_2024   ->  2024
      anac_projeto_2023   ->  2023

   Assim, rodar um ano nunca apaga o outro, e as tabelas (res_*, analise_voo,
   vw_analise_voo...) têm o MESMO formato em todos: a API só troca o banco.

 COMO FUNCIONA
      página ──/api/resumo?ano=2024──► servidor.js ──contexto(2024)──► anos.js
                                                                        │
            ┌───────────────────────────────────────────────────────────┘
            ▼
      { pool do anac_projeto_2024, memória do Explorar de 2024 }

   - O ano padrão (2025) é aberto quando o servidor liga, como antes.
   - Os outros anos só abrem quando alguém escolhe o ano na página (o 1º
     clique num ano novo lê os voos dele para o Explorar; depois fica rápido).
   - Quais anos existem: pergunta ao MySQL quais bancos anac_projeto* o
     usuário do dashboard pode ler (SHOW DATABASES). Rodou um ano novo com o
     servidor ligado? Ele aparece sozinho em até 1 minuto.

 QUEM CHAMA QUEM
   servidor.js  criarApp(pool) ──► iniciar(pool)       (registra o ano padrão)
   servidor.js  rota(...)      ──► contexto(ano)       (pool + memória do ano)
   servidor.js  /api/anos      ──► listar()
   gerar_estaticos.js          ──► listar() + contexto(ano) para cada ano
================================================================================
*/

const { criarPool } = require("./banco");
const memoriaPadrao = require("./explorar_memoria");

const BANCO_BASE = process.env.DB_BANCO || "anac_projeto";   // banco do ano padrão
const ANO_PADRAO = Number(process.env.DB_ANO || 2025);       // ano que o banco base guarda
const ANO_MIN = 2000, ANO_MAX = 2100;                        // só aceita anos com 4 dígitos razoáveis

const contextos = new Map();            // ano -> { ano, banco, pool, memoria, carga }
let poolPadrao = null;
let anosGuardados = null;               // última resposta de listar()
let anosQuando = 0;

/** Nome do banco de um ano: 2025 -> anac_projeto | 2024 -> anac_projeto_2024 */
function bancoDoAno(ano) {
  return ano === ANO_PADRAO ? BANCO_BASE : `${BANCO_BASE}_${ano}`;
}

/** Registra o ano padrão com o pool e a memória que o servidor já usa. */
function iniciar(pool) {
  poolPadrao = pool;
  if (!contextos.has(ANO_PADRAO))
    contextos.set(ANO_PADRAO, { ano: ANO_PADRAO, banco: BANCO_BASE, pool, memoria: memoriaPadrao, carga: null });
}

/**
 * Anos disponíveis (do mais novo para o mais antigo), olhando os bancos
 * anac_projeto* que existem. Guarda a resposta por 1 minuto.
 */
async function listar() {
  if (anosGuardados && Date.now() - anosQuando < 60 * 1000) return anosGuardados;
  const anos = new Set([ANO_PADRAO]);
  try {
    const [linhas] = await poolPadrao.query("SHOW DATABASES");
    for (const l of linhas) {
      const nome = String(Object.values(l)[0]);
      const m = nome.match(new RegExp(`^${BANCO_BASE}_(\\d{4})$`));
      if (m && +m[1] >= ANO_MIN && +m[1] <= ANO_MAX) anos.add(+m[1]);
    }
  } catch (erro) {
    console.error("[aviso] não consegui listar os anos:", erro.message);
  }
  anosGuardados = { padrao: ANO_PADRAO, anos: [...anos].sort((a, b) => b - a) };
  anosQuando = Date.now();
  return anosGuardados;
}

/**
 * Pool + memória do ano pedido. Ano vazio/inválido = ano padrão.
 * Um ano que não existe no MySQL gera erro (a rota responde 404).
 */
async function contexto(anoPedido) {
  const ano = Number(anoPedido);
  if (!anoPedido || !Number.isInteger(ano) || ano === ANO_PADRAO) return contextos.get(ANO_PADRAO);
  if (contextos.has(ano)) return contextos.get(ano);
  let { anos } = await listar();
  if (!anos.includes(ano)) { anosGuardados = null; ({ anos } = await listar()); }  // pode ter sido criado agora
  if (!anos.includes(ano)) { const e = new Error(`ano ${ano} não encontrado`); e.status = 404; throw e; }
  const banco = bancoDoAno(ano);
  const ctx = { ano, banco, pool: criarPool(banco), memoria: memoriaPadrao.criarMemoria(`explorar_${ano}`), carga: null };
  contextos.set(ano, ctx);
  console.log(`  Ano ${ano}: abrindo o banco ${banco} e lendo os voos do Explorar em segundo plano...`);
  ctx.carga = ctx.memoria.carregar(ctx.pool).catch((erro) =>
    console.error(`  (Explorar ${ano} seguirá usando o MySQL direto:`, erro.message + ")"));
  return ctx;
}

module.exports = { iniciar, listar, contexto, bancoDoAno, ANO_PADRAO };
