# Roadmap

Plano de desenvolvimento do Holofote, em etapas. Cada etapa vira uma versão e só começa
quando a anterior estiver pronta. Itens marcados com 👤 dependem de quem mantém o
repositório (configurações no GitHub/PyPI, chaves, decisões).

Princípio de sempre: preferir poucos alertas bem explicados a muitos alertas ruidosos, e
nunca expor pessoas ou empresas reais como "suspeitas" em material público.

---

## Etapa 1: lançamento da v0.1 (instalação em um comando)

**Objetivo:** qualquer pessoa experimenta o Holofote com um comando, sem clonar nada:
`uvx holofote demo --html demo.html`.

- [x] Metadados do pacote para o PyPI (links, classificadores, palavras-chave)
- [x] README que funciona também no PyPI (imagens e links absolutos)
- [x] `holofote --version`
- [x] `CHANGELOG.md`
- [x] Workflow de release: pelo botão "Run workflow" ou ao criar uma tag `v*`, roda os testes, publica no PyPI
      (trusted publishing, sem senha guardada) e cria a release no GitHub
- [x] Conferir o pacote: build, instalação limpa e `holofote demo` a partir do wheel
- [x] 👤 Tópicos do repositório no GitHub (engrenagem ao lado de "About"): `dados-abertos`, `transparencia`, `licitacoes`, `pncp`, `mcp`, `brasil`, `controle-social`
- [x] 👤 Cadastrar o "publicador confiável" no PyPI (passo a passo no fim deste arquivo)
- [x] 👤 Ligar a proteção da `main` e fazer o merge do PR do Dependabot
- [x] Publicar a v0.1.0 e conferir (PyPI + release no GitHub, `uvx holofote demo` funcionando)

**Pronto quando:** `uvx holofote demo` funciona numa máquina qualquer.

## Etapa 2: divulgação

**Objetivo:** chegar em quem usa: jornalistas, conselheiros, pesquisadores e devs.

- [x] Post no TabNews contando a história dos falsos positivos (rascunho revisado juntos)
- [x] Versão curta para LinkedIn; r/brdev e grupos de Python Brasil
- [ ] PR na awesome-mcp-servers; cadastro em mcp.so, Glama e Smithery
- [ ] Comunidades de transparência: Open Knowledge Brasil, Abraji, Escola de Dados,
      Base dos Dados, Fiquem Sabendo, Transparência Brasil
- [ ] Show HN, depois do README em inglês (issue #5)

Regras: nada de nomes reais como "suspeitos" (usar números agregados ou o `holofote demo`);
contar bastidores, não só listar funcionalidades. Detalhes em [backlog.md](backlog.md).

**Pronto quando:** os posts saíram e as issues abertas têm alguém respondendo rápido.

## Etapa 3: empresas punidas (CEIS/CNEP) ✅ (v0.4)

**Objetivo:** avisar quando um órgão contrata uma empresa impedida de contratar com o poder
público. Diferente das outras regras, é irregularidade de fato, não só indício.

- [x] ~~Chave da API do Portal da Transparência~~: não foi preciso. A CGU publica os cadastros
      inteiros, todo dia, como dados abertos sem chave
- [x] Conector `fontes/sancoes.py` (CEIS e CNEP, com cache de um dia)
- [x] Regra `empresa_punida`: sanção vigente na data de assinatura do contrato;
      sanção encerrada antes do contrato não conta
- [x] Considerar o alcance da sanção (âmbito federal, estadual, municipal) e explicar no alerta
- [x] Ferramenta MCP `consultar_sancoes`
- [x] Testes com arquivos fictícios no formato da CGU e documentação da regra

**Pronto quando:** a regra roda nos órgãos de teste sem falso positivo de sanção vencida.

## Etapa 4: achar os órgãos pelo nome da cidade ✅ (entrou na v0.1)

**Objetivo:** tirar a exigência de saber CNPJ:
`holofote radar --municipio "Uberlândia MG"`.

- [x] Investigar como listar os órgãos de um município no PNCP: a busca de contratações
      (`/v1/contratacoes/publicacao`) respeita o filtro `codigoMunicipioIbge`
- [x] Comando `holofote orgaos "Cidade UF"` e ferramenta MCP `listar_orgaos_do_municipio`
- [x] `--municipio` no `radar` e `--municipios` / `--cidade-inteira` no `rede`
- [x] Mensagem clara quando há mais de uma cidade com o mesmo nome
- [x] Sugerir os municípios vizinhos automaticamente (região geográfica imediata do IBGE;
      frente D da v0.5)

**Pronto quando:** dá para analisar uma cidade sem procurar nenhum CNPJ.

## Etapa 5: "vigie minha cidade" → v0.2

**Objetivo:** monitoramento contínuo e gratuito, sem servidor.

- [x] `--novos-desde ANTERIOR.json` (radar, rede, demo): destaca só os indícios novos ou
      mais graves. Testado em dados reais: contar "mesmo indício com mais um contrato" como
      novo fazia quase tudo reaparecer toda semana, então isso não conta
- [x] `--markdown ARQUIVO`: resumo pronto para virar corpo de issue (texto dos dados escapado:
      sem HTML, sem `@menções` e sem links `#123` acidentais)
- [x] Modelo de GitHub Action ([docs/vigia/vigia.yml](vigia/vigia.yml)) e guia
      ([docs/vigia.md](vigia.md))
- [x] Vigia de verdade rodando em Uberlândia (repositório privado `imneli/vigia-uberlandia`)
- [ ] Prints no guia

**Pronto quando:** um repositório de exemplo recebe uma issue automática por semana.

## Etapa 6: v0.5, mais indícios e uma vitrine mais viva ✅ (v0.5.0)

Desenvolvida em paralelo: cada frente numa branch própria, revisada e testada com dados reais
antes de entrar na `main`.

| Frente | Branch | O que entrega | Pronto quando |
|---|---|---|---|
| A. Aditivos acima do limite ✅ | `feat/aditivos` | Regra `aditivo_acima_do_limite`: acréscimos que passam de 25% do valor original (50% em reforma), lidos dos termos aditivos do PNCP. Prorrogação de prazo e reajuste não contam. | Regra com testes, documentada e conferida em Uberlândia sem falso positivo de prorrogação |
| B. Evolução na vitrine ✅ | `feat/vitrine-evolucao` | Gráfico semana a semana na página de cada cidade e um mini-gráfico nos cartões da entrada | Funciona com 1 semana ou com muitas, no claro e no escuro, sem nomes |
| C. Preço entre cidades ✅ (inviável só com o PNCP; virou a Etapa 7) | `feat/preco-entre-cidades` | Investigação dos itens das compras no PNCP (preço unitário e código do catálogo) e, se der, regra que compara o preço do mesmo item entre órgãos | Relatório da investigação e, se viável, regra com testes |
| D. Cidades vizinhas ✅ | `feat/vizinhos` | `holofote rede --municipios "Uberlândia MG" --vizinhos`: inclui as cidades da mesma região (IBGE), na CLI e no MCP | Uberlândia acha a sua região sozinha |
| E. Mais cidades na vitrine ✅ | `main` | SP, Rio, BH, Curitiba e Uberlândia em `site/cidades.json`, atualizadas toda segunda pelo `vitrine.yml` | Feito |

---

## Etapa 7: v0.6, preço contra referência oficial e avisos fora do GitHub ✅ (v0.5.0 e v0.6.0)

A investigação da frente C ([investigacao-precos.md](investigacao-precos.md)) mostrou que
comparar preço entre prefeituras só com o PNCP não é justo. O caminho é comparar com tabelas
oficiais, produto por produto.

| Frente | Branch | O que entrega |
|---|---|---|
| F. Combustível × ANP ✅ | `feat/preco-combustivel-anp` | Regra `combustivel_acima_da_anp`: litro pago bem acima do preço que a ANP levantou na cidade (ou no estado) na mesma época |
| G. Remédio × CMED ✅ | `feat/preco-remedios-cmed` | Regra `remedio_acima_do_teto_cmed`: unidade comprada acima do teto de venda ao governo (PMVG/PF), só quando dá para casar a apresentação com segurança |
| H. Avisos ✅ | `feat/avisos` | `holofote avisar`: manda os indícios novos para Telegram ou webhook (Discord/Slack), e o vigia avisa sozinho quando há segredos configurados |
| I. Diário oficial ✅ | `feat/querido-diario` | Investigação com o Querido Diário e, se der, regra `contrato_fora_do_pncp`: extrato no diário oficial que não aparece no PNCP |

---

## Etapa 8: v0.7, tração e confiança

Com 15 regras e 9 fontes, o gargalo deixou de ser detecção: é gente usando e confiando no que
o radar diz. Esta etapa troca regra nova por uso real.

- [x] `holofote lai`: pedido de acesso à informação a partir de um alerta (do indício ao documento)
- [ ] Divulgar a v0.6 depois da rodada da vitrine com o Rio (textos prontos)
- [x] README em inglês (issue #5)
- [ ] Listas de servidores MCP (awesome-mcp-servers, mcp.so, Glama)
- [ ] Conversar com 5 a 10 possíveis usuários (jornalistas de dados, observatórios sociais,
      escritórios de licitação, empresas que vendem ao governo): o que é útil, o que é ruído,
      e se pagariam por uma versão hospedada
- [x] Medir a precisão de cada regra: alertas conferidos x confirmados, publicados só como agregados
      (`holofote precisao`, método e primeira medição em [precisao.md](precisao.md))
- [x] Regras de capital social e de MEI cientes de credenciamento (valor dividido entre
      credenciados, pelos dados estruturados da compra) e da vigência (contrato de vários
      anos conta um ano para o MEI), os dois padrões de falso positivo da primeira medição
- [x] Dívida técnica: `radar/analise.py` dividido por fonte; não consultar a Receita para todas
      as empresas quando `--regras` não precisa dela; vitrine das capitais mais rápida
- [x] Página de explicação por alerta (caminho dos dados, links oficiais, o que conferir):
      bloco "Como conferir" com âncora `#alerta-N` no HTML, `holofote explicar` e `explicar_alerta` no MCP
- [x] `socio_recente` avisa quando a entrada do sócio é provável mudança de tipo societário
      (empresário individual ou MEI que virou sociedade limitada), os inconclusivos da medição
- [x] Segunda medição de precisão numa amostra independente (6 prefeituras de 6 estados, 1º
      semestre de 2026, 61 alertas conferidos), agora o número de referência em
      [precisao.md](precisao.md); primeira medida de contato em comum, sócios em comum, valor
      atípico e fracionamento
- [x] `contato_em_comum` separa salas diferentes do mesmo prédio e `fracionamento` descarta
      dispensas que não são por valor (emergência etc.), os dois falsos positivos corrigíveis
      da segunda medição
- [x] Valor atípico (e capital/MEI): quando vários empenhos da mesma compra e do mesmo
      fornecedor repetem o total da compra, usar o valor inicial de cada um (falso positivo
      da segunda medição); sem ele, o total entra uma vez na soma do fornecedor
- [x] Fracionamento por unidade gestora (art. 75, §1º, I), não só pelo CNPJ do órgão: soma
      por unidade do órgão no PNCP, com o órgão como reserva; naturezas diferentes (remédio x
      material hospitalar) ficam para quem confere, sem código de catálogo no PNCP
- [x] Sócios em comum: considerar a data de entrada no quadro (vínculo formado depois dos
      contratos) e separar administradores e dirigentes de sócios (também na rede e no grafo)
- [x] Avisar quando a análise para no limite de 2.000 contratos (v0.8.2, `--max-contratos`)
- [x] Contrato publicado junto com a sua nota de empenho, os dois com o mesmo valor que não é o
      total da compra, ainda conta duas vezes nas regras de valor (92 grupos numa varredura de
      ~75 mil contratos); hoje só o caso do total repetido é tratado
- [x] Medir remédios (CMED), combustível (ANP), MEI, aditivos e contrato fora do PNCP, que
      não apareceram nas duas amostras (medição dirigida em `docs/precisao.md`: remédio 9 de
      9; aditivos 1 de 3 com resposta e 7 inconclusivos; MEI 0 de 9, corrigido; combustível
      sem alerta em 105 órgãos; contrato fora do PNCP não medido, Querido Diário fora do ar)
- [x] Dossiê de um alerta (`holofote dossie`, ferramenta MCP `montar_dossie`): linha do
      tempo, ficha da empresa, contratos com os documentos publicados no PNCP, precisão da
      regra, o que conferir e pedido pela LAI, numa pasta pronta para a apuração
- [ ] Medir contrato fora do PNCP quando a busca do Querido Diário voltar, e MEI e aditivos
      numa amostra nova, depois das correções da medição dirigida
- [ ] Aditivos: "acréscimo" de ~100% do valor inicial assinado dias depois de um termo só de
      prorrogação, com o mesmo fim de vigência, é quase sempre o valor do novo período (6 dos
      7 inconclusivos da medição dirigida, termos sem arquivo); falta uma regra de datas que
      separe isso de um acréscimo de verdade
- [ ] Aditivos: reajuste registrado com valor zero e somado ao acréscimo seguinte (o termo
      traz o novo total menos o valor original); só o arquivo do termo mostra

**Pronto quando:** pelo menos uma pessoa de fora usa o Holofote numa pauta, pesquisa ou
fiscalização, e sabemos a precisão de cada regra.

## Depois

- Validar a regra com IA (CNAE x objeto) em órgãos reais e calibrar o prompt
- Comparar preços por **objeto semelhante** (embeddings), não só por categoria
- Querido Diário também para aditivos e nomeações (hoje só extratos de contrato)
- Seguir o dinheiro depois do contrato: empenhos e pagamentos (portais municipais, dados dos TCEs)
- Remédios injetáveis e soluções na regra da CMED, quando a unidade de compra trouxer o volume
- Análise regional com a regra de IA e com sanções

---

## 👤 Como cadastrar o publicador confiável no PyPI

Isso deixa o GitHub publicar o pacote sem nenhuma senha guardada no repositório.

1. Entre (ou crie a conta) em pypi.org e ative a verificação em duas etapas.
2. Vá em **Your account → Publishing → Add a new pending publisher → GitHub**.
3. Preencha:
   - PyPI project name: `holofote`
   - Owner: `imneli`
   - Repository name: `holofote`
   - Workflow name: `release.yml`
   - Environment name: `pypi`
4. Salve.

### Lançar uma versão

1. Confira se a versão em `pyproject.toml` e `src/holofote/__init__.py` é a nova e se o
   `CHANGELOG.md` tem a seção dela.
2. No GitHub, vá em **Actions → Release → Run workflow**, deixe a branch `main` e confirme.
3. O workflow roda os testes, publica no PyPI e cria a tag e a release com as notas do
   changelog. (Criar uma tag `v*` na mão também dispara a publicação.)
