"""server.json (registro oficial do MCP) coerente com o pacote e com o README."""

import json
import tomllib
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent


def test_server_json_bate_com_o_pacote_e_o_readme():
    servidor = json.loads((RAIZ / "server.json").read_text())
    projeto = tomllib.loads((RAIZ / "pyproject.toml").read_text())["project"]
    assert servidor["name"] == "io.github.imneli/holofote"
    assert len(servidor["description"]) <= 100  # limite do registro
    assert servidor["version"] == projeto["version"]
    pacote = servidor["packages"][0]
    assert pacote["registryType"] == "pypi" and pacote["identifier"] == projeto["name"]
    assert pacote["version"] == projeto["version"]
    assert "holofote-mcp" in projeto["scripts"]
    # o registro confere a posse do pacote por esta linha no README publicado no PyPI
    assert f"<!-- mcp-name: {servidor['name']} -->" in (RAIZ / projeto["readme"]).read_text()


def test_subcomando_mcp_e_o_do_server_json():
    from holofote.cli import _parser

    servidor = json.loads((RAIZ / "server.json").read_text())
    args = servidor["packages"][0]["packageArguments"]
    assert [a["value"] for a in args] == ["mcp"]
    assert _parser().parse_args(["mcp"]).comando == "mcp"
