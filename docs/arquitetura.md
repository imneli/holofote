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

O plano de desenvolvimento, dividido em etapas, está em [roadmap.md](roadmap.md).
