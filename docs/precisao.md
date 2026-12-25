# Precisão das regras

Um radar que aponta contratos precisa dizer quanto erra. Este documento mede, regra por
regra: **dos alertas conferidos à mão nos documentos oficiais, quantos se confirmaram**.

## O que conta como confirmado

Cada alerta conferido recebe um de três vereditos:

| Veredito | Quando |
|---|---|
| `confirmado` | O fato que a regra aponta existe nos documentos oficiais: a empresa estava mesmo na lista de punidas na data do contrato, o aditivo passou mesmo do limite, o CNPJ foi mesmo aberto semanas antes, o contrato tem mesmo aquele valor diante daquele capital social. |
| `falso_positivo` | O dado ou a interpretação estava errado: valor publicado errado no PNCP, valor que é o teto de um credenciamento inteiro e não o da empresa, data de abertura que é a de uma filial, unidade de medida trocada. |
| `inconclusivo` | Não deu para confirmar nem derrubar com o que está publicado (documento escaneado ilegível, informação que só a Junta Comercial ou o próprio órgão tem). |

**Confirmado não quer dizer que houve crime, fraude ou irregularidade.** Quer dizer só que o
radar leu os dados certo. Uma empresa aberta 30 dias antes do contrato pode ter sido criada
justamente para atender uma demanda legítima; um capital social baixo pode ser de uma
cooperativa, que tem capital variável. A pergunta que a medição responde é "o radar aponta
fatos verdadeiros?", não "as pessoas fizeram algo errado?".

A **precisão** é `confirmados / (confirmados + falsos positivos)`. Os inconclusivos ficam
fora da conta, mas aparecem na tabela: muitos inconclusivos também é informação (a regra
aponta coisas difíceis de conferir).

Como as amostras são pequenas, cada precisão vem com o **intervalo de confiança de Wilson de
95%**, que se comporta bem com poucos casos e perto de 0% ou 100% (5 acertos em 5 não viram
"100% de precisão": viram "entre 57% e 100%"). Abaixo de 20 casos com resposta, o comando
avisa que a amostra é pequena.

## Como a amostra é sorteada

Conferir alertas é trabalho manual: o comando gera a lista do que conferir numa ordem que não
favorece nenhum resultado.

1. Cada alerta tem um **id determinístico** de 16 caracteres, calculado do órgão, da regra,
   dos fornecedores e contratos envolvidos (em ordem, para não depender da ordem do PNCP) e,
   quando houver, da compra de origem e do sócio. O título e a descrição não entram, porque a
   redação pode mudar entre versões. Rodar a mesma análise com os mesmos dados dá os mesmos
   ids, então um rótulo feito hoje continua valendo na próxima rodada.
2. Dentro de cada regra, os alertas ainda sem rótulo são ordenados por um hash da **semente**
   (padrão `2026`) com o id. É um sorteio: não depende da ordem do relatório, nem da
   gravidade, nem de quem conferiu antes, e é o mesmo em qualquer máquina.
3. Quem confere vai de cima para baixo dentro de cada regra. Conferir os N primeiros é
   conferir uma amostra aleatória de N; pular os difíceis enviesa o resultado (marque-os como
   inconclusivos).

## Como medir na sua cidade

```bash
# 1. a análise, salva em JSON
uvx holofote radar --municipio "Sua Cidade UF" --de 2026-06-01 --ate 2026-11-30 --json > analise.json

# 2. a planilha para conferir: até 10 alertas sorteados por regra, com os links oficiais
uvx holofote precisao analise.json --para-conferir conferir.csv --por-regra 10

# 3. preencha as colunas veredito, nota, conferido_em e fonte; depois:
uvx holofote precisao analise.json --rotulos conferir.csv
uvx holofote precisao analise.json --rotulos conferir.csv --markdown tabela.md   # só números
```

Opções: `--regras empresa_punida aditivo_acima_do_limite` limita a planilha a algumas regras,
`--semente N` muda o sorteio, `--json` devolve a tabela em JSON. Várias análises podem entrar
de uma vez (`holofote precisao a.json b.json --rotulos r.jsonl`); um alerta repetido entre
elas conta uma vez, e rótulos de alertas que não estão nas análises ficam fora da conta (o
comando avisa quantos).

A planilha traz, para cada alerta, o link do contrato e da compra no PNCP, a fonte oficial da
regra (Portal da Transparência para punições, Receita Federal para dados cadastrais, CMED e
ANP para preços) e uma frase do que conferir. O CSV abre direto no Excel ou no LibreOffice.

### Formato dos rótulos

Além da própria planilha preenchida (CSV), os rótulos podem ficar num arquivo JSON Lines, um
rótulo por linha; linhas em branco e começadas por `#` são ignoradas, e se um id se repetir
vale a última linha:

```jsonl
{"id": "97d3e7be5f738015", "regra": "empresa_punida", "veredito": "confirmado", "conferido_em": "2026-12-25", "fonte": "CEIS (CGU)", "nota": "Sanção vigente de 01/02/2024 a 01/02/2026; contrato de 10/03/2024, mesmo CNPJ."}
{"id": "fbdb3b17440dc441", "regra": "capital_incompativel", "veredito": "falso_positivo", "nota": "Credenciamento: o valor é o teto de todos os credenciados (cláusula 5.2)."}
```

Só `id` e `veredito` são obrigatórios. (Os ids do exemplo são da prefeitura fictícia do
`holofote demo`.)

## Por que publicamos só agregados

Um rótulo `confirmado` diz que um fato sobre uma empresa ou pessoa real é verdadeiro; um
`falso_positivo` diz que o radar errou sobre ela. Os dois, publicados com nome, viram
acusação ou absolvição pública feita por um programa e uma pessoa que não ouviram ninguém.
Por isso:

- os arquivos de rótulos com dados reais **não entram neste repositório**: ficam com quem
  conferiu (numa pasta local ou num repositório privado);
- aqui só entram o formato, o código e a **tabela agregada por regra**, sem nenhuma cidade,
  empresa ou pessoa;
- as notas de cada rótulo devem descrever o que foi conferido, não julgar ninguém.

## Primeira medição (25/12/2026)

Quatro prefeituras de pequeno e médio porte, em três estados das regiões Sul e Sudeste:
1.547 contratos publicados no PNCP de junho a novembro de 2026 (numa delas, de janeiro a
novembro). Em duas, rodaram todas as regras; nas outras duas, só as regras objetivas
(punição, aditivos, remédios, combustível, situação cadastral e, numa delas, data de
abertura), para a análise caber no tempo. Nesta rodada, **todos** os alertas das regras
conferidas foram conferidos (não houve sorteio, porque eram poucos), consultando o contrato e
os termos no PNCP (inclusive o arquivo do contrato assinado, quando o valor dependia dele), o
cadastro na Receita Federal (via BrasilAPI) e a lista do CEIS/CNEP da CGU de 25/12/2026.
As regras relacionais (sócios e contatos em comum) e a estatística (valor atípico) ainda não
foram conferidas.

| Regra | Alertas | Conferidos | Confirmados | Falsos positivos | Inconclusivos | Precisão | IC 95% (Wilson) |
|---|---:|---:|---:|---:|---:|---:|---|
| Empresa recém-aberta | 15 | 15 | 14 | 1 | 0 | 93% ⚠️ | 70% a 99% |
| Capital social baixo | 12 | 12 | 8 | 4 | 0 | 67% ⚠️ | 39% a 86% |
| Sócio recém-chegado | 12 | 12 | 10 | 0 | 2 | 100% ⚠️ | 72% a 100% |
| MEI acima do limite | 9 | 9 | 6 | 3 | 0 | 67% ⚠️ | 35% a 88% |
| Empresa punida (CEIS/CNEP) | 2 | 2 | 2 | 0 | 0 | 100% ⚠️ | 34% a 100% |
| Aditivos acima do limite | 1 | 1 | 0 | 0 | 1 | — ⚠️ | — |
| Contato em comum | 8 | 0 | 0 | 0 | 0 | — | — |
| Valor atípico | 8 | 0 | 0 | 0 | 0 | — | — |
| Sócios em comum | 3 | 0 | 0 | 0 | 0 | — | — |
| **Total** | 70 | 51 | 40 | 8 | 3 | 83% | 70% a 91% |

⚠️ amostra pequena (menos de 20 conferidos com resposta): leia o intervalo, não o
percentual. A linha "Total" junta regras muito diferentes e serve só de ordem de grandeza.

Nenhum alerta de remédio acima do teto da CMED, combustível acima da ANP ou CNPJ baixado ou
inapto apareceu nas quatro prefeituras, então essas regras ainda não têm precisão medida
(não ter alerta não diz se a regra acerta).

### Remedição depois das correções (25/12/2026)

As mesmas quatro prefeituras, o mesmo período e as mesmas regras, analisados de novo com as
regras de capital social e de MEI cientes de credenciamento e da vigência (veja
[regras-do-radar.md](regras-do-radar.md#credenciamentos-valor-dividido-entre-os-credenciados))
e com `empresa_recente` ignorando filiais. Os rótulos são os mesmos da primeira medição; um
alerta que deixou de aparecer sai da conta.

| Regra | Alertas | Conferidos | Confirmados | Falsos positivos | Inconclusivos | Precisão | IC 95% (Wilson) |
|---|---:|---:|---:|---:|---:|---:|---|
| Empresa recém-aberta | 14 | 14 | 14 | 0 | 0 | 100% ⚠️ | 78% a 100% |
| Sócio recém-chegado | 12 | 12 | 10 | 0 | 2 | 100% ⚠️ | 72% a 100% |
| Capital social baixo | 9 | 9 | 8 | 1 | 0 | 89% ⚠️ | 56% a 98% |
| MEI acima do limite | 6 | 6 | 6 | 0 | 0 | 100% ⚠️ | 61% a 100% |
| Empresa punida (CEIS/CNEP) | 2 | 2 | 2 | 0 | 0 | 100% ⚠️ | 34% a 100% |
| Aditivos acima do limite | 1 | 1 | 0 | 0 | 1 | — ⚠️ | — |
| Contato em comum | 8 | 0 | 0 | 0 | 0 | — | — |
| Valor atípico | 6 | 0 | 0 | 0 | 0 | — | — |
| Sócios em comum | 3 | 0 | 0 | 0 | 0 | — | — |
| **Total** | 61 | 44 | 40 | 1 | 3 | 98% | 87% a 100% |

| Regra | Antes | Depois |
|---|---|---|
| Capital social baixo | 12 alertas, 8 confirmados, 4 falsos positivos (67%, IC 39% a 86%) | 9 alertas, 8 confirmados, 1 falso positivo (89%, IC 56% a 98%) |
| MEI acima do limite | 9 alertas, 6 confirmados, 3 falsos positivos (67%, IC 35% a 88%) | 6 alertas, 6 confirmados, nenhum falso positivo (100%, IC 61% a 100%) |

Saíram 7 alertas, todos rotulados como falso positivo: 3 de capital social (valor do
credenciamento inteiro, repetido para outro credenciado da mesma compra), 3 de MEI (contrato
de credenciamento de 5 anos, que agora conta um ano) e o de filial em `empresa_recente`.
**Nenhum alerta confirmado deixou de aparecer**, inclusive os 5 de credenciamentos em que o
valor é mesmo o teto de cada credenciado (cada um com a sua inexigibilidade). Dois alertas de
valor atípico, ainda não conferidos, saíram pelo mesmo motivo (valor do credenciamento
inteiro). Sobra um falso positivo de credenciamento em capital social: o valor do
credenciamento inteiro registrado numa inexigibilidade própria do credenciado, igual em tudo,
nos dados estruturados, aos casos confirmados; só o arquivo do contrato diferencia, e o
alerta agora avisa que o contrato é de credenciamento.

**Leia esta remedição com cautela.** As correções foram desenhadas olhando para estes mesmos
alertas, então medir de novo na mesma amostra mostra que elas resolvem os casos que as
motivaram, não quanto o radar acerta em geral. O número que vale é o de uma amostra nova, de
outras cidades e outro período, conferida depois das correções: até lá, a referência honesta
para capital social e MEI continua sendo a faixa da primeira medição, com a expectativa de
que melhore.

### O que a medição ensinou

- **Credenciamentos inflam o valor por empresa.** Em vários credenciamentos o PNCP registra,
  em cada contrato, o valor do credenciamento inteiro, e o contrato diz numa cláusula que
  esse montante é dividido entre todos os credenciados conforme a demanda. Isso respondeu por
  6 dos 8 falsos positivos (capital social baixo e MEI acima do limite). Em outros
  credenciamentos o valor é mesmo o teto de cada credenciado: só o arquivo do contrato
  diferencia. As regras passaram a descontar o primeiro caso quando os dados da compra o
  mostram (veja a remedição acima).
- **Contrato de vários anos não é faturamento de um ano.** Um MEI com contrato de 5 anos
  aparecia como se tivesse faturado tudo no ano da assinatura. Agora o contrato de mais de
  12 meses conta o valor de um ano.
- **Valor errado no PNCP.** Num contrato, o valor registrado no PNCP era centenas de vezes
  maior que o do contrato assinado.
- **Filial não é empresa nova.** A data de abertura de uma filial é a do estabelecimento; a
  regra `empresa_recente` passou a ignorar filiais depois desta medição.
- **Sócio único com o nome da empresa.** Quando o único sócio "entrou" na empresa que leva o
  nome dele, pode ter sido só uma transformação de tipo societário: marcamos como
  inconclusivo, porque só a Junta Comercial esclarece. Depois desta medição, o alerta passou
  a dizer isso ("provável mudança de tipo"; veja `docs/regras-do-radar.md`), sem deixar de
  alertar: os dois inconclusivos ganharam a explicação, e um confirmado (empresa que já foi
  MEI) ganhou o aviso de possível mudança de tipo.
- **Punições registradas depois.** Num dos alertas de empresa punida, a sanção começava antes
  do contrato, mas só foi registrada no CEIS semanas depois da assinatura: o fato confere,
  mas o órgão pode não ter tido como saber na hora.

## Como contribuir

Conferir alertas é a contribuição que mais aumenta a confiança no radar, e não exige saber
programar.

1. Rode a análise de uma prefeitura e gere a planilha (veja acima). Comece pelas regras
   objetivas (punição, aditivos, remédios, combustível, data de abertura, situação
   cadastral): são as mais rápidas de conferir.
2. Confira cada alerta na fonte oficial do link, na ordem da planilha. Na dúvida, marque
   `inconclusivo` e diga por quê.
3. Gere a tabela agregada com `--markdown` e abra uma issue ou um pull request com **só a
   tabela**, o período e o número de órgãos (sem dizer quais). Não envie a planilha com
   nomes.
4. Se um falso positivo revelar um padrão (como os credenciamentos acima), descreva o padrão
   numa issue com um exemplo fictício: é assim que as regras melhoram.
