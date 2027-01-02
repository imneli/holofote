"""Explicação de cada alerta: o que a regra verifica, de onde vieram os dados e como conferir.

Um indício só serve se quem lê consegue conferir sozinho. Para cada regra do radar, este
módulo guarda, num lugar só:

- o que a regra verifica e por que isso merece atenção (sem acusar ninguém);
- o caminho dos dados: de que fonte pública veio cada número;
- o que conferir nos documentos e as explicações alternativas mais comuns (os falsos
  positivos conhecidos, os que a regra já descarta e os que não descarta);
- o próximo passo: o pedido de acesso à informação (`holofote lai`) com o número do alerta.

Os links apontam só para sites oficiais (gov.br) e para o Querido Diário, onde estão os
diários oficiais das cidades. O raciocínio completo de cada regra está em
docs/regras-do-radar.md; aqui fica o resumo para quem vai conferir.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from urllib.parse import urlparse

from holofote.lai import alertas_numerados, documentos, link_contrato
from holofote.modelos import Alerta, Relatorio, RelatorioRegional
from holofote.radar.regras import nome_regra
from holofote.util import formatar_cnpj, formatar_reais


@dataclass(frozen=True)
class Fonte:
    nome: str
    descricao: str
    url: str


FONTES: dict[str, Fonte] = {
    "pncp": Fonte(
        "PNCP",
        "Portal Nacional de Contratações Públicas: contratos, compras, itens e termos aditivos",
        "https://pncp.gov.br",
    ),
    "receita": Fonte(
        "Receita Federal",
        "cadastro do CNPJ: abertura, situação, capital, sócios, endereço e contatos, "
        "lido dos dados abertos da Receita pela BrasilAPI",
        "https://solucoes.receita.fazenda.gov.br/Servicos/cnpjreva/Cnpjreva_Solicitacao.asp",
    ),
    "cgu": Fonte(
        "CGU",
        "Cadastros de empresas punidas (CEIS e CNEP), no Portal da Transparência",
        "https://portaldatransparencia.gov.br/sancoes/consulta",
    ),
    "cmed": Fonte(
        "Anvisa/CMED",
        "lista de preços máximos de medicamentos (Preço Fábrica)",
        "https://www.gov.br/anvisa/pt-br/assuntos/medicamentos/cmed/precos",
    ),
    "anp": Fonte(
        "ANP",
        "Levantamento de Preços de Combustíveis, série histórica mensal",
        "https://www.gov.br/anp/pt-br/assuntos/precos-e-defesa-da-concorrencia/precos/"
        "precos-revenda-e-de-distribuicao-combustiveis/serie-historica-do-levantamento-de-precos",
    ),
    "querido_diario": Fonte(
        "Querido Diário",
        "texto dos diários oficiais das cidades (Open Knowledge Brasil)",
        "https://queridodiario.ok.org.br",
    ),
    "tse": Fonte(
        "TSE",
        "prestação de contas das campanhas (doações recebidas) e resultado das eleições, nos "
        "dados abertos do Tribunal Superior Eleitoral",
        "https://divulgacandcontas.tse.jus.br/divulga/",
    ),
    "tcesp": Fonte(
        "TCE-SP",
        "despesas dos municípios paulistas enviadas ao Audesp (empenhos, liquidações e "
        "pagamentos), nos dados abertos do Tribunal de Contas do Estado de São Paulo",
        "https://transparencia.tce.sp.gov.br/conjunto-de-dados",
    ),
    "ibge": Fonte(
        "IBGE/CONCLA",
        "descrição oficial das atividades econômicas (CNAE)",
        "https://concla.ibge.gov.br/busca-online-cnae.html",
    ),
}
"""As fontes públicas do radar, com a página oficial de cada uma."""


@dataclass(frozen=True)
class Guia:
    """O que dizer sobre uma regra a quem vai conferir um alerta dela."""

    verifica: str
    por_que: str
    caminho: tuple[tuple[str, str], ...]
    """(dado, chave em FONTES): de onde veio cada número do alerta."""
    conferir: tuple[str, ...]
    alternativas: tuple[str, ...]


_CONTRATOS = ("Contratos, datas, valores e órgão contratante", "pncp")

GUIAS: dict[str, Guia] = {
    "empresa_recente": Guia(
        verifica="Se a empresa foi aberta pouco tempo (menos de 180 dias) antes de assinar "
        "o contrato.",
        por_que="Uma empresa muito nova tem pouco histórico para comprovar que consegue "
        "entregar o que foi contratado. Às vezes ela é aberta só para aquela contratação.",
        caminho=(_CONTRATOS, ("Data de abertura e enquadramento como MEI", "receita")),
        conferir=(
            "Abrir o contrato no PNCP e ver o objeto e o valor.",
            "Consultar o CNPJ na Receita e conferir a data de abertura.",
            "Ver nos documentos de habilitação se a empresa apresentou atestados de "
            "capacidade técnica e de quem.",
            "Conferir se o objeto foi de fato entregue (notas fiscais, comprovantes).",
        ),
        alternativas=(
            "MEI aberto para um serviço pontual, como artistas e oficineiros em eventos (por "
            "isso a severidade é baixa para MEI).",
            "Empresa nova de quem já atuava no ramo como pessoa física ou noutra empresa.",
            "Filial ou empresa reorganizada (troca de CNPJ por fusão ou cisão).",
        ),
    ),
    "capital_incompativel": Guia(
        verifica="Se a soma dos contratos é muitas vezes (20 ou mais) maior que o capital "
        "social que a empresa declarou à Receita.",
        por_que="O capital social é uma medida do porte que a empresa declara ter. Contratos "
        "muito acima dele pedem atenção à capacidade econômica de quem foi contratado.",
        caminho=(_CONTRATOS, ("Capital social", "receita")),
        conferir=(
            "Consultar o CNPJ na Receita e conferir o capital social.",
            "Ver se o edital exigia capital mínimo, patrimônio líquido ou garantia, e o que a "
            "empresa apresentou.",
            "Somar os contratos no PNCP: o valor contratado pode não ter sido todo pago. Em "
            "empenhos, somar o valor de cada nota de empenho, não o total da compra.",
            "Em credenciamento, ler a cláusula de valor do contrato: o valor publicado pode ser "
            "o de todos os credenciados juntos.",
        ),
        alternativas=(
            "Prestadoras de serviço costumam ter capital baixo e faturamento alto de forma "
            "legítima.",
            "Capital desatualizado na Receita: muitas empresas não registram aumentos.",
            "Credenciamento publicado com o valor total, dividido entre os credenciados. A "
            "regra já desconta quando os dados do PNCP mostram isso, mas nem sempre mostram.",
            "A regra já ignora MEI e somas abaixo de R$ 50 mil.",
        ),
    ),
    "mei_acima_do_limite": Guia(
        verifica="Se um MEI tem, num único ano e num único órgão, contratos acima do "
        "faturamento máximo permitido ao MEI (LC 123/2006, art. 18-A).",
        por_que="Um MEI que fatura acima do limite deveria ter mudado de enquadramento. Pode "
        "ser só um erro de enquadramento, ou uma empresa de fachada para outra.",
        caminho=(_CONTRATOS, ("Enquadramento como MEI", "receita")),
        conferir=(
            "Consultar o CNPJ na Receita e ver se continua como MEI.",
            "Conferir quanto foi de fato pago (empenhos e pagamentos), não só contratado.",
            "Ver se os contratos são do mesmo ano ou se o valor se estende por vários anos.",
            "Em credenciamento, ler a cláusula de valor do contrato: o valor publicado pode ser "
            "o de todos os credenciados juntos.",
        ),
        alternativas=(
            "Valor contratado não é valor pago: contratos podem ser executados só em parte.",
            "Contrato de vários anos com a vigência errada no PNCP (a regra já conta só um ano "
            "quando a vigência passa de 12 meses).",
            "Credenciamento publicado com o valor total, dividido entre os credenciados. A "
            "regra já desconta quando os dados do PNCP mostram isso, mas nem sempre mostram.",
            "Empresa que já saiu do MEI e a base consultada ainda não atualizou.",
        ),
    ),
    "situacao_irregular": Guia(
        verifica="Se o contrato foi assinado quando o CNPJ da empresa já estava baixado, "
        "inapto, suspenso ou nulo na Receita.",
        por_que="Um CNPJ nessa situação não deveria passar pela habilitação, que exige "
        "comprovar a regularidade da empresa na data da contratação.",
        caminho=(_CONTRATOS, ("Situação cadastral e data da situação", "receita")),
        conferir=(
            "Consultar o CNPJ na Receita e conferir a situação e a data em que ela começou.",
            "Ver no processo a certidão de regularidade juntada e a data em que foi emitida.",
            "Conferir se houve pagamentos depois da data da situação.",
        ),
        alternativas=(
            "Situação reativada depois (a Receita mostra só a atual e a data dela).",
            "Data do contrato publicada errada no PNCP.",
            "A regra já ignora empresas que fecharam depois do contrato, o que é comum.",
        ),
    ),
    "socio_recente": Guia(
        verifica="Se um sócio entrou numa empresa já estabelecida (com mais de 1 ano) menos de "
        "90 dias antes de ela ser contratada.",
        por_que="Sozinho é um sinal fraco, mas uma troca de sócios logo antes de um contrato "
        "pode indicar a compra de uma empresa pronta para participar de licitações.",
        caminho=(_CONTRATOS, ("Sócios e data de entrada de cada um", "receita")),
        conferir=(
            "Consultar o quadro de sócios na Receita.",
            "Ver o contrato social e as alterações juntados ao processo.",
            "Cruzar o nome do sócio com os demais fornecedores do órgão.",
            "Se o alerta fala em mudança de tipo societário: pedir na Junta Comercial a "
            "certidão simplificada ou a ficha cadastral, que mostram a transformação (de "
            "empresário individual ou MEI para sociedade limitada) e quem era o dono antes.",
            "Ver com que nomes o CNPJ aparece em contratos antigos no PNCP: o mesmo nome sem "
            "LTDA indica mudança de tipo; o nome de outra pessoa indica venda da empresa.",
        ),
        alternativas=(
            "Mudança de tipo societário: o empresário individual e o MEI não têm quadro de "
            "sócios na Receita, e o dono passa a constar nele na data em que a empresa vira "
            "sociedade limitada. A Receita mostra só o tipo atual, não o anterior.",
            "Sucessão familiar ou entrada de um sócio para capitalizar a empresa.",
            "A regra já ignora diretores e conselheiros, que não são sócios de fato.",
        ),
    ),
    "socios_em_comum": Guia(
        verifica="Se fornecedores diferentes do mesmo órgão têm pelo menos uma pessoa em comum "
        "no quadro de sócios e administradores (mesmo nome e mesmo trecho visível do CPF), e "
        "se ela já estava nas empresas quando os contratos foram assinados.",
        por_que="Empresas do mesmo dono disputando a mesma licitação não concorrem de "
        "verdade: a disputa pode ter sido só de fachada.",
        caminho=(_CONTRATOS, ("Sócios, qualificação e data de entrada de cada um", "receita")),
        conferir=(
            "Consultar o quadro de sócios de cada CNPJ na Receita: a qualificação de cada pessoa "
            "(sócio, administrador, diretor, presidente) e a data de entrada.",
            "Comparar a data de entrada com a data dos contratos e da sessão da licitação: se a "
            "pessoa entrou depois, as empresas não eram ligadas quando disputaram.",
            "Ver na ata da sessão e no mapa de lances se as empresas disputaram o mesmo processo.",
            "Comparar as propostas: mesmo formato, mesmos erros, valores em escada.",
            "Para saber quem estava no quadro numa data passada, pedir na Junta Comercial a "
            "ficha cadastral ou as alterações do contrato social.",
        ),
        alternativas=(
            "Grupos econômicos legítimos, sobretudo grandes empresas e seguradoras.",
            "Homônimos: o CPF da Receita vem mascarado, então nome igual pode ser outra pessoa.",
            "Empresas que nunca disputaram o mesmo processo (cada uma num objeto diferente).",
            "Administrador ou dirigente em comum não é dono em comum: associações e cooperativas "
            "não têm sócios, e administrador contratado pode gerir mais de uma empresa. A regra "
            "dá severidade menor a esses casos.",
            "Vínculo formado depois dos contratos: a regra já rebaixa para baixa e diz isso.",
            "A regra já ignora matriz e filial (mesmo CNPJ raiz).",
        ),
    ),
    "contato_em_comum": Guia(
        verifica="Se fornecedores diferentes do mesmo órgão declararam à Receita o mesmo "
        "endereço, telefone ou e-mail.",
        por_que="Empresas que dividem endereço ou contato podem ser, na prática, a mesma "
        "operação, e aí a concorrência entre elas pode não ser real.",
        caminho=(_CONTRATOS, ("Endereço, telefone, e-mail e ramo (CNAE)", "receita")),
        conferir=(
            "Consultar o cadastro de cada CNPJ na Receita e conferir o dado em comum.",
            "Ver se as empresas disputaram o mesmo processo (ata e mapa de lances).",
            "Procurar o endereço num mapa: prédio comercial, casa, galpão?",
        ),
        alternativas=(
            "Empresas no mesmo prédio comercial ou galpão.",
            "Escritório de contabilidade que registra o próprio contato (a regra já ignora "
            "contatos de mais de 4 fornecedores).",
            "A regra já ignora endereço sem número, telefones de preenchimento, matriz e "
            "filial, salas diferentes do mesmo prédio, e telefone ou e-mail entre empresas "
            "de ramos diferentes.",
        ),
    ),
    "fracionamento": Guia(
        verifica="Se a mesma unidade gestora do órgão fez duas ou mais dispensas separadas com "
        "o mesmo fornecedor, na mesma categoria e no mesmo ano, cada uma abaixo do limite de "
        "dispensa (Lei 14.133/2021, art. 75), mas que somadas passam do limite.",
        por_que="Dividir uma compra em partes menores pode evitar a licitação, que seria "
        "obrigatória para o valor total.",
        caminho=(
            _CONTRATOS,
            ("Modalidade da compra de origem (dispensa ou não)", "pncp"),
            ("Limite de dispensa do ano (decreto de atualização, em radar/limites.py)", "pncp"),
        ),
        conferir=(
            "Abrir cada contrato no PNCP e ver se os objetos são da mesma natureza (material "
            "hospitalar e medicamento podem não ser).",
            "Ver a justificativa de cada dispensa e as datas: foram previsíveis juntas?",
            "Consultar o plano de contratações anual do órgão.",
        ),
        alternativas=(
            'A categoria do PNCP ("Compras", "Serviços") é ampla: objetos diferentes podem '
            "cair na mesma.",
            "Necessidades que surgiram em momentos diferentes e não eram previsíveis.",
            "A regra soma por unidade do órgão no PNCP (a unidade gestora da lei). Se a "
            "prefeitura cadastra tudo numa unidade só, fundos com gestão própria continuam "
            "somados.",
            "A regra já descarta pregões, concorrências (como empenhos de registro de "
            "preços) e dispensas que não são por valor (emergência, por exemplo); com a "
            "modalidade não verificada, o alerta é de severidade baixa.",
        ),
    ),
    "concentracao_fornecedor": Guia(
        verifica="Se um único fornecedor ficou com metade ou mais do valor contratado pelo "
        "órgão no período (com pelo menos 10 contratos).",
        por_que="Concentração alta pode indicar pouca concorrência nas licitações, ou "
        "editais que favorecem uma empresa.",
        caminho=(_CONTRATOS,),
        conferir=(
            "Listar os processos com esse fornecedor e ver a modalidade de cada um.",
            "Ver nas atas quantas empresas participaram de cada disputa.",
            "Comparar com órgãos parecidos: o mercado local tem outros fornecedores?",
        ),
        alternativas=(
            "Serviços com poucos fornecedores possíveis (energia, água, coleta de lixo, "
            "planos de saúde, softwares de gestão).",
            "Um contrato grande e legítimo no período, como uma obra, domina a soma.",
        ),
    ),
    "valor_atipico": Guia(
        verifica="Se o valor do contrato está muito fora do padrão dos outros contratos da "
        "mesma categoria no órgão (comparação estatística robusta, com pelo menos 8 "
        "contratos na categoria).",
        por_que="Um valor muito acima do padrão pode ser sobrepreço, mas também um objeto "
        "maior. É um convite a olhar a pesquisa de preços.",
        caminho=(_CONTRATOS, ("Categoria do contrato (classificação do PNCP)", "pncp")),
        conferir=(
            "Abrir o contrato no PNCP e ver o objeto, a quantidade e o prazo.",
            "Ver a pesquisa de preços que embasou o valor estimado (Lei 14.133/2021, art. 23).",
            "Comparar com contratos de objeto parecido em outros órgãos.",
            "Em empenho, conferir o valor na nota de empenho: há órgãos que repetem em cada "
            "empenho o total da compra no PNCP.",
        ),
        alternativas=(
            "Categorias amplas misturam itens baratos e caros (a categoria do PNCP não é o "
            "objeto).",
            "Contrato de vários anos ou de vários lotes comparado com contratos menores.",
            "Erro de digitação no valor publicado no PNCP.",
            "Empenho publicado com o total da compra. A regra já usa o valor inicial quando "
            "vários empenhos do mesmo fornecedor repetem o total, mas não quando o total "
            "aparece num empenho só.",
        ),
    ),
    "rede_entre_orgaos": Guia(
        verifica="Se um grupo de empresas ligadas por sócio, endereço, telefone ou e-mail "
        "fornece para mais de um órgão da região.",
        por_que="Atuar em várias cidades é legal. O que pesa é empresas do mesmo grupo "
        "aparecerem como concorrentes no mesmo órgão, e esse padrão se repetir de "
        "prefeitura em prefeitura.",
        caminho=(
            ("Contratos de cada órgão, datas e valores", "pncp"),
            ("Sócios, endereço e contatos de cada empresa", "receita"),
        ),
        conferir=(
            "Consultar o cadastro de cada CNPJ na Receita e conferir a ligação.",
            "Ver, em cada órgão, se as empresas do grupo disputaram o mesmo processo (atas e "
            "mapas de lances).",
            "Fazer um pedido de acesso à informação para cada órgão envolvido.",
        ),
        alternativas=(
            "Grupos econômicos legítimos com atuação regional.",
            "Ligação por um contato em comum que não é da empresa (escritório de contabilidade, "
            "despachante).",
        ),
    ),
    "empresa_punida": Guia(
        verifica="Se o contrato foi assinado enquanto a empresa cumpria uma punição que "
        "impede contratar com o governo, registrada no CEIS ou no CNEP (CGU).",
        por_que="Uma empresa punida com impedimento, suspensão ou inidoneidade não pode ser "
        "contratada enquanto a punição vale para aquele órgão. Quando o alcance é toda a "
        "administração, a vedação é objetiva.",
        caminho=(
            _CONTRATOS,
            ("Punição: cadastro, categoria, alcance, período e órgão que puniu", "cgu"),
        ),
        conferir=(
            "Abrir a sanção no Portal da Transparência e conferir as datas e o alcance.",
            "Ver se a punição foi suspensa por decisão judicial (a lista pode demorar a "
            "atualizar).",
            "Ver no processo se o órgão consultou o CEIS e o CNEP na habilitação, e quando.",
        ),
        alternativas=(
            "Punição de outro ente que vale só para quem puniu (o alerta diz qual é a dúvida "
            "de alcance).",
            "Punição suspensa na Justiça antes da assinatura.",
            "Punição aplicada a outro estabelecimento da mesma empresa (o alerta cai um nível "
            "e diz qual CNPJ foi punido).",
        ),
    ),
    "combustivel_acima_da_anp": Guia(
        verifica="Se gasolina, etanol ou diesel foi comprado por litro a um preço bem acima "
        "(mais de 10%) do posto mais caro que a ANP pesquisou na cidade (ou no estado) na "
        "mesma época.",
        por_que="O preço da ANP é uma referência pública e externa. Pagar muito acima do posto "
        "mais caro da região pede uma justificativa no processo.",
        caminho=(
            ("Itens da compra, preço homologado por litro e quantidades", "pncp"),
            ("Preço médio e máximo dos postos, por mês e cidade (ou estado)", "anp"),
        ),
        conferir=(
            "Abrir o contrato e a compra no PNCP e conferir o item, a unidade e o preço por litro.",
            "Conferir na série da ANP o preço máximo do mês e da cidade (ou do estado).",
            "Ver no edital as condições: entrega em tanque, zona rural, prazo de pagamento.",
            "Comparar com as notas fiscais de abastecimento.",
        ),
        alternativas=(
            "Entrega em tanque na zona rural ou pagamento a prazo longo, que encarecem o litro.",
            "Cidade que a ANP não pesquisa: a referência é o posto mais caro do estado (o "
            "alerta cai um nível).",
            "A regra já ignora cartão combustível e gerenciamento de frota, itens fora de "
            "litro e preços que parecem erro de unidade.",
        ),
    ),
    "aditivo_acima_do_limite": Guia(
        verifica="Se o contrato cresceu por termos aditivos de acréscimo além do limite da "
        "Lei 14.133/2021 (art. 125): 25% do valor inicial atualizado, ou 50% em reforma de "
        "edifício ou de equipamento.",
        por_que="Passar do limite legal é um indício objetivo: acima dele, o caminho previsto "
        "na lei seria uma nova contratação.",
        caminho=(
            ("Valor inicial do contrato", "pncp"),
            ("Termos aditivos: tipo, texto, valor acrescido e prazo", "pncp"),
        ),
        conferir=(
            "Abrir os termos aditivos do contrato no PNCP e ver o que cada um alterou.",
            "Ver se algum aditivo somado é, na verdade, reajuste, repactuação ou reequilíbrio "
            "de preços.",
            "Ver se algum é prorrogação (renovação anual de serviço contínuo).",
            "Conferir o valor inicial: o órgão pode ter publicado o valor errado na assinatura.",
        ),
        alternativas=(
            "Renovação anual publicada só como acréscimo (a regra já descarta a maioria, mas "
            "não todas).",
            "Valor inicial publicado errado e nunca retificado.",
            "Acréscimo qualitativo (mudança de projeto), que a lei trata de outro jeito.",
            "Credenciamento, em que o valor é só uma estimativa da demanda (o alerta cai um "
            "nível).",
        ),
    ),
    "remedio_acima_do_teto_cmed": Guia(
        verifica="Se um remédio (comprimido, cápsula ou drágea) foi comprado acima do preço "
        "máximo fixado pela CMED, a câmara de preços de medicamentos da Anvisa.",
        por_que="O teto da CMED é uma tabela oficial, e vender ao governo acima dele não é "
        "permitido. A regra usa o teto mais folgado possível (Preço Fábrica, maior ICMS, o "
        "maior entre todas as apresentações), para não apontar à toa.",
        caminho=(
            ("Itens da compra, descrição, unidade e preço homologado", "pncp"),
            ("Preço Fábrica de cada apresentação do medicamento", "cmed"),
        ),
        conferir=(
            "Abrir a compra no PNCP e conferir a descrição, a unidade e o preço do item.",
            "Procurar o princípio ativo e a dose na lista da CMED (mesmo mês e coluna do alerta).",
            "Ver na ata e na proposta se o preço é por comprimido ou por caixa.",
            "Comparar com as notas fiscais de entrega.",
        ),
        alternativas=(
            "Erro de cadastro no PNCP: unidade errada ou preço da caixa lançado como unitário "
            "(a explicação mais comum).",
            "Produto diferente do que a descrição sugere (liberação modificada, associação).",
            "A regra já ignora soluções, ampolas, cremes e preços 3 vezes acima do teto ou "
            "mais, que quase sempre são erro de unidade.",
        ),
    ),
    "publicacao_atrasada": Guia(
        verifica="Se os contratos do órgão foram divulgados no PNCP dentro do prazo do art. 94 "
        "da Lei 14.133/2021: 20 dias úteis depois da assinatura quando houve licitação e 10 na "
        "contratação direta (dispensa ou inexigibilidade).",
        por_que="A divulgação no PNCP é condição para o contrato valer, e o atraso deixa a "
        "contratação fora do alcance do controle público nesse tempo. A falha, se confirmada, é "
        "do órgão: o alerta não pesa no ranking de nenhum fornecedor.",
        caminho=(("Data de assinatura, data de publicação e modalidade de cada contrato", "pncp"),),
        conferir=(
            "Abrir o contrato no PNCP e conferir as datas de assinatura e de inclusão.",
            "Ver se o processo veio de licitação ou de contratação direta: o prazo muda.",
            "Conferir se houve feriado estadual ou municipal no período.",
            "Pedir ao órgão a justificativa do atraso e a data em que o contrato passou a valer.",
        ),
        alternativas=(
            "Data de assinatura lançada errada no PNCP.",
            "Contrato publicado antes em outro sistema e só depois migrado para o PNCP.",
            "Feriados locais ou ponto facultativo no período. A regra já desconta os feriados "
            "nacionais, tolera 3 dias úteis a mais e, sem a modalidade, usa o prazo mais longo.",
        ),
    ),
    "contratacao_direta_sem_pncp": Guia(
        verifica="Se a prefeitura ou a câmara empenhou uma soma alta por dispensa ou "
        "inexigibilidade para uma empresa, segundo o Tribunal de Contas do Estado, sem que essa "
        "empresa tenha qualquer contrato ou empenho no PNCP com órgãos da cidade.",
        por_que="Desde 2024 a contratação direta segue a Lei 14.133/2021, que manda divulgar "
        "no PNCP o ato que a autoriza e o contrato (arts. 72 e 94). Contratar sem licitação e "
        "sem divulgar tira a compra do alcance do controle público. A falha, se confirmada, é "
        "de quem contratou: o alerta não pesa no ranking do fornecedor.",
        caminho=(
            ("Empenhos por dispensa ou inexigibilidade, com o credor e o histórico", "tcesp"),
            ("Contratos e empenhos da empresa em todos os órgãos da cidade", "pncp"),
        ),
        conferir=(
            "Procurar o CNPJ da empresa no PNCP, filtrando pela cidade.",
            "Ler o histórico dos empenhos: número do processo, objeto e a lei citada.",
            "Pedir ao órgão o processo de contratação direta e a data da divulgação no PNCP.",
            "Ver se a contratação é de emergência, de credenciamento ou de ata de outro órgão.",
        ),
        alternativas=(
            "Contrato antigo, da Lei 8.666, ainda em vigor (o histórico costuma dizer; esses "
            "casos já ficam de fora quando citam a lei).",
            "Contrato publicado no PNCP com outro CNPJ (matriz, filial ou consórcio).",
            "Modalidade lançada errada no Audesp.",
        ),
    ),
    "socio_doou_a_eleito": Guia(
        verifica="Se algum sócio de um fornecedor do município doou para a campanha de prefeito, "
        "vice ou vereador eleito na mesma cidade, cruzando o quadro de sócios da Receita com a "
        "prestação de contas das campanhas no TSE (nome e os seis dígitos do CPF que a Receita "
        "mostra).",
        por_que="Doar é legal, mas o financiador de campanha que depois vira fornecedor de quem "
        "ajudou a eleger é o caminho clássico do favorecimento, e o que apurações sobre "
        "corrupção costumam checar primeiro. Pesa mais quando a doação foi para quem manda em "
        "quem contratou: o prefeito ou vice, na prefeitura; o vereador, na câmara.",
        caminho=(
            ("Quadro de sócios da empresa, com parte do CPF", "receita"),
            ("Doações recebidas pelos eleitos e o resultado da eleição", "tse"),
            ("Contratos da empresa com o órgão", "pncp"),
        ),
        conferir=(
            "Abrir a prestação de contas do candidato no DivulgaCandContas e achar a doação "
            "(nome, valor e data).",
            "Confirmar no quadro de sócios que é a mesma pessoa: nome completo e os dígitos do "
            "CPF que aparecem nos dois lugares.",
            "Ver como os contratos foram feitos: licitação com vários concorrentes pesa menos "
            "que dispensa ou inexigibilidade.",
            "Comparar as datas: quando a pessoa entrou na empresa, quando doou e quando a "
            "empresa começou a ser contratada.",
            "Procurar se a empresa também tem contratos com a cidade antes da eleição.",
        ),
        alternativas=(
            "Homônimo com os mesmos seis dígitos do CPF (raro, mas possível).",
            "Empresa que já fornecia para a cidade antes e ganhou licitação disputada.",
            "Doação pequena de quem participa da vida política da cidade, sem relação com o "
            "contrato.",
        ),
    ),
    "contrato_fora_do_pncp": Guia(
        verifica="Se um contrato publicado no diário oficial da cidade não aparece no PNCP, "
        "onde a Lei 14.133/2021 (arts. 94 e 174) manda divulgar todo contrato.",
        por_que="A divulgação no PNCP é condição para o contrato valer e é o que permite a "
        "qualquer pessoa acompanhá-lo. A falha, se confirmada, é de quem contratou: o alerta "
        "não pesa no ranking do fornecedor.",
        caminho=(
            ("Extrato do contrato: número, CNPJ, valor e data", "querido_diario"),
            ("Contratos e empenhos do fornecedor na cidade", "pncp"),
        ),
        conferir=(
            "Abrir o diário oficial e conferir o extrato (CNPJ, valor, data).",
            "Procurar o fornecedor no PNCP, inclusive em outros órgãos da cidade (fundos, "
            "autarquias, câmara).",
            "Pedir ao órgão o número do contrato no PNCP ou a justificativa da não divulgação.",
        ),
        alternativas=(
            "Contrato publicado no PNCP com o CNPJ de outro estabelecimento.",
            "Contrato publicado no PNCP só como ata de registro de preços.",
            "Consórcio intermunicipal que publica no diário da cidade-sede.",
            "CNPJ lido errado no diário. A regra já ignora cidades até 20 mil habitantes até "
            "01/04/2027 (art. 176) e contratos dentro do prazo de publicação.",
        ),
    ),
    "cnae_incompativel": Guia(
        verifica="Se o objeto dos contratos cabe em alguma atividade (CNAE) que a empresa "
        "declarou à Receita. Uma IA (Claude) compara o texto e só aponta quando conclui que "
        "não cabe.",
        por_que="Uma empresa contratada para algo fora do seu ramo pode não ter estrutura "
        "para entregar, ou estar servindo de intermediária.",
        caminho=(
            ("Objeto dos contratos", "pncp"),
            ("Atividades declaradas (CNAE principal e secundárias)", "receita"),
            ("Descrição oficial de cada CNAE", "ibge"),
        ),
        conferir=(
            "Consultar o CNPJ na Receita e ler todas as atividades, inclusive as secundárias.",
            "Ler a descrição oficial do CNAE no IBGE.",
            "Ver os atestados de capacidade técnica apresentados na habilitação.",
        ),
        alternativas=(
            "Empresa que atualizou as atividades na Receita depois do contrato.",
            "Objeto genérico que a IA leu de forma estreita: é uma triagem, não um veredito.",
        ),
    ),
}

_DOMINIOS_OFICIAIS = ("gov.br", "jus.br", "queridodiario.ok.org.br")


def oficial(url: str) -> bool:
    """Só links https para sites do governo (gov.br), da Justiça (jus.br) ou do Querido Diário."""
    partes = urlparse(url)
    host = (partes.hostname or "").lower()
    return partes.scheme == "https" and any(
        host == d or host.endswith("." + d) for d in _DOMINIOS_OFICIAIS
    )


@dataclass(frozen=True)
class Link:
    rotulo: str
    url: str
    fonte: str


@dataclass
class Explicacao:
    numero: int | None
    alerta: Alerta
    guia: Guia
    links: list[Link] = field(default_factory=list)
    detalhes: list[str] = field(default_factory=list)
    arquivo: str = "ANALISE.json"

    @property
    def nome(self) -> str:
        return nome_regra(self.alerta.regra)

    @property
    def comando(self) -> str:
        n = self.numero if self.numero is not None else "N"
        return f"holofote lai {self.arquivo} --alerta {n}"

    @property
    def documentos(self) -> list[str]:
        return documentos(self.alerta.regra)

    def como_dict(self) -> dict:
        """Para o servidor MCP: tudo em tipos simples."""
        g = self.guia
        return {
            "numero": self.numero,
            "regra": self.alerta.regra,
            "nome_regra": self.nome,
            "titulo": self.alerta.titulo,
            "o_que_verifica": g.verifica,
            "por_que_importa": g.por_que,
            "caminho_dos_dados": [
                {"dado": d, "fonte": FONTES[f].nome, "pagina": FONTES[f].url} for d, f in g.caminho
            ],
            "links_oficiais": [{"rotulo": x.rotulo, "url": x.url} for x in self.links],
            "detalhes": self.detalhes,
            "o_que_conferir": list(g.conferir),
            "explicacoes_alternativas": list(g.alternativas),
            "documentos_para_pedir": self.documentos,
            "proximo_passo": self.comando,
            "aviso": "Indício não é prova: o que está aqui serve para conferir.",
        }


_GENERICA = Guia(
    verifica="Esta regra não tem explicação cadastrada.",
    por_que="Veja docs/regras-do-radar.md.",
    caminho=(_CONTRATOS,),
    conferir=("Abrir os contratos no PNCP e ler o processo completo.",),
    alternativas=(),
)


def guia(regra: str) -> Guia:
    return GUIAS.get(regra, _GENERICA)


def _link_cnpj(cnpj: str) -> Link:
    return Link(
        f"CNPJ {formatar_cnpj(cnpj)} na Receita",
        f"{FONTES['receita'].url}?cnpj={cnpj}",
        "receita",
    )


def _cnpjs(alerta: Alerta) -> list[str]:
    ev = alerta.evidencias
    docs = list(alerta.fornecedores) + list(ev.get("cnpjs") or [])
    if c := ev.get("cnpj_contratado"):
        docs.append(c)
    return [d for d in dict.fromkeys(docs) if isinstance(d, str) and len(d) == 14 and d.isdigit()]


def links(alerta: Alerta, *, contratos: bool = True, max_contratos: int = 8) -> list[Link]:
    """Links oficiais para conferir o alerta: contrato, CNPJ, sanção, tabela, diário."""
    g = guia(alerta.regra)
    fontes = {f for _, f in g.caminho}
    ev = alerta.evidencias
    saida: list[Link] = []
    if contratos:
        saida += [
            Link(f"Contrato {c} no PNCP", link_contrato(c), "pncp")
            for c in alerta.contratos[:max_contratos]
        ]
    if "receita" in fontes:
        saida += [_link_cnpj(d) for d in _cnpjs(alerta)[:6]]
    if "cgu" in fontes:
        for p in ev.get("punicoes") or []:
            cadastro = str(p.get("cadastro", "")).lower()
            codigo = str(p.get("codigo_sancao", ""))
            if cadastro in {"ceis", "cnep"} and codigo.isdigit():
                saida.append(
                    Link(
                        f"Sanção {codigo} no {cadastro.upper()} (Portal da Transparência)",
                        f"https://portaldatransparencia.gov.br/sancoes/{cadastro}/{codigo}",
                        "cgu",
                    )
                )
        saida.append(Link("Consulta ao CEIS e ao CNEP (CGU)", FONTES["cgu"].url, "cgu"))
    if "querido_diario" in fontes and (diario := ev.get("diario")):
        saida.append(
            Link("Diário oficial com o extrato (Querido Diário)", str(diario), "querido_diario")
        )
    if "tcesp" in fontes:
        saida.append(Link("Despesas municipais no TCE-SP", FONTES["tcesp"].url, "tcesp"))
    if alerta.regra == "contratacao_direta_sem_pncp":
        saida += [
            Link(
                "Procurar a empresa no PNCP",
                f"https://pncp.gov.br/app/contratos?q={d}&pagina=1",
                "pncp",
            )
            for d in [str(alerta.evidencias.get("cnpj_contratado") or "")][:1]
            if d
        ]
    if "tse" in fontes:
        saida.append(
            Link(
                "Prestação de contas dos candidatos (DivulgaCandContas, TSE)",
                FONTES["tse"].url,
                "tse",
            )
        )
    if alerta.regra == "contrato_fora_do_pncp":
        saida += [
            Link(
                "Procurar o fornecedor no PNCP",
                f"https://pncp.gov.br/app/contratos?q={d}&pagina=1",
                "pncp",
            )
            for d in _cnpjs(alerta)[:1]
        ]
    for chave, rotulo in (
        ("cmed", "Lista de preços da CMED (Anvisa)"),
        ("anp", "Série histórica de preços da ANP"),
        ("ibge", "Busca de CNAE no IBGE"),
    ):
        if chave in fontes:
            saida.append(Link(rotulo, FONTES[chave].url, chave))
    return [x for x in dict.fromkeys(saida) if oficial(x.url)]


def _pct(v) -> str:
    return f"{v:.0%}" if isinstance(v, int | float) else str(v)


def _num(v, casas: int = 1) -> str:
    """34.0 -> '34', 34.25 -> '34,3' (vírgula decimal)."""
    if not isinstance(v, int | float):
        return str(v)
    t = f"{v:.{casas}f}".rstrip("0").rstrip(".")
    return t.replace(".", ",")


def _data(iso) -> str:
    """'2024-03-25' -> '25/03/2024'; '2024-03' -> '03/2024'; outra coisa fica como veio."""
    partes = str(iso or "?").split("-")
    return "/".join(reversed(partes)) if all(p.isdigit() for p in partes) else str(iso or "?")


def detalhes(alerta: Alerta) -> list[str]:
    """Os números de referência que a pessoa vai procurar na fonte (datas, tabelas, códigos)."""
    ev, r = alerta.evidencias, alerta.regra
    saida: list[str] = []
    if r == "empresa_punida":
        for p in ev.get("punicoes") or []:
            periodo = (
                f"de {_data(p.get('inicio'))} a {_data(p['fim']) if p.get('fim') else 'sem prazo'}"
            )
            saida.append(
                f"{p.get('cadastro')} {p.get('codigo_sancao')}: {p.get('categoria')}, "
                f"{periodo}; alcance: {p.get('abrangencia') or 'não informado'}; "
                f"aplicada por {p.get('orgao_sancionador') or '?'} (processo "
                f"{p.get('processo') or '?'})."
            )
    elif r == "remedio_acima_do_teto_cmed":
        if t := ev.get("tabela_cmed"):
            saida.append(
                f"Lista CMED: {t.get('arquivo')}, publicada em {_data(t.get('publicada_em'))}, "
                f"coluna {t.get('coluna')}."
            )
        for i in (ev.get("itens") or [])[:5]:
            saida.append(
                f"Item {i.get('numero_item')}: pago "
                f"{formatar_reais(i.get('valor_unitario_pago', 0))} por unidade; "
                f"teto {formatar_reais(i.get('teto_unitario', 0))} "
                f"({i.get('cmed_produto')}, {i.get('cmed_apresentacao')}"
                + (f", GGREM {i['cmed_ggrem']}" if i.get("cmed_ggrem") else "")
                + ")."
            )
    elif r == "combustivel_acima_da_anp":
        for i in (ev.get("itens") or [])[:5]:
            ref = i.get("referencia_anp") or {}
            nivel = "referência do estado" if ref.get("nivel") == "estado" else "pesquisa na cidade"
            saida.append(
                f"Item {i.get('numero')} ({i.get('combustivel')}): "
                f"{formatar_reais(i.get('preco_unitario', 0))} por litro; "
                f"ANP {_data(ref.get('mes'))}, {ref.get('lugar')}, {nivel}: máximo "
                f"{formatar_reais(ref.get('maximo', 0))}, "
                f"média {formatar_reais(ref.get('medio', 0))}, {ref.get('postos')} postos."
            )
    elif r == "aditivo_acima_do_limite" and "percentual" in ev:
        saida.append(
            f"Valor inicial atualizado {formatar_reais(ev.get('valor_inicial_atualizado', 0))}; "
            f"acréscimos {formatar_reais(ev.get('acrescimos', 0))} "
            f"({_num(ev['percentual'])}%); limite {_num(ev.get('limite_percentual'))}%."
        )
    elif r == "fracionamento" and "soma" in ev:
        saida.append(
            f"Soma {formatar_reais(ev['soma'])} em {ev.get('processos')} processos; limite de "
            f"dispensa {formatar_reais(ev.get('limite_dispensa', 0))} "
            f"(valores de {ev.get('limite_referencia_ano')})."
            + (
                f" Unidade: {ev.get('unidade_nome') or ev['unidade_codigo']}."
                if ev.get("unidade_codigo")
                else " Sem unidade no PNCP: soma pelo órgão."
                if "unidade_codigo" in ev
                else ""
            )
        )
    elif r == "publicacao_atrasada" and "atrasados" in ev:
        saida.append(
            f"{ev['atrasados']} de {ev.get('avaliados')} contratos fora do prazo; o maior atraso "
            f"foi de {ev.get('maior_atraso_dias_uteis')} dias úteis (tolerância de "
            f"{ev.get('folga_dias_uteis')} dias úteis pelos feriados locais)."
        )
    elif r == "contratacao_direta_sem_pncp" and ev.get("empenhos"):
        for e in ev["empenhos"][:5]:
            saida.append(
                f"Empenho {e.get('numero') or '?'} de {_data(e.get('data'))}: "
                f"{formatar_reais(e.get('valor') or 0)}. {str(e.get('historico') or '')[:160]}"
            )
    elif r == "socio_doou_a_eleito" and ev.get("doacoes"):
        for d in ev["doacoes"][:6]:
            saida.append(
                f"{d.get('socio')} doou {formatar_reais(d.get('valor') or 0)} em "
                f"{_data(d.get('data'))} a {d.get('candidato')} ({str(d.get('cargo')).lower()}, "
                f"{d.get('partido')}), eleito em {ev.get('eleicao')}."
            )
        saida.append(
            f"Contratos da empresa com o órgão: {formatar_reais(ev.get('valor_contratado') or 0)}."
        )
    elif r == "contrato_fora_do_pncp":
        saida.append(
            f"Extrato do contrato {ev.get('numero') or '?'} no diário de "
            f"{_data(ev.get('data_diario'))}, valor {formatar_reais(ev.get('valor') or 0)}."
        )
    elif r == "concentracao_fornecedor" and "fatia" in ev:
        saida.append(f"Fatia do fornecedor no valor contratado: {_pct(ev['fatia'])}.")
    elif r == "valor_atipico" and "mediana_categoria" in ev:
        saida.append(
            f"Mediana da categoria {ev.get('categoria')}: "
            f"{formatar_reais(ev['mediana_categoria'])}, em {ev.get('tamanho_grupo')} contratos."
        )
    return saida


def explicar_alerta(
    alerta: Alerta, numero: int | None = None, arquivo: str = "ANALISE.json"
) -> Explicacao:
    return Explicacao(
        numero=numero,
        alerta=alerta,
        guia=guia(alerta.regra),
        links=links(alerta),
        detalhes=detalhes(alerta),
        arquivo=arquivo,
    )


def explicar(
    rel: Relatorio | RelatorioRegional, numero: int, arquivo: str = "ANALISE.json"
) -> Explicacao:
    """Explicação do alerta `numero`, na mesma numeração do `holofote lai`."""
    alertas = alertas_numerados(rel)
    if not 1 <= numero <= len(alertas):
        raise ValueError(f"não há alerta {numero}: o relatório tem {len(alertas)}")
    return explicar_alerta(alertas[numero - 1][2], numero, arquivo)


def numeros(rel: Relatorio | RelatorioRegional) -> dict[int, int]:
    """id(alerta) -> número do `holofote lai`, para as âncoras #alerta-N do relatório HTML."""
    return {id(a): n for n, _, a in alertas_numerados(rel)}


def texto(exp: Explicacao) -> str:
    """A explicação para o terminal."""
    g, a = exp.guia, exp.alerta
    cab = f"Alerta {exp.numero}" if exp.numero is not None else "Alerta"
    linhas = [
        f"{cab} · {exp.nome} · severidade {a.severidade}",
        a.titulo,
        "",
        a.descricao,
        "",
        "O QUE A REGRA VERIFICA",
        g.verifica,
        g.por_que,
        "",
        "DE ONDE VIERAM OS DADOS",
        *[f"- {d}: {FONTES[f].nome} ({FONTES[f].descricao})" for d, f in g.caminho],
    ]
    if exp.detalhes:
        linhas += ["", "NÚMEROS PARA PROCURAR NA FONTE", *[f"- {d}" for d in exp.detalhes]]
    if exp.links:
        linhas += ["", "LINKS OFICIAIS", *[f"- {x.rotulo}: {x.url}" for x in exp.links]]
        if len(a.contratos) > 8:
            linhas.append(f"- e mais {len(a.contratos) - 8} contratos (veja o relatório)")
    linhas += ["", "O QUE CONFERIR", *[f"- {c}" for c in g.conferir]]
    if g.alternativas:
        linhas += ["", "EXPLICAÇÕES ALTERNATIVAS COMUNS", *[f"- {c}" for c in g.alternativas]]
    linhas += [
        "",
        "PRÓXIMO PASSO",
        "Peça os documentos ao órgão com a Lei de Acesso à Informação:",
        f"  {exp.comando}",
        "",
        "Indício não é prova: o que está aqui serve para conferir.",
    ]
    return "\n".join(linhas) + "\n"
