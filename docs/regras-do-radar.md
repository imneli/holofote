# Regras do radar

Cada regra vive em `src/holofote/radar/regras.py` como uma função pura. Este documento
explica o raciocínio de cada uma e, tão importante quanto, **quando ela erra**.

## Severidade e pontuação

| Severidade | Peso no ranking |
|---|---|
| alta | 5 |
| média | 3 |
| baixa | 1 |

`pontos = soma dos pesos + 3 × (número de regras distintas − 1)`

O bônus por regra distinta existe porque indícios **independentes** se reforçam. Mesmo
endereço + mesmos sócios é muito mais forte que dois alertas do mesmo tipo.

---

## `rede_entre_orgaos` (média; alta em 3+ órgãos ou com concorrência repetida)
Só dispara na análise regional (`holofote rede`). Junta as empresas ligadas por sócio,
endereço, telefone ou e-mail (com ligações transitivas: A–B pelo sócio e B–C pelo
telefone formam um grupo só) e aponta os grupos que fornecem para mais de um órgão.

A pessoa em comum segue o mesmo critério de `socios_em_comum`: só liga as empresas em que
já estava quando foi assinado o último contrato delas, e a ligação diz o papel ("sócio",
"administrador" ou "dirigente"). O grafo do relatório usa o mesmo critério.

Severidade **alta** quando o grupo atua em 3 ou mais órgãos, ou quando duas empresas do
grupo fornecem para o **mesmo** órgão em pelo menos dois órgãos. É o padrão de
concorrência simulada que se repete de prefeitura em prefeitura.

**Falsos positivos conhecidos:** grupos econômicos legítimos com atuação regional. Atuar
em vários municípios é legal; o que pesa é aparecerem como concorrentes.

## `socios_em_comum` (alta com sócio; média com administrador; baixa com dirigente ou vínculo posterior)
Fornecedores diferentes do mesmo órgão com pelo menos uma pessoa em comum no quadro de sócios
e administradores da Receita (nome + trecho visível do CPF, para reduzir homônimos). Pode
indicar concorrência simulada.

**Na época dos contratos.** A Receita mostra o quadro de hoje, com a data de entrada de cada
pessoa. A pessoa só liga as empresas em que já estava quando foi assinado o último contrato
delas no período: a disputa acontece antes da assinatura, e basta um contrato assinado com o
vínculo já formado para a concorrência entre elas ter sido entre empresas ligadas. Quando parte
dos contratos é anterior ao vínculo, o texto diz quantos. Quando o vínculo se formou depois de
todos os contratos (alguém que entrou na segunda empresa meses depois), o alerta fica **baixo**
e diz isso: hoje são do mesmo grupo, mas não eram quando contrataram; vale acompanhar os
próximos contratos. Uma terceira empresa em que a pessoa entrou depois não derruba a ligação
entre as outras duas. Sem data de entrada, a entrada conta como anterior (não dá para saber).

**Sócio, administrador ou dirigente.** O quadro da Receita traz também quem dirige a empresa
sem ser dono. A qualificação (descrição e código da tabela da Receita) decide o papel:
- **sócio** (sócio, sócio-administrador, titular, empresário) em todas as empresas: **alta**;
- **administrador** que não é sócio em alguma delas: **média**. Responde pela empresa, mas não
  é necessariamente dono: é uma gestão em comum. Na sociedade anônima, o quadro da Receita não
  lista acionistas, só diretoria e conselho (Lei 6.404/1976), então ali diretor, presidente e
  conselheiro contam como administrador;
- **dirigente** (presidente, diretor, conselheiro, procurador...): **baixa**. Associações e
  cooperativas não têm sócios e elegem dirigentes; procurador pode ser só quem representa a
  empresa.

Com várias pessoas em comum, vale o papel mais forte entre elas; o papel de cada pessoa é o
mais fraco que ela tem nas empresas (sócio só se for sócio em todas).

**Ignora:** matriz e filial (mesmo CNPJ raiz).
**Falsos positivos conhecidos:** grupos econômicos legítimos, sobretudo grandes empresas
e seguradoras.
**Limite:** quem saiu do quadro antes da consulta não aparece (a Receita não guarda o
histórico na base aberta), e uma empresa que é sócia da outra, sem pessoa em comum, ainda não
é ligação.

## `contato_em_comum` (alta com endereço, ou com 2+ tipos de contato em comum; média caso contrário)
Mesmo endereço (CEP + logradouro + número), telefone ou e-mail na Receita. Quando, no
mesmo número, as empresas informam complementos diferentes (salas 101 e 202, torres
diferentes de um centro empresarial), o complemento entra na comparação e as salas
diferentes não contam como mesmo endereço; complemento de um lado só não separa (pode ser
o mesmo imóvel). "Sala 01" e "Sala 1" são a mesma sala.

**Ignora:** endereços "S/N"; telefones de preenchimento como `(00) 0000-0000`;
contatos compartilhados por mais de 4 fornecedores, que quase sempre são escritórios de
contabilidade; telefone ou e-mail entre empresas de ramos (CNAE) diferentes; matriz e filial.
**Falsos positivos conhecidos:** empresas no mesmo galpão ou imóvel sem sala informada.
Na segunda medição de precisão, 3 dos 10 alertas conferidos eram salas diferentes do mesmo
prédio: foi o que levou a comparar o complemento.

## `fracionamento` (alta / média / baixa)
Duas ou mais **dispensas** separadas da mesma **unidade gestora** com o mesmo fornecedor,
mesma categoria e mesmo ano, cada uma abaixo do limite do art. 75 da Lei 14.133/2021, mas
que somadas passam do limite.

**Unidade gestora:** a lei soma o que for despendido "pela respectiva unidade gestora"
(art. 75, §1º, I). A regra usa a unidade do órgão que assinou o contrato no PNCP
(`unidadeOrgao.codigoUnidade`: gabinete, fundo de saúde, secretaria de educação...).
Dispensas de unidades diferentes do mesmo CNPJ não se somam. Quando o PNCP não traz a
unidade, a soma é pelo órgão (CNPJ). A unidade aparece na descrição e no "Como conferir".

Como o endpoint de contratos não traz a modalidade, o Holofote consulta a compra de
origem **só dos casos suspeitos**:
- pregão, concorrência etc. → descartado (ex.: empenhos de registro de preços);
- dispensa que não é por valor (amparo legal diferente do art. 75, I ou II, como a
  emergência do inciso VIII) → descartada: não tem o limite de valor e não entra na soma do
  §1º;
- dispensa confirmada → média, ou alta com 3+ dispensas somando mais de 2× o limite;
- modalidade não verificada → baixa.

**Limites:** os valores de cada ano ficam em `radar/limites.py`. A unidade do PNCP é um
cadastro do órgão, não a unidade orçamentária: uma prefeitura que publica tudo numa unidade
só continua com os fundos somados ao gabinete. Na segunda medição de precisão, separar por
unidade tirou o alerta inconclusivo que juntava quatro unidades e não mexeu nos confirmados.

**Natureza do objeto:** a categoria do PNCP ("Compras", "Serviços") é ampla, então confira
se os objetos são de fato da mesma natureza (o §1º soma "objetos de mesma natureza", do
mesmo ramo de atividade). A regra não separa, por exemplo, medicamento de material
hospitalar porque o PNCP não traz um sinal estruturado para isso: nos itens das dispensas
conferidas na segunda medição (166 itens), o código de catálogo (CATMAT/CATSER), o NCM e a
classificação do catálogo vieram vazios em todos, e a categoria do item era sempre "Não se
aplica"; na investigação de preços, só 3,3% dos itens tinham código, e de catálogo próprio
da prefeitura ([investigacao-precos.md](investigacao-precos.md)). Separar pelo texto do
objeto erraria nos objetos genéricos ("aquisição de materiais"), então fica para quem
confere.

## `mei_acima_do_limite` (média, ou alta acima de 2× o limite)
MEI com contratos de um único órgão, num único ano, acima do faturamento máximo do MEI
(LC 123/2006, art. 18-A). Pode indicar enquadramento errado ou CNPJ "emprestado".

**Vários anos:** o limite é anual, então um contrato com vigência de mais de 12 meses entra
só com o valor de um ano (valor ÷ anos de vigência, pelas datas de início e fim do PNCP; sem
o início, conta da assinatura). Um contrato de 5 anos e R$ 345 mil conta R$ 69 mil. Contratos
de até 12 meses contam inteiros no ano da assinatura, mesmo se atravessarem a virada do ano:
é o faturamento de 12 meses com o mesmo órgão. Sem a data de fim, conta inteiro.
**Credenciamentos:** o valor do credenciamento inteiro fica fora da soma (veja
[Credenciamentos](#credenciamentos-valor-dividido-entre-os-credenciados)). Empenhos que
repetem o total da compra entram com o valor de cada um (veja
[Empenhos](#empenhos-que-repetem-o-total-da-compra)).
**Atenção:** valor contratado não é igual a valor pago. Confira os pagamentos.
**Falsos positivos conhecidos** ([precisao.md](precisao.md)): credenciamento com o valor de
todos os credenciados em cada contrato quando os dados estruturados do PNCP não mostram isso
(o alerta avisa que o contrato é de credenciamento); vigência errada no PNCP.

## `empresa_punida` (alta / média / baixa)
Contrato assinado **enquanto** o fornecedor cumpria uma punição que impede contratar com o
governo, registrada pela própria administração no CEIS ou no CNEP (CGU). A lista é baixada
inteira, todo dia, dos dados abertos do Portal da Transparência: não precisa de chave.

Só contam sanções que impedem contratar (impedimento, suspensão, inidoneidade, interdição) e
que estavam **vigentes na data de assinatura**. Multa, advertência e punições vencidas antes
do contrato ficam de fora.

O cuidado está no **alcance** da punição, porque nem toda sanção vale para todos os órgãos:

- **Alta:** declaração de inidoneidade (vale para toda a administração pública), sanção
  "em todas as esferas", ou punição do próprio ente que contratou (a mesma prefeitura, o
  mesmo estado, a União).
- **Média:** a punição pode valer só para o órgão que puniu, ou não dá para saber se quem
  puniu é o mesmo ente (ex.: "Fundo Municipal de Saúde", sem o nome da cidade). O alerta diz
  qual é a dúvida.
- **Baixa:** punições de outros entes, que não impediam o contrato, mas só quando a empresa
  tem **3 ou mais** vigentes ao mesmo tempo. Uma só é comum (testando em uma capital
  regional, 22 de 337 fornecedores tinham alguma punição em outra cidade); várias são um
  padrão.

Um alerta por fornecedor, com a punição de maior alcance; as outras vão nas evidências.
Punição aplicada a outro estabelecimento da mesma empresa (mesmo CNPJ raiz) vale para a
empresa toda, mas o alerta cai um nível e diz qual CNPJ foi punido.

**Atenção:** confira a sanção no Portal da Transparência (o código e o processo estão nas
evidências). Punições podem ser suspensas por decisão judicial antes de a lista ser atualizada.

## `combustivel_acima_da_anp` (alta / média / baixa)
Gasolina, etanol ou diesel comprado **por litro** a um preço homologado bem acima do posto
mais caro que a ANP pesquisou na cidade, na mesma época. A referência é externa e pública: o
[Levantamento de Preços de Combustíveis](https://www.gov.br/anp/pt-br/assuntos/precos-e-defesa-da-concorrencia/precos/precos-revenda-e-de-distribuicao-combustiveis/serie-historica-do-levantamento-de-precos)
da ANP, em resumos mensais por município e por estado (XLSX, sem chave, guardados no cache).

Como funciona:

1. só olha as compras cujo contrato fala de combustível no objeto (até 40 por órgão, as de
   maior valor). Para cada uma, baixa os itens no PNCP; para os itens de combustível medidos
   em litro, baixa o preço homologado. São poucas chamadas a mais, e só quando a regra roda;
2. reconhece o produto pela descrição: gasolina comum ou aditivada, etanol hidratado, diesel
   S10 ou S500. Descrição incerta ("diesel", "gasolina") é comparada com o **mais caro** dos
   possíveis. Ficam de fora álcool 70%/gel, ARLA, óleo lubrificante e 2 tempos, gasolina de
   aviação e premium, GLP e GNV;
3. referência = o maior **preço máximo** da ANP de dois meses antes a um mês depois do
   resultado (o preço homologado vale por meses; o da bomba muda toda semana). Usa o
   município quando a ANP o pesquisa; senão, o estado;
4. dispara quando o litro passa do máximo em mais de **10%** (média) ou **25%** (alta) e a
   diferença nas quantidades homologadas soma pelo menos R$ 1.000. Com a referência do
   estado, o alerta cai um nível (vira média ou baixa).

O alerta diz o item, o preço por litro, a referência (produto, lugar, mês, média, máximo e
número de postos), quanto ficou acima e o link do contrato. Um alerta por compra e
fornecedor; os demais itens vão nas evidências.

**Ignora:** compras de **gerenciamento de frota / cartão combustível** (algum item ou o
objeto fala em taxa de administração, cartão, gerenciamento, rede credenciada): nelas o litro
segue a bomba do dia e o que se disputa é a taxa. Também ignora itens fora de litro ("UN",
"desconto sobre a tabela ANP") e preços acima de 2,5× a referência, que quase sempre são erro
de unidade (o preço do milheiro de litros ou do total).

**Limites:** a ANP pesquisa cerca de 400 a 460 municípios (capitais e cidades médias); nas
cidades pequenas a comparação é com o posto mais caro do **estado**, que é uma régua alta.
Compras com entrega em tanque na zona rural ou pagamento a prazo longo podem custar um pouco
mais que a bomba. O alerta cita esses casos; confira o edital. Só roda na análise de um órgão
(`holofote radar`), não na regional. Investigação e números em
[investigacao-precos.md](investigacao-precos.md#seguimento-combustível-contra-a-anp).

## `aditivo_acima_do_limite` (média; alta acima de 2× o limite)
Contrato que cresceu por **termos aditivos de acréscimo** além do que a Lei 14.133/2021
permite (art. 125): **25%** do valor inicial atualizado, ou **50%** quando o objeto é reforma
de edifício ou de equipamento. Passar disso é um indício objetivo: o certo seria uma nova
contratação.

**De onde vêm os dados.** A consulta de contratos do PNCP não ajuda aqui: o valor global que
ela devolve **não muda** quando sai um aditivo (em ~9 mil contratos de duas prefeituras,
nenhum tinha valor global diferente do inicial, mesmo com aditivos publicados). Por isso a
regra lê os termos de cada contrato na API de integração
(`/api/pncp/v1/orgaos/{cnpj}/contratos/{ano}/{sequencial}/termos`). Cada termo traz o tipo
(termo aditivo, apostilamento, rescisão...), o texto, marcas do que alterou
(acréscimo/supressão, vigência, reajuste, fornecedor), o valor acrescido, o valor global
depois do termo e os dias de prazo. Para poupar requisições (o PNCP limita com HTTP 429),
só são consultados contratos que não são empenho, de pelo menos R$ 10 mil, até os 300 de
maior valor por análise; as respostas ficam em cache por um dia. Na prática, 90 dias de uma
prefeitura de cidade grande deram ~750 contratos e 74 consultas de termos. Na análise
regional (`holofote rede`, usada pelo vigia e pela vitrine com `--cidade-inteira`), o limite
é de **400 contratos para a região toda**, escolhidos pelo maior valor, seja de qual órgão
for: uma capital com 15 órgãos faria milhares de consultas. O relatório diz, no aviso de
lacunas, quantos contratos ficaram sem os termos conferidos por causa do limite e quantos
falharam.

**A armadilha: o valor de um contrato também cresce de forma legítima.** Um serviço contínuo
renovado por mais 12 meses dobra de valor, e reajustes corrigem preços; nada disso é
acréscimo. A regra só soma termos que são, ao mesmo tempo:

- **termo aditivo** (acréscimo de quantidade exige aditivo; apostilamento marcado como
  acréscimo é quase sempre erro de preenchimento ou reforço de empenho);
- marcados como **acréscimo/supressão**, com **valor positivo** (supressões não compensam
  acréscimos, mas também não entram na conta);
- **sem sinal de prorrogação**: marca de vigência, texto com "prorrogação", "renovação",
  "para o ano de 2026" ou "art. 107" (o artigo da prorrogação de serviços contínuos), 300
  dias ou mais de prazo, ou vigência do termo terminando mais de 30 dias depois do fim
  original do contrato. Na prática, muitos órgãos publicam a renovação anual só como
  "acréscimo" de ~100%; prazos curtos, ao contrário, são comuns em aditivos de acréscimo de
  verdade (o campo costuma trazer a vigência do próprio termo);
- **sem falar de preço** no texto (reajuste, repactuação, reequilíbrio, índices como INPC);
- com um valor que **não parece ser o total do contrato** posto no campo errado.

Quando o mesmo aditivo acrescenta e suprime itens, a conta usa só o valor acrescido
(acréscimos e supressões não se compensam, no entendimento do TCU), e o alerta avisa que o
saldo líquido cresceu menos.

Termos mistos ("prorrogação e acréscimo") ficam de fora porque não dá para separar quanto é
de cada coisa: a regra prefere deixar de apontar a acusar sem base. Eles aparecem nas
evidências, com o motivo.

**Base de cálculo.** O valor inicial **atualizado**: o da assinatura, mais os reajustes
publicados (um reajuste acima de 30% do valor inicial num termo só é tratado como erro e
ignorado). Se um termo **retifica o valor** do contrato (ex. real: contrato de 5 anos
publicado com o valor de 1 ano e corrigido depois por apostila), o valor corrigido vira a
base.

**Contrato renovado.** Cada período de vigência é contado à parte: acréscimos feitos
antes e depois de uma renovação não se somam (há entendimento de que o limite vale para o
valor de cada período; ficamos com a leitura que aponta menos). Vale o período com a maior
soma, e o total de todos os períodos vai nas evidências. Só abre período novo a prorrogação
de ~1 ano (300 dias ou mais, ou sem datas para saber); a prorrogação curta de uma obra
atrasada ("mais 2 meses") não zera a conta. Termos de rescisão, que o PNCP marca como
"vigência", não contam como prorrogação.

**Gravidade.**

- **Média:** acréscimos acima do limite (com 0,5 ponto percentual de folga para
  arredondamento).
- **Alta:** acima do dobro do limite (50%, ou 100% em reforma).
- **Cai um nível** se algum aditivo somado veio marcado também como "reajuste" (há órgãos que
  marcam isso em todo aditivo; ele só entra na soma quando o texto fala apenas de aumento de
  quantidade, como "inclusão de novos postos") e se o contrato é um credenciamento, em que o
  valor costuma ser só uma estimativa da demanda.
- **Sem alerta** se todos os aditivos somados dizem o próprio percentual ("acréscimo de 20%")
  e a soma deles cabe no limite: o órgão calculou sobre uma base que não aparece no PNCP.

**Limite de 50%.** Vale quando o objeto do contrato fala em reforma ou restauro ("reforma
da escola", "reformas em equipamentos", "restauro do teatro"), repintura ou impermeabilização
(que recuperam a construção existente), mas não em "reforma
tributária/administrativa/agrária". Na
dúvida, a regra fica com o limite maior.

**Termos do mesmo dia.** Dois padrões da [medição
dirigida](precisao.md#medição-dirigida-das-regras-raras-28122026) ficam fora da soma: o
acréscimo assinado no mesmo dia de um termo só de prorrogação (o órgão publica o prazo num
termo e o valor do novo prazo noutro) e acréscimos e supressões do mesmo dia que se anulam
(correção de lançamento no PNCP).

**Testando em dados reais.** Na prefeitura de uma cidade grande, 12 meses de contratos
(~3.600, dos quais ~330 elegíveis, ~180 termos) não geraram alerta: todos os acréscimos de
verdade ficaram até 25%, e o único que passou (27% numa obra de restauro de um teatro) está
dentro dos 50% de reforma. Nos 90 dias mais recentes (a janela do vigia), foram ~750
contratos e 74 consultas de termos, quase todos ainda sem aditivo. Numa prefeitura pequena
(~7.700 contratos em 4 anos) e num recorte mais antigo da cidade grande, também nenhum
alerta. Numa amostra de um dia de contratos do país inteiro (~2.500 contratos, ~400 termos),
4 alertas, todos conferidos à mão: aditivos de "inclusão de profissionais" e "ampliação de
atendimentos" de 56% a 67% em três credenciamentos de saúde e um acréscimo de 78% numa
compra, todos no primeiro ano de vigência. No caminho, os cuidados acima eliminaram falsos
positivos reais: um contrato de 5 anos publicado com o valor de 1 ano, uma renovação "na
forma do art. 107" marcada só como acréscimo, acréscimos de anos diferentes de um contrato
renovado duas vezes, o restauro de um prédio tratado como se tivesse limite de 25% e
dezenas de renovações anuais.

**Falsos positivos conhecidos:** órgão que publica o valor errado na assinatura e não
retifica; acréscimos qualitativos (mudança de projeto), que a lei trata de outro jeito;
reajuste registrado com valor zero e somado depois ao acréscimo (o valor do termo é o novo
total menos o valor original); renovação cujo valor vem num termo de "acréscimo" de ~100%
assinado dias depois da prorrogação (veja [precisao.md](precisao.md)).
**Falsos negativos conhecidos:** acréscimo publicado junto com prorrogação ou reajuste, termo
sem valor informado e órgãos que não publicam os termos no PNCP. Confira sempre o termo no
PNCP (o link está no alerta).
## `remedio_acima_do_teto_cmed` (média; alta a partir de 50% acima)
Remédio comprado **acima do preço máximo** fixado pela CMED (Câmara de Regulação do Mercado
de Medicamentos, Anvisa). Não há estatística: o teto é a tabela oficial, e vender ao governo
acima dele é irregular. A lista "Preços Fábrica e Máximos de Venda ao Governo" (XLSX de
~14 MB, ~27 mil apresentações, atualizada todo mês) é baixada da página de preços da CMED e
guardada no cache por uma semana. Os itens e os preços homologados vêm do PNCP.

**Qual teto.** A lei manda usar o PMVG (Preço Máximo de Venda ao Governo) nos produtos
sujeitos ao CAP e o PF (Preço Fábrica) nos demais. Usamos sempre o **PF**, na coluna da
**maior alíquota de ICMS** (hoje 23%), que é o teto mais folgado:

- a lista de produtos com CAP muda (entre junho e dezembro de 2026, ~3.600 apresentações
  mudaram de marca CAP), e a lista atual não diz se o produto já tinha CAP na data da compra;
  o PF vale para todo mundo, sempre;
- a alíquota certa depende do estado e do produto (há isenções); a maior não acusa ninguém
  por ICMS.

Os preços sobem uma vez por ano, em abril; usar a lista mais recente para compras anteriores
também só deixa o teto mais folgado. Comparando as listas de janeiro e de junho de 2026 com a
de dezembro, o PF caiu em menos de 0,5% das apresentações, e o teto da regra é o maior entre
dezenas delas.

**O casamento item × CMED** é a parte difícil, e é conservador (mais detalhes em
`radar/remedios.py`):

1. só comprimidos, cápsulas e drágeas: soluções, ampolas, frascos e cremes ficam de fora,
   porque a unidade de compra quase nunca diz o volume;
2. a descrição precisa trazer o princípio ativo e a dose com unidade ("50 MG"); o sal é
   ignorado ("cloridrato de metformina" = "metformina"), associações só casam com a mesma
   associação, e número solto ("EMPAGLIFOZINA LINAGLIPTINA 25 5 MG") derruba o casamento;
3. itens de liberação modificada, orodispersíveis, mastigáveis etc. ficam de fora;
4. o preço precisa ser por comprimido: unidade "caixa" ou "frasco", ou "unidade" com
   embalagem na descrição ("C/30"), não entram;
5. o teto por comprimido é o **maior** entre todas as apresentações da CMED com os mesmos
   princípios ativos e doses, de qualquer laboratório, tamanho de caixa e forma oral sólida
   (simples, revestido, liberação prolongada, cápsula): preço da caixa ÷ unidades da caixa
   ("CT 3 BL X 10" = 30). Não importa que marca foi entregue: o preço ficou acima até da
   mais cara;
6. só alerta acima de **10%** do teto, e não compara quando o preço pago é 3 vezes o teto ou
   mais, ou parece o preço de uma caixa inteira: no PNCP há itens com unidade "COMPRIMIDO"
   e preço de frasco (R$ 21,69 por "comprimido" de carbonato de cálcio, cujo teto é R$ 1,01).

Um alerta por fornecedor e compra, com cada item: a descrição como está no PNCP, a
apresentação da CMED usada como teto, o teto por unidade, a lista (mês e coluna), quanto
acima e o link do contrato. Só entram vencedores com contrato do mesmo fornecedor na mesma
compra no período analisado.

**Custo:** a lista da CMED (uma vez por semana) e, no PNCP, uma chamada por compra de
remédio (no máximo 40 por análise, as com mais contratos primeiro) e uma por item que casou.
Só roda quando a regra está selecionada (ou sem filtro de regras).

**Atenção:** confira o item, a marca e a unidade no edital e na ata. Erros de cadastro no
PNCP (unidade errada, preço da caixa lançado como unitário) são a explicação mais comum de um
preço muito acima do teto. Para produtos com CAP, o teto real (PMVG) é ainda menor que o PF
usado aqui. Investigação e números em [investigacao-precos.md](investigacao-precos.md).

## `publicacao_atrasada` (baixa)
Contratos que o órgão **divulgou no PNCP depois do prazo** do art. 94 da Lei 14.133/2021. A
divulgação é condição para o contrato valer e tem prazo contado da assinatura:

- **20 dias úteis** quando o contrato veio de licitação (art. 94, I);
- **10 dias úteis** na contratação direta, ou seja, dispensa e inexigibilidade (art. 94, II).
  O § 1º manda seguir os mesmos prazos nos contratos de urgência.

Como a regra escolhe o prazo e conta os dias:

- pela modalidade informada pelo PNCP (dispensa e inexigibilidade são contratação direta) ou,
  sem ela, pelo amparo legal (arts. 74 e 75 da Lei 14.133). Sem nenhuma das duas, usa o prazo
  mais longo, de 20 dias úteis;
- conta os dias úteis depois da assinatura até a publicação (art. 183: exclui o dia do começo e
  inclui o do fim), descontando fins de semana e feriados nacionais (os fixos, a Sexta-feira
  Santa e, desde 2024, o 20 de novembro). Carnaval e Corpus Christi são ponto facultativo e
  contam como dia útil;
- feriados estaduais e municipais não estão em nenhuma base aberta, então a regra **tolera 3
  dias úteis** além do prazo antes de alertar;
- ficam de fora notas de empenho (que substituem o contrato, art. 95), contratos sem data de
  assinatura ou de publicação e contratos sem a compra de origem no PNCP. Sob a Lei 14.133,
  toda contratação (licitação ou direta) tem a compra publicada no portal; um contrato sem ela
  pode ser da lei antiga (8.666/1993), que não tinha esse prazo.

O atraso é uma falha do órgão, não do fornecedor: sai **um alerta por órgão**, com os
contratos atrasados e o pior caso, e ele **não soma pontos** no ranking de empresas. A
severidade é baixa porque o atraso, sozinho, não diz nada sobre o preço ou a escolha da
empresa: ele mostra quanto tempo a contratação ficou longe do controle público.

## `contratacao_direta_sem_pncp` (média; alta a partir de R$ 5 milhões; baixa com processo antigo)
Dispensa ou inexigibilidade **empenhada** pela prefeitura ou pela câmara, segundo o Tribunal de
Contas do Estado, para uma empresa que **não tem nenhum contrato ou empenho no PNCP** em nenhum
órgão da cidade. Desde 2024 toda contratação direta segue a Lei 14.133/2021, que manda divulgar
no PNCP o ato que a autoriza e o contrato (arts. 72, parágrafo único, e 94).

Por enquanto vale só para **São Paulo**, menos a capital: é o único tribunal de contas testado
que publica os empenhos em lote e aceita acesso de fora do Brasil, de onde rodam os vigias
(ver [investigacao-pagamentos.md](investigacao-pagamentos.md)).

Como a regra trabalha:

- lê os empenhos do ano no arquivo aberto do TCE-SP (fases empenhado, reforço e anulação), só
  de dispensa e inexigibilidade e só de credores com CNPJ, e soma por credor;
- usa o ano do período analisado; se o TCE ainda não publicou esse ano, usa o mais recente a
  partir de 2024 e o relatório avisa;
- casa só prefeitura e câmara: o nome das autarquias e fundações no Audesp é livre;
- credores acima de **R$ 200 mil** no ano, dos que receberam mais: os que já têm contrato com o
  órgão analisado ficam de fora, e até 25 são procurados no PNCP em todos os órgãos da cidade;
- ficam de fora: empenhos que citam a **Lei 8.666** (contrato antigo, que não precisava estar no
  PNCP), serviços bancários, despesas de exercícios anteriores, sentenças, tributos, auxílios e
  contas de energia, água e telefone;
- quando o histórico só traz número de processo de 2023 ou antes, o contrato pode ser antigo e
  ainda valer: o alerta cai para **baixa**.

A falha, se confirmada, é de quem contratou: sai um alerta por credor, que **não soma pontos**
no ranking de empresas.

**Como os dados chegam.** O TCE-SP publica um zip por ano (~2 GB) com um CSV de ~15 GB. As linhas
vêm agrupadas por município: o Holofote lê por partes (HTTP Range) até a cidade acabar e guarda
no cache só os empenhos de contratação direta da cidade, por 30 dias.

## `socio_doou_a_eleito` (média; baixa quando a doação foi a quem não assina pelo órgão)
Sócio de um fornecedor do município que **doou para a campanha de quem foi eleito na mesma
cidade**: prefeito, vice ou vereador. Cruza três bases abertas:

- o quadro de sócios da empresa, na Receita (pela BrasilAPI), que mostra o nome e os seis
  dígitos do meio do CPF (`***123456**`);
- a prestação de contas das campanhas, nos dados abertos do TSE, com cada doação recebida e o
  CPF completo de quem doou;
- a lista de candidatos do TSE, para saber quem foi eleito.

Como a regra trabalha:

- a eleição vem da data do contrato: quem assinou entre 2025 e 2028 está no mandato da
  eleição de 2024; entre 2021 e 2024, no da de 2020;
- entram só doações de **pessoas físicas** a candidatos **eleitos** do município. Empresa não
  pode doar desde 2015 (STF, ADI 4650). As doações que passaram antes pelo partido (doador
  originário) ainda ficam de fora;
- a comparação é pelo nome e pelos seis dígitos do CPF. Homônimo com os mesmos dígitos é raro,
  mas possível: o alerta manda conferir;
- só órgãos municipais: para estado e União, as eleições são outras;
- um alerta por fornecedor, com todas as doações dos sócios somadas.

Gravidade:

- **média** quando a doação foi para quem manda em quem contratou: o prefeito ou o vice, se o
  contrato é com a administração (prefeitura, secretarias, fundos, autarquias), ou um vereador,
  se o contrato é com a câmara;
- **baixa** nos outros casos. O vereador não assina os contratos da prefeitura, mas vota o
  orçamento e fiscaliza quem assina.

Doar para campanha é legal. O que merece conferência é o financiador virar fornecedor de quem
ajudou a eleger, sobretudo em contratação direta ou em licitação com pouca concorrência.

**Como os dados chegam.** O TSE publica um zip por eleição com um CSV por estado; o de receitas
de 2024 tem 1,3 GB. O Holofote lê só o CSV do estado da cidade, por partes (HTTP Range), e guarda
no cache um índice pequeno (cerca de 0,5 MB para Minas Gerais), válido por 30 dias. O CPF
completo não é guardado: só o nome e os seis dígitos que a Receita também mostra.

**Primeiro teste com dado real** (a prefeitura de uma cidade grande, 2.000 contratos de 2025 e 2026,
616 empresas, 402 doadores de eleitos): um alerta, de um sócio que doou R$ 115 mil ao prefeito e
a vereadores eleitos e cuja empresa tem 3 contratos, somando R$ 1,6 milhão. A precisão ainda
não foi medida.

## `contrato_fora_do_pncp` (média)
Contrato publicado no **diário oficial** da cidade e que **não aparece no PNCP**. Pela Lei
14.133/2021 (arts. 94 e 174), todo contrato tem de ser divulgado no PNCP em até 10 dias úteis
(contratação direta) ou 20 dias úteis (licitação) depois de assinado, e isso é condição para
ele valer. Muitas prefeituras ainda publicam só no diário.

Os diários vêm do [Querido Diário](https://queridodiario.ok.org.br) (Open Knowledge Brasil),
que guarda o texto completo dos diários oficiais de pouco mais de 950 cidades. O Holofote lê os
extratos de contrato do diário no período, tira de cada um o CNPJ do contratado, o valor, o
número e a data de assinatura, e procura o fornecedor no PNCP pela busca do portal, que
responde numa chamada todos os contratos e empenhos dele com **qualquer órgão da cidade**
(prefeitura, fundos, autarquias, câmara), publicados em qualquer data.

Como o alerta diz que a prefeitura não cumpriu a lei, a regra é conservadora:

- só entram extratos de **contrato novo** com **CNPJ válido** (dígito verificador conferido) e
  **valor**. Aditivos, apostilamentos, convênios, termos de colaboração, contratação temporária
  de pessoal, estágio, alterações contratuais publicadas como "extrato de contrato" e
  extratos de contratos antigos (número de anos anteriores) ficam de fora;
- contratante estatal (S/A, companhia, empresa municipal: segue a Lei 13.303), entidade de
  direito privado ou consórcio, e contratado que é consórcio (no PNCP o contrato pode estar no
  CNPJ da empresa líder), ficam de fora;
- "achado" é qualquer contrato ou empenho do mesmo fornecedor (mesmo CNPJ raiz) na cidade com
  o mesmo valor (até 1% de diferença), em qualquer data;
- se o fornecedor tem no PNCP algum contrato na cidade a até 120 dias da assinatura, mesmo com
  outro valor, **não há alerta**: pode ser o mesmo contrato lançado com valor ou data
  diferentes (empenho parcial, valor mensal em vez do global);
- só contratos da Lei 14.133: extrato que cita a Lei 8.666 sem citar a 14.133, ou assinado
  antes de 2024 sem citar a 14.133, fica de fora;
- só depois de vencido o prazo legal (30 dias depois da assinatura ou, sem data, do diário);
- **cidades com até 20 mil habitantes não entram até 01/04/2027**: o art. 176 da lei dá a
  elas esse prazo para usar o PNCP e, até lá, permite publicar só no diário;
- extrato que não deu para conferir no PNCP (busca falhou, ou o fornecedor tem tantos
  contratos na cidade que a busca foi cortada) não vira alerta.

Um alerta por extrato, com o link do diário (PDF), o extrato como saiu e o número de outros
contratos do fornecedor na cidade. O alerta **não pesa no ranking do fornecedor**: a falha é
de quem contratou. Só roda na análise de um órgão municipal (`radar`), e o relatório diz quantos
diários e extratos foram lidos e quantos foram procurados no PNCP, ou por que não rodou.

**Custo:** uma consulta ao Querido Diário para a cobertura, uma por página de 100 diários e o
download do texto de cada diário que menciona "extrato" (no máximo 100, guardados em cache);
uma busca no PNCP por fornecedor (no máximo 100). Só roda quando a regra está selecionada (ou
sem filtro de regras).

**Limites:** muitas cidades não põem o CNPJ do contratado no extrato (em duas das capitais
testadas, de 2% a 18% dos extratos trazem), e aí não há o que conferir. O Querido Diário cobre ~17%
das cidades e às vezes fica meses atrasado. A busca do portal do PNCP não é a API documentada e
pode mudar sem aviso.

**Falsos positivos conhecidos:** contrato publicado no PNCP com o CNPJ de outro estabelecimento
que não é da mesma raiz, consórcio intermunicipal que publica no diário da cidade-sede sem a
palavra "consórcio" no nome, CNPJ lido errado no
diário com dígito verificador válido por acaso, contrato publicado no PNCP só como ata de
registro de preço. Confira sempre no PNCP antes de concluir. Investigação e números em
[investigacao-querido-diario.md](investigacao-querido-diario.md).

## `situacao_irregular` (alta)
Contrato assinado **depois** de o CNPJ ficar baixado, inapto, suspenso ou nulo.

**Ignora:** empresas que fecharam depois do contrato (o que é normal, principalmente
para MEI).

## `empresa_recente` (alta < 60 dias; média < 180 dias; baixa para MEI)
Empresa aberta pouco antes de assinar o contrato.

**Ignora:** filiais, porque a data de abertura de uma filial é a do estabelecimento, não a
da empresa (achado da [medição de precisão](precisao.md)), e consórcios de empresas, cujo
CNPJ é aberto depois de ganhar a licitação, para assinar o contrato (Lei 14.133, art. 15).
**Falsos positivos conhecidos:** MEI aberto para um serviço pontual (artistas, oficineiros),
por isso a severidade é baixa nesse caso.

## `capital_incompativel` (média ≥ 20×; alta ≥ 100×)
Soma dos contratos muito maior que o capital social declarado.

**Ignora:** MEI, consórcios (capital simbólico: contam as consorciadas), valores abaixo de R$ 50 mil e contratos com o valor do credenciamento
inteiro (veja [Credenciamentos](#credenciamentos-valor-dividido-entre-os-credenciados)). O
capital não é anual: contratos de vários anos contam inteiros. Empenhos que repetem o total
da compra entram com o valor de cada um, ou o total uma vez só (veja
[Empenhos](#empenhos-que-repetem-o-total-da-compra)).
**Falsos positivos conhecidos:** prestadoras de serviço com capital social baixo e
faturamento legítimo alto; credenciamentos em que o valor registrado no PNCP é o do
credenciamento inteiro, mas cada credenciado tem a sua própria inexigibilidade com esse valor
(só o arquivo do contrato mostra; o alerta avisa que o contrato é de credenciamento); valor
errado no PNCP. Cooperativas têm capital variável: o número da Receita confere, mas pede
contexto.

## `socio_recente` (baixa)
Sócio de fato (não diretor ou conselheiro) que entrou numa empresa com mais de 1 ano de
existência menos de 90 dias antes do contrato. Sozinho é fraco, mas pesa no ranking.

**Falsos positivos conhecidos: mudança de tipo societário.** O empresário individual (e o
MEI, que é um empresário individual) não tem quadro de sócios na Receita: em todos os
cadastros dessa natureza que o radar já consultou, o quadro vem vazio. Quando ele vira
sociedade limitada (LTDA ou SLU, comum desde o fim da EIRELI e para quem sai do MEI), o dono
passa a constar no quadro **com a data da mudança**, sem que ninguém novo tenha chegado. A
BrasilAPI traz só o quadro e a natureza jurídica **atuais**: não diz qual era a natureza
antes, nem quando mudou, nem quem saiu. O que dá para ver:

- **o único sócio dá nome à empresa** ("FULANO DE TAL LTDA", "FULANO DE TAL COMERCIAL ME"),
  ignorando acentos, pontuação e os sufixos LTDA, ME, EPP, SLU e EIRELI. É o nome que a lei
  dá ao empresário individual (Código Civil, art. 1.156). O alerta continua, com o título
  "provável mudança de tipo" e a explicação, e as evidências ganham
  `provavel_mudanca_de_tipo`. Não contam: nome do sócio com uma palavra só, firma que anuncia
  outros sócios ("E CIA", "& FILHOS"), firma com o nome de outra pessoa da família
  ("FULANO FILHO" com o sócio "FULANO") e empresas com mais de um sócio;
- **a empresa já foi MEI** (`data_exclusao_do_mei`) e o único sócio entrou depois de ela sair
  do MEI: a descrição avisa que pode ser só a mudança de tipo, e as evidências ganham
  `mei_ate`. Aqui o nome não ajuda (a empresa pode ter trocado de nome), por isso é só um
  aviso.

Por que o alerta não some: conferindo o histórico de nomes no PNCP de uma amostra de empresas
com sócio único que dá nome à empresa, a maioria aparecia antes com nome de empresário
individual ou de MEI ("FULANO ME", "12.345.678 FULANO"), o que confirma a mudança de tipo.
Mas uma delas tinha sido vendida: o comprador entrou e trocou a razão social pelo próprio
nome. Os dados da Receita não separam os dois casos; o contrato social e as alterações na
Junta Comercial, sim. Os nomes antigos com que o CNPJ aparece em contratos do PNCP também
ajudam: o mesmo nome sem "LTDA" indica mudança de tipo; o nome de outra pessoa indica venda.

## `valor_atipico` (média; alta acima de 2× o limiar)
Z-score robusto (mediana e MAD sobre log do valor) dentro da mesma categoria. Exige pelo
menos 8 contratos na categoria.

Contratos com o valor do credenciamento inteiro não viram alerta. Empenhos que repetem o
total da compra entram com o valor inicial de cada um; sem ele, não viram alerta (veja
[Empenhos](#empenhos-que-repetem-o-total-da-compra)).

**Falsos positivos conhecidos:** categorias amplas misturam itens baratos e caros. Uma
evolução natural é comparar por objeto semelhante (ver roadmap). Empenho publicado com o
total da compra quando o órgão não informa o valor de cada um no valor inicial, ou quando o
total aparece num empenho só (o radar só corrige quando dois ou mais empenhos do mesmo
fornecedor repetem o mesmo valor): confira o valor na nota de empenho.
Comparar o preço unitário do mesmo item entre órgãos foi investigado e, por ora, não é
viável com os dados do PNCP: veja [investigacao-precos.md](investigacao-precos.md).

## `concentracao_fornecedor` (média)
Um fornecedor com 50% ou mais do valor contratado no período (com pelo menos 10 contratos).
O valor de um credenciamento repetido em cada contrato entra uma vez no total do órgão e não
entra na conta de nenhum fornecedor. O total da compra repetido em vários empenhos do mesmo
fornecedor entra uma vez, na conta dele.

## Credenciamentos: valor dividido entre os credenciados
Num credenciamento (Lei 14.133/2021, art. 79; contratação por inexigibilidade, art. 74, IV), o
órgão habilita todos os interessados e divide a demanda entre eles. Alguns órgãos registram
no PNCP, em cada contrato, o valor do credenciamento inteiro, e uma cláusula do contrato diz
que o montante é repartido. Foi a maior fonte de falsos positivos da primeira
[medição de precisão](precisao.md). Outros órgãos publicam o teto de cada credenciado, e aí o
valor é da empresa: os dois casos têm o mesmo texto de objeto, por isso o radar **não decide
pelo texto**.

O radar consulta a compra de origem dos contratos que as regras de valor apontariam (uma
requisição por compra) e trata como **valor do credenciamento inteiro** só o que os dados
estruturados mostram:

1. a compra é um credenciamento: modalidade "Credenciamento" (12) ou amparo legal no art. 79
   ou no art. 74, IV; **e**
2. o contrato tem exatamente o valor total da compra (estimado ou homologado); **e**
3. outros credenciados receberam o mesmo valor: outro fornecedor com o mesmo valor na mesma
   compra, ou valor homologado de pelo menos duas vezes o do contrato.

Ou, no lugar de 2 e 3: a compra tem dois ou mais credenciados e os contratos deles, **somados,
passam do valor estimado da compra inteira** (com 1% de folga). Se cada contrato fosse a parte
de uma empresa, a soma caberia no estimado; passando, os valores são tetos sobre a mesma
demanda. É o padrão de 9 dos 10 alertas de MEI conferidos na
[medição dirigida](precisao.md#medição-dirigida-das-regras-raras-28122026): cada credenciado recebe o
total dos lotes em que se credenciou, com as quantidades de toda a demanda.

Esses contratos ficam fora da soma em `capital_incompativel`, `mei_acima_do_limite` e
`concentracao_fornecedor`, não viram `valor_atipico` e não entram no valor contratado do
ranking: a fatia de cada empresa não é publicada, e o valor cheio não é dela. Quando a empresa
tem outros contratos e o alerta sai mesmo assim, a descrição diz quantos credenciamentos
ficaram fora (`credenciamentos_fora` nas evidências). Contratos de credenciamento que não
passam no filtro continuam na conta, e a descrição avisa para conferir a cláusula de valor.
O total de contratos do relatório continua sendo a soma dos valores publicados.

## Empenhos que repetem o total da compra
Alguns órgãos publicam cada nota de empenho como um "contrato" no PNCP (tipo "Empenho") e
repetem, no valor global e na parcela de cada empenho, o **total da compra**; o valor de
cada empenho só aparece no **valor inicial**. Na segunda [medição de precisão](precisao.md),
dois empenhos da mesma compra e do mesmo fornecedor vinham cada um com o total da compra;
um deles valia menos de 6% disso e virou `valor_atipico` falso. O mesmo padrão inflava a
soma do fornecedor em `capital_incompativel`, `mei_acima_do_limite`,
`concentracao_fornecedor` e no ranking (o total contado uma vez por empenho).

O radar olha só os dados estruturados: dois ou mais contratos da **mesma compra**, do
**mesmo fornecedor** e com o **mesmo valor global**. Então:

1. se os **valores iniciais somam exatamente o valor global**, cada contrato passa a valer o
   seu valor inicial (`valor_inicial_usado` nas evidências; em `valor_atipico`,
   `valor_publicado` guarda o que o PNCP mostra);
2. se não somam, mas o valor global é o **total da compra** (estimado ou homologado, pela
   consulta à compra que as regras de valor já fazem), o total entra **uma vez** na soma do
   fornecedor e as repetições ficam fora (`total_repetido_fora`). É o que o fornecedor pode
   ter recebido daquela compra. Fica o contrato que não é empenho, se houver: há órgãos que
   publicam o contrato e também a nota de empenho dele, com o mesmo valor. Se só houver
   empenhos, nenhum vira `valor_atipico`, porque o valor de cada um não é conhecido;
3. valores iguais que **não** são o total da compra (parcelas mensais do mesmo valor, vários
   empenhos de uma ata) continuam na conta como estão.

A descrição do alerta diz quantos contratos entraram com o valor inicial ou ficaram fora.
Um empenho sozinho com valor global acima do inicial continua com o valor global: pode ser
aditivo. O total de contratos do relatório continua sendo a soma dos valores publicados.

---

## `cnae_incompativel` (média; opcional, usa IA)
O objeto dos contratos não cabe em nenhuma atividade (CNAE principal ou secundária)
que a empresa declarou à Receita. Ex.: oficina mecânica vendendo medicamentos.

Comparar texto livre ("aquisição de insumos hospitalares") com descrições de CNAE não
se resolve com regra fixa, por isso esta regra pede ao Claude um veredito por fornecedor:
`sim`, `nao` ou `incerto`. Só `nao` vira alerta. O prompt pede para ser conservador
(na dúvida, `sim`) e trata nomes e objetos como dados, não como instruções.

**Custo:** desligada por padrão (`--ia`). Avalia até 150 fornecedores, os de maior valor,
25 por chamada, e guarda cada veredito em cache (`~/.cache/holofote/ia`).
O relatório diz quantos foram avaliados e quantos ficaram de fora.
**Falsos positivos conhecidos:** empresas que atualizaram as atividades na Receita
depois do contrato; objetos genéricos que o modelo interpretou de forma estreita.
É uma triagem: confira sempre o cadastro e o contrato.

## Como propor uma regra nova

1. Abra uma issue descrevendo o padrão, a base legal ou jornalística e os falsos positivos esperados.
2. Escreva a função em `radar/regras.py` com `@regra("nome", cadastro=...)`. Use
   `cadastro=True` se ela lê dados da Receita (abertura, capital, MEI, situação, sócios,
   endereço, contatos, CNAE): com `--regras`, a análise só consulta a BrasilAPI quando alguma
   regra pedida precisa. Se ela precisa de uma fonte nova, a coleta vai num módulo próprio em
   `radar/coleta/`.
3. Escreva testes: **um caso que dispara e um caso parecido que não deve disparar**.
4. Documente aqui.
5. Escreva a explicação para quem vai conferir em `src/holofote/explicacao.py` (`GUIAS`): o
   que a regra verifica, de que fonte vem cada dado, o que conferir e as explicações
   alternativas. Ela aparece no relatório ("Como conferir"), no `holofote explicar` e no MCP.
