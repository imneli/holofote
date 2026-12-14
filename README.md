<p align="center">
  <img src="assets/logo.svg" alt="Holofote — luz sobre o dinheiro público" width="470">
</p>

<p align="center">
  <b>Radar open source de indícios em contratações públicas brasileiras.</b><br>
  Cruza contratos do PNCP com o cadastro da Receita Federal e aponta o que merece atenção, explicando o porquê.
</p>

<p align="center">
  <a href="LICENSE"><img alt="Licença MIT" src="https://img.shields.io/badge/licen%C3%A7a-MIT-f5b301"></a>
  <img alt="Python 3.11+" src="https://img.shields.io/badge/python-3.11%2B-0b1d33">
  <img alt="MCP" src="https://img.shields.io/badge/MCP-servidor-0b1d33">
  <a href="CONTRIBUTING.md"><img alt="Contribuições bem-vindas" src="https://img.shields.io/badge/contribui%C3%A7%C3%B5es-bem--vindas-f5b301"></a>
</p>

---

Todo dia, milhares de contratos públicos são publicados no [PNCP](https://pncp.gov.br). Os dados são abertos, mas ninguém consegue ler tudo. O **Holofote** lê por você e aponta padrões que costumam aparecer em irregularidades: empresas de fachada, sócios em comum entre "concorrentes", compras fatiadas para fugir da licitação e mais.

Ele **não acusa ninguém**. Ele acende a luz onde vale a pena olhar.

## O que ele faz de diferente

Já existem ótimos projetos que *buscam* dados públicos. O Holofote *interpreta* esses dados:

| | |
|---|---|
| 🧩 **Cruza fontes** | Contrato (PNCP) + cadastro da empresa e sócios (Receita) + modalidade da compra |
| 🗺️ **Visão regional** | Cruza várias prefeituras e acha o mesmo grupo de empresas "rodando" entre elas |
| 🕸️ **Rede de relações** | Grafo mostrando quem está ligado a quem por sócios, endereços, telefones e e-mails |
| 🏆 **Ranking de risco** | Um indício isolado vale pouco. Vários indícios de naturezas diferentes no mesmo fornecedor são um padrão |
| 🎯 **Poucos falsos positivos** | Trata MEI à parte, ignora matriz/filial, separa contador de laranja e só aponta fracionamento quando a compra foi mesmo uma dispensa |
| 🧾 **Explica cada alerta** | Toda regra diz o porquê, com as evidências e o link para o contrato original |
| 📊 **Diz o que não viu** | Se alguma consulta falhou, o relatório avisa, em vez de fingir que está tudo limpo |
| 🤖 **Fala com IAs** | Servidor [MCP](https://modelcontextprotocol.io): Claude e outros agentes podem investigar contratos em linguagem natural |

## Exemplo

```console
$ holofote radar 00000000000191 --de 2024-10-01 --ate 2024-11-30 --html relatorio.html

🔦 Holofote — MUNICIPIO EXEMPLO
   01/10/2024 a 30/11/2024
   367 contratos, R$ 643.431,29
   cadastro verificado: 61 de 61 empresas fornecedoras

🏆 Fornecedores com mais indícios
   1. ALFA COMERCIO LTDA — 11 pts (contato_em_comum, socios_em_comum)
   2. BETA SERVICOS LTDA — 11 pts (contato_em_comum, socios_em_comum)

🔴 [socios_em_comum] 2 fornecedores do mesmo órgão com sócio(s) em comum
   ALFA COMERCIO LTDA, BETA SERVICOS LTDA compartilham: FULANA DE TAL.
🟠 [contato_em_comum] 2 fornecedores com mesmo telefone
   ALFA COMERCIO LTDA, BETA SERVICOS LTDA informam à Receita o mesmo telefone.
🟠 [valor_atipico] Valor 61x acima do típico
   Contrato de R$ 39.606,46 na categoria 'Compras', cujo valor típico (mediana) é R$ 644,37.
```

*(Nomes fictícios. O relatório HTML traz o mesmo conteúdo com links para cada contrato no PNCP.)*

## Instalação

Requer Python 3.11+ e [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/imneli/holofote.git
```

```bash
cd holofote && uv sync
```

```bash
uv run holofote radar <CNPJ_DO_ORGAO> --de 2024-01-01 --ate 2024-03-31 --html relatorio.html
```

Para cruzar vários órgãos (ex.: prefeituras vizinhas) atrás de grupos de empresas que atuam em todos eles:

```bash
uv run holofote rede <CNPJ_1> <CNPJ_2> <CNPJ_3> --de 2024-01-01 --ate 2024-03-31 --html regiao.html
```

Dica: o CNPJ do órgão (prefeitura, secretaria, fundo) aparece no próprio PNCP. Rodar de novo é rápido, porque as consultas ficam em cache em `~/.cache/holofote`.

## Usando com IA (MCP)

Adicione o Holofote ao Claude Code:

```bash
claude mcp add holofote -- uvx --from git+https://github.com/imneli/holofote holofote-mcp
```

Ou, em qualquer cliente MCP (Claude Desktop, Cursor...):

```json
{
  "mcpServers": {
    "holofote": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/imneli/holofote", "holofote-mcp"]
    }
  }
}
```

Aí é só perguntar: *"Analise os contratos da prefeitura de Exemplo no último trimestre e me explique os indícios mais fortes."*

| Ferramenta | O que faz |
|---|---|
| `analisar_orgao_publico` | Roda o radar completo e devolve alertas + ranking |
| `analisar_rede_de_orgaos` | Cruza 2 a 15 órgãos atrás de grupos de empresas ligadas |
| `buscar_contratos` | Lista contratos do PNCP por período e órgão |
| `consultar_empresa` | Cadastro de um CNPJ: abertura, capital, situação, sócios |
| `buscar_municipio` | Nome do município → código IBGE |

## Regras do radar

| Regra | O que procura |
|---|---|
| `rede_entre_orgaos` | Grupo de empresas ligadas entre si fornecendo para vários órgãos (análise regional) |
| `socios_em_comum` | "Concorrentes" que são, na verdade, dos mesmos donos |
| `contato_em_comum` | Fornecedores com o mesmo endereço, telefone ou e-mail (ignorando contadores) |
| `fracionamento` | Dispensas fatiadas para ficar abaixo do limite legal (Lei 14.133, art. 75) |
| `mei_acima_do_limite` | MEI recebendo mais que o faturamento anual permitido |
| `situacao_irregular` | Contrato assinado com CNPJ já baixado ou inapto |
| `empresa_recente` | Empresa aberta pouco antes de ser contratada |
| `capital_incompativel` | Contratos muito maiores que o capital social |
| `socio_recente` | Troca de dono pouco antes do contrato |
| `valor_atipico` | Valor muito acima do padrão da categoria (z-score robusto) |
| `concentracao_fornecedor` | Um fornecedor concentrando a maior parte do gasto |

O raciocínio, os limites e os falsos positivos conhecidos de cada regra estão em [docs/regras-do-radar.md](docs/regras-do-radar.md).

## Uso responsável

- **Indício não é prova.** Toda regra tem explicações legítimas possíveis. Confira os documentos originais antes de qualquer conclusão.
- **Não publique acusações** com base apenas nos alertas. Para denúncias, use os canais oficiais: Ministério Público, Tribunal de Contas, CGU e ouvidorias.
- Os dados são públicos (PNCP e Receita Federal), mas envolvem pessoas reais. Trate-os com o cuidado que você gostaria que tivessem com os seus.

## Arquitetura

```
src/holofote/
├── fontes/        conectores: PNCP, BrasilAPI (Receita), IBGE → modelos comuns
├── radar/         regras (funções puras), limites legais, ranking, grafo e análise regional
├── servidor.py    servidor MCP
├── cli.py         linha de comando
└── relatorio_html.py
```

Mais detalhes e o roadmap estão em [docs/arquitetura.md](docs/arquitetura.md).

## Contribua

Dá para ajudar mesmo sem programar muito. Criar uma regra nova é escrever **uma função**. Veja o [CONTRIBUTING.md](CONTRIBUTING.md).

## Fontes de dados

[PNCP](https://pncp.gov.br/api/consulta/swagger-ui/index.html) · [BrasilAPI](https://brasilapi.com.br) (dados abertos da Receita Federal) · [IBGE](https://servicodados.ibge.gov.br/api/docs/localidades)

## Licença

[MIT](LICENSE)
