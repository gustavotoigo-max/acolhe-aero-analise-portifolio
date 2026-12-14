/*
================================================================================
 banco.js  -  conexão com o MySQL (usado pelo servidor.js)
================================================================================

   servidor.js ──consultar(sql)──► banco.js ──► pool de conexões ──► MySQL
                                      │
                                      └── guarda a resposta por 10 min (cache)

 POOL: em vez de abrir e fechar uma conexão a cada pergunta, o pool deixa
       algumas abertas e reaproveita. É mais rápido.

 CACHE: os resultados (tabelas res_*) só mudam quando você roda o
       analisar_dados.py de novo. Então guardamos cada resposta por 10 minutos;
       a segunda pessoa que abrir o dashboard nem chega a tocar no banco.
       Rodou o analisar_dados.py? Feche e abra o servidor para limpar o cache.

 Dados de acesso: arquivo config.env (DB_HOST, DB_PORTA, DB_USUARIO, DB_SENHA, DB_BANCO).

 VÁRIOS ANOS: cada ano é um banco (anac_projeto = 2025, anac_projeto_2024...).
       criarPool(banco) abre um pool para o banco pedido (anos.js cuida disso)
       e o cache separa as respostas por banco.
================================================================================
*/

const mysql = require("mysql2/promise");

const DURACAO_CACHE_MS = 10 * 60 * 1000;  // 10 minutos
const cache = new Map();                   // chave: sql + valores  ->  { quando, linhas }

/** Cria o pool usando os dados do config.env (banco = o do config.env, ou o informado). */
function criarPool(banco = process.env.DB_BANCO || "anac_projeto") {
  const pool = mysql.createPool({
    host: process.env.DB_HOST || "127.0.0.1",
    port: Number(process.env.DB_PORTA || 3306),
    user: process.env.DB_USUARIO || "dashboard_leitura",
    password: process.env.DB_SENHA || "",
    database: banco,
    // MySQL 8.4 usa a senha "caching_sha2_password": na 1ª conexão ele manda
    // uma chave para proteger a senha. Como o banco está NESTE PC (127.0.0.1),
    // a senha nunca passa pela rede, então podemos aceitar essa chave.
    allowPublicKeyRetrieval: true,
    connectionLimit: 5,
    decimalNumbers: true,   // DECIMAL do MySQL chega como número, não como texto
    supportBigNumbers: true,
    bigNumberStrings: false,
  });
  pool.banco = banco;   // usado na chave do cache (a mesma pergunta em anos diferentes)
  return pool;
}

/**
 * Roda um SELECT e devolve as linhas (lista de objetos { coluna: valor }).
 *   sql     : texto com "?" no lugar de cada valor vindo da URL
 *   valores : lista com os valores, na ordem dos "?"
 */
async function consultar(pool, sql, valores = []) {
  const chave = (pool.banco || "") + "|" + sql + "|" + JSON.stringify(valores);
  const guardado = cache.get(chave);
  if (guardado && Date.now() - guardado.quando < DURACAO_CACHE_MS) return guardado.linhas;

  const [linhas] = await pool.query(sql, valores);
  // SUM() no MySQL devolve DECIMAL; aqui garantimos número comum para o gráfico
  const limpas = linhas.map((l) => {
    const o = {};
    for (const [k, v] of Object.entries(l)) o[k] = typeof v === "bigint" ? Number(v) : v;
    return o;
  });
  cache.set(chave, { quando: Date.now(), linhas: limpas });
  return limpas;
}

module.exports = { criarPool, consultar };
