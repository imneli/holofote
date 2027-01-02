<!-- mcp-name: io.github.imneli/holofote -->
<p align="center">
  <img src="https://raw.githubusercontent.com/imneli/holofote/main/assets/logo.svg" alt="Holofote — luz sobre o dinheiro público" width="470">
</p>

<p align="center">
  <b>Radar open source de indícios em contratações públicas brasileiras.</b><br>
  Cruza contratos do PNCP com o cadastro da Receita Federal e aponta o que merece atenção, explicando o porquê.
</p>

<p align="center">
  <a href="https://github.com/imneli/holofote/blob/main/README.en.md">🇬🇧 English</a> ·
  <a href="https://github.com/imneli/holofote/blob/main/LICENSE"><img alt="Licença MIT" src="https://img.shields.io/badge/licen%C3%A7a-MIT-f5b301"></a>
  <img alt="Python 3.11+" src="https://img.shields.io/badge/python-3.11%2B-0b1d33">
  <img alt="MCP" src="https://img.shields.io/badge/MCP-servidor-0b1d33">
  <a href="https://glama.ai/mcp/servers/imneli/holofote"><img alt="Servidor MCP no Glama" src="https://glama.ai/mcp/servers/imneli/holofote/badges/score.svg"></a>
  <a href="https://github.com/imneli/holofote/blob/main/CONTRIBUTING.md"><img alt="Contribuições bem-vindas" src="https://img.shields.io/badge/contribui%C3%A7%C3%B5es-bem--vindas-f5b301"></a>
</p>

---

Todo dia, milhares de contratos públicos são publicados no [PNCP](https://pncp.gov.br). Os dados são abertos, mas ninguém consegue ler tudo. O **Holofote** lê por você e aponta padrões que costumam aparecer em irregularidades: empresas de fachada, sócios em comum entre "concorrentes", compras fatiadas para fugir da licitação e mais.

Ele **não acusa ninguém**. Ele acende a luz onde vale a pena olhar.

## O que ele faz de diferente

Já existem ótimos projetos que *buscam* dados públicos. O Holofote *interpreta* esses dados:

| | |
|---|---|
| 🧩 **Cruza fontes** | Contrato (PNCP) + cadastro da empresa e sócios (Receita) + modalidade da compra |
| 🗺️ **Visão regional** | Cruza várias prefeituras e acha o mesmo grupo de empresas "rodando" entre elas, com uma matriz de quanto cada empresa do grupo recebeu de cada órgão |
| 🕸️ **Rede de relações** | Grafo mostrando quem está ligado a quem por sócios, endereços, telefones e e-mails |
| 🏆 **Ranking de risco** | Um indício isolado vale pouco. Vários indícios de naturezas diferentes no mesmo fornecedor são um padrão |
| 🎯 **Poucos falsos positivos** | Trata MEI à parte, ignora matriz/filial, separa contador de laranja e só aponta fracionamento quando a compra foi mesmo uma dispensa |
| 🧾 **Explica cada alerta** | Toda regra diz o porquê, com as evidências e o link para o contrato original |
| 📊 **Diz o que não viu** | Se alguma consulta falhou, o relatório avisa, em vez de fingir que está tudo limpo |
| 🧠 **IA onde ela ajuda** | Regra opcional que lê o objeto do contrato e compara com o ramo declarado da empresa |
| 🤖 **Fala com IAs** | Servidor [MCP](https://modelcontextprotocol.io): Claude e outros agentes podem investigar contratos em linguagem natural |

## Veja funcionando

<p align="center">
  <img src="https://raw.githubusercontent.com/imneli/holofote/main/assets/demo.gif" alt="O Holofote rodando no terminal, o relatório HTML com onde olhar primeiro, ranking de risco, rede de relações e alertas, e o dossiê de um alerta com a linha do tempo e o pedido pela LAI" width="800">
</p>

*(Prefeitura, empresas e pessoas fictícias, geradas pelo `holofote demo`.)*

O relatório HTML é um arquivo único: abre em qualquer navegador, funciona no celular, tem modo escuro e versão para impressão. Ele traz:

- **a manchete** com o achado principal e os números do período;
- **onde olhar primeiro**: os fornecedores que somam mais indícios;
- **ranking de risco** com o motivo de cada pontuação;
- **quem está ligado a quem**: o grafo de sócios, endereços e contatos em comum;
- **todos os alertas**, com filtros por gravidade e por regra e o link de cada contrato no PNCP.

## Instalação

O jeito mais rápido é com o [uv](https://docs.astral.sh/uv/), sem instalar nada antes. Este comando gera um relatório de uma prefeitura fictícia, sem internet:

```bash
uvx holofote demo --html demo.html
```

Para analisar uma cidade de verdade, basta o nome (o Holofote acha a prefeitura sozinho):

```bash
uvx holofote radar --municipio "Uberlândia MG" --de 2024-01-01 --ate 2024-03-31 --html relatorio.html
```

Também dá para instalar com `pip install holofote` (Python 3.11+).

### A partir do código-fonte

Para contribuir ou usar a versão mais nova:

```bash
git clone https://github.com/imneli/holofote.git
```

```bash
cd holofote && uv sync
```

Para experimentar sem internet, com uma prefeitura fictícia:

```bash
uv run holofote demo --html demo.html
```

Para ver só os indícios de uma severidade ou mais graves, use `--severidade` (`alta`, `media` ou `baixa`; `media` inclui os graves) — vale para terminal, CSV, Markdown e HTML, e o JSON continua completo.

E a análise regional fictícia, com três prefeituras vizinhas:

```bash
uv run holofote demo --rede --html demo-rede.html
```

Para analisar a prefeitura de uma cidade:

```bash
uv run holofote radar --municipio "Uberlândia MG" --de 2024-01-01 --ate 2024-03-31 --html relatorio.html
```

Para ver todos os órgãos da cidade (prefeitura, câmara, fundos, autarquias, consórcios) e seus CNPJs:

```bash
uv run holofote orgaos "Uberlândia MG"
```

Qualquer um deles pode ser analisado pelo CNPJ:

```bash
uv run holofote radar <CNPJ_DO_ORGAO> --de 2024-01-01 --ate 2024-03-31 --html relatorio.html
```

Para cruzar cidades vizinhas atrás de grupos de empresas que atuam em todas elas:

```bash
uv run holofote rede --municipios "Uberlândia MG" "Araguari MG" "Monte Carmelo MG" --de 2024-01-01 --ate 2024-03-31 --html regiao.html
```

Com `--cidade-inteira`, entram todos os órgãos municipais de cada cidade, não só a prefeitura. Também dá para passar CNPJs direto: `holofote rede <CNPJ_1> <CNPJ_2> ...`.

Sem saber quais são as cidades vizinhas, use `--vizinhos`: entram as cidades da mesma **região geográfica imediata** do IBGE (a área de influência da cidade, onde se vai trabalhar, estudar, comprar e se tratar; em geral 5 a 15 cidades), das mais populosas para as menos:

```bash
uv run holofote rede --municipios "Uberlândia MG" --vizinhos --max-vizinhos 3 --de 2024-01-01 --ate 2024-03-31 --html regiao.html
```

Cada cidade a mais custa dezenas de consultas ao PNCP, então entram no máximo 5 vizinhas (mude com `--max-vizinhos N`; a análise aceita até 15 órgãos). Vizinhas sem prefeitura no PNCP no período são puladas e a próxima entra no lugar; o Holofote diz quais cidades entraram e quais ficaram de fora e por quê. Para uma região maior, use `--vizinhos intermediaria` (dezenas de cidades). Para só ver a região, sem consultar o PNCP:

```bash
uv run holofote vizinhos "Uberlândia MG"
```

Rodar de novo é rápido, porque as consultas ficam em cache em `~/.cache/holofote`.

## Vigie sua cidade toda semana

O **vigia** é um modelo de GitHub Action que roda o Holofote na sua cidade toda segunda-feira e **abre uma issue só quando aparece um indício novo**. É grátis e não precisa de servidor. Monte o seu em 5 minutos com o guia [docs/vigia.md](https://github.com/imneli/holofote/blob/main/docs/vigia.md).

Toda semana o vigia também atualiza uma **vitrine**: uma página pública só com números (contratos analisados, pontos para conferir por tipo, evolução semana a semana), sem nenhum nome de empresa ou pessoa, para compartilhar o trabalho sem expor ninguém. Ela também pode ser gerada à mão com `holofote vitrine`.

Por baixo, ele usa duas opções que você também pode usar à mão: `--novos-desde ANTERIOR.json`, que compara com uma análise salva com `--json` e destaca só o que é novo, e `--markdown ARQUIVO`, que gera um resumo pronto para colar numa issue.

```bash
uv run holofote radar --municipio "Uberlândia MG" --de 2024-01-08 --ate 2024-04-07 --novos-desde semana-passada.json --markdown novos.md
```

Para quem não usa o GitHub, o vigia também pode **avisar no Telegram**, num webhook do Discord ou do Slack, ou por e-mail, com um resumo curto dos indícios novos e o link do relatório. Tokens e URLs ficam em secrets do repositório, nunca no código ([passo a passo](https://github.com/imneli/holofote/blob/main/docs/vigia.md#receber-avisos-no-telegram)). À mão:

```bash
# HOLOFOTE_TELEGRAM_TOKEN e HOLOFOTE_TELEGRAM_CHAT definidas no ambiente; analise.json salva com --novos-desde ... --json
uv run holofote avisar analise.json --telegram --link https://github.com/voce/vigia/issues/7
```

## Exportar alertas para planilha

Os comandos `radar`, `rede` e `demo` aceitam `--csv ARQUIVO`. Para experimentar sem internet:

```bash
uv run holofote demo --csv alertas.csv
uv run holofote demo --rede --csv alertas-regionais.csv
```

O CSV usa UTF-8 com BOM e separador `;`, então abre com dois cliques no Excel em português.
Contém órgão, severidade, nome da regra, título, descrição (a explicação do alerta),
fornecedores e contratos; dentro de uma coluna, as listas são separadas por vírgula. Na
análise regional, inclui alertas de cada órgão e da rede (com `rede` na coluna do órgão).
Textos que começam com `=`, `+`, `-` ou `@` ganham um `'` na frente, para a planilha não os
interpretar como fórmula. Um relatório sem alertas gera só o cabeçalho.
O arquivo existente é substituído; as saídas de texto, JSON e HTML continuam disponíveis.
Alertas são indícios para análise humana, não provas de irregularidade.

## Aprofunde um alerta: o dossiê

O relatório mostra todos os alertas de uma vez. Para apurar **um** deles, o `holofote dossie`
junta numa pasta tudo o que a apuração precisa, com o caminho de volta para cada fonte oficial:

- a **linha do tempo** do caso: abertura da empresa, entrada de sócios, punições na CGU,
  assinatura de cada contrato e de cada aditivo, publicação no PNCP e fim da vigência. O fato
  que a regra aponta fica em destaque, com o intervalo até o contrato ("40 dias depois");
- a **ficha da empresa** na Receita (sócios, atividade, endereço) e as punições no CEIS e no CNEP;
- os **contratos completos**, com os **documentos publicados no PNCP** (o contrato assinado ou
  a nota de empenho, quando o órgão publicou) e os termos aditivos;
- os outros alertas da mesma empresa na análise e a posição dela no ranking;
- **quanto confiar na regra**: a precisão medida à mão ([precisão](docs/precisao.md));
- o que conferir e o **pedido pela LAI**, pronto para protocolar.

```bash
uvx holofote dossie analise.json                       # lista os alertas numerados
uvx holofote dossie analise.json --alerta 3            # cria a pasta dossie-alerta-3/
uvx holofote dossie analise.json --alerta 3 --zip      # ou um .zip, para mandar por e-mail
uvx holofote dossie --demo --alerta 1                  # experimente com a prefeitura fictícia
```

A pasta traz a página (`index.html`, que dá para imprimir ou salvar em PDF), o mesmo conteúdo
em Markdown, a linha do tempo e os contratos em CSV, o pedido em texto e tudo em JSON. O
dossiê consulta o PNCP, a Receita e a CGU na hora; com `--sem-consulta`, usa só a análise
salva. **Ele tem nomes reais**: é material de apuração, não para publicar como está.

## Achou um indício? Peça os documentos (LAI)

Indício não é prova: quem confirma ou derruba um alerta são os documentos do próprio órgão.
O `holofote lai` escreve o pedido de acesso à informação (Lei 12.527/2011) com exatamente os
documentos que conferem aquele alerta (o termo aditivo, a pesquisa de preços, as notas
fiscais...), pronto para protocolar no e-SIC da prefeitura. O texto é neutro: pede
documentos, não acusa ninguém, e não precisa dizer por que você quer a informação.

```bash
uvx holofote radar --municipio "Sua Cidade UF" --de 2026-01-01 --ate 2026-03-31 --json > analise.json
uvx holofote lai analise.json                                # lista os alertas numerados
uvx holofote lai analise.json --alerta 3 --saida pedido.txt  # escreve o pedido do alerta 3
```

Antes de pedir, veja como conferir sozinho: `holofote explicar analise.json --alerta 3` mostra o
que a regra verifica, de onde veio cada dado, os links oficiais (contrato no PNCP, CNPJ na
Receita, sanção na CGU, tabelas da CMED e da ANP, diário oficial), o que conferir e as
explicações alternativas mais comuns. No relatório HTML, o mesmo conteúdo fica no botão
"Como conferir" de cada alerta, e `relatorio.html#alerta-3` leva direto ao alerta 3.

Complete seu nome e contato no fim e protocole no Serviço de Informação ao Cidadão do órgão.
O órgão tem 20 dias para responder, prorrogáveis por mais 10. Não é orientação jurídica.

## Usando com IA (MCP)

Adicione o Holofote ao Claude Code:

```bash
claude mcp add holofote -- uvx --from holofote holofote-mcp
```

Ou, em qualquer cliente MCP (Claude Desktop, Cursor...):

```json
{
  "mcpServers": {
    "holofote": {
      "command": "uvx",
      "args": ["--from", "holofote", "holofote-mcp"]
    }
  }
}
```

Aí é só perguntar: *"Analise os contratos da prefeitura de Exemplo no último trimestre e me explique os indícios mais fortes."*

Para configurar o Holofote em diferentes clientes MCP, consulte o
[guia de configuração](docs/mcp.md).

| Ferramenta | O que faz |
|---|---|
| `analisar_orgao_publico` | Roda o radar completo e devolve alertas + ranking |
| `analisar_rede_de_orgaos` | Cruza 2 a 15 órgãos atrás de grupos de empresas ligadas |
| `analisar_cidade_e_vizinhas` | O mesmo, a partir do nome da cidade: a prefeitura dela e as das vizinhas |
| `explicar_alerta` | Explica um alerta: o que a regra verifica, fonte de cada dado, links oficiais, o que conferir |
| `montar_dossie` | Dossiê de um alerta: linha do tempo, ficha da empresa, contratos com os documentos publicados, precisão da regra e pedido pela LAI |
| `buscar_contratos` | Lista contratos do PNCP por período e órgão |
| `consultar_empresa` | Cadastro de um CNPJ: abertura, capital, situação, sócios |
| `consultar_sancoes` | Punições de um CNPJ/CPF no CEIS e no CNEP (CGU) |
| `listar_orgaos_do_municipio` | Nome da cidade → prefeitura e demais órgãos, com CNPJ |
| `listar_cidades_vizinhas` | Nome da cidade → cidades da mesma região do IBGE, com população |
| `buscar_municipio` | Nome do município → código IBGE |

## Regras do radar

| Regra | O que procura |
|---|---|
| `rede_entre_orgaos` | Grupo de empresas ligadas entre si fornecendo para vários órgãos (análise regional) |
| `socios_em_comum` | "Concorrentes" que são, na verdade, dos mesmos donos |
| `contato_em_comum` | Fornecedores com o mesmo endereço, telefone ou e-mail (ignorando contadores) |
| `fracionamento` | Dispensas da mesma unidade gestora fatiadas para ficar abaixo do limite legal (Lei 14.133, art. 75) |
| `mei_acima_do_limite` | MEI recebendo mais que o faturamento anual permitido |
| `empresa_punida` | Contrato com empresa que cumpria punição que impede contratar com o governo (CEIS/CNEP, da CGU), considerando o alcance da punição |
| `combustivel_acima_da_anp` | Litro de gasolina, etanol ou diesel homologado bem acima do posto mais caro que a ANP pesquisou na cidade (ou no estado) na mesma época |
| `aditivo_acima_do_limite` | Contrato que cresceu por termos aditivos além do limite legal de 25% (50% em reformas), sem contar prorrogações e reajustes (Lei 14.133, art. 125) |
| `remedio_acima_do_teto_cmed` | Remédio (comprimido ou cápsula) comprado acima do preço máximo da tabela da CMED (Anvisa) |
| `contrato_fora_do_pncp` | Contrato publicado no diário oficial da cidade (Querido Diário) que não aparece no PNCP em nenhum órgão da cidade (Lei 14.133, art. 94) |
| `contratacao_direta_sem_pncp` | Dispensa ou inexigibilidade empenhada pela prefeitura ou câmara (dados abertos do TCE-SP) para empresa sem nenhum registro no PNCP na cidade. Só São Paulo, menos a capital. Alerta do órgão, fora do ranking de empresas |
| `socio_doou_a_eleito` | Sócio de fornecedor que doou para a campanha de prefeito, vice ou vereador eleito na mesma cidade (dados abertos do TSE, cruzados pelo nome e pelos dígitos do CPF que a Receita mostra) |
| `publicacao_atrasada` | Contrato divulgado no PNCP depois do prazo do art. 94 (20 dias úteis na licitação, 10 na contratação direta). Alerta do órgão, fora do ranking de empresas |
| `situacao_irregular` | Contrato assinado com CNPJ já baixado ou inapto |
| `empresa_recente` | Empresa aberta pouco antes de ser contratada |
| `capital_incompativel` | Contratos muito maiores que o capital social |
| `socio_recente` | Troca de dono pouco antes do contrato |
| `valor_atipico` | Valor muito acima do padrão da categoria (z-score robusto) |
| `concentracao_fornecedor` | Um fornecedor concentrando a maior parte do gasto |
| `cnae_incompativel` *(opcional, IA)* | Empresa vendendo algo fora do próprio ramo, como uma oficina mecânica vendendo remédio |

A regra com IA fica desligada por padrão porque tem custo. Para usar, instale o extra e faça login na API da Anthropic (ou defina `ANTHROPIC_API_KEY`):

```bash
uv sync --extra ia
```

```bash
uv run holofote radar <CNPJ_DO_ORGAO> --de 2024-01-01 --ate 2024-03-31 --ia --html relatorio.html
```

Ela avalia até 150 fornecedores por análise (os de maior valor), agrupa vários numa chamada e guarda cada resposta em cache, então rodar de novo não paga de novo.

O raciocínio, os limites e os falsos positivos conhecidos de cada regra estão em [docs/regras-do-radar.md](https://github.com/imneli/holofote/blob/main/docs/regras-do-radar.md).

Quanto cada regra acerta: dos alertas conferidos à mão nos documentos oficiais, quantos se
confirmaram. O método, a tabela (só números agregados) e como contribuir com conferências
estão em [docs/precisao.md](https://github.com/imneli/holofote/blob/main/docs/precisao.md).
O mesmo cálculo roda na sua máquina:

```bash
uv run holofote precisao analise.json --para-conferir conferir.csv --por-regra 10
uv run holofote precisao analise.json --rotulos conferir.csv
```

## Uso responsável

- **Indício não é prova.** Toda regra tem explicações legítimas possíveis. Confira os documentos originais antes de qualquer conclusão. A [precisão medida de cada regra](https://github.com/imneli/holofote/blob/main/docs/precisao.md) diz o quanto o radar costuma ler certo, não se houve irregularidade.
- **Não publique acusações** com base apenas nos alertas. Para denúncias, use os canais oficiais: Ministério Público, Tribunal de Contas, CGU e ouvidorias.
- Os dados são públicos (PNCP e Receita Federal), mas envolvem pessoas reais. Trate-os com o cuidado que você gostaria que tivessem com os seus.

## Arquitetura

```
src/holofote/
├── fontes/        conectores: PNCP, BrasilAPI (Receita), IBGE, CEIS/CNEP (CGU), CMED, preços da ANP, Querido Diário → modelos comuns
├── radar/         regras (funções puras), limites legais, ranking, grafo e análise regional
│   └── coleta/    o que cada fonte acrescenta aos contratos (um módulo por fonte)
├── servidor.py    servidor MCP
├── cli.py         linha de comando
├── localizar.py   do nome da cidade aos órgãos públicos dela (IBGE + PNCP)
├── demo.py        prefeitura fictícia para experimentar sem internet
├── relatorio_md.py    resumo em Markdown (corpo das issues do vigia)
├── vitrine.py         página pública do vigia, só com números
└── relatorio_html.py
```

Mais detalhes e o roadmap estão em [docs/arquitetura.md](https://github.com/imneli/holofote/blob/main/docs/arquitetura.md).

## Contribua

Dá para ajudar mesmo sem programar muito. Criar uma regra nova é escrever **uma função**. Veja o [CONTRIBUTING.md](https://github.com/imneli/holofote/blob/main/CONTRIBUTING.md).

## Fontes de dados

[PNCP](https://pncp.gov.br/api/consulta/swagger-ui/index.html) · [BrasilAPI](https://brasilapi.com.br) (dados abertos da Receita Federal) · [IBGE](https://servicodados.ibge.gov.br/api/docs/localidades) · [CEIS e CNEP](https://portaldatransparencia.gov.br/download-de-dados) (empresas punidas, CGU) · [CMED](https://www.gov.br/anvisa/pt-br/assuntos/medicamentos/cmed/precos) (preços máximos de remédios, Anvisa) · [Levantamento de Preços de Combustíveis](https://www.gov.br/anp/pt-br/assuntos/precos-e-defesa-da-concorrencia/precos/precos-revenda-e-de-distribuicao-combustiveis/serie-historica-do-levantamento-de-precos) (ANP) · [Querido Diário](https://queridodiario.ok.org.br) (diários oficiais municipais, Open Knowledge Brasil)

## Licença

[MIT](https://github.com/imneli/holofote/blob/main/LICENSE)
