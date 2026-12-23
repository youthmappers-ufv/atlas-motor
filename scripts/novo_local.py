"""Cria o repositório do atlas de um município novo, de qualquer país, a partir de modelo-local/.

Busca no OpenStreetMap (Overpass) o limite do município, a caixa envolvente, o Wikidata, o país, a
região e a sede, e preenche o modelo. O município é dado de um destes modos:
  --ibge 3162104                 Brasil: o código IBGE de 7 dígitos;
  --relacao 5400890              qualquer país: a relação do limite em openstreetmap.org;
  --nome "Óbidos" --pais PT      qualquer país: o nome local (se houver mais de um, lista os candidatos).
Sem rede (--sem-rede), informe --nome, --relacao, --bbox e --sede-bbox; como as caixas começam com
sinal de menos, use o sinal de igual: --bbox=-19.45,-46.54,-19.04,-46.08.

Uso (da pasta que contém o atlas-motor):
  python atlas-motor/scripts/novo_local.py --nome "São Gotardo" --ibge 3162104
  python atlas-motor/scripts/novo_local.py --relacao 5400890 --baixar --git
  python atlas-motor/scripts/novo_local.py --nome "Óbidos" --pais PT --programa meu-grupo.toml
Outro grupo que não o Programa Youthmappers UFV: copie catalogo/programa.toml, troque autoria,
instituição, organização e hashtags, e passe --programa. Os textos do atlas são em português.
Outras opções: --slug, --destino, --baixar, --git, --organizacao, --privado (veja --help).
"""
from __future__ import annotations

import argparse
import math
import re
import shutil
import subprocess
import sys
import tomllib
import unicodedata
import zlib
from datetime import date
from pathlib import Path

from citacao_repositorio import atualizar as atualizar_citacao
from citacao_repositorio import linha_badges  # noqa: F401  (o CHANGELOG da v0.10.0 cita novo_local.linha_badges)
from comum import MOTOR, PROGRAMA, ler_toml, versao_motor

MODELO = MOTOR / "modelo-local"
SERVIDORES = {"overpass": {"servidores": ["https://overpass-api.de/api/interpreter",
                                          "https://overpass.openstreetmap.fr/api/interpreter"],
                           "tempo_limite": 90}}


def slug(nome: str) -> str:
    t = unicodedata.normalize("NFKD", nome).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-")


def horario(s: str) -> tuple[int, int]:
    """Hora (8h a 11h UTC) e minuto fixos por município, tirados do slug: os agendamentos
    de municípios diferentes não coincidem (Overpass e gh-pages do repositório público)."""
    n = zlib.crc32(s.encode())
    return 8 + n // 60 % 4, n % 60


def caixa_da_sede(lat: float, lon: float, lugar: str, populacao: str, bbox: list[float]) -> list[float]:
    """Recorte dos mapas da sede: um quadrado em torno do centro, do tamanho que a população sugere
    (cerca de 3 mil habitantes por km²), de 3,3 km a 30 km de lado e sem passar da caixa do município.
    Sem população no OSM, uma cidade (place=city) conta como de 100 mil habitantes."""
    digitos = re.sub(r"\D", "", str(populacao or ""))
    habitantes = int(digitos) if digitos else (100_000 if lugar == "city" else 0)
    meia = min(max(0.015, math.sqrt(habitantes / 3000) / 2 / 111.2), 0.135)
    meia_lon = meia * 1.07 / math.cos(math.radians(lat))
    s, o, n, l = bbox
    return [round(max(s, lat - meia), 4), round(max(o, lon - meia_lon), 4),
            round(min(n, lat + meia), 4), round(min(l, lon + meia_lon), 4)]


def caixa(valor: str) -> list[float]:
    partes = [float(x) for x in valor.replace(" ", "").split(",")]
    if len(partes) != 4:
        raise argparse.ArgumentTypeError("use sul,oeste,norte,leste")
    return partes


def _elementos(consulta: str) -> list[dict]:
    from baixar_osm import consultar              # só com rede
    return consultar(SERVIDORES, consulta)[0]["elements"]


def _citado(texto: str) -> str:
    """Texto do usuário dentro de aspas numa consulta Overpass."""
    return texto.replace("\\", "\\\\").replace('"', '\\"')


def achar_relacao(nome: str, ibge: str, relacao: int | None, codigo_pais: str) -> dict:
    """O limite do município no OSM: pela relação, pelo código IBGE (Brasil) ou pelo nome no país.
    Nome com mais de um limite: lista os candidatos e para (escolha com --relacao)."""
    if relacao:
        rels = _elementos(f"relation({relacao});out tags bb;")
        if not rels or "boundary" not in rels[0].get("tags", {}):
            sys.exit(f"A relação {relacao} não existe no OSM ou não é um limite (boundary).")
        return rels[0]
    if ibge:
        rels = _elementos(f'relation["boundary"="administrative"]["admin_level"="8"]["IBGE:GEOCODIGO"="{ibge}"];out tags bb;')
        if not rels:
            sys.exit(f"Nenhum limite municipal com IBGE:GEOCODIGO={ibge} no OSM. Informe --relacao.")
        return rels[0]
    rels = _elementos(f'area["ISO3166-1"="{codigo_pais}"]["admin_level"="2"]->.p;'
                      f'relation(area.p)["boundary"="administrative"]["name"="{_citado(nome)}"];out tags bb;')
    rels = list({r["id"]: r for r in rels}.values())      # o país pode ter mais de uma área no OSM: repetidos
    if not rels:
        sys.exit(f"Nenhum limite administrativo chamado \"{nome}\" em {codigo_pais} no OSM. Confira a grafia local do nome "
                 "ou informe --relacao (o número da relação do limite em openstreetmap.org).")
    if len(rels) > 1:
        lista = "\n".join(f"  --relacao {r['id']}: {r['tags'].get('name')}, admin_level={r['tags'].get('admin_level', '?')}, "
                          f"perto de {r['bounds']['minlat']:.2f}, {r['bounds']['minlon']:.2f}"
                          for r in sorted(rels, key=lambda r: r["tags"].get("admin_level", "").zfill(2)))
        sys.exit(f"Há mais de um limite chamado \"{nome}\" em {codigo_pais}. Escolha um:\n{lista}")
    return rels[0]


def pais_e_regiao(lat: float, lon: float) -> tuple[str, str, int | None]:
    """(país ISO, região, relação da região) de um ponto, pelos limites do OSM que o contêm. A região
    é o admin_level=4 (estado, província...), o nível mais comum, ou, onde ele não existe, o seguinte
    (5, 6, 3); no Brasil, a sigla da UF."""
    codigo, niveis = "", {}
    for a in _elementos(f'is_in({lat},{lon})->.a;area.a["boundary"="administrative"]["admin_level"~"^[2-6]$"];out tags;'):
        tags = a.get("tags", {})
        if tags.get("admin_level") == "2":
            codigo = tags.get("ISO3166-1") or tags.get("ISO3166-1:alpha2") or codigo
        else:
            sigla = tags.get("ISO3166-2", "")
            niveis[tags.get("admin_level")] = (sigla[3:] if sigla.startswith("BR-") else tags.get("name", ""),
                                               a["id"] - 3_600_000_000 if a["id"] > 3_600_000_000 else None)
    nome, relacao = next((niveis[n] for n in "4563" if n in niveis), ("", None))
    return codigo.upper(), nome, relacao


def buscar_no_osm(nome: str, ibge: str, relacao: int | None = None, codigo_pais: str = "BR") -> dict:
    rel = achar_relacao(nome, ibge, relacao, codigo_pais)
    tags = rel["tags"]
    oficial = tags.get("name", nome)
    if nome and slug(oficial) != slug(nome):
        print(f"Aviso: no OSM, este município se chama '{oficial}'.", file=sys.stderr)
    b = rel["bounds"]
    bbox = [round(b["minlat"] - 0.0005, 4), round(b["minlon"] - 0.0005, 4),
            round(b["maxlat"] + 0.0005, 4), round(b["maxlon"] + 0.0005, 4)]
    s, o, n, l = bbox
    # A sede: o centro administrativo indicado no próprio limite; sem ele, o lugar com o mesmo nome.
    sedes = _elementos(f'relation({rel["id"]});node(r:"admin_centre");out;') or _elementos(
        f'node({s},{o},{n},{l})[place~"^(city|town|village)$"]["name"="{_citado(oficial)}"];out;')
    lugar, populacao = "", tags.get("population", "")
    if sedes:
        lat, lon = sedes[0]["lat"], sedes[0]["lon"]
        da_sede = sedes[0].get("tags", {})
        lugar, populacao = da_sede.get("place", ""), da_sede.get("population", "") or populacao
    else:
        print("Aviso: sede não encontrada (admin_centre ou lugar com o nome do município); usei o centro da caixa.",
              file=sys.stderr)
        lat, lon = (s + n) / 2, (o + l) / 2
    onde, nome_regiao, relacao_regiao = pais_e_regiao(lat, lon)
    return {"nome": oficial, "nome_latino": tags.get("name:en") or tags.get("int_name", ""), "relacao": rel["id"],
            "bbox": bbox, "sede_bbox": caixa_da_sede(lat, lon, lugar, populacao, bbox), "wikidata": tags.get("wikidata", ""),
            "ibge": ibge or tags.get("IBGE:GEOCODIGO", ""), "pais": onde or codigo_pais, "regiao": nome_regiao,
            "regiao_osm": relacao_regiao}


def lugar_no_toml(codigo_pais: str, regiao: str, ibge: str, codigo: str, regiao_osm: int | None) -> str:
    """As linhas do atlas.toml que dizem onde o município fica: UF e IBGE no Brasil; fora, país e região."""
    if codigo_pais == "BR":
        return f'uf = "{regiao}"\nibge = "{ibge}"'
    linhas = [f'pais = "{codigo_pais}"                                          # ISO 3166-1',
              f'regiao = "{regiao}"                                 # estado, província ou distrito (aparece nos textos)']
    if codigo:
        linhas.append(f'codigo_oficial = "{codigo}"                         # código do município no órgão de estatística')
    if regiao_osm:
        linhas.append(f"regiao_osm = {regiao_osm}                           # limite da região no OSM (encarte dos mapas)")
    return "\n".join(linhas)


def criar(destino: Path, trocas: dict[str, str]) -> None:
    shutil.copytree(MODELO, destino)
    (destino / "gitignore").rename(destino / ".gitignore")
    for arq in destino.rglob("*"):
        if arq.is_file() and arq.suffix in {".toml", ".md", ".qmd", ".yml", ".csv", ".cff"} or arq.name == ".gitignore":
            texto = arq.read_text(encoding="utf-8")
            for marca, valor in trocas.items():
                texto = texto.replace(marca, valor)
            arq.write_text(texto, encoding="utf-8", newline="\n")
    prancha = (MOTOR / "modelos" / "prancha.qmd").read_text(encoding="utf-8")
    for marca, valor in {"@@NUMERO@@": "1", "@@TITULO@@": "Localização e limites", "@@ID@@": "localizacao",
                         "@@TEXTO@@": f"{trocas['@@NOME@@']} fica em {trocas['@@REGIAO@@']}. O mapa mostra o limite do "
                                      "município no OpenStreetMap, a sede e os distritos, povoados e localidades registrados."}.items():
        prancha = prancha.replace(marca, valor)
    pranchas = destino / "atlas" / "pranchas"      # pasta vazia no modelo: o Git não a guarda
    pranchas.mkdir(parents=True, exist_ok=True)
    (pranchas / "01-localizacao.qmd").write_text(prancha, encoding="utf-8", newline="\n")
    atualizar_citacao(destino, trocas["@@ORGANIZACAO@@"])     # CITATION.cff, .zenodo.json, badges, Como citar


def limpo(texto: str) -> str:
    """Valor que vai entre aspas num TOML e no meio de textos."""
    return " ".join(str(texto).replace("\\", "/").replace('"', "'").split())


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--nome", default="", help="nome do município (dispensável com --relacao ou --ibge: vale o do OSM)")
    ap.add_argument("--ibge", default="", help="código IBGE de 7 dígitos (Brasil)")
    ap.add_argument("--pais", default="", help="país, ISO 3166-1 de duas letras (padrão: BR, ou o que o OSM disser)")
    ap.add_argument("--regiao", default="", help="estado, província ou região (padrão: a do OSM)")
    ap.add_argument("--uf", default="", help="o mesmo que --regiao, no Brasil")
    ap.add_argument("--codigo", default="", help="código oficial do município, fora do Brasil (opcional)")
    ap.add_argument("--slug")
    ap.add_argument("--destino", type=Path)
    ap.add_argument("--sem-rede", action="store_true", help="não consultar o OSM (informe --relacao, --bbox, --sede-bbox)")
    ap.add_argument("--relacao", type=int, help="relação do limite do município no OSM")
    ap.add_argument("--bbox", type=caixa)
    ap.add_argument("--sede-bbox", type=caixa)
    ap.add_argument("--wikidata", default="")
    ap.add_argument("--baixar", action="store_true", help="baixar o primeiro retrato do OSM")
    ap.add_argument("--git", action="store_true", help="git init e primeiro commit")
    ap.add_argument("--programa", type=Path, help="TOML de quem faz o atlas (padrão: catalogo/programa.toml do motor)")
    ap.add_argument("--organizacao", help="dona do repositório no GitHub (padrão: a do programa)")
    ap.add_argument("--privado", action="store_true", help="repositório privado: sem Pages, só artefato")
    args = ap.parse_args()

    codigo_pais, regiao = args.pais.upper(), args.regiao or args.uf
    if args.ibge and not re.fullmatch(r"\d{7}", args.ibge):
        sys.exit("--ibge deve ter 7 dígitos")
    if codigo_pais and not re.fullmatch(r"[A-Z]{2}", codigo_pais):
        sys.exit("--pais deve ter duas letras (ISO 3166-1), ex.: PT")
    if args.ibge and codigo_pais not in ("", "BR"):
        sys.exit("--ibge só vale no Brasil; fora dele, use --codigo")
    if not (args.nome or args.ibge or args.relacao):
        sys.exit("Informe o município: --ibge (Brasil), --relacao (limite no OSM) ou --nome com --pais")
    programa = dict(PROGRAMA)
    if args.programa:
        try:
            programa = {"coordenacao": "", "coordenacao_orcid": "", **ler_toml(args.programa)}
        except (OSError, tomllib.TOMLDecodeError) as erro:
            sys.exit(f"--programa: {erro}")
        faltam = [c for c in ("autoria", "instituicao", "organizacao", "hashtag_programa", "hashtag_projeto") if not programa.get(c)]
        if faltam:
            sys.exit(f"{args.programa}: faltam as chaves {', '.join(faltam)} (modelo: catalogo/programa.toml do motor)")
    organizacao = args.organizacao or programa["organizacao"]

    if args.sem_rede:
        if not (args.nome and args.relacao and args.bbox and args.sede_bbox):
            sys.exit("--sem-rede exige --nome, --relacao, --bbox e --sede-bbox")
        dados = {"nome": args.nome, "nome_latino": "", "relacao": args.relacao, "bbox": args.bbox, "sede_bbox": args.sede_bbox,
                 "wikidata": args.wikidata, "ibge": args.ibge, "pais": codigo_pais or "BR",
                 "regiao": regiao or ("MG" if (codigo_pais or "BR") == "BR" else ""), "regiao_osm": None}
    else:
        dados = buscar_no_osm(args.nome, args.ibge, args.relacao, codigo_pais or "BR")
        if codigo_pais and dados["pais"] != codigo_pais:
            print(f"Aviso: pelo OSM, o município fica em {dados['pais']}, não em {codigo_pais}; vale o --pais.", file=sys.stderr)
            dados["pais"] = codigo_pais
        dados.update({c: v for c, v in (("bbox", args.bbox), ("sede_bbox", args.sede_bbox), ("wikidata", args.wikidata),
                                        ("regiao", regiao)) if v})
    if dados["pais"] == "BR" and not dados["ibge"]:
        sys.exit("No Brasil, informe o código IBGE do município (--ibge, 7 dígitos)")
    nome, regiao = limpo(args.nome or dados["nome"]), limpo(dados["regiao"])
    s = args.slug or slug(nome) or slug(dados["nome_latino"])
    if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", s):
        sys.exit("O nome não tem letras latinas para formar o endereço do atlas: informe --slug (minúsculas, números e hífen)")
    destino = (args.destino or MOTOR.parent / f"atlas-{s}").resolve()
    if destino.exists() and any(destino.iterdir()):
        sys.exit(f"{destino} já existe e não está vazio.")
    if destino.exists():
        destino.rmdir()
    hora, minuto = horario(s)
    codigo = (f"IBGE {dados['ibge']}" if dados["pais"] == "BR" else f"código {limpo(args.codigo)}" if args.codigo
              else f"relação {dados['relacao']} do OpenStreetMap")
    criar(destino, {
        "@@NOME_COMPLETO@@": nome + (f" ({regiao})" if regiao else ""), "@@NOME@@": nome, "@@REGIAO@@": regiao or dados["pais"],
        "@@LUGAR@@": lugar_no_toml(dados["pais"], regiao, dados["ibge"], limpo(args.codigo), dados["regiao_osm"]),
        "@@CODIGO@@": codigo, "@@SLUG@@": s,
        "@@AUTORIA@@": limpo(programa["autoria"]), "@@INSTITUICAO_TEXTO@@": limpo(programa["instituicao"]).replace(" — ", ", "),
        "@@INSTITUICAO@@": limpo(programa["instituicao"]),
        "@@COORDENACAO@@": ("" if programa["coordenacao"] else "# ") + f'coordenacao = "{limpo(programa["coordenacao"])}"',
        "@@ORCID@@": f'coordenacao_orcid = "{limpo(programa["coordenacao_orcid"])}"',
        "@@HASHTAG_PROGRAMA@@": limpo(programa["hashtag_programa"]), "@@HASHTAG_PROJETO@@": limpo(programa["hashtag_projeto"]),
        "@@RELACAO@@": str(dados["relacao"]), "@@WIKIDATA@@": dados["wikidata"],
        "@@BBOX@@": str(dados["bbox"]), "@@SEDE_BBOX@@": str(dados["sede_bbox"]),
        "@@MOTOR@@": versao_motor(), "@@DATA@@": date.today().isoformat(), "@@ORGANIZACAO@@": organizacao,
        "@@HORA@@": str(hora), "@@MINUTO@@": str(minuto),
        "@@HOSPEDAGEM@@": "artefato" if args.privado else "pages",
        "@@URL@@": "" if args.privado else f"https://{organizacao}.github.io/atlas-{s}/",
        "@@SITE@@": ("gerados como artefato do workflow *Publicar atlas* (repositório privado, sem site público)"
                     if args.privado else f"https://{organizacao}.github.io/atlas-{s}/"),
    })
    if args.programa and programa.get("identidade"):
        shutil.copytree(args.programa.parent / programa["identidade"], destino / "identidade", dirs_exist_ok=True)
    print(f"Criado: {destino}")
    if args.baixar:
        if subprocess.run([sys.executable, str(MOTOR / "scripts" / "baixar_osm.py"), "--local", str(destino)]).returncode:
            return 1
    if args.git:
        subprocess.run(["git", "init", "-q", "-b", "main"], cwd=destino, check=True)
        subprocess.run(["git", "add", "-A"], cwd=destino, check=True)
        subprocess.run(["git", "commit", "-q", "-m", f"[CONFIG] Cria o atlas de {nome} (motor {versao_motor()})"],
                       cwd=destino, check=True)
    visibilidade = "privado" if args.privado else "público, com GitHub Pages da branch gh-pages"
    print("Próximos passos: conferir atlas.toml (sede_bbox, registro), rodar validar.py, criar o repositório "
          f"{organizacao}/atlas-{s} ({visibilidade}) e seguir docs/configuracao-github.md do motor.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
