# Levantamento: pagamentos das prefeituras em dados abertos (issue #74)

Primeiro passo da issue: quais tribunais de contas estaduais publicam os pagamentos das
prefeituras como dado aberto, com o credor e o empenho. Depois do acesso testado, o piloto é o TCE-SP (abaixo).

| Tribunal | O que publica | Formato | Observação |
|---|---|---|---|
| TCE-RS | Despesa orçamentária por empenhos: empenho, liquidação e pagamento dos órgãos municipais, inclusive de anos anteriores | zip/7z anual, CSV, UTF-8 | Também tem o LicitaCon, com licitantes, útil para o rodízio (#73) |
| TCE-SP | Despesas municipais enviadas ao Audesp, por ano, de 2008 a 2025 | CSV anual (~2 GB) | Arquivo grande: precisa ler por partes, como a fonte do TSE |
| TCE-PB | Tabelas do Sagres, inclusive empenhos municipais com valor empenhado e pago | `.txt.gz` | ~31 milhões de linhas no arquivo de empenhos |
| TCE-PE | API de dados abertos com pagamentos de empenhos municipais | API | Sem download em lote encontrado |

## O que dá para acessar (testado em janeiro de 2027)

| Tribunal | Acesso daqui (servidor fora do Brasil, como o GitHub Actions) |
|---|---|
| TCE-RS | **Bloqueado**: a conexão é cortada |
| TCE-PE | **Bloqueado**: a API só aceita IPs do Brasil |
| TCE-PB | Responde |
| TCE-SP | **Responde**, com download direto e leitura por partes (HTTP Range) |

Bloqueio por IP é um problema sério para o Holofote: os vigias e a vitrine rodam no GitHub
Actions, fora do Brasil. **O piloto passa a ser o TCE-SP.**

## TCE-SP: o que o arquivo traz

Um zip por ano (`despesas-AAAA.zip`, 2,1 GB em 2025) com um CSV de 15,6 GB e 28 milhões de
linhas, com todas as prefeituras do estado menos a capital (fiscalizada pelo TCM-SP). As
linhas vêm agrupadas por município, então dá para parar de ler quando a cidade acaba. Ler o ano
inteiro levou 5 minutos daqui.

Colunas úteis: município e código IBGE, órgão (pelo nome, sem CNPJ), fase (`Empenhado`,
`Valor Liquidado`, `Valor Pago`, `Anulação`, `Reforço`), número do empenho, CPF ou CNPJ do
credor, data, valor, elemento de despesa, função de governo e **modalidade da contratação**.

## Primeiro cruzamento (uma cidade grande do interior, 2025, só números agregados)

| | |
|---|---|
| Linhas da cidade no ano | 225 mil, 7 órgãos |
| Credores PJ pagos pela prefeitura | 2.729, R$ 7,7 bilhões |
| Valor pago a credores com algum contrato da prefeitura no PNCP (2023–2025) | 14% |

O PNCP cobre pouco do que a prefeitura paga: folha, repasses, contratos antigos da Lei 8.666 e
convênios ficam fora. Por isso "pagou sem contrato no PNCP", de forma geral, não serve de regra.

O recorte que funciona é a **contratação direta recente**. Desde 2024 toda dispensa e
inexigibilidade segue a Lei 14.133 e tem de estar no PNCP (arts. 72, parágrafo único, e 94):

| Empenhado em 2025 por dispensa ou inexigibilidade, por credor | Credores | Sem nada no PNCP da prefeitura |
|---|---|---|
| ≥ R$ 100 mil | 149 | 77 (R$ 161 milhões) |
| ≥ R$ 1 milhão | 31 | 14 (R$ 147 milhões) |

Procurando esses 14 em **todos os órgãos da cidade** no PNCP (fundos e autarquias publicam com
CNPJ próprio), 3 apareceram e 1 não pôde ser conferido: **10 credores seguem sem nenhum
registro**. Pelo tipo de despesa, há casos fortes (limpeza de escolas, obras e serviços urbanos
por dispensa, de R$ 2 a R$ 50 milhões) e falsos positivos esperados (serviços bancários e
despesas de exercícios anteriores).

## Próximo passo

Regra **`contratacao_direta_sem_pncp`**, só para prefeituras de SP no começo:

- conector `fontes/tcesp.py`, lendo só o trecho da cidade (por partes, com cache);
- empenhos de dispensa e inexigibilidade do ano, somados por credor, acima de um piso;
- sem registro do credor no PNCP em nenhum órgão da cidade (busca que a regra do diário oficial
  já usa);
- fora: serviços bancários, despesas de exercícios anteriores, credores pessoa física e órgãos
  sem contratação própria;
- cuidado a medir: empenho de 2025 feito sob contrato antigo da Lei 8.666 ainda em vigor.

Fontes: [dados.tce.rs.gov.br](https://dados.tce.rs.gov.br/group/despesa),
[transparencia.tce.sp.gov.br](https://transparencia.tce.sp.gov.br/conjunto-de-dados),
[dados.tce.pb.gov.br](https://dados.tce.pb.gov.br/),
[sistemas.tce.pe.gov.br](https://sistemas.tce.pe.gov.br/DadosAbertos/Exemplo!listar).
