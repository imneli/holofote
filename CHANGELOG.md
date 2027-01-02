# Changelog

Todas as mudanças relevantes do Holofote. O formato segue o
[Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/) e as versões seguem o
[Versionamento Semântico](https://semver.org/lang/pt-BR/).

## [Não lançado]

## [0.13.0] - 2027-01-02

### Adicionado

- **Regra `contratacao_direta_sem_pncp`** (média; alta a partir de R$ 5 milhões; baixa com
  processo antigo): dispensa ou inexigibilidade empenhada pela prefeitura ou pela câmara,
  segundo o TCE-SP, para empresa que não tem nenhum registro no PNCP em nenhum órgão da cidade.
  Só São Paulo, menos a capital. Primeiro passo de "seguir o dinheiro"
  ([#74](https://github.com/imneli/holofote/issues/74)).
- **Fonte `DespesasTCESP`** (`holofote.fontes.tcesp`): lê por partes o arquivo anual do TCE-SP
  (~15 GB) até o trecho da cidade acabar e guarda no cache só a contratação direta.
- `holofote.fontes.zip_remoto`: leitura de um membro de zip remoto por partes, usada pelo TSE e
  pelo TCE-SP.

## [0.12.0] - 2027-01-02

### Adicionado

- **Filtro `--severidade`** em `radar`, `rede` e `demo`: mostra só os indícios da severidade
  pedida ou mais graves no terminal, no CSV, no Markdown e no HTML, mantendo a numeração dos
  alertas; o JSON continua completo. Contribuição de @sagar-coder29
  ([#59](https://github.com/imneli/holofote/issues/59)).
- **Regra `socio_doou_a_eleito`** (média ou baixa): sócio de fornecedor do município que doou
  para a campanha de prefeito, vice ou vereador eleito na mesma cidade. Cruza o quadro de sócios
  da Receita com a prestação de contas das campanhas e a lista de eleitos do TSE (dados
  abertos), pelo nome e pelos seis dígitos do CPF que a Receita mostra. É média quando a doação
  foi para quem manda em quem contratou (prefeito e vice na prefeitura, vereador na câmara).
- **Fonte `DoacoesTSE`** (`holofote.fontes.tse`): lê só o CSV do estado pedido dentro do zip da
  eleição, por partes (HTTP Range), e guarda no cache um índice pequeno das doações a eleitos,
  sem o CPF completo de quem doou.
- O dossiê do alerta mostra cada doação na linha do tempo, e o pedido pela LAI pede as
  declarações de conflito de interesses da contratada.

## [0.11.0] - 2027-01-01

### Adicionado

- **Regra `publicacao_atrasada`** (baixa): contratos divulgados no PNCP depois do prazo do
  art. 94 da Lei 14.133/2021, 20 dias úteis depois da assinatura na licitação e 10 na
  contratação direta. Conta os dias úteis descontando os feriados nacionais
  (`holofote.radar.feriados`, que a regra de fim de semana e feriado da #4 pode reaproveitar)
  e tolera 3 dias úteis pelos feriados locais. É um alerta do órgão e não entra no ranking de
  empresas ([#70](https://github.com/imneli/holofote/issues/70)).

### Corrigido

- Consórcios de empresas (Lei 14.133, art. 15) não geram mais alerta de empresa recém-aberta
  nem de capital social baixo: o CNPJ do consórcio é aberto depois de ganhar a licitação, para
  assinar o contrato, e o capital dele é simbólico. Quem responde pelo contrato são as
  empresas consorciadas.

## [0.10.1] - 2027-01-01

### Corrigido

- Limites de dispensa por valor de 2026 (Decreto 12.807/2025: R$ 130.984,20 para obras e
  R$ 65.492,11 para compras) e de 2027 (Portaria MGI 10.379/2026: R$ 137.634,36 e
  R$ 68.817,19). Até aqui a regra de fracionamento usava os valores de 2025 nesses anos e
  podia apontar somas que ficam abaixo do limite certo
  ([#1](https://github.com/imneli/holofote/issues/1)).
- Quando o ano do contrato ainda não tem limite cadastrado, o alerta de fracionamento diz
  que usou o do último ano conhecido.

### Alterado

- A vitrine pública (página de cada cidade e página inicial) passa a usar o mesmo visual do
  relatório e do dossiê: folha branca, fontes embutidas, títulos na margem e sem cartões.

## [0.10.0] - 2027-01-01

### Adicionado

- **Dossiê de um alerta** (`holofote dossie ANALISE.json --alerta N`): uma pasta com tudo o
  que a apuração de um alerta precisa, com o caminho de volta para cada fonte oficial.
  - Linha do tempo do caso: abertura da empresa, entrada de sócios, punições na CGU (início
    e fim), assinatura de contratos e termos aditivos, publicação no PNCP e fim da vigência.
    O fato que a regra aponta fica em destaque, com o intervalo até o contrato.
  - Ficha da empresa na Receita e punições no CEIS e no CNEP; outros alertas da mesma empresa
    na análise e a posição no ranking.
  - Contratos completos no PNCP, com processo, número, os documentos publicados (contrato
    assinado, nota de empenho) e os termos aditivos; nos aditivos, quais entraram na conta
    do limite e por quê.
  - A precisão medida da regra, o que conferir, as explicações alternativas e o pedido pela
    LAI.
  - Arquivos: página HTML (com modo escuro e impressão em PDF), Markdown, linha do tempo e
    contratos em CSV (separador `;`), pedido em texto, JSON e LEIA-ME. `--zip` gera um .zip;
    `--sem-consulta` usa só a análise salva; `--demo` usa a prefeitura fictícia.
  - Se uma fonte falha, o dossiê sai mesmo assim e diz o que não foi consultado.
- Visual novo do relatório HTML e do dossiê, num estilo de caderno de apuração: folha branca,
  títulos em Archivo condensado, texto corrido em Newsreader e um marca-texto amarelo só no
  que o radar aponta. As fontes (licença OFL) vão embutidas no arquivo, que continua abrindo
  sem internet; modo escuro e impressão em PDF mantidos.
- Ferramenta MCP `montar_dossie`: o mesmo dossiê a partir de um alerta da conversa ou de uma
  análise salva, com a opção de gravar a pasta.

## [0.9.3] - 2027-01-01

### Corrigido

- Contrato publicado junto com a sua nota de empenho, os dois com o mesmo valor que não é o
  total da compra, não conta mais duas vezes nas regras de valor (capital social, MEI,
  concentração, valor atípico) nem no ranking: cada contrato absorve um empenho do mesmo
  valor, e o alerta diz quantos ficaram fora da conta.

### Testes

- Separação dos rótulos do grafo de relações coberta por testes, com nós fictícios (por
  @chenhuaicy, [#57](https://github.com/imneli/holofote/pull/57)).

## [0.9.2] - 2026-12-28

### Adicionado
- **Medição dirigida das regras raras** em `docs/precisao.md`: órgãos escolhidos para cada
  regra disparar (mede a precisão de quando dispara, não a frequência). Remédio acima do teto
  da CMED: 9 confirmados em 9 com resposta (IC 95% de 70% a 100%). Aditivos acima do limite:
  1 confirmado, 2 falsos positivos e 7 inconclusivos (termos sem arquivo). MEI acima do
  limite: 9 falsos positivos em 9, todos de credenciamento (corrigido abaixo). Combustível
  acima da ANP: nenhum alerta em 105 órgãos (nenhum preço passou da margem de 10%). Contrato
  fora do PNCP não foi medido: a busca do Querido Diário ficou fora do ar.

### Corrigido
- **Resposta vazia ou quebrada do PNCP não derruba mais a análise.** Um "200 OK" sem corpo
  passa a valer como "sem dados" (como o 204), e um corpo que não é JSON (resposta cortada,
  página de erro do gateway) é tentado de novo como uma falha passageira. A vitrine perdeu
  São Paulo e Curitiba por isso em 28/12/2026.
- **Credenciamento com tetos repetidos entre os credenciados.** Contrato de credenciamento
  cuja compra tem dois ou mais credenciados com contratos que, somados, passam do valor
  estimado da compra inteira passa a contar como valor do credenciamento, não da empresa
  (fora da soma em `mei_acima_do_limite`, `capital_incompativel`, `concentracao_fornecedor`,
  de `valor_atipico` e do ranking). Antes, só contava quando o contrato tinha exatamente o
  total da compra; cada credenciado recebia o total dos lotes em que se credenciou, com as
  quantidades de toda a demanda, e virava alerta de MEI.
- `aditivo_acima_do_limite` deixa fora da soma o acréscimo assinado no mesmo dia de um termo
  só de prorrogação (o valor do novo prazo publicado à parte) e acréscimos e supressões do
  mesmo dia que se anulam (correção de lançamento no PNCP).
- `aditivo_acima_do_limite` aplica o limite de 50% também a repintura e impermeabilização
  (recuperação de edifício existente, como reforma).

## [0.9.1] - 2026-12-28

### Adicionado

- **Registro oficial do MCP** (registry.modelcontextprotocol.io): `server.json` com o nome
  `io.github.imneli/holofote`, a linha `mcp-name` no README (que o registro confere no PyPI) e
  um job no workflow de release que publica no registro depois do PyPI, com login pelo próprio
  GitHub Actions. Um teste garante que a versão do `server.json` acompanha a do pacote.
- `holofote mcp`: inicia o servidor MCP (o mesmo que `holofote-mcp`). É o comando que os
  clientes usam a partir do registro (`uvx holofote mcp`).
- `Dockerfile` do servidor MCP (`docker run -i --rm holofote` fala MCP por stdio) e
  `glama.json`, para o Holofote entrar em diretórios de servidores MCP como o Glama.

## [0.9.0] - 2026-12-28

### Adicionado
- `--csv` ganhou as colunas `orgao` (de onde veio cada alerta na análise regional; `rede` nos
  alertas da rede) e `descricao` (a explicação do alerta). Textos que começam com `=`, `+`, `-`
  ou `@` recebem um `'` na frente, para o Excel não os interpretar como fórmula.

### Mudado
- **Regras de valor e ranking usam o valor de cada empenho, não o total da compra
  repetido.** Quando dois ou mais contratos da mesma compra e do mesmo fornecedor têm o mesmo
  valor global e os valores iniciais deles somam esse valor, cada um entra com o seu valor
  inicial em `valor_atipico`, `capital_incompativel`, `mei_acima_do_limite`,
  `concentracao_fornecedor` e no valor contratado do ranking. Quando os valores iniciais não
  ajudam mas o valor global é o total da compra, o total entra uma vez na soma do fornecedor
  (o contrato publicado junto com o seu empenho conta uma vez) e, se só houver empenhos,
  nenhum vira `valor_atipico`. A descrição do alerta avisa; as evidências ganham
  `valor_inicial_usado`, `total_repetido_fora` e, em `valor_atipico`, `valor_publicado`.
- **Sócios em comum na época dos contratos, e sócio separado de administrador**:
  `socios_em_comum` passa a usar a data de entrada de cada pessoa no quadro da Receita. Ela só
  liga as empresas em que já estava quando foi assinado o último contrato delas; vínculo
  formado depois de todos os contratos vira alerta baixo, com a explicação (hoje são do mesmo
  grupo, mas não eram quando contrataram), e o texto diz quantos contratos são anteriores ao
  vínculo. A qualificação (descrição e código da Receita, agora guardado no cadastro) separa
  sócio (alta), administrador que não é sócio (média, "gestão em comum"; na sociedade
  anônima, que não lista acionistas, diretor e conselheiro contam como administrador) e
  presidente, diretor, conselheiro ou procurador (baixa; associações e cooperativas não têm
  sócios). O
  alerta ganha `vinculo` e `pessoas` nas evidências. `rede_entre_orgaos` e o grafo usam o
  mesmo critério, e a ligação diz o papel. São os dois padrões da segunda medição de precisão
  (pessoa que entrou na segunda empresa depois dos contratos; dirigentes, não sócios).
- `fracionamento` soma as dispensas por **unidade gestora** (Lei 14.133/2021, art. 75, §1º,
  I), não mais pelo CNPJ inteiro do órgão: dispensas do gabinete, de um fundo e de uma
  secretaria, cada um com a sua unidade no PNCP, não se somam. Sem unidade no PNCP, a soma
  continua pelo órgão. A unidade entra na descrição, nas evidências (`unidade_codigo`,
  `unidade_nome`) e no "Como conferir". Reaplicada aos 5 alertas rotulados da segunda
  medição, sai o inconclusivo que juntava quatro unidades e ficam os 2 confirmados. Separar
  naturezas diferentes (remédio x material hospitalar) não foi possível: o PNCP não traz
  código de catálogo nos itens (explicado em `docs/regras-do-radar.md`).
- Os contratos do PNCP passam a guardar a unidade do órgão que os assinou
  (`Contrato.unidade_codigo` e `unidade_nome`).
- `--csv` usa `;` como separador, para abrir com dois cliques no Excel em português, e as
  listas de fornecedores e contratos passam a ser separadas por `, `. Quem lê o arquivo com um
  script precisa ajustar o separador.

### Corrigido
- **`valor_atipico` falso em empenhos que repetem o total da compra.** Na segunda medição de
  precisão, um empenho de menos de 6% do total da compra virou alerta porque o PNCP repetia o
  total no valor global dele e no de outro empenho do mesmo fornecedor; o valor certo estava
  no valor inicial. Reaplicado nas análises salvas da medição, o falso positivo sai e os
  alertas confirmados continuam (veja `docs/regras-do-radar.md`, "Empenhos que repetem o
  total da compra").

## [0.8.2] - 2026-12-25

### Adicionado
- **Segunda medição de precisão, numa amostra independente**: 6 prefeituras de 6 estados,
  janeiro a junho de 2026, 61 alertas sorteados com `holofote precisao --para-conferir`
  (semente 2026) e todos conferidos nos documentos oficiais. 89% dos conferidos com resposta
  se confirmaram (48 de 54, IC 95% de 78% a 95%); passa a ser o número de referência em
  `docs/precisao.md`, que ganhou também a primeira medida de contato em comum, sócios em
  comum, valor atípico e fracionamento, com o critério de cada uma definido antes da
  conferência. Só agregados: nenhuma cidade, empresa ou pessoa.

### Corrigido

- **A análise avisa quando para no limite de contratos.** Com mais de 2.000 contratos no
  período, o radar parava nos primeiros sem dizer nada, e o relatório parecia completo (a
  segunda medição de precisão pegou isso numa prefeitura com cerca de 3 mil contratos no
  semestre). Agora o terminal, o relatório HTML e o resumo em Markdown avisam que o período
  tem mais, e o JSON traz `contratos_no_limite`. A nova opção `--max-contratos N` (em `radar`
  e `rede`) aumenta o limite.
- **`contato_em_comum` não junta salas diferentes do mesmo prédio.** O endereço comparava CEP,
  logradouro e número; agora, quando no mesmo número as empresas informam complementos
  diferentes (salas, torres), as salas diferentes não contam como mesmo endereço
  ("Sala 01" e "Sala 1" são a mesma; complemento de um lado só continua contando). Vale
  também para o grafo e para `rede_entre_orgaos`. O cadastro guarda o `complemento`. Eram 3
  dos 10 alertas conferidos na segunda medição.
- **`fracionamento` descarta dispensas que não são por valor.** Quando a compra de origem
  (já consultada nos casos suspeitos) tem amparo legal diferente do art. 75, I ou II da Lei
  14.133 (ou do art. 24, I e II da 8.666), como a emergência do inciso VIII, a dispensa não
  entra na soma. O "Como conferir" lembra que a lei soma por unidade gestora.

## [0.8.1] - 2026-12-25

### Corrigido

- **Um dia de PNCP lento não derruba mais a vitrine.** Depois de timeout ou conexão recusada,
  o Holofote espera até 10 vezes mais entre as tentativas, com jitter (antes voltava em meio
  segundo). O PNCP, a fonte principal, ganhou 5 tentativas e 60 s de timeout. A vitrine dá uma
  segunda chance a cada cidade, aproveitando o cache. Em 25/12/2026, São Paulo, Rio e Curitiba
  ficaram de fora por timeout no PNCP.

### Mudado

- **`socio_recente` reconhece a provável mudança de tipo societário.** O empresário
  individual e o MEI não têm quadro de sócios na Receita; quando viram sociedade limitada, o
  dono aparece como sócio "novo" na data da mudança. Quando o único sócio dá nome à empresa
  (ignorando acentos e os sufixos LTDA, ME, EPP, SLU e EIRELI), o alerta continua com
  severidade baixa, mas o título diz "provável mudança de tipo", a descrição explica e manda
  conferir na Junta Comercial, e as evidências ganham `provavel_mudanca_de_tipo`. Quando a
  empresa já foi MEI e o único sócio entrou depois de ela sair do MEI, a descrição avisa da
  possível mudança de tipo (`mei_ate`). O alerta não some porque a Receita mostra só o
  quadro atual: na conferência, uma empresa nesse padrão tinha sido vendida e renomeada com
  o nome do comprador. O cadastro guarda a data de saída do MEI (`data_exclusao_mei`). O
  "Como conferir" e o pedido de LAI da regra foram atualizados.

## [0.8.0] - 2026-12-25

### Adicionado

- **"Como conferir" no resumo em Markdown** (o corpo das issues do vigia). Cada indício traz
  o número do `holofote lai`/`explicar` e um bloco recolhido com os números para procurar na
  fonte, o que conferir, os links oficiais, as explicações comuns e o comando do pedido de
  acesso à informação. Se a issue passar do limite do GitHub, os indícios menos graves perdem
  primeiro o bloco e só depois ficam de fora. `--analise-salva ARQUIVO.json` diz onde a
  análise fica salva, para o comando sair certo (o modelo do vigia já passa
  `dados/ultima-analise.json`).

### Mudado

- **Credenciamentos não inflam mais o valor por empresa.** Quando os dados da compra no PNCP
  mostram que o valor de um contrato é o do credenciamento inteiro (compra de credenciamento,
  art. 79 ou art. 74, IV da Lei 14.133; contrato com o valor total da compra; e outro
  credenciado com o mesmo valor, ou homologado de pelo menos 2× o contrato), esse contrato
  fica fora da soma em `capital_incompativel`, `mei_acima_do_limite` e
  `concentracao_fornecedor`, não vira `valor_atipico` e não entra no valor contratado do
  ranking. A descrição do alerta diz quantos credenciamentos ficaram fora e avisa quando um
  contrato somado é de credenciamento (para conferir a cláusula de valor). A análise consulta
  a compra só dos contratos que essas regras apontariam. Detalhes em
  `docs/regras-do-radar.md`; a remedição está em `docs/precisao.md`.
- **MEI: contrato de vários anos conta um ano.** O limite do MEI é anual: um contrato com
  vigência de mais de 12 meses entra em `mei_acima_do_limite` com o valor de um ano (valor ÷
  anos de vigência); a descrição e as evidências (`valor_publicado`, `vigencia_anos`) mostram
  a conta. Contratos de até 12 meses continuam inteiros.
- O contrato guarda o início da vigência (`vigencia_inicio`) e, quando a compra é consultada,
  o amparo legal e os valores estimado e homologado da compra. A base local de contratos
  passa para a versão 3 e é refeita na primeira análise.
- O cadastro da Receita fica 10 dias no cache (eram 7). A vitrine e os vigias rodam a cada 7
  dias e encontravam o cache recém-vencido toda semana, consultando a Receita de novo quase
  inteira; agora a consulta acontece a cada duas rodadas. Uma mudança no cadastro da última
  semana pode levar uma rodada a mais para aparecer.

## [0.7.0] - 2026-12-25

### Adicionado
- **Precisão de cada regra.** `holofote precisao ANALISE.json --rotulos ROTULOS` cruza os
  alertas de uma ou mais análises com um arquivo de rótulos de conferência manual (JSON Lines
  ou a planilha CSV preenchida) e mostra, por regra, alertas, conferidos, confirmados, falsos
  positivos, inconclusivos e a precisão com o intervalo de Wilson de 95%, avisando quando a
  amostra tem menos de 20 casos. `--para-conferir ARQUIVO.csv` gera a planilha dos alertas
  ainda sem rótulo, sorteados por regra com semente fixa (`--semente`, `--por-regra`,
  `--regras`), com os links oficiais e o que conferir em cada um; `--markdown` salva a tabela
  agregada. Cada alerta tem um id determinístico (órgão, regra, fornecedores, contratos e
  compra), que não muda entre rodadas com os mesmos dados. O método e a primeira medição
  estão em `docs/precisao.md`; os rótulos com dados reais ficam fora do repositório.
- **Explicação por alerta.** Cada alerta do relatório HTML ganhou um bloco "Como conferir"
  com o que a regra verifica e por que merece atenção, de que fonte pública veio cada dado
  (PNCP, Receita/BrasilAPI, CGU, Anvisa/CMED, ANP, Querido Diário), os números de referência
  para procurar na fonte (código e período da sanção, mês e lugar da ANP, lista da CMED),
  links oficiais (CNPJ na Receita, sanção no Portal da Transparência, tabela CMED, série da
  ANP, diário oficial), o que conferir, as explicações alternativas comuns e o comando
  `holofote lai` com o número do alerta. Cada alerta tem âncora própria (`#alerta-N`, a mesma
  numeração do `lai`) para linkar um alerta específico. No terminal,
  `holofote explicar ANALISE.json --alerta N`; no MCP, a ferramenta `explicar_alerta`.
  O conteúdo de cada regra fica em `src/holofote/explicacao.py`, e um teste garante que
  nenhuma regra fica sem explicação.
- README em inglês (`README.en.md`), com link nos dois sentidos.

### Mudado

- O link "Abrir o diário (PDF)" do relatório só aparece para endereços do Querido Diário ou
  de sites gov.br (o relatório só leva a sites oficiais).
- **Análise mais rápida.** Depois de baixar os contratos, as fontes rodam ao mesmo tempo
  (Receita, CGU, Anvisa, ANP, Querido Diário e PNCP); as etapas do PNCP entram numa fila, uma
  por vez e com a concorrência de sempre, para não somar requisições. Na análise regional
  (`holofote rede`, usada pela vitrine e pelos vigias), os órgãos são coletados juntos, e a
  Receita de um órgão anda enquanto o PNCP baixa os contratos do seguinte. As janelas e
  páginas de contratos do PNCP são pedidas juntas (até 3 por vez), e um pedido igual a outro
  ainda em andamento espera a mesma resposta. O resultado é o mesmo; o tempo passa de soma para
  o da fonte mais lenta (numa rede de 5 órgãos de uma cidade média, o PNCP caiu de ~100 s para
  ~20 s, e a Receita, limitada pela BrasilAPI, virou o caminho crítico). Medições em
  [docs/arquitetura.md](docs/arquitetura.md).
- **`--regras` não consulta a Receita à toa.** Cada regra declara se lê o cadastro
  (`@regra(..., cadastro=True)`); com `--regras` só de regras que não leem (ex.:
  `valor_atipico`, `fracionamento`, `concentracao_fornecedor`, `aditivo_acima_do_limite`),
  a análise não chama a BrasilAPI e o relatório diz "cadastro da Receita não consultado"
  (o ranking usa o nome que está no contrato e o grafo fica sem ligações).
  Sem `empresa_punida` na lista, a lista da CGU também não é baixada.
- `radar/analise.py` ficou só com a orquestração; a coleta de cada fonte foi para
  `radar/coleta/` (um módulo por fonte).

### Corrigido

- `empresa_recente` ignora filiais: a data de abertura de uma filial é a do estabelecimento,
  não a da empresa. Na primeira medição de precisão, uma empresa aberta havia anos aparecia
  como recém-aberta porque contratou pela filial nova.
- Quando uma fonte não respondia por timeout, o erro saía vazio ("Fonte indisponível após 3
  tentativas: "), sem dizer qual fonte. Agora ele traz o endereço e o tipo do erro.
- Um diário oficial cujo texto não baixava fazia a análise ignorar todos os outros do período;
  agora só aquela edição fica de fora (e o relatório diz quantas).
- Fonte opcional que escapasse com erro (ex.: arquivo da CGU corrompido) derrubava a análise;
  agora vira aviso e a análise segue sem ela.

## [0.6.1] - 2026-12-22

### Adicionado

- **Pedido de acesso à informação.** `holofote lai ANALISE.json` lista os alertas numerados
  de uma análise salva com `--json`; com `--alerta N` escreve o pedido à prefeitura pela Lei
  12.527/2011, com os documentos que confirmam ou derrubam aquele indício (cada regra pede os
  seus: termos aditivos, pesquisa de preços, consulta à CMED ou à ANP, atas e propostas...),
  os links dos contratos no PNCP, o prazo legal e o pedido de negativa fundamentada. O texto
  é neutro: não traz a conclusão do radar nem acusa ninguém. `--saida` salva num arquivo.

### Corrigido
- O IBGE às vezes barra os servidores do GitHub com 403 por vários minutos seguidos, e o vigia
  de São Paulo caiu em 21/12 mesmo com as 5 tentativas. Agora a lista de municípios fica em
  cache no disco e, se o IBGE não responder, o Holofote usa a cópia guardada (mesmo vencida)
  ou, em último caso, uma cópia da lista que vem junto com o pacote (5.571 municípios).

## [0.6.0] - 2026-12-16

### Adicionado

- **Regra `combustivel_acima_da_anp`.** Gasolina, etanol ou diesel comprado por litro bem acima
  do posto mais caro que a ANP pesquisou na cidade (ou no estado, quando a cidade não é
  pesquisada) entre dois meses antes e um mês depois do resultado. Média acima de 10%, alta
  acima de 25%; ignora cartão combustível / gerenciamento de frota e erros de unidade. Novo
  conector `fontes/anp.py` para as planilhas mensais do Levantamento de Preços de
  Combustíveis da ANP, com cache em disco, e caso fictício no `holofote demo`. Detalhes em
  [docs/regras-do-radar.md](docs/regras-do-radar.md); investigação dos dados da ANP e
  validação (155 preços reais comparados, nenhum alerta) em
  [docs/investigacao-precos.md](docs/investigacao-precos.md).
- **Regra `contrato_fora_do_pncp`.** Lê os extratos de contrato do diário oficial da cidade
  do órgão, pelo [Querido Diário](https://queridodiario.ok.org.br), e procura cada um no
  PNCP em qualquer órgão da cidade. Alerta quando não há contrato do mesmo fornecedor com o
  mesmo valor, nem outro dele perto da data. Conservadora: só extratos com CNPJ válido e valor,
  só contratos da Lei 14.133 com o prazo de divulgação vencido, e fora das cidades com até 20
  mil habitantes até 01/04/2027 (art. 176). O alerta traz o link do diário e o extrato, e não
  pesa no ranking do fornecedor. Novos conectores `fontes/querido_diario.py`,
  `fontes/extratos.py` e `fontes/pncp_busca.py`; caso fictício no `holofote demo`.
- Investigação sobre usar o diário oficial para achar contratos fora do PNCP
  ([docs/investigacao-querido-diario.md](docs/investigacao-querido-diario.md)).

- **Regra `remedio_acima_do_teto_cmed`.** Compara o preço homologado de remédios (comprimidos
  e cápsulas) com o preço máximo da tabela da CMED (Anvisa), baixada todo mês da página de
  preços. O teto por comprimido é o maior Preço Fábrica, na maior alíquota de ICMS, entre todas
  as marcas e caixas da mesma substância e dose; o casamento só aceita itens com princípio
  ativo, dose e unidade por comprimido inequívocos. O alerta mostra o item como está no PNCP,
  a apresentação da CMED usada, o teto por unidade, a lista (mês e coluna), quanto acima e o
  link do contrato. Roda só quando selecionada (ou sem filtro de regras). Novo conector
  `fontes/cmed.py` (lê o XLSX sem dependência nova) e caso fictício no `holofote demo`.

## [0.5.0] - 2026-12-16

### Adicionado

- **Avisos fora do GitHub.** `holofote avisar ANALISE.json --telegram` (ou `--webhook`,
  `--email`) manda um resumo curto dos indícios novos de uma análise feita com
  `--novos-desde` (ou de todos, sem comparação): local, período, contagem por gravidade, os
  mais graves, o lembrete de que indício não é prova e o `--link` do relatório. Sem indício
  novo nada é enviado, a não ser com `--sempre`; `--previa` só mostra a mensagem. Telegram
  em texto puro (até 4.096 caracteres, com "…e mais N indícios"); webhook nos formatos
  `json`, `discord` e `slack`; e-mail por SMTP com TLS obrigatório. Token, URL do webhook e
  senha vêm só de variáveis de ambiente (`HOLOFOTE_TELEGRAM_TOKEN`,
  `HOLOFOTE_TELEGRAM_CHAT`, `HOLOFOTE_WEBHOOK_URL`, `HOLOFOTE_SMTP_*`), nunca de argumentos.
- Modelo do vigia: passo opcional que envia os avisos quando os secrets existem, com o link
  da issue aberta; `AVISO_SEMANAL: "sim"` manda também um "nada de novo".
- **Cidades vizinhas automáticas.** `holofote rede --municipios "Uberlândia MG" --vizinhos`
  inclui as prefeituras da mesma região geográfica imediata do IBGE (ou, com
  `--vizinhos intermediaria`, da intermediária), das mais populosas para as menos, até
  `--max-vizinhos N` (padrão 5). Vizinhas sem prefeitura no PNCP no período são puladas, e
  o Holofote avisa quais cidades entraram e quais ficaram de fora. O comando
  `holofote vizinhos "Cidade UF"` só lista a região. No MCP: `listar_cidades_vizinhas` e
  `analisar_cidade_e_vizinhas`.
- Regra `aditivo_acima_do_limite`: contratos cujos termos aditivos de acréscimo passam de
  25% do valor inicial atualizado (50% em reforma de edifício ou equipamento), como limita a
  Lei 14.133/2021 (art. 125). Lê os termos de cada contrato na API de integração do PNCP e
  deixa de fora prorrogações, renovações e reajustes, que também aumentam o valor de forma
  legítima. Só consulta contratos que não são empenho, de pelo menos R$ 10 mil: até 300 por
  órgão e, na análise regional, até 400 para a região toda (os de maior valor). O relatório
  avisa quantos contratos ficaram sem os termos conferidos, por falha ou pelo limite.
- Contratos guardam o valor inicial e o tipo do instrumento (contrato, empenho...). A base
  local de contratos muda de versão e é baixada de novo na primeira análise.
- Comando `holofote indice`: monta a página de entrada da vitrine, com um cartão por cidade.
- Workflow `vitrine.yml`: atualiza sozinho, toda segunda-feira, a vitrine pública do projeto.
  Analisa as cidades de `site/cidades.json` uma de cada vez e publica só os números; o
  relatório com nomes fica no cache do Actions.
- Vitrine: gráfico de evolução semana a semana em cada página de cidade, com os pontos para
  conferir e os graves no mesmo eixo, dica por semana e a tabela com os números logo abaixo.
  SVG gerado em Python, sem JavaScript; mostra as últimas 26 semanas e, na primeira análise,
  avisa que a evolução aparece a partir da segunda semana.
- Página de entrada da vitrine: cada cartão ganha um minigráfico das últimas 12 semanas.
- Investigação sobre comparar preço unitário do mesmo item entre órgãos
  ([docs/investigacao-precos.md](docs/investigacao-precos.md)). Conclusão: com os dados atuais
  do PNCP não é viável (código de catálogo quase nunca preenchido, descrições e unidades que
  não se comparam), então a regra não foi criada.
- Conector `ItensPNCP` (`fontes/pncp_itens.py`): itens de uma compra e o preço unitário
  homologado de cada um, base para futuras regras de preço com referência externa (CMED, ANP).

### Corrigido

- IBGE: o Holofote tenta de novo quando o IBGE responde 403, o que às vezes acontece por
  alguns segundos com os servidores compartilhados do GitHub Actions. Antes a análise
  desistia na hora (foi o que derrubou a vitrine do Rio de Janeiro em 15/12).

## [0.4.1] - 2026-12-15

Melhorias sugeridas pela comunidade para quem roda vigias no GitHub Actions, onde o PNCP
costuma responder HTTP 429.

### Adicionado

- **Base local de contratos por órgão, atualizada de forma incremental.** A primeira análise
  baixa tudo; as seguintes pedem ao PNCP só o que foi publicado depois da última carga e o
  que foi atualizado depois da maior `dataAtualizacaoGlobal` já vista (retificações de
  contratos antigos). A cada 30 dias a base é refeita do zero, para pegar exclusões.
- O modelo do vigia espera de 0 a 10 minutos ao acaso nas rodadas agendadas, para vários
  vigias da mesma segunda-feira não baterem no PNCP ao mesmo tempo.

### Mudado

- O espaçamento após um 429 agora tem *jitter* também quando o PNCP manda `Retry-After`
  (nunca espera menos do que o pedido).
- O tamanho máximo de página de cada endpoint do PNCP virou uma constante
  (`TAMANHO_MAXIMO_PAGINA`): pedir mais que o permitido dava HTTP 400.
- O cliente confere se cada contrato devolvido é mesmo do órgão e do período pedidos (e, na
  busca por cidade, do código IBGE e do período) e descarta, com aviso no log, o que não
  bate. Alguns filtros do PNCP são ignorados em silêncio.

## [0.4.0] - 2026-12-14

### Adicionado

- Regra `empresa_punida`: contrato assinado enquanto o fornecedor cumpria punição que impede
  contratar com o governo (CEIS e CNEP, da CGU). Considera o alcance da punição (inidoneidade
  e "todas as esferas" valem para todos; impedimento vale para o ente que puniu) e explica a
  dúvida quando não dá para saber. Punições de outros entes só viram alerta (leve) quando a
  empresa tem 3 ou mais ao mesmo tempo.
- A lista vem dos dados abertos do Portal da Transparência, sem chave, e fica no cache por um
  dia. O relatório diz a data da lista usada e avisa se não foi possível consultá-la.
- Ferramenta MCP `consultar_sancoes` (punições de um CNPJ/CPF).
- Demo: uma empresa fictícia declarada inidônea.

## [0.3.0] - 2026-12-14

### Adicionado

- `holofote vitrine`: página pública de um vigia **só com números** (contratos analisados,
  pontos para conferir por tipo, evolução semana a semana), sem nome de empresa, pessoa, CNPJ
  ou contrato. Guarda o histórico em JSON Lines com `--historico`.
- Vigia: gera a vitrine e o histórico toda semana.

### Corrigido

- Resumo em Markdown respeita o limite de tamanho das issues do GitHub: numa capital, a
  primeira análise passava de 65 mil caracteres e a issue era recusada. Os indícios menos
  graves que não cabem são contados e apontam para o relatório completo.
- Vigia: o cache das consultas é salvo mesmo quando um passo seguinte falha.
- Arquivos de saída (`--html`, `--markdown`, `--csv`) criam a pasta que faltar: a primeira
  vitrine de um vigia falhava porque `vitrine/` ainda não existia.

## [0.2.2] - 2026-12-14

### Corrigido

- Em cidades grandes, a busca escolhia uma "prefeitura regional" ou subprefeitura como se
  fosse a prefeitura (em São Paulo, a de Sapopemba). Agora só vale o órgão com nome de
  prefeitura/município da própria cidade; sem nenhum, a CLI explica o que fazer em vez de
  chutar.
- Aviso quando a prefeitura publica só uma pequena parte das contratações da cidade (caso de
  São Paulo, onde cada secretaria tem CNPJ próprio).

### Adicionado

- `rede --cidade-inteira` em cidades com muitos órgãos usa os 15 com mais contratações.
- Vigia: opção `CIDADE_INTEIRA: "sim"` para analisar a cidade toda, e tempo máximo maior
  para capitais.

## [0.2.1] - 2026-12-14

### Corrigido

- Limite de requisições do PNCP (HTTP 429), que derrubava o vigia nos servidores do GitHub:
  o 429 agora tem paciência própria (até 6 esperas crescentes, ou o tempo que a API pedir) e
  pausa todas as requisições em andamento, não só a que foi barrada. A busca de órgãos da
  cidade faz menos requisições ao mesmo tempo.
- Fonte de dados fora do ar gera uma mensagem de erro clara em vez de um traceback.

## [0.2.0] - 2026-12-14

### Adicionado

- **Vigia**: modelo de GitHub Action que analisa uma cidade toda semana e abre uma issue só
  com os indícios novos. Guia em `docs/vigia.md`.
- `--novos-desde ANTERIOR.json`: compara com uma análise salva com `--json` e destaca só os
  indícios novos (ou que ficaram mais graves). O JSON ganha o campo `novos`.
- `--markdown ARQUIVO`: resumo em Markdown, pronto para virar corpo de issue.
- Opção `--csv ARQUIVO` em `radar`, `rede` e `demo` para exportar os alertas em UTF-8
  compatível com Excel (contribuição de @jwalith4418-Mj).

### Mudado

- Mensagens de "arquivo salvo" vão para a saída de erro, para `--json` continuar gerando um
  JSON válido quando usado junto com outras saídas.

## [0.1.0] - 2026-12-14

Primeira versão pública.

### Radar de indícios
- Cruza contratos do PNCP com o cadastro da Receita Federal (via BrasilAPI), incluindo sócios,
  endereço, contatos, MEI e atividades (CNAE).
- 11 regras explicadas: empresa recém-aberta, capital social baixo, MEI acima do limite, CNPJ
  irregular, sócio recém-chegado, sócios em comum, contato em comum, possível fracionamento,
  concentração em um fornecedor, valor atípico e rede em vários órgãos.
- Regra opcional com IA (`--ia`): contrato fora do ramo da empresa (CNAE x objeto).
- Busca pela cidade, sem precisar de CNPJ: `holofote orgaos "Uberlândia MG"` lista a
  prefeitura e os demais órgãos, `radar --municipio` e `rede --municipios` analisam direto pelo
  nome. Também como ferramenta MCP (`listar_orgaos_do_municipio`).
- Ranking de risco por fornecedor: indícios de regras diferentes pesam mais.
- Filtros contra falsos positivos: MEI, matriz e filial, contador compartilhado, telefone de
  preenchimento da Receita, fracionamento só em dispensas confirmadas.
- Avisa quais fornecedores não puderam ser verificados, em vez de omitir.

### Análise regional
- `holofote rede`: cruza de 2 a 15 órgãos atrás de grupos de empresas ligadas.
- Matriz empresa x órgão de cada grupo, destacando onde empresas do mesmo grupo
  foram contratadas pelo mesmo órgão.

### Relatórios e uso
- Relatório HTML em arquivo único: manchete, destaques, ranking, grafo de relações e alertas
  com filtros; modo escuro, celular e impressão.
- `holofote demo` (e `demo --rede`): prefeituras fictícias para experimentar sem internet.
- Servidor MCP com 5 ferramentas para Claude e outros agentes.
- Cache em disco das consultas à Receita.

[Não lançado]: https://github.com/imneli/holofote/compare/v0.13.0...HEAD
[0.13.0]: https://github.com/imneli/holofote/compare/v0.12.0...v0.13.0
[0.12.0]: https://github.com/imneli/holofote/compare/v0.11.0...v0.12.0
[0.11.0]: https://github.com/imneli/holofote/compare/v0.10.1...v0.11.0
[0.10.1]: https://github.com/imneli/holofote/compare/v0.10.0...v0.10.1
[0.10.0]: https://github.com/imneli/holofote/compare/v0.9.3...v0.10.0
[0.9.3]: https://github.com/imneli/holofote/compare/v0.9.2...v0.9.3
[0.9.2]: https://github.com/imneli/holofote/compare/v0.9.1...v0.9.2
[0.9.1]: https://github.com/imneli/holofote/compare/v0.9.0...v0.9.1
[0.9.0]: https://github.com/imneli/holofote/compare/v0.8.2...v0.9.0
[0.8.2]: https://github.com/imneli/holofote/compare/v0.8.1...v0.8.2
[0.8.1]: https://github.com/imneli/holofote/compare/v0.8.0...v0.8.1
[0.8.0]: https://github.com/imneli/holofote/compare/v0.7.0...v0.8.0
[0.7.0]: https://github.com/imneli/holofote/compare/v0.6.1...v0.7.0
[0.6.1]: https://github.com/imneli/holofote/compare/v0.6.0...v0.6.1
[0.6.0]: https://github.com/imneli/holofote/compare/v0.5.0...v0.6.0
[0.5.0]: https://github.com/imneli/holofote/compare/v0.4.1...v0.5.0
[0.1.0]: https://github.com/imneli/holofote/releases/tag/v0.1.0
