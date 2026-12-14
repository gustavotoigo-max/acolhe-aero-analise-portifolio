/*
================================================================================
 criar_usuario_leitura.js  -  cria no MySQL o usuário que o dashboard usa
================================================================================
 Rode UMA vez:   npm run criar-usuario     (ou dois cliques em 1_preparar.bat)

   você (root, senha de admin) ──► MySQL: cria "dashboard_leitura"
                                          com permissão só de SELECT
                                          no banco anac_projeto

 Por quê: se alguém de fora mexer no dashboard, o pior que consegue é LER os
 resultados. Não dá para apagar, alterar nem ver outros bancos.

 A senha desse usuário já está no config.env (DB_SENHA). O script pede só a
 senha do root (a que você criou na instalação do MySQL; nos scripts Python
 está como "root").
================================================================================
*/

const mysql = require("mysql2/promise");
const readline = require("readline/promises");

async function main() {
  const usuario = process.env.DB_USUARIO || "dashboard_leitura";
  const senha = process.env.DB_SENHA;
  const banco = process.env.DB_BANCO || "anac_projeto";
  if (!senha) throw new Error("DB_SENHA está vazio no config.env");

  // 1. Pede a senha do root (Enter = "root", a mesma dos scripts Python)
  const rl = readline.createInterface({ input: process.stdin, output: process.stdout });
  const senhaRoot = (await rl.question('Senha do root do MySQL (Enter = "root"): ')) || "root";
  rl.close();

  // 2. Entra como root
  const conn = await mysql.createConnection({
    host: process.env.DB_HOST || "127.0.0.1",
    port: Number(process.env.DB_PORTA || 3306),
    user: "root",
    password: senhaRoot,
    // MySQL 8.4 (caching_sha2_password): aceita a chave do servidor. Seguro
    // aqui porque o banco está neste PC (127.0.0.1), fora da internet.
    allowPublicKeyRetrieval: true,
  });

  // 3. Cria (ou recria) o usuário só de leitura, válido apenas neste PC
  //    'localhost' e '127.0.0.1' são o mesmo PC escrito de dois jeitos
  for (const host of ["localhost", "127.0.0.1"]) {
    await conn.query("DROP USER IF EXISTS ?@?", [usuario, host]);
    await conn.query("CREATE USER ?@? IDENTIFIED BY ?", [usuario, host, senha]);  // usa o padrão do MySQL (caching_sha2_password)
    await conn.query(`GRANT SELECT, SHOW VIEW ON \`${banco}\`.* TO ?@?`, [usuario, host]);
  }
  await conn.end();

  console.log(`✔ Usuário "${usuario}" criado: só pode LER o banco ${banco}.`);
  console.log("  Agora rode 2_iniciar_dashboard.bat (ou npm start).");
}

main().catch((erro) => {
  console.error("✘ Não deu certo:", erro.message);
  console.error("  Confira a senha do root e se o MySQL está ligado.");
  process.exitCode = 1;
});
