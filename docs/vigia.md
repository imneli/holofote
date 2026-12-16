# Vigie sua cidade em 5 minutos

O **vigia** é um robô gratuito que roda o Holofote na sua cidade toda semana, no GitHub, e
**abre uma issue só quando aparece um indício novo**. Não precisa de servidor nem de
computador ligado, e não custa nada.

```
toda segunda-feira
  → analisa os contratos dos últimos 90 dias da prefeitura
  → compara com a análise da semana anterior
  → achou algo novo? abre uma issue com o resumo e o link do relatório completo
```

## Passo a passo

**1. Crie um repositório** em https://github.com/new
- Nome: algo como `vigia-minha-cidade`.
- Marque **Private** (recomendado, veja [Cuidados](#cuidados)).
- Marque **"Add a README file"**, para o repositório não começar vazio.

**2. Adicione o workflow**
- No repositório novo, clique em **Add file → Create new file**.
- No nome do arquivo, digite `.github/workflows/vigia.yml`.
- Cole o conteúdo de [vigia.yml](https://github.com/imneli/holofote/blob/main/docs/vigia/vigia.yml).

**3. Troque a cidade**
Na linha `CIDADE: "Sua Cidade UF"`, coloque a sua cidade com a UF, por exemplo `"Uberlândia MG"`.
Se não souber se o nome está certo, teste antes no seu computador:

```bash
uvx holofote orgaos "Uberlândia MG"
```

Clique em **Commit changes**.

**4. Espere a primeira análise**
- Ela começa sozinha assim que você salva o arquivo (acompanhe em **Actions**). Para rodar de novo quando quiser: **Actions → Vigia do Holofote → Run workflow**.
- A primeira análise leva alguns minutos, porque baixa todos os contratos e consulta o cadastro de cada empresa na Receita. As próximas aproveitam o cache: pedem ao PNCP só o que mudou desde a semana anterior e são bem mais rápidas.
- Nas rodadas agendadas, o vigia espera alguns minutos ao acaso antes de começar. Assim vários vigias da mesma segunda-feira não chegam ao PNCP ao mesmo tempo.
- No fim aparece uma issue **"Primeira análise de …"** com todos os indícios encontrados até agora.

Pronto. A partir daí ele roda sozinho toda segunda-feira e só abre issue quando aparece algo novo. Para receber por e-mail, deixe o repositório como **Watch → All Activity** (o GitHub já faz isso por padrão para o dono). Para avisar quem não usa o GitHub, veja [Receber avisos no Telegram](#receber-avisos-no-telegram).

## O que conta como "novo"

- Um indício que não existia na semana anterior: uma empresa recém-aberta contratada, um novo par de fornecedores com o mesmo sócio, um valor fora do padrão.
- Um indício que **ficou mais grave**, por exemplo de médio para grave.

Um indício já conhecido que só ganhou mais um contrato (o mesmo grupo de sócios vendendo de novo, por exemplo) **não** gera issue nova. Testando com dados reais, contar esses casos fazia quase todo alerta reaparecer toda semana. O relatório HTML de cada execução continua mostrando tudo.

## Ajustes

| O quê | Onde |
|---|---|
| Dia e horário | `cron: "17 11 * * 1"`: minuto, hora (UTC, 3h a mais que Brasília), dia do mês, mês, dia da semana. `* * 1` = segunda-feira |
| Período analisado | `DIAS: "90"` |
| Cidade inteira | `CIDADE_INTEIRA: "sim"` analisa os 15 órgãos municipais com mais contratações (secretarias, fundos, autarquias), não só a prefeitura. Use em capitais como São Paulo, onde cada secretaria publica com CNPJ próprio |
| Rodar agora | Actions → Vigia do Holofote → Run workflow |
| Avisos fora do GitHub | Secrets `HOLOFOTE_TELEGRAM_*`, `HOLOFOTE_WEBHOOK_URL` ou `HOLOFOTE_SMTP_*`; `AVISO_SEMANAL` e `WEBHOOK_FORMATO`. Veja [Receber avisos no Telegram](#receber-avisos-no-telegram) |
| Recomeçar do zero | Apague `dados/ultima-analise.json`: a próxima rodada vira uma "primeira análise" |

O relatório completo em HTML de cada semana fica em **Actions → (a execução) → Artifacts**.

## Receber avisos no Telegram

Quem quer acompanhar a cidade não precisa ter conta no GitHub: o vigia pode mandar um resumo curto dos indícios novos para um chat do Telegram, com o link da issue. A mensagem traz a cidade, o período, quantos indícios novos de cada gravidade, os mais graves (título e uma linha de explicação), o lembrete de que indício não é prova e o link do relatório completo. Sem indício novo, nada é enviado.

**1. Crie um bot.** No Telegram, abra uma conversa com [@BotFather](https://t.me/BotFather), mande `/newbot` e escolha um nome. Ele responde com um **token** parecido com `123456789:AAH...`. Guarde-o: quem tiver o token controla o bot.

**2. Descubra o id do chat.**
- Para receber só você: mande qualquer mensagem ao seu bot (sem isso, ele não pode escrever para você).
- Para um grupo: adicione o bot ao grupo e mande no grupo `/start@nome_do_seu_bot`.
- Abra no navegador `https://api.telegram.org/bot<TOKEN>/getUpdates` (troque `<TOKEN>` pelo token) e procure `"chat":{"id":...}`. Esse número é o id do chat. O de grupos começa com `-`.
- Para um canal: adicione o bot como administrador e use `@nome_do_canal` como id.

**3. Guarde os dois como secrets** no repositório do vigia: **Settings → Secrets and variables → Actions → New repository secret**.
- `HOLOFOTE_TELEGRAM_TOKEN`: o token do bot.
- `HOLOFOTE_TELEGRAM_CHAT`: o id do chat.

Nunca cole o token no `vigia.yml` nem numa issue: secrets não aparecem nos logs e não vão para o repositório.

**4. Teste.** Uma rodada manual (**Actions → Vigia do Holofote → Run workflow**) normalmente não acha nada novo, e aí não manda nada. Para ver uma mensagem chegar, mude por uma rodada `AVISO_SEMANAL: "nao"` para `"sim"` (ele avisa "nada de novo"), ou teste no seu computador com os dados fictícios da demonstração:

```bash
read -rs HOLOFOTE_TELEGRAM_TOKEN && export HOLOFOTE_TELEGRAM_TOKEN   # cole o token (não aparece na tela)
export HOLOFOTE_TELEGRAM_CHAT=123456789
uvx holofote demo --json > demo.json
uvx holofote avisar demo.json --telegram --previa   # só mostra a mensagem
uvx holofote avisar demo.json --telegram            # envia
```

Se algo der errado, o passo fica vermelho em Actions com o motivo (token inválido, chat não encontrado, Telegram pedindo para esperar). A análise da semana já foi guardada antes do aviso, então a comparação da semana seguinte não se perde.

Para receber toda semana um "nada de novo", e saber que o vigia está rodando, deixe `AVISO_SEMANAL: "sim"`.

### Discord, Slack ou outro sistema (webhook)

O vigia também faz um POST JSON num *webhook de entrada*:

- **Discord**: no canal, **Editar canal → Integrações → Webhooks → Novo webhook → Copiar URL do webhook**.
- **Slack**: crie um app com **Incoming Webhooks** e copie a URL (`https://hooks.slack.com/services/...`).
- **Sistema próprio**: com `WEBHOOK_FORMATO: "json"`, o corpo traz os campos `titulo`, `local`, `periodo`, `comparado_com_anterior`, `indicios`, `total`, `por_severidade`, `lista` (cada indício com severidade, regra, título, descrição, órgão e contratos), `link`, `aviso` e `texto`.

Guarde a URL no secret `HOLOFOTE_WEBHOOK_URL` (ela funciona como uma senha: quem a tem posta no canal) e ajuste `WEBHOOK_FORMATO` no `vigia.yml` para `discord`, `slack` ou `json`.

### E-mail

Para mandar por e-mail sem passar pelo GitHub, crie os secrets `HOLOFOTE_SMTP_HOST` (ex.: `smtp.gmail.com`), `HOLOFOTE_SMTP_USUARIO`, `HOLOFOTE_SMTP_SENHA` e `HOLOFOTE_EMAIL_PARA` (um ou mais endereços separados por vírgula). Opcionais: `HOLOFOTE_SMTP_PORTA` (padrão 587) e `HOLOFOTE_EMAIL_DE`. A conexão é sempre criptografada (STARTTLS, ou TLS direto na porta 465); um servidor sem criptografia é recusado. No Gmail e no Outlook, use uma **senha de app**, não a senha da conta.

### Quem recebe vê nomes reais

Os avisos trazem nomes de empresas e de pessoas ao lado da palavra "indício", como as issues. Mande para você ou para um grupo de pessoas que sabem que **indício não é prova**, nunca para um canal ou grupo público. As mensagens também passam pelos servidores do Telegram, do Discord ou do Slack.

## Vitrine: a parte que dá para mostrar

Toda semana o vigia também atualiza `vitrine/index.html`, uma página **só com números**: quantos contratos foram olhados, quantos pontos merecem conferência, de que tipo, e a evolução semana a semana (guardada em `dados/historico.jsonl`). Ela não traz nome de empresa, pessoa, CNPJ ou número de contrato, então pode ser compartilhada mesmo com o repositório privado: baixe o arquivo e publique onde quiser.

Para gerar à mão a partir de qualquer análise salva com `--json`:

```bash
uvx holofote vitrine analise.json --titulo "Uberlândia (MG)" --historico historico.jsonl --html vitrine.html
```

## Cuidados

- **Indício não é prova.** Toda issue traz esse aviso, mas vale repetir: um alerta é um ponto de partida para investigar, não uma acusação. Muitos têm explicação legal.
- **Prefira repositório privado.** As issues trazem nomes reais de empresas ao lado da palavra "indício". Num repositório público, isso pode expor pessoas inocentes e até virar um problema jurídico para você. Se for publicar alguma coisa, confira os documentos originais antes.
- Repositórios privados têm 2.000 minutos grátis de GitHub Actions por mês. O vigia usa poucos minutos por semana.

## Sem GitHub

O vigia é só um script em volta de dois comandos. Dá para rodar em qualquer agendador (cron, Agendador de Tarefas do Windows):

```bash
uvx holofote radar --municipio "Uberlândia MG" --de 2024-01-01 --ate 2024-03-31 --json > semana1.json
```

```bash
uvx holofote radar --municipio "Uberlândia MG" --de 2024-01-08 --ate 2024-04-07 --novos-desde semana1.json --json > semana2.json
```

E, para avisar no Telegram (com as variáveis `HOLOFOTE_TELEGRAM_TOKEN` e `HOLOFOTE_TELEGRAM_CHAT` definidas):

```bash
uvx holofote avisar semana2.json --telegram --titulo "Uberlândia (MG)"
```
