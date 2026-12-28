# Precisão das regras

Um radar que aponta contratos precisa dizer quanto erra. Este documento mede, regra por
regra: **dos alertas conferidos à mão nos documentos oficiais, quantos se confirmaram**.

**Número de referência: a [segunda medição](#segunda-medição-amostra-independente-25122026)**,
numa amostra independente (6 prefeituras de 6 estados, primeiro semestre de 2026, conferida
depois das correções da primeira): **89% dos alertas conferidos com resposta se confirmaram
(48 de 54; IC 95% de 78% a 95%)**, com as regras objetivas e cadastrais entre 90% e 100% e os
falsos positivos concentrados em contato em comum, fracionamento e valor atípico. A
[primeira medição](#primeira-medição-25122026) (4 prefeituras, 2º semestre de 2026) e a
remedição dela servem de histórico: a remedição foi feita na mesma amostra que motivou as
correções, por isso é otimista. Todas as amostras são pequenas; leia os intervalos.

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

## Segunda medição (amostra independente, 25/12/2026)

Seis prefeituras de pequeno e médio porte, **em seis estados de quatro regiões** (nenhuma de
Minas Gerais e nenhuma das cidades usadas antes, na primeira medição ou na validação das
correções): 2.539 contratos publicados no PNCP de **janeiro a junho de 2026**, analisados
com todas as regras na versão que já descontava credenciamentos e ignorava filiais. Numa
delas, o período tinha cerca de 3 mil contratos e a análise parou nos 2.000 primeiros (o
limite atual do radar). A planilha saiu de `holofote precisao --para-conferir` com a semente
`2026` e até 10 alertas por regra (todos, onde havia menos), e **todos os 61 alertas
sorteados foram conferidos**, nesta ordem: contrato e compra no PNCP (inclusive o arquivo do
contrato ou a nota de empenho quando o valor importava), cadastro na Receita (via BrasilAPI)
e o CEIS/CNEP da CGU de 25/12/2026.

Antes de conferir, ficou definido o que conta como confirmado nas regras que ainda não
tinham medida:

| Regra | Confirmado quando | Falso positivo quando |
|---|---|---|
| Contato em comum | o endereço, telefone ou e-mail é o mesmo no cadastro atual das empresas e nada indica que é de contador | o dado difere no cadastro (inclusive salas diferentes do mesmo prédio) ou é de um escritório de contabilidade |
| Sócios em comum | a mesma pessoa (nome e CPF mascarado, ou CNPJ do sócio PJ) está como **sócio** no quadro das empresas | homônimo com CPF diferente, ou nome ausente (se aparece só como administrador ou dirigente: inconclusivo) |
| Valor atípico | o valor publicado é o do contrato (conferido no arquivo ou na nota de empenho) e fica muito acima dos demais da categoria | o valor publicado não é o daquele contrato (total da compra, do credenciamento, erro de digitação) |
| Fracionamento | são mesmo 2+ dispensas por valor (art. 75, I ou II), mesmo fornecedor e ano, de mesma natureza, somando mais que o limite | a dispensa não é por valor (emergência, por exemplo), ou os valores estão errados |
| Concentração | os valores somados conferem e o fornecedor tem mesmo mais da metade do total | os valores não conferem |

| Regra | Alertas | Conferidos | Confirmados | Falsos positivos | Inconclusivos | Precisão | IC 95% (Wilson) |
|---|---:|---:|---:|---:|---:|---:|---|
| Capital social baixo | 31 | 10 | 9 | 1 | 0 | 90% ⚠️ | 60% a 98% |
| Sócio recém-chegado | 24 | 10 | 8 | 0 | 2 | 100% ⚠️ | 68% a 100% |
| Contato em comum | 10 | 10 | 6 | 3 | 1 | 67% ⚠️ | 35% a 88% |
| Empresa recém-aberta | 8 | 8 | 8 | 0 | 0 | 100% ⚠️ | 68% a 100% |
| Sócios em comum | 6 | 6 | 4 | 0 | 2 | 100% ⚠️ | 51% a 100% |
| Empresa punida (CEIS/CNEP) | 5 | 5 | 5 | 0 | 0 | 100% ⚠️ | 57% a 100% |
| Possível fracionamento | 5 | 5 | 2 | 1 | 2 | 67% ⚠️ | 21% a 94% |
| Valor atípico | 5 | 5 | 4 | 1 | 0 | 80% ⚠️ | 38% a 96% |
| Concentração em um fornecedor | 1 | 1 | 1 | 0 | 0 | 100% ⚠️ | 21% a 100% |
| CNPJ irregular (baixado, inapto) | 1 | 1 | 1 | 0 | 0 | 100% ⚠️ | 21% a 100% |
| **Total** | 96 | 61 | 48 | 6 | 7 | 89% | 78% a 95% |

⚠️ amostra pequena (menos de 20 conferidos com resposta): leia o intervalo, não o
percentual. A linha "Total" junta regras muito diferentes e serve só de ordem de grandeza.

Quatro regras ganharam a primeira medida (contato em comum, sócios em comum, valor atípico e
fracionamento, além de um caso de CNPJ baixado e um de concentração). Não apareceu nenhum
alerta de remédio acima do teto da CMED, combustível acima da ANP, MEI acima do limite,
aditivos acima do limite nem contrato fora do PNCP (o Querido Diário estava fora do ar para
cinco das seis cidades durante a análise), então essas regras continuam sem medida nesta
amostra.

**Comparação com a primeira medição.** Nas regras medidas nas duas, os números são
compatíveis: empresa recém-aberta 100% (IC 68% a 100%) contra 93%; sócio recém-chegado 100%
contra 100%, de novo com 2 inconclusivos pelo mesmo motivo (sócio único com o nome da
empresa); empresa punida 100% contra 100%. Em capital social baixo, a regra corrigida para
credenciamentos deu 90% (IC 60% a 98%) numa amostra que não serviu para desenhar a correção,
contra 67% antes dela: a melhora se sustenta, e o único falso positivo desta vez não foi de
credenciamento.

### Os falsos positivos e o que mudou

Os 6 falsos positivos têm 4 causas:

- **Salas diferentes do mesmo prédio (3, contato em comum).** A regra comparava CEP,
  logradouro e número e ignorava o complemento: empresas em salas e torres diferentes de um
  centro empresarial apareciam com "o mesmo endereço". **Corrigido nesta versão:** quando, no
  mesmo número, as empresas informam complementos diferentes, as salas diferentes não contam
  (complemento de um lado só continua contando, porque pode ser o mesmo imóvel; num dos casos
  confirmados, as duas empresas sem sala em comum dividiam também um telefone). Num dos três,
  as duas empresas têm o mesmo sócio, e o alerta de sócios em comum continua apontando a
  ligação.
- **Dispensa emergencial contada como fracionamento (1).** As duas dispensas eram do art. 75,
  VIII (emergência), que não tem limite de valor e não entra na soma do §1º. **Corrigido:** a
  regra já consultava a compra de origem dos casos suspeitos; agora descarta as dispensas
  cujo amparo legal não é o do valor (art. 75, I ou II).
- **Fornecedor trocado no PNCP (1, capital social).** O contrato publicado tinha como
  fornecedor um hotel, mas o arquivo do contrato é com outra empresa, por adesão a uma ata;
  o hotel era o fornecedor de outra compra. Erro de registro do órgão: o radar não tem como
  saber sem ler o arquivo.
- **Total da compra repetido em cada empenho (1, valor atípico).** Dois empenhos da mesma
  compra e do mesmo fornecedor aparecem no PNCP com o valor total da compra; o valor de cada
  um está no campo do valor inicial e confere com a nota de empenho. É parecido com o padrão
  dos credenciamentos, mas numa compra comum: fica anotado no roadmap.

Rodando de novo a análise de cinco das seis prefeituras com as duas correções (na sexta, o
PNCP respondeu com erro na nova rodada; lá, as regras corrigidas foram aplicadas aos
cadastros e às compras já conferidos, e nenhum alerta muda), **saíram os 4 alertas rotulados
como falso positivo por essas causas e nenhum confirmado ou inconclusivo**
(contato em comum fica com 6 confirmados, 0 falsos positivos e 1 inconclusivo; fracionamento
com 2, 0 e 2). Como na primeira remedição, isso mostra que as correções resolvem os casos que
as motivaram, não quanto as regras acertam em geral: o número de referência continua sendo
a tabela acima, até uma terceira amostra.

### O que a segunda medição ensinou

- **As regras cadastrais se sustentam fora da amostra original.** Punição, CNPJ baixado,
  empresa recém-aberta, sócio recém-chegado e capital social somaram 31 confirmados e 1 falso
  positivo, e o falso positivo foi erro de registro do órgão, não de leitura do radar.
- **Contato em comum era a regra mais ruidosa**, por causa de prédios comerciais (veja acima).
  Nenhum dos contatos conferidos era de escritório de contabilidade: o filtro de mais de 4
  empresas e o de ramos diferentes parecem dar conta disso.
- **Fracionamento depende de leitura jurídica.** Dos 5, 2 ficaram inconclusivos: num, as
  quatro dispensas eram de unidades diferentes (gabinete e fundos), e a lei soma por unidade
  gestora; no outro, a soma só passava do limite juntando materiais hospitalares e
  medicamentos. A regra somava pelo CNPJ do órgão; agora soma por unidade gestora, e o
  primeiro caso sai (os 2 confirmados continuam). O segundo continua: o PNCP não traz um
  código que separe medicamento de material hospitalar.
- **Os vínculos societários vêm do quadro atual.** Em 2 dos 6 alertas de sócios em comum, a
  pessoa entrou na segunda empresa meses depois dos contratos do período; e em 2, as pessoas
  em comum eram administradoras ou dirigentes de associação e cooperativa, não sócias
  (inconclusivos pelo critério definido antes). O fato confere hoje, mas pode não valer na
  data do contrato. **Tratado depois:** a regra passou a usar a data de entrada e a
  qualificação de cada pessoa. Reaplicada às análises desta medição, os 3 confirmados com o
  vínculo anterior aos contratos continuam altos; o confirmado com vínculo posterior e os 2
  inconclusivos (vínculo posterior com administradores; dirigentes de associação e
  cooperativa) caem para baixa, com a explicação no texto. Nenhum alerta sai.
- **Cooperativas dominam capital social baixo.** Quatro dos 10 alertas conferidos eram
  cooperativas da agricultura familiar, com capital simbólico e contratos da alimentação
  escolar: o fato confere, mas a explicação legítima é a regra.
- **O limite de 2.000 contratos é silencioso.** Numa das prefeituras, a análise parou nos
  2.000 primeiros contratos do semestre sem avisar. Ficou no roadmap avisar quando isso
  acontece.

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
outras cidades e outro período, conferida depois das correções: é a
[segunda medição](#segunda-medição-amostra-independente-25122026), acima, em que capital
social ficou em 90% (IC 60% a 98%). MEI acima do limite não apareceu nela e continua com a
faixa da primeira medição.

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
