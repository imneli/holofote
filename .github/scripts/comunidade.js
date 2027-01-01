// Respostas automáticas para quem chega ao Holofote: boas-vindas na primeira issue ou PR e
// atribuição de uma issue a quem diz que vai pegá-la. Usado por .github/workflows/comunidade.yml
// (actions/github-script). Não executa código de PR: só lê o evento e comenta.

const CONTRIBUTING = "https://github.com/imneli/holofote/blob/main/CONTRIBUTING.md";
const ABERTAS = "https://github.com/imneli/holofote/issues?q=is%3Aissue+is%3Aopen+label%3A%22good+first+issue%22";
const ROTULOS_ABERTOS = ["good first issue", "help wanted"];
const PRIMEIRA_VEZ = ["FIRST_TIME_CONTRIBUTOR", "FIRST_TIMER", "NONE"];

// "vou pegar", "quero contribuir", "posso fazer essa?", "I'd like to work on this"...
const QUER_PEGAR = new RegExp(
  [
    "\\b(vou|quero|gostaria de|posso|consigo|queria|topo)\\b[^.\\n]{0,40}\\b(pegar|fazer|contribuir|trabalhar|resolver|assumir|implementar|ajudar)",
    "\\b(pego|assumo|fa[cç]o) (essa|esta|ela|isso)\\b",
    "\\b(i'?d like to|i want to|i can|can i|may i|let me|i'?ll)\\b[^.\\n]{0,30}\\b(work on|take|pick|handle|tackle|contribute|fix|do)\\b",
    "\\bassign (it |this )?(to )?me\\b",
  ].join("|"),
  "i",
);

// Responde no idioma de quem escreveu: inglês quando o texto tem mais marcas de inglês que de
// português; na dúvida, português (a língua do projeto).
const MARCAS_PT = /\b(n[aã]o|voc[eê]|que|para|com|uma?|est[aá]|essa|esta|issue é|obrigad[oa]|gostaria|vou|posso|quero|pegar|fazer)\b|[ãõçâêô]/gi;
const MARCAS_EN = /\b(the|this|that|is|are|and|to|i|i'?d|i'?ll|i'?m|like|would|could|please|work|issue|thanks|looking|forward|with|on)\b/gi;

function idioma(texto) {
  const t = texto || "";
  const pt = (t.match(MARCAS_PT) || []).length;
  const en = (t.match(MARCAS_EN) || []).length;
  return en > pt ? "en" : "pt";
}

function querPegar(texto) {
  return QUER_PEGAR.test(texto || "");
}

function deFora(usuario, dono) {
  return Boolean(usuario) && usuario.type !== "Bot" && usuario.login !== dono;
}

function boasVindasIssue(login, lingua = "pt") {
  if (lingua === "en") {
    return [
      `Hi @${login}, thanks for opening this issue! 🔦`,
      "",
      "The maintainer gets notified and usually replies within two business days. The project is in Portuguese, but feel free to write in English.",
      "",
      "- If it is an **alert that looks like a false positive**, it helps a lot to say which rule fired and what the official documents show (without pasting personal data).",
      `- If you'd like to **contribute code**, [CONTRIBUTING.md](${CONTRIBUTING}) explains how to set up the environment, and the [good first issues](${ABERTAS}) are a good place to start.`,
    ].join("\n");
  }
  return [
    `Oi, @${login}, obrigado por abrir a issue! 🔦`,
    "",
    "O mantenedor recebe um aviso e costuma responder em até dois dias úteis.",
    "",
    "- Se é um **alerta que parece falso positivo**, ajuda muito dizer qual regra disparou e o que os documentos oficiais mostram (sem colar dados pessoais).",
    `- Se quiser **contribuir com código**, o [CONTRIBUTING.md](${CONTRIBUTING}) explica como preparar o ambiente, e as [issues para começar](${ABERTAS}) são um bom ponto de partida.`,
  ].join("\n");
}

function boasVindasPR(login, lingua = "pt") {
  if (lingua === "en") {
    return [
      `Hi @${login}, thanks for the contribution! 🔦`,
      "",
      "Since this is your first PR here, GitHub may ask the maintainer to approve the test run first. Meanwhile, please check:",
      "",
      "- [ ] `uv run pytest` and `uv run ruff check .` pass on your machine",
      "- [ ] new tests use fictitious data (made-up CNPJs and names)",
      "- [ ] no real company, person, public body or city name appears linked to a red flag",
      "- [ ] one line in `CHANGELOG.md`, under **Não lançado** (Portuguese is welcome, English is fine)",
      "",
      "The maintainer gets notified and usually reviews within two business days.",
    ].join("\n");
  }
  return [
    `Oi, @${login}, obrigado pela contribuição! 🔦`,
    "",
    "Como é seu primeiro PR aqui, o GitHub pode pedir que o mantenedor libere os testes antes de rodarem. Enquanto isso, vale conferir:",
    "",
    "- [ ] `uv run pytest` e `uv run ruff check .` passam na sua máquina",
    "- [ ] testes novos usam dados fictícios (CNPJs e nomes inventados)",
    "- [ ] nenhum nome real de empresa, pessoa, órgão ou cidade aparece ligado a um indício",
    "- [ ] uma linha no `CHANGELOG.md`, em **Não lançado**",
    "",
    "O mantenedor recebe um aviso e costuma revisar em até dois dias úteis.",
  ].join("\n");
}

function atribuida(login, lingua = "pt") {
  if (lingua === "en") {
    return [
      `Done, @${login}, the issue is yours! 🙌`,
      "",
      `- [CONTRIBUTING.md](${CONTRIBUTING}) explains how to set up the environment and run the tests.`,
      "- Feel free to open a draft PR early if you'd like feedback along the way.",
      "- If you get stuck or change your mind, just comment here, no problem at all.",
      "- The project and its docs are in Portuguese, but English is fine in issues and PRs.",
    ].join("\n");
  }
  return [
    `Fechado, @${login}, a issue é sua! 🙌`,
    "",
    `- O [CONTRIBUTING.md](${CONTRIBUTING}) explica como preparar o ambiente e rodar os testes.`,
    "- Pode abrir o PR como rascunho cedo, se quiser opinião no meio do caminho.",
    "- Se travar ou desistir, é só comentar aqui, sem problema nenhum.",
  ].join("\n");
}

function jaTemAlguem(login, responsaveis, lingua = "pt") {
  const quem = responsaveis.map((r) => `@${r}`).join(", ");
  if (lingua === "en") {
    return [
      `Hi @${login}! This issue is already taken by ${quem}.`,
      "",
      `Take a look at the [other good first issues](${ABERTAS}). If this one goes quiet, the maintainer can reassign it.`,
    ].join("\n");
  }
  return [
    `Oi, @${login}! Esta issue já está com ${quem}.`,
    "",
    `Dá uma olhada nas [outras issues para começar](${ABERTAS}). Se esta ficar parada, o mantenedor pode repassar.`,
  ].join("\n");
}

async function responder({ github, context }) {
  const { owner, repo } = context.repo;
  const p = context.payload;
  const comentar = (numero, body) =>
    github.rest.issues.createComment({ owner, repo, issue_number: numero, body });

  if (context.eventName === "issues" && p.action === "opened") {
    const i = p.issue;
    if (deFora(i.user, owner) && PRIMEIRA_VEZ.includes(i.author_association)) {
      await comentar(i.number, boasVindasIssue(i.user.login, idioma(`${i.title}\n${i.body}`)));
    }
    return;
  }

  if (context.eventName === "pull_request_target" && p.action === "opened") {
    const pr = p.pull_request;
    if (deFora(pr.user, owner) && PRIMEIRA_VEZ.includes(pr.author_association)) {
      await comentar(pr.number, boasVindasPR(pr.user.login, idioma(`${pr.title}\n${pr.body}`)));
    }
    return;
  }

  if (context.eventName === "issue_comment" && p.action === "created") {
    const i = p.issue;
    const quem = p.comment.user;
    if (i.pull_request || i.state !== "open" || !deFora(quem, owner)) return;
    if (!querPegar(p.comment.body)) return;
    const lingua = idioma(p.comment.body);
    const rotulos = (i.labels || []).map((l) => l.name);
    if (!rotulos.some((r) => ROTULOS_ABERTOS.includes(r))) return;
    const responsaveis = (i.assignees || []).map((a) => a.login);
    if (responsaveis.includes(quem.login)) return;
    if (responsaveis.length) {
      await comentar(i.number, jaTemAlguem(quem.login, responsaveis, lingua));
      return;
    }
    await github.rest.issues.addAssignees({
      owner,
      repo,
      issue_number: i.number,
      assignees: [quem.login],
    });
    await comentar(i.number, atribuida(quem.login, lingua));
  }
}

module.exports = { responder, querPegar, deFora, idioma };
