# Levantamento: pagamentos das prefeituras em dados abertos (issue #74)

Primeiro passo da issue: quais tribunais de contas estaduais publicam os pagamentos das
prefeituras como dado aberto, com o credor e o empenho. **Ainda não conferido coluna por
coluna**: é o ponto de partida para escolher o estado piloto.

| Tribunal | O que publica | Formato | Observação |
|---|---|---|---|
| TCE-RS | Despesa orçamentária por empenhos: empenho, liquidação e pagamento dos órgãos municipais, inclusive de anos anteriores | zip/7z anual, CSV, UTF-8 | Também tem o LicitaCon, com licitantes, útil para o rodízio (#73) |
| TCE-SP | Despesas municipais enviadas ao Audesp, por ano, de 2008 a 2025 | CSV anual (~2 GB) | Arquivo grande: precisa ler por partes, como a fonte do TSE |
| TCE-PB | Tabelas do Sagres, inclusive empenhos municipais com valor empenhado e pago | `.txt.gz` | ~31 milhões de linhas no arquivo de empenhos |
| TCE-PE | API de dados abertos com pagamentos de empenhos municipais | API | Sem download em lote encontrado |

**Candidato a piloto: TCE-RS**, por ter empenho, liquidação e pagamento no mesmo conjunto, em
CSV e por ano, e por ter os licitantes no LicitaCon.

Primeiras regras possíveis, como a issue descreve: pagamento bem acima do valor do contrato sem
aditivo publicado, e pagamento antes da assinatura do contrato.

Fontes: [dados.tce.rs.gov.br](https://dados.tce.rs.gov.br/group/despesa),
[transparencia.tce.sp.gov.br](https://transparencia.tce.sp.gov.br/conjunto-de-dados),
[dados.tce.pb.gov.br](https://dados.tce.pb.gov.br/),
[sistemas.tce.pe.gov.br](https://sistemas.tce.pe.gov.br/DadosAbertos/Exemplo!listar).
