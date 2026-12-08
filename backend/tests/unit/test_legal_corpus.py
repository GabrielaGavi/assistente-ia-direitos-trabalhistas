"""Critérios documentais da base oficial distribuída com o backend."""

import hashlib
import json
from pathlib import Path

from scripts.build_legal_corpus import CORPUS, build


def test_publicacao_reproduzivel(tmp_path: Path):
    manifest = json.loads((CORPUS / "manifest.json").read_bytes())
    assert {
        "cf",
        "clt",
        "reforma",
        "fgts",
        "decimo-terceiro",
        "pagamento-13",
        "aviso-previo",
        "repouso",
        "contribuicao-fgts",
        "seguro-desemprego",
    } <= {source["id"] for source in manifest}
    expected = {
        "cf": {"7"},
        "clt": {"58", "59", "129", "130", "134", "477", "487", "488"},
        "fgts": {"18"},
        "decimo-terceiro": {"1"},
        "pagamento-13": {"2"},
        "aviso-previo": {"1"},
        "repouso": {"9"},
        "seguro-desemprego": {"3"},
    }
    for source in manifest:
        key = source["id"]
        assert source["url_oficial"].startswith("https://www2.camara.leg.br/legin/")
        raw = (CORPUS / "raw" / f"{key}.html").read_bytes()
        assert hashlib.sha256(raw).hexdigest() == source["sha256_do_raw"]
        assert source["data_download"]
        registros = [
            json.loads(line)
            for line in (CORPUS / "chunks" / f"{key}.jsonl").read_bytes().splitlines()
        ]
        ativos = {r["artigo"]: r for r in registros if r["indexavel"]}
        assert expected.get(key, set()) <= ativos.keys()
        assert all(not r["revogado"] and r["texto"].strip() for r in ativos.values())
        assert all("Disque-Câmara" not in r["texto"] for r in registros)
        if key == "cf":
            assert {r["artigo"] for r in registros} == set(map(str, range(5, 12)))
        if key == "clt":
            assert "30 (trinta) dias" in ativos["130"]["texto"]
            assert "CAPÍTULO IV — DAS FÉRIAS ANUAIS" in ativos["130"]["hierarquia"]
            assert any(r["revogado"] for r in registros if r["artigo"] == "130-A")
            assert all(
                "oito dias" not in r["texto"]
                for r in registros
                if r["artigo"] == "487" and r["indexavel"]
            )
        if key == "aviso-previo":
            assert "90 (noventa) dias" in ativos["1"]["texto"]
        if key == "pagamento-13":
            assert "VETADO" not in ativos["1"]["texto"].upper()
    build(CORPUS, tmp_path)
    for path in [
        CORPUS / "manifest.json",
        *CORPUS.glob("normalized/*.md"),
        *CORPUS.glob("chunks/*.jsonl"),
    ]:
        assert path.read_bytes() == (tmp_path / path.relative_to(CORPUS)).read_bytes()
