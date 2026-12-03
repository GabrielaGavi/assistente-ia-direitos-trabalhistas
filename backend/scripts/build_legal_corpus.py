"""Reconstrói a base da Câmara offline. --atualizar faz uma nova coleta."""

import argparse
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlopen

from bs4 import BeautifulSoup

CORPUS = Path(__file__).resolve().parents[2] / "docs" / "fontes-legais"
ARTICLE = re.compile(r"^Art\.\s*(\d+)(?:[º°o])?(?:-([A-Z]+))?(?=[.\s:–-]|$)")
PARAGRAPH = re.compile(r"^(§\s*\d+[º°o]?(?:-[A-Z])?|Parágrafo único)\b", re.I)
ITEM = re.compile(r"^([IVXLCDM]+)\s*[-–]")
LEVELS = ["livro", "título", "capítulo", "seção", "subseção"]
END = re.compile(r"^(?:Brasília|Rio de Janeiro),\s*\d", re.I)
NOTES = re.compile(r"\((?:[^()]|\([^()]*\))*\)")
EDITORIAL = re.compile(
    r"redação dada|com redação|acrescid|incluíd|renumerad|transformad|regulamentad|"
    r"revogad|vetad|inconstitucional|vide\b|produ[çz].*efeito|vigência|sustad|"
    r"suprimid|restabelecid|medida provisória|promulgad",
    re.I,
)
UNAVAILABLE = re.compile(r"revogad|vetad|inconstitucional|suprimid", re.I)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def json_bytes(obj, *, indent=None):
    return (json.dumps(obj, ensure_ascii=False, indent=indent) + "\n").encode()


def blocks(raw):
    soup = BeautifulSoup(raw.decode("utf-8-sig"), "html.parser")
    body = soup.select_one(".textoNorma .texto") or soup.body
    for p in body.find_all(["p", "h1", "h2", "h3", "h4", "h5", "h6"]):
        for br in p.find_all("br"):
            br.replace_with("\x1e")
        for tag in p.select("s, strike, del"):
            tag.decompose()
        for line in p.get_text().split("\x1e"):
            line = " ".join(line.split())
            if line:
                yield line, p.name != "p" or p.get("align") == "center", p.get("style", "")


def parse(raw, key):
    result = []
    hierarchy = {}
    heading = None
    started = key != "clt"
    current = None
    for line, centered, style in blocks(raw):
        if not started:
            started = line.upper() == "CONSOLIDAÇÃO DAS LEIS DO TRABALHO"
            continue
        if current and END.match(line):
            break
        group = re.match(r"^Arts\. (\d+) a (\d+)\. \((?:Revogados|Suprimidos)", line)
        if group:
            for number in range(int(group[1]), int(group[2]) + 1):
                result.append(
                    {
                        "artigo": str(number),
                        "hierarquia": " > ".join(hierarchy.values()),
                        "linhas": [line],
                        "notas": [],
                        "revogado": True,
                    }
                )
            current = None
            continue
        article = ARTICLE.match(line)
        # Citações em blocos recuados de leis modificadoras pertencem ao artigo que as contém.
        if "margin-left:" in style and current and key in {"reforma", "estagio", "domesticos"}:
            article = None
        if article:
            number = article[1] + ("-" + article[2] if article[2] else "")
            if key == "cf" and number == "12":
                break
            current = {
                "artigo": number,
                "hierarquia": " > ".join(hierarchy.values()),
                "linhas": [],
                "notas": [],
                "revogado": False,
            }
            result.append(current)
            heading = None
        elif centered:
            if line.startswith("(") and EDITORIAL.search(line):
                continue
            level = line.split()[0].casefold()
            if level in LEVELS:
                heading = LEVELS.index(level)
                hierarchy = {n: v for n, v in hierarchy.items() if n < heading}
                hierarchy[heading] = line
                current = None
                continue
            if heading is not None:
                hierarchy[heading] += " — " + line
                continue
        if current is None:
            continue
        notes = [m.group() for m in NOTES.finditer(line) if EDITORIAL.search(m.group())]
        cleaned = line
        for note in notes:
            cleaned = cleaned.replace(note, "")
        cleaned = cleaned.strip()
        current["notas"].extend({"dispositivo": line[:45], "nota": n} for n in notes)
        body = cleaned[article.end() :] if article else cleaned
        empty = re.fullmatch(
            r"(?:§\s*\d+[º°o]?(?:-[A-Z])?|Parágrafo único|[IVXLCDM]+|[a-z]\))?"
            r"[\s().–:;-]*(?:(?:REVOGAD[OA]|VETAD[OA])[\s().;:-]*)?",
            body,
            re.I,
        )
        if empty and UNAVAILABLE.search(line):
            if article:
                current["revogado"] = True
                current["linhas"].append(cleaned or line)
            elif not notes:
                current["notas"].append({"dispositivo": line, "nota": line})
            continue
        if cleaned:
            current["linhas"].append(cleaned)
    if key == "cf":
        result = [a for a in result if a["artigo"] in set("5 6 7 8 9 10 11".split())]
    if not result:
        raise ValueError(f"{key}: nenhum artigo encontrado")
    return result


def topic(source, article):
    if source["id"] != "clt":
        return source["tema"]
    number = int(article.split("-")[0])
    for low, high, name in [
        (58, 75, "jornada"),
        (129, 153, "férias"),
        (487, 491, "aviso_previo"),
        (477, 486, "rescisao"),
    ]:
        if low <= number <= high:
            return name
    return "outros"


def passages(lines, key, number):
    # No art. 487, os prazos dos incisos exigem leitura conjunta da CF e da Lei 12.506.
    # O parágrafo do art. 488 remete aos mesmos incisos. Preservar tudo para auditoria.
    if key == "clt" and number == "487":
        return [(line, line.startswith("§")) for line in lines]
    if key == "clt" and number == "488":
        return [(line, i == 0) for i, line in enumerate(lines)]
    if sum(map(len, lines)) <= 850:
        return [("\n".join(lines), True)]
    parts = []
    for line in lines:
        if parts and not (PARAGRAPH.match(line) or ITEM.match(line)):
            parts[-1] += "\n" + line
        else:
            parts.append(line)
    return [(part, True) for part in parts]


def build(inputs, output, *, dates=None):
    catalog = json.loads((inputs / "fontes.json").read_bytes())
    if dates is None:
        dates = {
            s["id"]: (s["sha256_do_raw"], s["data_download"])
            for s in json.loads((inputs / "manifest.json").read_bytes())
        }
    manifest = []
    for directory in ("chunks", "normalized"):
        (output / directory).mkdir(parents=True, exist_ok=True)
    for source in catalog:
        key = source["id"]
        raw = (inputs / "raw" / f"{key}.html").read_bytes()
        checksum, collected = dates[key]
        if digest(raw) != checksum:
            raise ValueError(f"{key}: hash do original divergente")
        meta = {k: v for k, v in source.items() if k != "artigos_mvp"}
        meta.update(
            sha256_do_raw=checksum,
            data_download=collected,
            orgao="Câmara dos Deputados",
            situacao="publicação original"
            if "publicacaooriginal" in source["url_oficial"]
            else "texto atualizado pela Câmara",
        )
        md = [f"# {source['norma']}"]
        records = []
        approved = set(source["artigos_mvp"])
        articles = parse(raw, key)
        found = set()
        for article in articles:
            number = article["artigo"]
            if number in found:
                raise ValueError(f"{key}: artigo repetido {number}")
            found.add(number)
            md.extend([f"## Art. {number}", "\n\n".join(article["linhas"])])
            caput = article["linhas"][0]
            parent = ""
            for passage, usable in passages(article["linhas"], key, number):
                context = []
                if passage != caput and not passage.startswith(caput + "\n"):
                    context.append(caput)
                if PARAGRAPH.match(passage):
                    parent = passage.split("\n", 1)[0]
                elif ITEM.match(passage) and parent:
                    context.append(parent)
                paragraphs = [m[1] for line in passage.splitlines() if (m := PARAGRAPH.match(line))]
                items = [m[1] for line in passage.splitlines() if (m := ITEM.match(line))]
                records.append(
                    {
                        **meta,
                        "artigo": number,
                        "hierarquia": article["hierarquia"],
                        "tema": topic(source, number),
                        "paragrafo": paragraphs,
                        "inciso": items,
                        "revogado": article["revogado"],
                        "notas": article["notas"],
                        "indexavel": number in approved and usable and not article["revogado"],
                        "contexto": context,
                        "texto": passage,
                    }
                )
        if approved - found:
            raise ValueError(f"{key}: artigos ausentes {approved - found}")
        normalized = ("\n\n".join(md) + "\n").encode()
        chunks = b"".join(json_bytes(r) for r in records)
        (output / "normalized" / f"{key}.md").write_bytes(normalized)
        (output / "chunks" / f"{key}.jsonl").write_bytes(chunks)
        active = [r for r in records if r["indexavel"]]
        manifest.append(
            {
                **meta,
                "sha256_normalized": digest(normalized),
                "sha256_chunks": digest(chunks),
                "artigos": len(articles),
                "artigos_indexaveis": len({r["artigo"] for r in active}),
                "trechos_indexaveis": len(active),
            }
        )
    (output / "manifest.json").write_bytes(json_bytes(manifest, indent=2))


def refresh():
    catalog = (CORPUS / "fontes.json").read_bytes()
    previous = {s["id"]: s for s in json.loads((CORPUS / "manifest.json").read_bytes())}
    with TemporaryDirectory(dir=CORPUS) as temp:
        stage = Path(temp)
        (stage / "fontes.json").write_bytes(catalog)
        (stage / "raw").mkdir()
        dates = {}
        for source in json.loads(catalog):
            key = source["id"]
            with urlopen(source["url_oficial"], timeout=45) as response:
                if not response.url.startswith("https://www2.camara.leg.br/legin/"):
                    raise ValueError(f"{key}: redirecionamento fora da Câmara")
                raw = response.read()
            sha = digest(raw)
            old = previous.get(key, {})
            date = (
                old["data_download"]
                if old.get("sha256_do_raw") == sha
                else datetime.now(timezone.utc).isoformat(timespec="seconds")
            )
            (stage / "raw" / f"{key}.html").write_bytes(raw)
            dates[key] = sha, date
        build(stage, stage, dates=dates)
        for subdir in ("raw", "normalized", "chunks"):
            for path in (stage / subdir).iterdir():
                path.replace(CORPUS / subdir / path.name)
        (stage / "manifest.json").replace(CORPUS / "manifest.json")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--atualizar", action="store_true")
    if parser.parse_args().atualizar:
        refresh()
    else:
        build(CORPUS, CORPUS)
