# Investigação: dá para comparar preço unitário entre órgãos com dados do PNCP?

Dezembro de 2026. Objetivo: saber se o PNCP traz dados por **item** bons o bastante para
uma regra regional do tipo "este órgão pagou muito mais que os vizinhos pelo **mesmo**
item" (um remédio, um combustível, papel A4). O `objeto` do contrato é vago demais para
isso; precisaria do preço unitário de cada item e de um jeito confiável de saber que dois
itens são o mesmo produto.

**Resposta curta: hoje não dá, pelo menos não para prefeituras pequenas e médias.** O preço
unitário homologado existe e é confiável, mas falta o que torna dois itens comparáveis: o
código de catálogo quase nunca vem preenchido, as descrições são texto livre (ou genéricas
demais) e as unidades de medida não se conversam. Detalhes e números abaixo.

## Amostra

Contratos publicados de 01/01/2026 a 30/06/2026 por cinco prefeituras:

| Prefeitura | CNPJ consultado | Contratos | Compras de origem distintas |
|---|---|---|---|
| Uberlândia (MG) | 18431312000620 | 2.281 | 434 |
| Monte Carmelo (MG) | 18593103000178 | 2.933 | 453 |
| Coromandel (MG) | 18591149000158 | 187 | 68 |
| Patrocínio (MG) | 18468033000126 | 763 | 168 |
| Nova Roma (GO) | 01067925000112 | 1.782 | 54 |

Nas 1.177 compras, **19.086 itens** (86% materiais, 14% serviços), mediana de 3 itens por
compra; a maior tinha 2.128.

Observação lateral: a Prefeitura de Uberlândia publica no PNCP com o CNPJ `18431312000620`
(é o que `holofote orgaos "Uberlândia MG"` mostra); outro estabelecimento da mesma raiz,
`18431312000115`, não tem contratos em 2025 e 2026. E 60% dos contratos da prefeitura vêm
de compras feitas por **um terceiro** CNPJ da mesma raiz (`18431312001006`). Quem for buscar itens precisa usar o CNPJ do
`numeroControlePncpCompra`, não o do contrato.

## O que o PNCP oferece por item

Os endpoints ficam em `https://pncp.gov.br/api/pncp` (não em `/api/consulta`, que é a base
usada pelo resto do Holofote):

| Endpoint | O que traz |
|---|---|
| `/v1/orgaos/{cnpj}/compras/{ano}/{seq}/itens` | descrição, material ou serviço, unidade, quantidade, **valor unitário estimado**, situação, `temResultado`, `catalogo`, `catalogoCodigoItem`, `ncmNbsCodigo` |
| `.../itens/{numeroItem}/resultados` | fornecedor, quantidade e **valor unitário homologado**, data, cancelamento |
| `.../itens/quantidade` | só o total de itens |
| `.../compras/{ano}/{seq}/atas` | atas de registro de preço, **sem itens** (`.../atas/{n}/itens` responde 403); o detalhe só vem nos PDFs |
| contratos (`/orgaos/{cnpj}/contratos/{ano}/{seq}/itens`) | não existe (403): um contrato não tem itens próprios |

Cuidados:

- **Página padrão de 10 itens.** Sem `tamanhoPagina`, a lista de itens vem cortada em 10,
  sem aviso. Com `tamanhoPagina=500` vem tudo em uma ou poucas páginas (testamos até 5.000).
- O ligamento contrato → itens é `Contrato.compra_id` (`numeroControlePncpCompra`). Para
  saber **qual item** um contrato comprou é preciso cruzar o fornecedor do contrato com o
  fornecedor do resultado. Em 74% dos itens amostrados o vencedor batia com um contrato do
  período (de 38% em Coromandel a 98% em Monte Carmelo); o resto são itens de atas ainda
  não empenhados, fracassados ou contratados fora do período.
- O valor **estimado** não substitui o homologado: a razão homologado/estimado teve mediana
  entre 0,48 (Coromandel) e 0,99 (Monte Carmelo), e 28% dos itens amostrados ficaram fora
  da faixa de 0,5 a 1,5. Ou seja, para comparar preço é preciso uma chamada a mais por item.

### Confiabilidade do preço

Boa. Numa amostra de 400 itens com `temResultado` (80 por prefeitura), **todos** tinham
resultado, quase sempre um único fornecedor (em Patrocínio, metade tinha 3 resultados: registro
de preço com vários classificados). A quantidade homologada bateu com a do item em 99%.

### Comparabilidade: o problema

| Medida | Resultado |
|---|---|
| Itens com `catalogoCodigoItem` | **3,3%** (625 de 19.086), todos de Coromandel |
| Catálogo desses códigos | sempre "Outros" (código interno do sistema da prefeitura, não CATMAT/CATSER) |
| Códigos presentes em 2 ou mais prefeituras | **0** |
| Itens com NCM | 4,9% (só Uberlândia, 22% dos itens dela); o NCM é fiscal e largo demais (um mesmo código cobre centenas de remédios) |
| Descrições idênticas (após normalizar) em 2+ prefeituras | **25** de 15.155 descrições distintas (0,16%) |
| Casamento aproximado (3 primeiras palavras + medidas) | 156 de 9.101 chaves de materiais; na conferência manual, a maioria **não** era o mesmo produto |
| Unidades de medida distintas | 302 grafias; 63% dos itens usam só "unidade"/"peça", sem dizer a embalagem |

Exemplos do que dá errado (preços estimados):

- "Óleo lubrificante SAE 15W40": R$ 28,84 a "unidade" numa cidade, R$ 5.649 o "tubo" em outra
  (é um tambor). Mesma descrição, unidades incomparáveis.
- "Sonda trato digestivo": R$ 1.992 numa cidade (descrição só com o nome genérico) e R$ 2,37
  em outra (sonda nasogástrica simples). São produtos diferentes com o mesmo nome.
- "Leite longa vida": desnatado de um lado, integral do outro; "água mineral com gás 500 ml":
  fardo com 12 de um lado, garrafa avulsa do outro.
- Em Uberlândia, a descrição é só o nome do material no catálogo federal, sem a especificação:
  "Rivaroxabana", unidade "Comprimido", com preço estimado de R$ 0,27 a R$ 10,49 **dentro da
  própria prefeitura** (doses diferentes). O código CATMAT, que resolveria isso, não vem no
  PNCP. Conferimos também dois órgãos federais que compram pelo Compras.gov.br: nenhum item
  com código de catálogo.
- Remédios com dose na descrição (ex.: "PREGABALINA 150MG CPS") só apareceram em Monte
  Carmelo (765 itens). Nas outras, a dose não vem ou o remédio não foi comprado no período:
  **zero** remédios casaram entre duas prefeituras pela chave princípio ativo + dose + forma.
- Combustível, o caso mais fácil (gasolina comum, diesel S10, etanol, por litro), só apareceu
  em duas das cinco prefeituras no semestre, e em estados diferentes, onde o preço da bomba
  é legitimamente diferente.

## Custo em requisições

| Etapa | Requisições | Tempo (4 em paralelo) |
|---|---|---|
| Itens das 1.177 compras | 1.184 (1 por compra, raras páginas extras) | 80 s |
| Resultado de 400 itens | 400 (1 por item) | 18 s |
| Resultado de todos os itens com resultado (estimado) | ~15.400 | ~12 min |

Nenhum HTTP 429 nesses testes, com o `ClienteHTTP` do Holofote (retentativa e cache em
disco). O custo seria aceitável **se** desse para filtrar antes os itens comparáveis (listar
os itens é barato; o caro é o resultado item a item). O que não fecha é a comparabilidade.

## Veredito

**Não é viável** fazer agora uma regra `preco_acima_entre_orgaos` confiável só com o PNCP:

1. sem código de catálogo compartilhado, não há chave para dizer "mesmo item";
2. casar por texto gera poucas comparações (menos de 2% dos itens) e, entre elas, muitos
   produtos diferentes: os alertas mais fortes seriam justamente os erros (tambor contra
   litro, sonda simples contra sonda especial);
3. a unidade de medida raramente diz a embalagem, então mesmo descrições idênticas podem
   ter preços por unidades diferentes.

Uma regra assim acusaria prefeituras de pagar caro por coisas que não compraram. Pelo
princípio do projeto ("poucos alertas bem explicados a muitos alertas ruidosos"), melhor não
lançar.

## Recomendações

1. **Não implementar a regra genérica por enquanto.** Revisitar se o PNCP passar a expor o
   código CATMAT/CATSER (o campo `catalogoCodigoItem` existe, mas vem vazio).
2. **Comparar com uma referência externa, por nicho, em vez de entre cidades:**
   - remédios: tabela CMED da Anvisa (preço máximo de venda ao governo, PMVG) ou o Banco de
     Preços em Saúde. Funciona com uma só prefeitura, mas só onde a descrição traz princípio
     ativo e dose (Monte Carmelo sim; Uberlândia não);
   - combustíveis: levantamento semanal de preços da ANP por município, comparando o litro
     homologado com o preço de bomba da cidade na mesma época.
3. **Testar os dados abertos do Compras.gov.br** (`dadosabertos.compras.gov.br`), que trazem o
   código CATMAT dos itens de quem compra por lá (Uberlândia, órgãos federais). Não foi
   possível testar daqui: o domínio não estava liberado na rede usada nesta investigação.
   Mesmo funcionando, só cobriria quem usa o Compras.gov.br; prefeituras que usam outras
   plataformas continuariam de fora.
4. O conector de itens e resultados (`fontes/pncp_itens.py`) ficou no código, com testes,
   para servir a essas regras de nicho: ele já cuida da base de URL diferente, da página
   padrão de 10 itens e do CNPJ da compra que difere do CNPJ do contrato.

---

# Seguimento: remédios contra a tabela da CMED

Dezembro de 2026. Seguindo a recomendação 2 acima: em vez de comparar cidades entre si,
comparar o preço homologado de cada remédio com o **preço máximo** fixado pela CMED
(Câmara de Regulação do Mercado de Medicamentos, Anvisa). Funciona com uma prefeitura só e
não depende de estatística: acima do teto é irregular.

**Resposta curta: dá, para comprimidos e cápsulas descritos com princípio ativo e dose.**
Virou a regra `remedio_acima_do_teto_cmed` (ver [regras-do-radar.md](regras-do-radar.md)).

## O que a CMED publica

| Item | Detalhe |
|---|---|
| Página | `https://www.gov.br/anvisa/pt-br/assuntos/medicamentos/cmed/precos` (links "PMC - xls" e "PMVG - xls"); listas antigas em `.../precos/anos-anteriores` |
| Arquivo | `.../precos/arquivos/lista_pmvg_AAAAMMDD_HHMMSSmmm.xlsx/@@download/file` (o nome muda a cada edição: é preciso ler a página) |
| Formato | XLSX de ~13 a 14 MB (~70 MB de XML), ~25 a 27 mil apresentações, 73 colunas. Até agosto de 2025 era `.xls` antigo (binário); de setembro de 2025 em diante, `.xlsx`. PDF só em parte dos meses |
| Layout | Muda entre edições: em dezembro de 2026, uma planilha de capa com as notas e outra com a tabela (textos compartilhados); em janeiro e junho de 2026, uma planilha só, com ~50 linhas de notas antes do cabeçalho e textos embutidos. O cabeçalho é o mesmo |
| Frequência | Mensal (às vezes duas no mês); reajuste anual em abril |
| Campos | substância (associações separadas por `;`), CNPJ e nome do laboratório, código GGREM, registro, EAN 1 a 3, produto (marca), **apresentação** (concentração, forma e embalagem: "50 MG COM REV CT BL AL AL X 30"), classe terapêutica, tipo (novo, genérico, similar...), regime de preço, **PF** e **PMVG** sem impostos e por alíquota de ICMS (0%, 12%, 17% ... 23%, cada uma também na versão "ALC", área de livre comércio), restrição hospitalar, **CAP**, Confaz 87, ICMS 0%, análise recursal, comercialização no ano anterior, tarja |
| Preço | Por **embalagem**. O PMVG na lista é sempre PF × 0,8022 (CAP de 19,78%), mas só vale como teto para os produtos marcados com CAP; para os demais, o teto do governo é o PF |

Leitura: com a biblioteca padrão do Python (zipfile + XML em fluxo), ~4 s; convertido para
JSON, ~8 MB, que carrega em 0,1 s.

### Variação entre edições

| Comparação | Apresentações em comum | PF subiu | PF caiu | Marca CAP mudou |
|---|---|---|---|---|
| jan/2026 → dez/2026 | 24.105 | 23.334 | 121 (0,5%) | 3.352 |
| jun/2026 → dez/2026 | 25.066 | 411 | 112 (0,4%) | 3.605 |

Por isso a regra usa o **PF** (não o PMVG) e a lista mais recente: a marca CAP muda muito e a
lista atual não diz se valia na data da compra, enquanto o PF quase só sobe.

## Casamento com os itens do PNCP

Amostra: compras publicadas de janeiro a novembro de 2026 com "medicamento", "fármaco" etc.
no objeto, em dez municípios (Monte Carmelo, Patrocínio, Uberlândia, Uberaba, Araguari,
Patos de Minas e Ituiutaba, em MG; Juiz de Fora, MG; Ribeirão Preto, SP; Londrina, PR), de
qualquer órgão da cidade (prefeituras, fundos de saúde, consórcios, hospitais federais).

| Medida | Resultado |
|---|---|
| Compras / itens | 948 / 12.450 (12.265 materiais) |
| Itens de comprimido, cápsula ou drágea | ~4.800 |
| Casados com a CMED (princípio ativo + dose + forma oral sólida + preço por unidade) | **1.235** (26% dos orais sólidos; de 4% em Ribeirão Preto a 72% em Monte Carmelo) |
| Com preço homologado (vencedores) | 458 comparações |
| Acima do teto em mais de 10% | 7 comparações (6 itens) |
| Descartados por parecer preço de caixa (3x o teto ou mais) | 3 |

Por que a maioria não casa (é o esperado, e o certo):

- descrição só com o nome ("Nifedipino", "Clonazepam") ou dose sem unidade ("Pregabalina
  concentração: 35", "Hidralazina dosagem: 50"): comum em Uberlândia, Ribeirão Preto,
  Juiz de Fora e Uberaba;
- liberação prolongada, "XR", "LP" (fora de propósito: o preço varia muito);
- unidade "unitário" com embalagem na descrição e códigos de catálogo no texto (Londrina);
- marca sem o princípio ativo ("ATENTAH 25MG", "SELOZOK 50MG").

**Precisão do casamento:** numa amostra de 60 itens casados, sorteados e conferidos à mão,
60 tinham o mesmo princípio ativo, a mesma dose e forma oral sólida. Os erros encontrados nas
primeiras versões, e corrigidos, foram: princípio ativo com erro de grafia que fazia uma
associação casar com um dos componentes ("EMPAGLIFOZINA LINAGLIPTINA 25 5 MG" → número solto
agora derruba o casamento); o mesmo remédio listado com sal diferente
("SULFATO DE MORFINA PENTAIDRATADO") e a mesma associação listada como uma substância ou
duas ("SACUBITRIL VALSARTANA SÓDICA" e "VALSARTANA;SACUBITRIL"), que deixavam o teto baixo
demais.

**O risco que sobra é a unidade.** Há itens com unidade "COMPRIMIDO" e preço de caixa (até
R$ 172,88 por "comprimido" de losartana com hidroclorotiazida, cujo teto é R$ 3,75). Por isso
o teto por comprimido é o mais folgado possível (o maior entre todas as marcas, caixas e
formas orais sólidas da mesma substância e dose) e a regra não compara preços 3 vezes acima
do teto ou que caibam no preço de uma caixa.

## Validação com a regra no radar

`holofote radar <CNPJ> --de 2026-01-01 --ate 2026-11-30 --regras remedio_acima_do_teto_cmed`
numa prefeitura pequena de MG (2.000 contratos, 35 compras de remédio conferidas): 5 alertas,
todos conferidos à mão contra a planilha da CMED e o item no PNCP. Os itens vão como faixa,
sem dizer qual prefeitura comprou: indício não é prova.

| Acima do teto | Alertas |
|---|---|
| de 10% a 20% | 3 |
| de 50% a 120% | 2 |

Outra prefeitura pequena de MG (julho de 2025 a novembro de 2026; 2.000 contratos, 6 compras
de remédio conferidas): nenhum alerta.

Nos 5 alertas, a unidade de compra é "COMPRIMIDO", o preço não bate com o de nenhuma caixa e o
teto usado já é o da marca e caixa mais caras por comprimido. Fora do radar, a amostra achou
mais 3 comparações entre 15% e 28% acima do teto.

## Limitações

- Só comprimidos, cápsulas e drágeas. Injetáveis, soluções e cremes precisariam do volume
  da embalagem, que a unidade de compra do PNCP quase nunca traz.
- Itens descritos sem dose (boa parte de Uberlândia, Ribeirão Preto e Juiz de Fora) ficam
  de fora; a cobertura depende de como cada cidade escreve.
- Usa só a lista mais recente. Produto que saiu da lista, ou cujo preço caiu, pode ter tido
  teto maior na data da compra; a margem de 10% e o teto pelo maior preço reduzem, mas não
  zeram, esse risco. As listas antigas em `.xls` binário não são lidas.
- Produtos com CAP têm teto real (PMVG) ~20% menor que o PF usado: a regra perde esses casos
  de propósito.

---

# Seguimento: combustível contra a ANP

Dezembro de 2026. A outra recomendação acima: comparar o litro de combustível homologado com
o preço de bomba que a ANP pesquisa na mesma cidade e época. Funciona com uma prefeitura só e
não depende de achar o "mesmo item" em outra cidade.

**Resposta curta: dá, como rede de segurança contra sobrepreço grosseiro.** Virou a regra
`combustivel_acima_da_anp` (ver [regras-do-radar.md](regras-do-radar.md)). Na prática ela
quase nunca dispara: os preços homologados ficam perto da média da bomba.

## O que a ANP publica

O Levantamento de Preços de Combustíveis (LPC) pesquisa os postos toda semana e publica, sem
chave, em duas páginas do gov.br:

| Página | Arquivos | Granularidade |
|---|---|---|
| [Últimas semanas pesquisadas](https://www.gov.br/anp/pt-br/assuntos/precos-e-defesa-da-concorrencia/precos/levantamento-de-precos-de-combustiveis-ultimas-semanas-pesquisadas) | `arquivos-lpc/<ano>/resumo_semanal_lpc_<datas>.xlsx` (abas capitais, municípios, estados, regiões, Brasil) e `revendas_lpc_<datas>.xlsx` (posto a posto) | semanal, desde 2022 |
| [Série histórica](https://www.gov.br/anp/pt-br/assuntos/precos-e-defesa-da-concorrencia/precos/precos-revenda-e-de-distribuicao-combustiveis/serie-historica-do-levantamento-de-precos) | `shlp/mensal/mensal-municipios-<faixa>.xlsx`, `shlp/mensal/mensal-estados-desde-jan2013.xlsx` (e semanais por faixa de anos) | mensal, desde 2013 |
| [Dados abertos](https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/serie-historica-de-precos-de-combustiveis) | CSV semestrais posto a posto | por coleta |

- **Campos:** mês (número de série do Excel), produto, região, estado, município, número de
  postos pesquisados, unidade, preço de revenda médio, desvio padrão, mínimo, máximo e
  coeficiente de variação. "Óleo diesel" é o diesel B S500; S10 vem à parte. GLP (R$/13 kg) e
  GNV (R$/m³) também.
- **Cobertura:** cerca de **400 a 460 municípios** (capitais e cidades médias), dos 5.570.
  Em 2026, 417 municípios; de 2022 a 2025, 459 distintos (nem todos todo mês). Na semana de
  06 a 12/12/2026, 392. Cidade pequena quase nunca entra: aí a referência é o estado.
- **Atualização:** o resumo semanal sai na semana seguinte; o mensal, no começo do mês
  seguinte (em 15/12/2026, o último mês era novembro).
- **Nomes de arquivo instáveis:** a própria página mistura `resumo_semanal_lpc_2026-12-06_...`,
  `resumo_semanal_lpc_2026_11_29-...`, `Resumo_SEMANAL_LPC_2024.12.22_...`. Por isso o
  conector lê os links da página da série histórica, em vez de montar a URL.
- **Tamanho:** o mensal de municípios desde jan/2026 tem 2,6 MB (28 mil linhas); o de 2022 a
  2025, 11 MB (118 mil linhas); o de estados, 2,9 MB. Ler os três com a biblioteca padrão leva
  ~25 s na primeira vez; depois o resultado fica em cache (JSON) e carrega em ~1,5 s.

Escolhemos o **mensal** e não o semanal: a data que importa (o resultado da licitação) é uma
só, o preço contratado vale por meses, e o mensal cobre mais cidades (quem é pesquisado em
semanas alternadas aparece no mês).

## Os itens no PNCP

Mesmo conector de itens e resultados de antes (`fontes/pncp_itens.py`). O caminho é: contratos
cujo objeto fala de combustível → itens da compra de origem → só os itens de combustível em
litro → preço homologado de cada um.

O que aparece nas descrições: "GASOLINA COMUM", "Gasolina", "DIESEL COMUM", "DIESEL S-10",
"S500Oleo diesel", "OLEO DIESL S10", "GASOLINA ADTIVADA", "Etanol Hidratado", "COMBUSTÍVEL EM
TRÂNSITO - Gasolina Comum"... A identificação por palavras-chave acerta quase tudo; os
cuidados que a amostra pediu:

- **Não é combustível:** álcool etílico 70% (em litro, nas compras de saúde), álcool em gel,
  ARLA 32, óleo 2 tempos e **"óleo para motor diesel"** (lubrificante vendido por litro, que
  apareceu como diesel cinco vezes acima da ANP), veículos e locação "a diesel/gasolina".
- **Produto incerto:** "diesel comum" (S500? S10?) e "gasolina" sem qualificação são
  comparados com o mais caro dos possíveis.
- **Unidade:** quase sempre litro ("L", "LT", "LITROS"). Ficam de fora "UN" e os itens de
  "fornecimento de combustíveis por desconto na tabela ANP" com preço total.
- **Cartão combustível / gerenciamento de frota:** muitas prefeituras grandes e médias
  compram assim (numa capital regional da amostra, nenhum litro foi comprado diretamente em dois anos). Nessas
  compras o litro é o da bomba no dia e o que se disputa é a taxa de administração: a regra
  ignora a compra inteira se algum item ou o objeto fala em cartão, taxa de administração,
  gerenciamento, rede credenciada ou intermediação.
- **Objeto do contrato:** "abastecimento" pega abastecimento de água e "álcool" pega álcool
  70%; o filtro usa só combustível, gasolina, diesel, etanol e álcool hidratado.

## Validação com dados reais

Duas amostras, sem nomes (indício não é prova):

1. **Radar por órgão** (contratos de jan/2025 a nov/2026, do jeito que a regra roda): 35
   órgãos municipais (prefeituras e câmaras) de MG, GO, BA, PI e MT, de capitais regionais a
   cidades de 2 mil habitantes. ~31.500 contratos; 54 compras com objeto de combustível;
   42 itens de combustível em litro (o resto era cartão combustível, máquinas, peças ou
   preço por "UN"); **27 preços homologados** com contrato do mesmo fornecedor, em 8 órgãos
   (12 com referência municipal, 15 com a do estado). Nenhum alerta: 25 abaixo do máximo da
   ANP e 2 entre 0% e 10% acima (o maior, 9,4%, de um diesel S10 comprado em pequena
   quantidade para as eleições). Uma capital regional não teve nenhum item: compra só por
   cartão combustível.
2. **Amostra larga de compras** (pregões publicados em mar-abr/2025 em GO, MG e BA e em
   jan-fev/2026 em 10 estados, sem passar pelos contratos): 169 compras com objeto de
   combustível, 313 itens de combustível em litro, **128 preços homologados** comparados em
   48 compras (PI, MA, PA, CE, TO, MG, GO). Só 2 tiveram referência municipal; o resto, a do
   estado.

| Preço homologado ÷ máximo da ANP | Comparações |
|---|---|
| abaixo do máximo | 123 |
| de 0% a 10% acima | 5 (o maior: 7,3%) |
| mais de 10% acima | 0 |

Em relação à **média** da bomba, a mediana ficou em −0,7% e o percentil 90 em +10,6%: comparar
com a média, mesmo com margem, alertaria em compras normais de cidade pequena (o posto local
costuma ser mais caro que a média do estado). Comparar com o **máximo** não gerou nenhum alerta
nessas amostras: não há falso positivo que se veja, mas também nenhum caso real para mostrar.
A regra fica como rede de segurança para o sobrepreço grosseiro; o caso fictício do
`holofote demo` mostra como o alerta aparece.

## Limitações

- Só olha compras ligadas a um contrato do período: atas de registro de preço sem contrato
  publicado (comum em combustível, com empenhos fora do PNCP) ficam de fora.
- Cidade não pesquisada usa o máximo do **estado**, que inclui postos remotos: uma régua
  alta, que deixa passar sobrepreços menores.
- Nomes de municípios que a ANP grafa diferente do IBGE (ex.: "MOJI MIRIM") caem na referência
  do estado.
- Não roda na análise regional (`holofote rede`), para não multiplicar as consultas ao PNCP.
