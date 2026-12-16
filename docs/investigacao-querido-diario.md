# Investigação: contratos no diário oficial que não estão no PNCP

Dezembro de 2026. Pergunta: dá para usar os diários oficiais municipais, pelo
[Querido Diário](https://queridodiario.ok.org.br), para achar contratos que a prefeitura
publicou no diário e não no PNCP, como manda a Lei 14.133/2021 (art. 94)?

Resposta curta: **em parte**. Funciona bem nas cidades cujo extrato de contrato traz o CNPJ do
contratado e o valor, e quase não funciona nas que não trazem. Daí a regra
`contrato_fora_do_pncp`, conservadora, descrita em [regras-do-radar.md](regras-do-radar.md).

## A API do Querido Diário

- Endereço: `https://api.queridodiario.org.br` (versão 0.19.0; o antigo
  `queridodiario.ok.org.br/api` redireciona para lá). Documentação em `/docs`, esquema em
  `/openapi.json`. Sem chave e sem limite de requisições documentado.
- `GET /gazettes`: diários por `territory_ids` (código IBGE, vários de uma vez),
  `published_since`/`published_until`, `querystring` (busca textual com `|`, `+`, aspas),
  `excerpt_size`, `number_of_excerpts`, `size`, `offset` e `sort_by`. Cada diário traz a data,
  a edição, se é extra, o link do PDF (`url`), o link do **texto completo** (`txt_url`) e, com
  `querystring`, trechos em volta das palavras achadas.
- `GET /gazettes/by_theme/{tema}`: trechos já classificados por tema (há poucos temas, sem um
  de contratos).
- `GET /cities` e `GET /cities/{código}`: cobertura de cada cidade (`level` e
  `availability_date`). Também há `/company/info/{cnpj}`, `/aggregates/{uf}` e `/scraper/*`.
- **Os trechos não bastam**: são cortados e emendados, e o CNPJ ou o valor caem fora com
  frequência. O texto completo (`txt_url`, em `data.queridodiario.ok.org.br`) é rápido, tem em
  média ~120 KB por diário, e é o que o Holofote lê (guardado em cache).
- Instabilidade: em dezembro de 2026 a API respondia HTTP 520 em parte das chamadas, às vezes
  por horas. O conector tenta de novo com espera crescente e guarda tudo em cache.

## Cobertura

Das 5.570 cidades, `level` 0 (sem diários) em 4.615, 1 em 445 e 3 em 510: **~955 cidades
(17%)** têm algum diário. A cobertura é desigual no tempo:

| Cidade | Cobertura em 12/2026 |
|---|---|
| Uberlândia (MG) | desde 2005; 340 diários em 2025, só 8 em 2026 (último em 05/03/2026) |
| Belo Horizonte (MG) | 263 diários em 2023, 246 em 2024, nenhum em 2025, 7 em 2026 |
| Rio de Janeiro (RJ) | ~360 por ano de 2023 a 2025; 257 em 2026, só 11 em outubro |
| Curitiba (PR) | 520 a 700 por ano, em dia |
| São Paulo (SP) | nível 1, só 20 diários (jan. a mar. de 2025) |
| Nova Roma (GO) | sem cobertura |

Ou seja: mesmo em capitais cobertas há buracos de meses, e o atraso de algumas cidades impede
usar a regra para vigiar a semana corrente. Ela serve para olhar períodos passados.

## Os extratos de contrato

Lemos o texto completo dos diários que mencionam "extrato" e recortamos cada extrato de
contrato (cabeçalhos "extrato do contrato", "extrato de contrato", "termo de contrato",
"instrumento contratual", "resumo do contrato"), descartando aditivos, apostilamentos,
convênios, termos de colaboração, contratação temporária de pessoal e atas. De cada extrato
saem o CNPJ do contratado (o primeiro CNPJ válido depois de "contratado(a)" ou de "partes",
tolerando os erros de OCR mais comuns: ponto no lugar da barra, ponto faltando, zero à
esquerda), o valor (preferindo valor total ou global ao mensal), o número e a data de
assinatura.

Os formatos variam muito: campo a campo em linhas ("CONTRATADA: ... CNPJ: ..."), tudo num
parágrafo ("Partes: Município de ... e a empresa ..., CNPJ ..."), vários contratos num extrato
só (um por fornecedor, com o valor de cada um), valor por extenso, data por extenso.

**Taxa de extração** (extrato completo = CNPJ válido do contratado + valor), numa amostra de
diários de 2024 a 2026:

| Cidade | Diários | Extratos de contrato | Completos |
|---|---|---|---|
| Uberlândia (MG), jan.–mar. 2025 | 87 | 72 | 68 (94%) |
| Alagoinhas (BA), mar. 2025 | – | 12 | 10 (83%) |
| Maringá (PR), mar. 2025 | – | 10 | 9 |
| Belo Horizonte (MG), nov. 2024 | 19 | 84 | 34 (40%) |
| Curitiba (PR), set.–out. 2026 | – | 49 | 9 (18%) |
| Uberaba (MG), mar. 2025 | – | 17 | 3 |
| Contagem (MG), mar. 2025 | – | 13 | 1 |
| Campo Mourão (PR), mar. 2025 | – | 26 | 1 |
| Rio de Janeiro (RJ), mar. 2025 e out. 2026 | – | 97 | 2 (2%) |
| Itajubá (MG) e Botucatu (SP), mar. 2025 | – | 0 | – |

Onde falta, o motivo quase sempre é o mesmo: **o extrato não traz o CNPJ do contratado**, só o
nome. Sem CNPJ não há como procurar no PNCP com segurança.

## O cruzamento com o PNCP

A API de consulta do PNCP não filtra por fornecedor. A busca do portal
(`pncp.gov.br/api/search/?q=<CNPJ>&tipos_documento=contrato&municipios=<IBGE>`) filtra, e
devolve numa chamada os contratos e empenhos do fornecedor com **qualquer órgão da cidade**
(prefeitura, fundos, autarquias, câmara). Ela não é a API documentada e, em dezembro de 2026,
derrubava a maior parte das conexões; com retentativa insistente, todas as buscas da amostra
responderam.

Cada extrato completo foi classificado como:

- **achado**: o fornecedor (mesmo CNPJ raiz) tem no PNCP, na cidade, contrato ou empenho com o
  mesmo valor (até 1% de diferença), em qualquer data;
- **dúvida**: não há o mesmo valor, mas há contrato do fornecedor a até 120 dias, ou a busca
  veio cortada (fornecedor com mais de 300 contratos na cidade);
- **ausente**: nem uma coisa nem outra.

Resultado nos 137 extratos completos da amostra, depois das exclusões descritas abaixo:

| | Extratos | % |
|---|---|---|
| Achado no PNCP | 104 | 76% |
| Dúvida | 18 | 13% |
| Ausente | 15 | 11% |

Os 15 ausentes estão espalhados por seis das nove cidades, de 1 a 6 por cidade; nas cidades
onde quase todo extrato traz o CNPJ, a grande maioria dos contratos está no PNCP.

### Conferência manual

Antes das exclusões, a mesma amostra (175 extratos completos) dava 44 ausentes. Conferimos um
a um no PNCP. A maior parte **não era falha da prefeitura**:

- **estatais municipais** (S/A, companhias): seguem a Lei 13.303, não a 14.133, e não são
  obrigadas ao PNCP da mesma forma — a maior fatia dos falsos ausentes;
- **entidades de direito privado** (associações filantrópicas) que publicam extratos no diário
  da cidade;
- **consórcios**: contrato com consórcio de empresas que está no PNCP sob outro CNPJ (ou nem
  isso), e consórcio público de saúde que publica no diário da cidade-sede;
- **alterações contratuais e reajustes** publicados com o título "extrato de contrato", e
  extratos de contratos de anos anteriores.

Esses casos agora são descartados. Entre os 15 ausentes que sobraram, a conferência manual
achou:

- contratos de autarquias e institutos municipais (saúde, previdência, turismo) e da
  administração direta, de R$ 1,5 mil a R$ 21 milhões, sem nada do fornecedor na cidade ou só
  contratos de outros anos: **ausências plausíveis**;
- uma contratação por adesão a ata de registro de preço: pode estar no PNCP só como ata;
- um consórcio intermunicipal sem a palavra "consórcio" no nome: **falso positivo** que a
  regra não pega (registrado como limite).

Também confirmamos, entre os "dúvida", ao menos um contrato de autarquia ausente do PNCP (o
fornecedor tinha outro contrato perto da data, com outro valor): a regra prefere perder esse
caso a acusar sem base.

## Veredito

**Viável em parte.** A regra foi implementada (`contrato_fora_do_pncp`), com as salvaguardas:

- só extratos completos, de contrato novo, da Lei 14.133, com prazo de divulgação vencido;
- fora as cidades com até 20 mil habitantes até 01/04/2027 (art. 176 permite publicar só no
  diário até lá);
- fora estatais, entidades privadas, consórcios e alterações;
- qualquer sinal de que o contrato pode estar no PNCP (mesmo valor em qualquer data, ou outro
  contrato do fornecedor perto da data) cancela o alerta;
- o alerta não pesa no ranking do fornecedor, traz o link do diário e o extrato e pede
  conferência.

Ela é útil nas cidades cobertas pelo Querido Diário que põem o CNPJ no extrato, e para
períodos passados. Não serve para as cidades que omitem o CNPJ (algumas capitais), nem para
as ~83% de cidades sem cobertura, nem para vigiar a semana corrente onde o Querido Diário
atrasa.

## Limites

- Cobertura do Querido Diário (~17% das cidades) e atrasos de meses.
- Extratos sem CNPJ do contratado não são conferidos.
- A busca do portal do PNCP não é documentada e pode mudar; a regra confere CNPJ e município
  de cada resultado em vez de confiar no filtro.
- CNPJ lido errado do OCR com dígito verificador válido por acaso, contrato no PNCP com CNPJ de
  outra raiz e contrato publicado só como ata podem gerar falso positivo.
- Leitura limitada a 100 diários e 100 fornecedores por análise, para manter o volume baixo.
