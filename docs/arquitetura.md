# Arquitetura

```
           ┌────────────┐   ┌──────────────┐   ┌──────┐
 fontes    │    PNCP    │   │  BrasilAPI   │   │ IBGE │
           │ (contratos │   │ (CNPJ, QSA)  │   │      │
           │  compras)  │   │              │   │      │
           └─────┬──────┘   └──────┬───────┘   └──┬───┘
                 │  ClienteHTTP: retentativa, Retry-After, cache em memória e disco
                 ▼                 ▼              ▼
 modelos   Contrato · Empresa · Socio · Municipio      (pydantic)
                 │
                 ▼
 radar     regras puras ──► alertas ──► ranking ──► Relatorio
                 │
                 ▼
 saídas    CLI (texto/JSON/HTML) · servidor MCP
```

## Princípios

1. **Regras são funções puras** `(contratos, empresas) -> alertas`. Isso deixa cada regra
   fácil de testar e de entender, e permite contribuir sem conhecer a parte de rede.
2. **Toda fonte converte para os modelos comuns.** Uma fonte nova (ex.: Portal da
   Transparência) não muda as regras.
3. **Enriquecer só o necessário.** Consultas caras (como a modalidade de cada compra)
   são feitas apenas para os casos suspeitos.
4. **Transparência sobre lacunas.** O relatório diz o que não conseguiu verificar.

## Coleta e desempenho

`radar/analise.py` só orquestra; o que cada fonte acrescenta aos contratos fica num módulo
de `radar/coleta/` (Receita, CGU, termos aditivos, CMED, ANP, Querido Diário). A análise:

1. baixa os contratos do PNCP (janelas de 31 dias e páginas pedidas juntas, até 3 por vez);
2. roda **ao mesmo tempo** as fontes que as regras pedidas usam. Só uma etapa por vez fala com
   o PNCP (a "fila do PNCP", em `radar/coleta/fila.py`), cada uma com a concorrência de sempre;
   Receita, CGU, Anvisa, ANP e Querido Diário andam enquanto isso. Na análise regional todos
   os órgãos dividem a mesma fila, e a Receita de um órgão anda enquanto o PNCP baixa os
   contratos do seguinte;
3. não consulta o que nenhuma regra pedida usa: cada regra declara se lê o cadastro
   (`@regra(..., cadastro=True)`), e com `--regras` sem nenhuma dessas a BrasilAPI não é
   chamada (o ranking usa o nome do contrato e o grafo fica sem ligações).

Fonte opcional que falha vira aviso no relatório; só a falta dos contratos derruba a análise.
Os limites de cada API (concorrência, pausa em HTTP 429, Retry-After) e o cache em disco
continuam como antes, e pedidos iguais em andamento ao mesmo tempo vão uma vez só à rede.

**Medições** (dezembro de 2026, 90 dias, cache vazio, rede deste ambiente; números agregados).
O PNCP e a BrasilAPI variam muito de uma rodada para outra (a mesma página de contratos levou
de 1 a 30 s; a BrasilAPI responde 429 em rajadas), então os pares foram rodados alternados:

| Análise | Antes | Depois |
| --- | --- | --- |
| `rede --cidade-inteira`, cidade média (5 órgãos, 565 contratos, 272 consultas à Receita) | 347 s e 199 s | 172 s e 234 s |
| ...só o tempo de PNCP nessa rede (parede) | 118 s e 95 s | 19 s e 25 s |
| `radar --regras valor_atipico fracionamento concentracao_fornecedor` (299 contratos, 162 empresas) | 144 s, 180 chamadas à BrasilAPI | 18 s, nenhuma |
| `radar` de uma prefeitura (91 contratos), depois de baixar os contratos | 34 s e 30 s | 21 s e 31 s |

Antes, o tempo era a **soma** das fontes; agora é o da **mais lenta**. O PNCP caiu de 4 a 6
vezes, e a BrasilAPI virou o caminho crítico: nas rodadas medidas, de 100 a 226 s esperando
o limite de requisições (HTTP 429) para 272 CNPJs, contra 9 a 26 s de rede de fato. Para as
capitais da vitrine, com milhares de fornecedores, é aí que está o resto do tempo. Por isso o
cadastro fica **10 dias** no cache em disco: com 7, a vitrine e os vigias (que rodam a cada 7
dias) encontravam o cadastro recém-vencido toda semana e consultavam a Receita de novo quase
inteira. Com 10, a Receita é consultada a cada duas rodadas. O custo é um cadastro até 10 dias
desatualizado: uma baixa ou troca de sócio da última semana pode aparecer só na rodada seguinte.

## Roadmap

O plano de desenvolvimento, dividido em etapas, está em [roadmap.md](roadmap.md).
