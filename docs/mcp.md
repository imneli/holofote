# Configurando o Holofote em clientes MCP

O Holofote oferece um servidor MCP (Model Context Protocol) que permite
a assistentes de IA consultar dados públicos brasileiros e analisar
contratações governamentais usando linguagem natural.

Este guia explica como conectar o servidor ao Claude Desktop,
Claude Code, Cursor e VS Code.

## 1. Pré-requisitos

Antes de começar, instale:

- [uv](https://docs.astral.sh/uv/getting-started/installation/):
  gerenciador de pacotes e execução de ferramentas Python.
- Um dos clientes compatíveis: Claude Desktop, Claude Code,
  Cursor ou Visual Studio Code.

Confira se o `uv` está disponível no terminal:

```bash
uv --version
```

## 2. Comando do servidor

O Holofote pode ser executado diretamente pelo `uvx`, sem precisar
clonar o repositório ou instalar o pacote manualmente:

```bash
uvx --from holofote holofote-mcp
```

O servidor utiliza o transporte `stdio`, no qual o próprio cliente
inicia o processo localmente.

## 3. Claude Desktop

Abra as configurações do Claude Desktop e localize o arquivo
`claude_desktop_config.json`.

Caminhos por sistema operacional:

| Sistema | Caminho |
|---|---|
| Windows | `%APPDATA%\Claude\claude_desktop_config.json` |
| macOS | `~/Library/Application Support/Claude/claude_desktop_config.json` |


Adicione a seguinte configuração:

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

Se já existir a chave `mcpServers`, adicione apenas a entrada
`holofote`, preservando os outros servidores.

Salve o arquivo e reinicie completamente o Claude Desktop.

## 4. Claude Code

No terminal, execute:

```bash
claude mcp add holofote -- uvx --from holofote holofote-mcp
```

Para verificar a conexão:

```bash
claude mcp list
```

Dentro de uma sessão do Claude Code, também é possível usar
o comando `/mcp` para consultar o estado dos servidores.

## 5. Cursor

O Cursor permite configurar servidores MCP por projeto ou globalmente.

- **Por projeto:** `.cursor/mcp.json`, na raiz do projeto.
- **Globalmente:** `~/.cursor/mcp.json` no macOS/Linux ou
  `%USERPROFILE%\.cursor\mcp.json` no Windows.

Crie ou edite o arquivo escolhido e adicione:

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

Salve o arquivo e verifique a conexão na seção MCP das configurações
do Cursor.

## 6. Visual Studio Code

No VS Code, abra a paleta de comandos (`Ctrl+Shift+P` ou
`Cmd+Shift+P` no macOS).

Procure por **Chat: Open Customizations** e abra a seção
**MCP Servers**. Selecione **Add Server** e escolha o destino
da configuração:

- **Copilot Global:** disponibiliza o servidor em todos os workspaces.
- **Workspace:** salva a configuração em `.mcp.json` na raiz
  do projeto atual.

Em seguida, configure:

- Tipo: `stdio`
- Nome: `holofote`
- Comando: `uvx`
- Argumentos: `--from holofote holofote-mcp`

Para configuração manual compartilhada com o workspace, também é
possível criar `.mcp.json` na raiz do projeto:

```json
{
  "mcpServers": {
    "holofote": {
      "type": "stdio",
      "command": "uvx",
      "args": ["--from", "holofote", "holofote-mcp"]
    }
  }
}
```

Salve a configuração e verifique se o servidor aparece na seção
MCP Servers do VS Code.

## 7. Testando o Holofote

Depois de conectar o servidor, experimente perguntas como:

1. "Quais contratos a prefeitura de Uberlândia publicou nos
   últimos 30 dias?"

2. "Analise os contratos de uma prefeitura e explique os indícios
   mais fortes encontrados."

3. "Como posso consultar as sanções registradas para uma empresa
   nos órgãos públicos brasileiros?"

O cliente deverá identificar e utilizar as ferramentas do Holofote
adequadas à solicitação.

## 8. Solução de problemas

**O servidor não aparece no cliente**

- Confira se o `uv` está instalado e se o diretório que contém
  `uvx` está disponível no PATH do sistema.
- No Windows, o caminho padrão de instalação do `uvx.exe` pode ser
  `%USERPROFILE%\.local\bin\uvx.exe`.
- Se o comando funcionar no PowerShell, mas não no cliente de IA,
  verifique o PATH e reinicie completamente o cliente.
- Confira a sintaxe JSON e as vírgulas do arquivo de configuração.

**O servidor não inicia**

Confira se o comando está disponível no terminal: `uvx --version`.

Para testar a inicialização, execute
`uvx --from holofote holofote-mcp`.

Como o servidor utiliza `stdio`, ele pode permanecer em execução
aguardando a conexão de um cliente MCP. Isso é esperado.

Se ocorrer um erro, confira a mensagem exibida e verifique sua
conexão com a internet, necessária para baixar o pacote na primeira execução.

**As ferramentas não aparecem**

Verifique se o cliente está conectado ao servidor e consulte
os logs ou a saída de diagnóstico disponibilizados pelo cliente.


## 9. Uso responsável

O Holofote identifica indícios em contratações públicas, não provas
de irregularidades.

Ao apresentar resultados, a IA deve deixar essa distinção clara
e indicar as fontes e os links dos contratos para conferência.
