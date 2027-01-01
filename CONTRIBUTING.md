# Como contribuir

Que bom que você quer ajudar! O Holofote é feito para ser fácil de contribuir, mesmo
para quem está começando.

## Preparando o ambiente

```bash
git clone https://github.com/imneli/holofote.git
```

```bash
cd holofote && uv sync
```

```bash
uv run pre-commit install
```

Isso faz o `ruff` arrumar a formatação sozinho antes de cada commit, para o CI não reclamar.

```bash
uv run pytest
```

```bash
uv run ruff check . && uv run ruff format --check .
```

Para ver o relatório na hora, sem internet e sem dados reais (útil ao mexer no visual):

```bash
uv run holofote demo --html demo.html
```

## Formas de ajudar

- **Criar uma regra nova:** veja [docs/regras-do-radar.md](docs/regras-do-radar.md). Uma
  regra é uma função pura e não precisa mexer em rede nem em banco.
- **Reportar falso positivo:** abra uma issue explicando o caso (sem expor nomes de
  pessoas, se possível). Falsos positivos são a principal coisa a melhorar.
- **Adicionar uma fonte de dados:** crie um conector em `src/holofote/fontes/` que
  converta a resposta da API para os modelos de `modelos.py`.
- **Documentação e traduções.**

## Regras do jogo

1. Todo código novo vem com testes. Para regras do radar: um caso que dispara **e** um
   parecido que **não** deve disparar.
2. Testes não acessam a internet: use `respx` para simular as APIs.
3. Escreva código e mensagens em português. O projeto é para o público brasileiro.
4. Nunca coloque dados reais de pessoas em testes, exemplos ou issues. Use dados fictícios.

## Fluxo

1. Abra (ou comente) uma issue dizendo no que vai trabalhar.
   Nas issues marcadas como `good first issue` ou `help wanted`, um comentário como "vou
   pegar esta" já atribui a issue a você.
2. Crie um branch, faça commits pequenos e abra um PR explicando o que mudou e por quê.
3. O CI roda testes e lint. Com tudo verde, alguém revisa.
