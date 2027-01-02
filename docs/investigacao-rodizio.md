# Investigação: rodízio de vencedores no PNCP (issue #73)

**Resultado: não dá para detectar rodízio com o que o PNCP publica hoje.** A regra não foi
implementada. Este documento registra o que foi medido, para quem quiser retomar.

## O que é rodízio

O mesmo grupo de empresas disputa várias compras de um órgão e elas se revezam como vencedoras:
cada uma ganha a sua vez, e as outras entram só para perder. Para ver isso é preciso saber
**quem participou e perdeu**, não só quem ganhou.

## O que o PNCP traz

Cada item de uma compra tem `/itens/{n}/resultados`, com o fornecedor homologado, o valor e,
em registro de preços, a ordem de classificação (`ordemClassificacaoSrp`). Não há lista de
participantes nem de propostas perdedoras.

## O que foi medido (dados agregados, sem nome de órgão ou empresa)

Duas amostras de prefeituras de cidades médias e grandes, pregões e concorrências eletrônicas:

| | 6 cidades, 6 meses de 2026 | 2 cidades, 2023 a 2026 |
|---|---|---|
| Compras | 595 | 1.583 |
| Itens com resultado | 2.599 | 5.714 |
| Itens com **um só** resultado (só o vencedor) | 99,2% | 98,2% |
| Itens com NCM | 16% | 22% |
| Itens com código de catálogo | 3% | 7% |
| Compras sem nenhum item com resultado publicado | 210 | 812 |
| "Mercados" (mesmo órgão, mesmo tipo de item) com 4+ compras | 11 | 37 |
| Mercados com padrão de revezamento | 0 | 0 |

"Padrão de revezamento" foi testado de forma generosa: de 2 a 4 empresas com 80% ou mais das
vitórias, nenhuma com mais de 60%, e o vencedor trocando a cada compra.

## Por que não funciona

1. **Sem perdedores.** Em 98% dos itens só aparece quem ganhou. Sem saber quem disputou, não há
   como distinguir rodízio de mercado competitivo com poucos fornecedores.
2. **Itens mal classificados.** Quase 80% dos itens não têm NCM nem código de catálogo, e a
   descrição é texto livre. Agrupar "o mesmo tipo de compra" fica impreciso.
3. **Poucas compras repetidas.** Mesmo em 4 anos, quase nenhum órgão compra a mesma coisa 4
   vezes ou mais por pregão, então não há série para ver alternância.

## O que já cobre parte do problema

- `socios_em_comum` e `contato_em_comum`: "concorrentes" que são dos mesmos donos ou dividem
  endereço, telefone ou e-mail.
- `rede_entre_orgaos`: o mesmo grupo de empresas ligadas em vários órgãos.

## Como retomar

A fonte que resolveria é a **ata de julgamento** ou o **relatório de propostas** de cada
pregão, com todos os participantes. O Compras.gov.br (compras federais) publica propostas por
item; para prefeituras, alguns tribunais de contas estaduais têm os licitantes (ex.: o
LicitaCon, do TCE-RS). Com os participantes, a regra fica simples: grupos que disputam juntos
repetidamente e se alternam na vitória.
