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

Severidade **alta** quando o grupo atua em 3 ou mais órgãos, ou quando duas empresas do
grupo fornecem para o **mesmo** órgão em pelo menos dois órgãos. É o padrão de
concorrência simulada que se repete de prefeitura em prefeitura.

**Falsos positivos conhecidos:** grupos econômicos legítimos com atuação regional. Atuar
em vários municípios é legal; o que pesa é aparecerem como concorrentes.

## `socios_em_comum` (alta)
Fornecedores diferentes do mesmo órgão com pelo menos um sócio em comum (nome + trecho
visível do CPF, para reduzir homônimos). Pode indicar concorrência simulada.

**Ignora:** matriz e filial (mesmo CNPJ raiz).
**Falsos positivos conhecidos:** grupos econômicos legítimos, sobretudo grandes empresas
e seguradoras.

## `contato_em_comum` (alta com endereço, ou com 2+ tipos de contato em comum; média caso contrário)
Mesmo endereço (CEP + logradouro + número), telefone ou e-mail na Receita.

**Ignora:** endereços "S/N"; telefones de preenchimento como `(00) 0000-0000`;
contatos compartilhados por mais de 4 fornecedores, que quase sempre são escritórios de
contabilidade; telefone ou e-mail entre empresas de ramos (CNAE) diferentes; matriz e filial.
**Falsos positivos conhecidos:** empresas no mesmo prédio comercial ou galpão.

## `fracionamento` (alta / média / baixa)
Duas ou mais **dispensas** separadas com o mesmo fornecedor, mesma categoria e mesmo
ano, cada uma abaixo do limite do art. 75 da Lei 14.133/2021, mas que somadas passam
do limite.

Como o endpoint de contratos não traz a modalidade, o Holofote consulta a compra de
origem **só dos casos suspeitos**:
- pregão, concorrência etc. → descartado (ex.: empenhos de registro de preços);
- dispensa confirmada → média, ou alta com 3+ dispensas somando mais de 2× o limite;
- modalidade não verificada → baixa.

**Limites:** os valores de cada ano ficam em `radar/limites.py`. A categoria do PNCP
("Compras", "Serviços") é ampla, então confira se os objetos são de fato da mesma natureza.

## `mei_acima_do_limite` (média, ou alta acima de 2× o limite)
MEI com contratos de um único órgão, num único ano, acima do faturamento máximo do MEI
(LC 123/2006, art. 18-A). Pode indicar enquadramento errado ou CNPJ "emprestado".

**Atenção:** valor contratado não é igual a valor pago. Confira os pagamentos.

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
[investigacao-precos.md](investigacao-precos.md#combustível-contra-a-anp).

## `situacao_irregular` (alta)
Contrato assinado **depois** de o CNPJ ficar baixado, inapto, suspenso ou nulo.

**Ignora:** empresas que fecharam depois do contrato (o que é normal, principalmente
para MEI).

## `empresa_recente` (alta < 60 dias; média < 180 dias; baixa para MEI)
Empresa aberta pouco antes de assinar o contrato.

**Falsos positivos conhecidos:** MEI aberto para um serviço pontual (artistas, oficineiros),
por isso a severidade é baixa nesse caso.

## `capital_incompativel` (média ≥ 20×; alta ≥ 100×)
Soma dos contratos muito maior que o capital social declarado.

**Ignora:** MEI e valores abaixo de R$ 50 mil.
**Falsos positivos conhecidos:** prestadoras de serviço com capital social baixo e
faturamento legítimo alto.

## `socio_recente` (baixa)
Sócio de fato (não diretor ou conselheiro) que entrou numa empresa com mais de 1 ano de
existência menos de 90 dias antes do contrato. Sozinho é fraco, mas pesa no ranking.

## `valor_atipico` (média; alta acima de 2× o limiar)
Z-score robusto (mediana e MAD sobre log do valor) dentro da mesma categoria. Exige pelo
menos 8 contratos na categoria.

**Falsos positivos conhecidos:** categorias amplas misturam itens baratos e caros. Uma
evolução natural é comparar por objeto semelhante (ver roadmap).
Comparar o preço unitário do mesmo item entre órgãos foi investigado e, por ora, não é
viável com os dados do PNCP: veja [investigacao-precos.md](investigacao-precos.md).

## `concentracao_fornecedor` (média)
Um fornecedor com 50% ou mais do valor contratado no período (com pelo menos 10 contratos).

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
2. Escreva a função em `radar/regras.py` com `@regra("nome")`.
3. Escreva testes: **um caso que dispara e um caso parecido que não deve disparar**.
4. Documente aqui.
