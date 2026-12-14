"""Regra CNAE x objeto: testada com um cliente falso, sem chamar a API."""

from types import SimpleNamespace

from holofote.radar.ia import Resposta, Veredito, verificar_cnae_objeto


class ClienteFalso:
    """Imita client.beta.messages.parse e registra o que foi pedido."""

    def __init__(self, decidir):
        self.decidir = decidir
        self.chamadas = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(parse=self._parse))

    async def _parse(self, **kw):
        self.chamadas.append(kw)
        import json

        fichas = json.loads(kw["messages"][0]["content"].split("\n", 1)[1])
        vereditos = [self.decidir(f) for f in fichas]
        return SimpleNamespace(stop_reason="end_turn", parsed_output=Resposta(vereditos=vereditos))


def _oficina_vendendo_remedio(f):
    if "MECANICA" in f["razao_social"]:
        return Veredito(
            cnpj=f["cnpj"],
            compativel="nao",
            motivo="Oficina mecânica vendeu medicamentos.",
            contratos_fora_do_ramo=[f["contratos"][0]["id"], "ID-INVENTADO"],
        )
    return Veredito(cnpj=f["cnpj"], compativel="sim", motivo="Cabe no ramo.")


def _cenario(contrato, empresa):
    oficina = empresa(
        "11222333000181",
        razao_social="OFICINA MECANICA LTDA",
        cnae_principal="Manutenção e reparação de veículos",
        cnae_codigo="4520001",
    )
    farmacia = empresa(
        "44555666000181",
        razao_social="FARMACIA BOA LTDA",
        cnae_principal="Comércio varejista de produtos farmacêuticos",
        cnae_codigo="4771701",
    )
    contratos = [
        contrato(fornecedor_documento=oficina.cnpj, objeto="Medicamentos", valor_global=80_000),
        contrato(fornecedor_documento=farmacia.cnpj, objeto="Medicamentos", valor_global=5_000),
    ]
    return contratos, {oficina.cnpj: oficina, farmacia.cnpj: farmacia}


async def test_alerta_so_para_fora_do_ramo_e_ignora_ids_inventados(contrato, empresa, tmp_path):
    contratos, empresas = _cenario(contrato, empresa)
    cliente = ClienteFalso(_oficina_vendendo_remedio)
    alertas, resumo = await verificar_cnae_objeto(
        contratos, empresas, cliente=cliente, cache=tmp_path
    )
    assert len(alertas) == 1
    a = alertas[0]
    assert a.regra == "cnae_incompativel" and a.fornecedores == ["11222333000181"]
    assert a.contratos == [contratos[0].id]  # o id inventado pelo modelo foi descartado
    assert resumo.avaliados == 2 and resumo.nao_avaliados == []
    pedido = cliente.chamadas[0]
    assert pedido["fallbacks"] == "default"
    assert "dados" in pedido["system"]  # instrução contra prompt injection


async def test_cache_evita_pagar_duas_vezes(contrato, empresa, tmp_path):
    contratos, empresas = _cenario(contrato, empresa)
    cliente = ClienteFalso(_oficina_vendendo_remedio)
    await verificar_cnae_objeto(contratos, empresas, cliente=cliente, cache=tmp_path)
    alertas, _ = await verificar_cnae_objeto(contratos, empresas, cliente=cliente, cache=tmp_path)
    assert len(cliente.chamadas) == 1
    assert len(alertas) == 1


async def test_limite_de_fornecedores_e_lotes(contrato, empresa, tmp_path):
    contratos, empresas = _cenario(contrato, empresa)
    cliente = ClienteFalso(_oficina_vendendo_remedio)
    alertas, resumo = await verificar_cnae_objeto(
        contratos, empresas, cliente=cliente, cache=tmp_path, max_fornecedores=1
    )
    # só o de maior valor (a oficina) é avaliado; a farmácia é declarada como não avaliada
    assert resumo.nao_avaliados == ["44555666000181"]
    assert len(alertas) == 1


async def test_recusa_do_modelo_vira_nao_avaliado(contrato, empresa, tmp_path):
    contratos, empresas = _cenario(contrato, empresa)

    class Recusa(ClienteFalso):
        async def _parse(self, **kw):
            self.chamadas.append(kw)
            return SimpleNamespace(stop_reason="refusal", parsed_output=None)

    cliente = Recusa(None)
    alertas, resumo = await verificar_cnae_objeto(
        contratos, empresas, cliente=cliente, cache=tmp_path
    )
    assert alertas == []
    assert sorted(resumo.nao_avaliados) == sorted(empresas)
