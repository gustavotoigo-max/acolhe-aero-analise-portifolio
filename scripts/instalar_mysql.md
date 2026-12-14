# Como instalar o MySQL no Windows (passo 2 do projeto)

Tempo: uns 20 minutos. Versão recomendada: **MySQL 8.4 LTS** (versão de suporte longo, a mais usada em cursos).

## 1. Baixar
1. Abra https://dev.mysql.com/downloads/mysql/
2. Em "Select Version", escolha **8.4.x LTS**. Em "Select Operating System", **Microsoft Windows**.
3. Baixe o **Windows (x86, 64-bit), MSI Installer**.
4. Na página seguinte, clique em **"No thanks, just start my download"** (não precisa criar conta).

## 2. Instalar
1. Abra o arquivo `.msi` baixado e escolha o tipo **Typical**.
2. No fim, deixe marcada a opção para abrir o **MySQL Configurator**.

## 3. Configurar (MySQL Configurator)
1. **Type and Networking:** deixe "Development Computer" e a porta **3306**.
2. **Accounts and Roles:** crie a senha do usuário `root`. **Anote essa senha**: vamos precisar dela no script de carga e no dashboard.
3. **Windows Service:** deixe marcado "Start the MySQL Server at System Startup".
4. Avance até "Execute" e depois "Finish".

## 4. (Opcional) Programa para ver o banco
Instale o **MySQL Workbench** (https://dev.mysql.com/downloads/workbench/) se quiser ver as tabelas com o mouse. Não é obrigatório: o script e o dashboard funcionam sem ele.

## 5. Testar
No menu Iniciar, abra **"MySQL 8.4 Command Line Client"**, digite a senha do root e rode:

    SELECT VERSION();

Se aparecer `8.4.x`, está pronto. Me avise e eu mando o script que cria o banco e carrega os CSVs.
