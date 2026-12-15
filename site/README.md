# Vitrine pública

https://imneli.github.io/holofote/ é atualizada sozinha toda segunda-feira pelo workflow
[`vitrine.yml`](../.github/workflows/vitrine.yml):

1. analisa cada cidade de [`cidades.json`](cidades.json), uma de cada vez (para não bater no
   PNCP ao mesmo tempo), comparando com a semana anterior;
2. guarda **só os números** da semana em `<slug>/historico.jsonl` na branch `gh-pages` e gera a
   página da cidade;
3. refaz a página de entrada e publica.

O relatório completo, que tem nomes de empresas e pessoas, nunca vai para o repositório: fica
só no cache do GitHub Actions, para a comparação da semana seguinte.

Para incluir uma cidade, acrescente uma entrada em `cidades.json`. Use `"cidade_inteira": true`
em capitais onde cada secretaria publica com CNPJ próprio. Ao salvar o arquivo, a vitrine roda
na hora.
