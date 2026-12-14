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

## Roadmap

### Próximos passos
- [ ] Comparar valores por **objeto semelhante** (embeddings), não só por categoria
- [ ] **CNAE × objeto**: oficina mecânica vendendo medicamento (classificação com IA)
- [x] Ranking **entre órgãos**: o mesmo grupo de empresas aparecendo em vários municípios
- [ ] Descobrir automaticamente os órgãos de um município/região (a busca por nome do
      PNCP ignora o filtro; hoje é preciso informar os CNPJs)
- [x] **Grafo** de fornecedores, sócios e endereços no relatório HTML
- [ ] Fonte: **Querido Diário** (diários oficiais municipais) para achar aditivos e nomeações
- [ ] Fonte: **CEIS/CNEP** (empresas inidôneas e punidas) via Portal da Transparência
- [ ] Publicação no PyPI

### Boas primeiras contribuições
- Atualizar os limites de dispensa do ano em `radar/limites.py`
- Melhorar mensagens dos alertas
- Testes com casos reais anonimizados
