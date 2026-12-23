"""Funções comuns aos scripts do motor do atlas: configuração, geometria e nomes.

Dois lugares:
  MOTOR  este repositório (atlas-motor): catálogo, livro, scripts, modelo de município;
  local  o repositório de um município (atlas-<cidade>): atlas.toml, temas.toml, dados/, atlas/.
Os scripts recebem o local em --local (padrão: a pasta atual).

Só biblioteca padrão (Python 3.11+), para que a verificação do CI rode sem
instalar nada. O que precisa de bibliotecas externas (mapas) fica em mapas.py.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tomllib
import unicodedata
from dataclasses import dataclass
from pathlib import Path

MOTOR = Path(__file__).resolve().parents[1]

# Saída em UTF-8 em qualquer sistema: no Windows, com a saída redirecionada (Git Bash, CI, arquivo),
# o Python usaria a página de código local e os acentos sairiam trocados.
for _saida in (sys.stdout, sys.stderr):
    if hasattr(_saida, "reconfigure"):
        _saida.reconfigure(encoding="utf-8", errors="replace")
CATALOGO = MOTOR / "catalogo"
SITUACOES = ("planejado", "em-andamento", "publicado")


# ---------------------------------------------------------------- Configuração
@dataclass
class Tema:
    id: str
    numero: int
    titulo: str
    situacao: str
    consulta: str
    referencia: str
    recorte: str
    proprio: bool = False          # prancha só deste município (fora do catálogo)
    cor: str = "#304068"           # cor dos objetos do tema no mapa
    mapa: str = "pontos"           # pontos (objetos em destaque sobre as vias) | linhas (rede: vias, estradas)
    indicadores: tuple = ()        # além de total e nome: "servico" (endereço, horário), "vias" (km, pavimento)
    cobra_nome: bool = False       # o objeto do tema costuma ter nome: a falta dele é lacuna
    texto: str = ""                # abertura da prancha (texto-modelo)
    revisado: str = ""             # data em que a equipe conferiu o texto-modelo (AAAA-MM-DD)
    excluir: tuple = ()            # regras do que fica de fora, por já estar em outra prancha
    fundo_agua: bool = False       # desenha a hidrografia ao fundo do mapa, como referência
    densidade: bool = False        # mapa a mais: objetos por km², em quadrículas
    vistas: tuple = ()             # mapas a mais, com outras classes: (id, título, classes)
    classes: tuple = ()            # classes de cor do mapa: (rótulo, cor, regras); ver classe_do_objeto

    def classe(self, tags: dict) -> tuple[str, str] | None:
        """(rótulo, cor) da classe do objeto, ou None se o tema não tem classes ou nenhuma casa."""
        return classe_do_objeto(self.classes, tags)

    @property
    def prancha(self) -> str:
        return f"{self.numero:02d}-{self.id}.qmd"

    @property
    def ativo(self) -> bool:
        return self.situacao != "planejado"


# Temas que todo mapa usa como fundo (vias e nomes das localidades): são baixados mesmo em "planejado".
TEMAS_DE_FUNDO = ("sistema-viario", "localizacao")
MAPAS = ("pontos", "linhas", "areas")
INDICADORES = ("servico", "vias", "linhas", "areas")


def _classes(lista) -> tuple:
    return tuple((str(c.get("rotulo", "")), str(c.get("cor", "")), tuple(c.get("filtro", ()))) for c in lista)


def _visual(base: dict, escolha: dict) -> dict:
    """cor, mapa, indicadores e classes de um tema: do catálogo, trocáveis pelo município."""
    return {"cor": escolha.get("cor", base.get("cor", "#304068")),
            "mapa": escolha.get("mapa", base.get("mapa", "pontos")),
            "cobra_nome": bool(escolha.get("nome", base.get("nome", False))),
            "texto": str(escolha.get("texto", base.get("texto", ""))),
            "revisado": str(escolha.get("revisado", "")),
            "indicadores": tuple(escolha.get("indicadores", base.get("indicadores", ()))),
            "excluir": tuple(escolha.get("excluir", base.get("excluir", ()))),
            "fundo_agua": bool(escolha.get("fundo_agua", base.get("fundo_agua", False))),
            "densidade": bool(escolha.get("densidade", base.get("densidade", False))),
            "vistas": tuple((str(v.get("id", "")), str(v.get("titulo", "")), _classes(v.get("classe", ())))
                            for v in escolha.get("vista", base.get("vista", ()))),
            "classes": _classes(escolha.get("classe", base.get("classe", ())))}


def casa_regras(tags: dict, regras) -> bool:
    """Alguma regra casa com as etiquetas? Regra: "chave=valor", com alternativas separadas por |
    ("landuse=farmland|orchard"); só a chave ("healthcare") aceita qualquer valor; "!name" casa quando a etiqueta falta."""
    for regra in regras:
        if regra.startswith("!"):
            if regra[1:] not in tags:
                return True
            continue
        chave, _, valores = regra.partition("=")
        if chave in tags and (not valores or re.fullmatch(valores, tags[chave])):
            return True
    return False


def classe_do_objeto(classes, tags: dict) -> tuple[str, str] | None:
    """Classe de cor de um objeto num tema com classes ([[tema.classe]] no catálogo ou no temas.toml
    do município: rotulo, cor e filtro). Vale a primeira classe cuja regra casa; sem nenhuma, None
    (o objeto fica na cor do tema, como "outros")."""
    for rotulo, cor, regras in classes:
        if casa_regras(tags, regras):
            return rotulo, cor
    return None


def ler_toml(arquivo: Path) -> dict:
    with arquivo.open("rb") as f:
        return tomllib.load(f)


def versao_motor() -> str:
    return (MOTOR / "VERSAO").read_text(encoding="utf-8").strip()


def argumento_local(ap: argparse.ArgumentParser) -> None:
    ap.add_argument("--local", type=Path, default=Path.cwd(),
                    help="repositório do município (padrão: a pasta atual)")


def ler_config(local: Path) -> dict:
    return ler_toml(local / "atlas.toml")


PROGRAMA = ler_toml(CATALOGO / "programa.toml")   # quem faz o atlas, quando o atlas.toml não diz


def pais(config: dict) -> str:
    """País do município (ISO 3166-1, duas letras). Sem a chave, Brasil: é o caso dos atlas criados
    antes da v0.16.0."""
    return str(config.get("municipio", {}).get("pais") or "BR").upper()


def regiao(config: dict) -> str:
    """Estado, província ou região do município, como aparece nos textos: a sigla da UF, no Brasil."""
    mun = config.get("municipio", {})
    return str(mun.get("regiao") or mun.get("uf") or "")


def nome_completo(config: dict) -> str:
    """"Rio Paranaíba (MG)", "Óbidos (Centro)" ou só o nome, sem região."""
    r = regiao(config)
    return config["municipio"]["nome"] + (f" ({r})" if r else "")


# ---------------------------------------------------------------- Versão declarada
CACHE_VERSOES = Path(os.environ.get("ATLAS_MOTOR_CACHE", Path.home() / ".cache" / "atlas-motor"))


def tirar_somente_leitura(funcao, caminho, _info) -> None:
    """No Windows (e em pastas do OneDrive), o Quarto deixa itens somente leitura que o
    rmtree não apaga: tira o atributo e tenta de novo."""
    os.chmod(caminho, 0o700)
    funcao(caminho)


def _local_dos_argumentos(argv: list[str]) -> Path:
    for i, a in enumerate(argv):
        if a == "--local" and i + 1 < len(argv):
            return Path(argv[i + 1])
        if a.startswith("--local="):
            return Path(a.split("=", 1)[1])
    return Path.cwd()


def _extrair_versao(versao: str, destino: Path) -> None:
    """Extrai a tag do clone local do motor para o cache (as tags do motor nunca mudam)."""
    r = subprocess.run(["git", "-C", str(MOTOR), "archive", "--format=tar", f"refs/tags/{versao}"],
                       capture_output=True)
    if r.returncode:
        sys.exit(f"O atlas.toml declara o motor {versao}, que não está no clone do motor em {MOTOR}.\n"
                 f"Rode: git -C \"{MOTOR}\" fetch --tags   (ou use --motor-atual para usar o motor desta pasta)")
    temporario = destino.with_name(destino.name + ".parcial")
    shutil.rmtree(temporario, ignore_errors=True)
    temporario.mkdir(parents=True)
    with tarfile.open(fileobj=io.BytesIO(r.stdout)) as tar:
        if hasattr(tarfile, "data_filter"):               # Python 3.11.4+
            tar.extractall(temporario, filter="data")
        else:
            tar.extractall(temporario)
    temporario.replace(destino)


def usar_versao_declarada(script: str) -> None:
    """Roda o script na versão do motor declarada no atlas.toml do município.

    Localmente, o motor ao lado pode estar em outra versão; neste caso, a versão declarada é
    extraída da tag (cache em ~/.cache/atlas-motor/) e o script dela roda no lugar deste.
    No CI o motor já vem na versão declarada e nada muda. --motor-atual (ou ATLAS_MOTOR_ATUAL=1)
    força o motor desta pasta, para desenvolver o próprio motor."""
    if "--motor-atual" in sys.argv:
        sys.argv.remove("--motor-atual")
        return
    if os.environ.get("ATLAS_MOTOR_ATUAL"):
        return
    argv = sys.argv[1:]
    local = _local_dos_argumentos(argv).resolve()
    if local == MOTOR or MOTOR in local.parents:          # município de exemplo dos testes
        return
    try:
        declarada = ler_config(local)["motor"]["versao"]
    except (OSError, KeyError, tomllib.TOMLDecodeError):
        return                                             # o próprio script reporta o problema
    if declarada == versao_motor():
        return
    pasta = CACHE_VERSOES / declarada
    if not (pasta / "scripts" / script).exists():
        _extrair_versao(declarada, pasta)
    if script == "construir.py" and (local / "_construcao").exists():
        # versões antigas apagam _construcao sem tratar itens somente leitura
        shutil.rmtree(local / "_construcao", onerror=tirar_somente_leitura)
    print(f"O atlas.toml declara o motor {declarada}; usando essa versão (este motor é {versao_motor()}; "
          "--motor-atual usa este).", file=sys.stderr, flush=True)
    env = dict(os.environ, ATLAS_MOTOR_ATUAL="1")
    sys.exit(subprocess.run([sys.executable, str(pasta / "scripts" / script), *argv], env=env).returncode)


def ler_temas(local: Path) -> list[Tema]:
    """Catálogo do motor combinado com o temas.toml do município.

    No município: [tema.<id>] com situacao (e, opcionalmente, referencia, recorte, titulo).
    Um id fora do catálogo é prancha própria do município e precisa de numero, titulo e
    consulta (em consultas/ do município).
    """
    catalogo = {t["id"]: t for t in ler_toml(CATALOGO / "temas.toml")["tema"]}
    # A base oficial do catálogo só vale nos países dela (paises); nos demais o tema fica sem base,
    # a não ser que o município aponte a sua em referencia.
    try:
        onde = pais(ler_config(local))
    except (OSError, tomllib.TOMLDecodeError):
        onde = "BR"
    escolhas = ler_toml(local / "temas.toml").get("tema", {}) if (local / "temas.toml").exists() else {}
    if isinstance(escolhas, list):               # formato anterior ao motor ([[tema]] com id), em commits antigos
        escolhas = {t["id"]: t for t in escolhas if "id" in t}
    temas = []
    for tid, base in catalogo.items():
        e = escolhas.get(tid, {})
        temas.append(Tema(id=tid, numero=base["numero"], titulo=e.get("titulo", base["titulo"]),
                          situacao=e.get("situacao", "planejado"), consulta=base["consulta"],
                          referencia=e.get("referencia", base["referencia"] if onde in base.get("paises", [onde]) else "interno"),
                          recorte=e.get("recorte", base["recorte"]), **_visual(base, e)))
    for tid, e in escolhas.items():
        if tid not in catalogo:
            temas.append(Tema(id=tid, numero=e.get("numero", 0), titulo=e.get("titulo", tid),
                              situacao=e.get("situacao", "planejado"), consulta=e.get("consulta", ""),
                              referencia=e.get("referencia", "interno"), recorte=e.get("recorte", "municipio"),
                              proprio=True, **_visual({}, e)))
    return sorted(temas, key=lambda t: t.numero)


def caminho_consulta(local: Path, tema: Tema) -> Path:
    """Consulta do município (consultas/) se existir; senão, a do catálogo."""
    propria = local / "consultas" / tema.consulta
    return propria if propria.exists() or tema.proprio else CATALOGO / "consultas" / tema.consulta


def ler_esquemas(local: Path) -> dict[str, tuple[Path, dict]]:
    """Esquemas dos CSV de dados/curados/: os do catálogo e os próprios do município
    (dados/esquemas/), que prevalecem quando descrevem o mesmo arquivo."""
    esquemas = {}
    for pasta in (CATALOGO / "esquemas", local / "dados" / "esquemas"):
        for arq in sorted(pasta.glob("*.toml")):
            try:
                e = ler_toml(arq)
            except tomllib.TOMLDecodeError as erro:
                esquemas[f"!{arq}"] = (arq, {"_erro": str(erro)})
                continue
            esquemas[e.get("arquivo", arq.stem + ".csv")] = (arq, e)
    return esquemas


def ler_csv(arquivo: Path) -> tuple[list[str], list[dict]]:
    with arquivo.open(encoding="utf-8", newline="") as f:
        leitor = csv.DictReader(f)
        linhas = list(leitor)
        return list(leitor.fieldnames or []), linhas


def escrever_json(arquivo: Path, dados) -> None:
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    # Fim de linha LF também no Windows: o mesmo retrato gera o mesmo arquivo em qualquer sistema.
    arquivo.write_text(json.dumps(dados, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")


# ---------------------------------------------------------------- Formatos (pt-BR)
def numero(valor: float, casas: int = 1) -> str:
    """Número no formato brasileiro: 3213.64 -> "3.213,6"; 9 (casas=0) -> "9"."""
    return f"{valor:,.{casas}f}".translate(str.maketrans(",.", ".,"))


def porcentagem(valor: float | None) -> str:
    """88.9 -> "88,9%"; 100.0 -> "100%"; None -> "—"."""
    return "—" if valor is None else numero(valor).removesuffix(",0") + "%"


def data_br(iso: str) -> str:
    """"2026-10-21T20:01:36Z" ou "2026-10-21" -> "21/10/2026"; o que não for data volta como veio."""
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", iso or "")
    return f"{m[3]}/{m[2]}/{m[1]}" if m else iso


def texto_md(texto: str) -> str:
    """Texto vindo de dados (nomes do OSM ou de bases oficiais) para uma célula de tabela Markdown."""
    return re.sub(r"\s+", " ", str(texto)).replace("|", "\\|").strip()


# ---------------------------------------------------------------- Geometria
def aneis_externos(relacao: dict) -> list[list[tuple[float, float]]]:
    """Junta os caminhos 'outer' de uma relação do Overpass (out geom) em anéis (lon, lat)."""
    pedacos = [[(p["lon"], p["lat"]) for p in m["geometry"]]
               for m in relacao.get("members", []) if m.get("type") == "way" and m.get("role") == "outer"]
    aneis = []
    while pedacos:
        anel = pedacos.pop(0)
        while anel[0] != anel[-1]:
            for i, p in enumerate(pedacos):
                if p[0] == anel[-1]:
                    anel += p[1:]
                elif p[-1] == anel[-1]:
                    anel += p[-2::-1]
                else:
                    continue
                pedacos.pop(i)
                break
            else:
                break                     # anel aberto: dados incompletos
        aneis.append(anel)
    return aneis


def dentro(lon: float, lat: float, aneis: list) -> bool:
    """Ponto no polígono (par-ímpar), para um ou mais anéis."""
    res = False
    for anel in aneis:
        for (x1, y1), (x2, y2) in zip(anel, anel[1:]):
            if (y1 > lat) != (y2 > lat) and lon < x1 + (lat - y1) * (x2 - x1) / (y2 - y1):
                res = not res
    return res


def distancia_m(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    """Distância em metros (haversine)."""
    r = 6371008.8
    f1, f2 = math.radians(lat1), math.radians(lat2)
    df, dl = f2 - f1, math.radians(lon2 - lon1)
    a = math.sin(df / 2) ** 2 + math.cos(f1) * math.cos(f2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def linhas_de(geometria: dict) -> list[list]:
    """As linhas de uma geometria linear: uma (LineString) ou várias (MultiLineString, que é
    como fica a via cortada pelo limite em mais de um trecho). Outras geometrias: nenhuma."""
    if geometria["type"] == "LineString":
        return [geometria["coordinates"]]
    if geometria["type"] == "MultiLineString":
        return list(geometria["coordinates"])
    return []


def poligonos_de(geometria: dict) -> list[list]:
    """Os polígonos de uma geometria de área, cada um como lista de anéis (o primeiro é o externo):
    um (Polygon) ou vários (MultiPolygon, que é como fica a relação multipolígono do OSM)."""
    if geometria["type"] == "Polygon":
        return [geometria["coordinates"]]
    if geometria["type"] == "MultiPolygon":
        return list(geometria["coordinates"])
    return []


def coordenadas(geometria: dict) -> list[tuple[float, float]]:
    """Todos os vértices de uma geometria GeoJSON (ponto, linha, área e as formas "Multi" das duas)."""
    t, c = geometria["type"], geometria["coordinates"]
    if t == "Point":
        return [tuple(c)]
    if t in ("LineString", "MultiLineString"):
        return [tuple(p) for linha in linhas_de(geometria) for p in linha]
    if t in ("Polygon", "MultiPolygon"):
        return [tuple(p) for poligono in poligonos_de(geometria) for anel in poligono for p in anel]
    raise ValueError(f"geometria não suportada: {t}")


def ponto_representativo(geometria: dict) -> tuple[float, float]:
    pts = coordenadas(geometria)
    if geometria["type"] in ("LineString", "MultiLineString"):
        return pts[len(pts) // 2]
    if geometria["type"] == "MultiPolygon":       # centro do maior polígono (o que tem mais vértices)
        pts = [tuple(p) for p in max(poligonos_de(geometria), key=lambda pol: len(pol[0]))[0]]
    return sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)


def area_m2(geometria: dict) -> float:
    """Área em metros quadrados de uma geometria de área (anéis internos descontados); outras: zero.
    Plano local na latitude média de cada anel: erro desprezível na escala de um município."""
    def anel_m2(anel) -> float:
        if len(anel) < 4:
            return 0.0
        fx = math.cos(math.radians(sum(p[1] for p in anel) / len(anel)))
        soma = sum(a[0] * fx * b[1] - b[0] * fx * a[1] for a, b in zip(anel, anel[1:]))
        return abs(soma) / 2 * 111_194.9 ** 2
    return sum(anel_m2(pol[0]) - sum(anel_m2(furo) for furo in pol[1:]) for pol in poligonos_de(geometria) if pol)


def _distancia_segmento_m(lon: float, lat: float, a, b) -> float:
    """Distância em metros do ponto ao segmento a-b (plano local: erro desprezível a poucos km)."""
    fx = math.cos(math.radians(lat))
    ax, ay, bx, by = (a[0] - lon) * fx, a[1] - lat, (b[0] - lon) * fx, b[1] - lat
    dx, dy = bx - ax, by - ay
    t = 0.0 if not (dx or dy) else max(0.0, min(1.0, -(ax * dx + ay * dy) / (dx * dx + dy * dy)))
    return math.hypot(ax + t * dx, ay + t * dy) * 111_194.9


def distancia_geometria_m(lon: float, lat: float, geometria: dict) -> float:
    """Distância em metros do ponto ao objeto: zero dentro de um polígono; senão, até a borda
    (polígono) ou até a linha. Medir até o "centro" do objeto afastaria os lotes grandes: a
    coordenada oficial de uma escola costuma cair em qualquer lugar do terreno."""
    t, c = geometria["type"], geometria["coordinates"]
    if t == "Point":
        return distancia_m(lon, lat, c[0], c[1])
    if t in ("Polygon", "MultiPolygon"):
        for pol in poligonos_de(geometria):
            if dentro(lon, lat, pol[:1]) and not any(dentro(lon, lat, [furo]) for furo in pol[1:]):
                return 0.0
        partes = [anel for pol in poligonos_de(geometria) for anel in pol]
    else:
        partes = linhas_de(geometria)
    return min((_distancia_segmento_m(lon, lat, a, b) for parte in partes for a, b in zip(parte, parte[1:])),
               default=float("inf"))


def _area_dentro_de(poligono: list, arestas_limite: list, linhas: int = 200) -> float:
    """Fração (0 a 1) da área de um polígono que fica dentro do limite, por linhas de varredura:
    em cada linha horizontal, compara os trechos do polígono com os do limite. Não depende de como
    as bordas se cruzam nem falha quando o polígono usa a própria divisa como borda."""
    ys = [p[1] for p in poligono[0]]
    base, passo = min(ys), (max(ys) - min(ys)) / linhas
    if not passo:
        return 0.0

    def trechos(arestas) -> list[list[tuple[float, float]]]:
        xs = [[] for _ in range(linhas)]
        for (x1, y1), (x2, y2) in arestas:
            if y1 == y2:
                continue
            baixo, alto = min(y1, y2), max(y1, y2)
            # linha k em base + (k + 0,5) * passo, no intervalo [baixo, alto)
            for k in range(max(0, math.ceil((baixo - base) / passo - 0.5)),
                           min(linhas, math.ceil((alto - base) / passo - 0.5))):
                xs[k].append(x1 + (base + (k + 0.5) * passo - y1) * (x2 - x1) / (y2 - y1))
        return [list(zip(sorted(x)[::2], sorted(x)[1::2])) for x in xs]

    total = parte = 0.0
    do_poligono = trechos([(a[:2], b[:2]) for anel in poligono for a, b in zip(anel, anel[1:])])
    do_limite = trechos([(a, b) for a, b in arestas_limite if max(a[1], b[1]) >= base and min(a[1], b[1]) <= max(ys)])
    for pol, lim in zip(do_poligono, do_limite):
        total += sum(b - a for a, b in pol)
        parte += sum(max(0.0, min(b, d) - max(a, c)) for a, b in pol for c, d in lim)
    return parte / total if total else 0.0


def area_dentro_m2(geometria: dict, indice: IndiceDeBordas) -> float:
    """Área (m²) da parte da geometria que está dentro do limite. Só os polígonos perto da divisa
    são medidos por varredura; os outros estão inteiros de um lado ou do outro."""
    soma = 0.0
    for pol in poligonos_de(geometria):
        if not pol or len(pol[0]) < 4:
            continue
        area = area_m2({"type": "Polygon", "coordinates": pol})
        if any(indice.perto(a, b) for a, b in zip(pol[0], pol[0][1:])):
            area *= _area_dentro_de(pol, indice.arestas)
        elif not dentro(*pol[0][0][:2], indice.aneis):
            area = 0.0 if not indice.dentro_de(pol[0]) else area * _area_dentro_de(pol, indice.arestas)
        soma += area
    return soma


class IndiceDeBordas:
    """Arestas dos anéis do limite numa grade, para achar depressa as que um segmento pode cruzar."""

    def __init__(self, aneis: list, celula: float = 0.01) -> None:
        self.aneis, self.celula, self.grade = aneis, celula, {}
        self.arestas = [(a, b) for anel in aneis for a, b in zip(anel, anel[1:])]
        for a, b in self.arestas:
            for chave in self._celulas(a, b):
                self.grade.setdefault(chave, []).append((a, b))

    def perto(self, a, b) -> bool:
        """O segmento a-b passa por alguma célula da grade que tem um pedaço do limite?"""
        return any(chave in self.grade for chave in self._celulas(a, b))

    def dentro_de(self, anel) -> bool:
        """O limite está (ao menos em parte) dentro deste anel?"""
        return any(dentro(*a, [anel]) for a in (limite[0] for limite in self.aneis))

    def _celulas(self, a, b):
        c = self.celula
        for i in range(math.floor(min(a[0], b[0]) / c), math.floor(max(a[0], b[0]) / c) + 1):
            for j in range(math.floor(min(a[1], b[1]) / c), math.floor(max(a[1], b[1]) / c) + 1):
                yield i, j

    def cruzamentos(self, a, b) -> list[float]:
        """Posições (entre 0 e 1) em que o segmento a-b cruza o limite, em ordem."""
        ts = set()
        for chave in self._celulas(a, b):
            for p, q in self.grade.get(chave, ()):
                rx, ry, sx, sy = b[0] - a[0], b[1] - a[1], q[0] - p[0], q[1] - p[1]
                den = rx * sy - ry * sx
                if not den:
                    continue                       # paralelos
                t = ((p[0] - a[0]) * sy - (p[1] - a[1]) * sx) / den
                u = ((p[0] - a[0]) * ry - (p[1] - a[1]) * rx) / den
                if 0 < t < 1 and 0 <= u <= 1:
                    ts.add(t)
        return sorted(ts)


def recortar_linha(pontos: list, indice: IndiceDeBordas, casas: int = 7) -> list[list]:
    """Trechos da linha que ficam dentro do limite (lista de listas de [lon, lat]).

    A linha é cortada onde cruza o limite; o ponto de corte entra nos trechos, arredondado como as
    demais coordenadas. Quem decide se um pedaço está dentro é o ponto médio dele, o que também
    resolve a linha que só toca o limite. Entre dois cruzamentos nada muda de lado, e por isso o
    teste de ponto no polígono só roda no começo da linha e nos segmentos que cruzam o limite."""
    trechos, atual, lado = [], [], None           # lado: True dentro, False fora, None ainda não se sabe

    def meio_dentro(a, b, t0, t1) -> bool:
        tm = (t0 + t1) / 2
        return dentro(a[0] + (b[0] - a[0]) * tm, a[1] + (b[1] - a[1]) * tm, indice.aneis)

    def ponto(a, b, t):
        if t <= 0:
            return list(a)
        if t >= 1:
            return list(b)
        return [round(a[0] + (b[0] - a[0]) * t, casas), round(a[1] + (b[1] - a[1]) * t, casas)]

    def fechar():
        nonlocal atual
        if len(atual) >= 2:
            trechos.append(atual)
        atual = []

    for a, b in zip(pontos, pontos[1:]):
        cortes = [0.0, *indice.cruzamentos(a, b), 1.0]
        for t0, t1 in zip(cortes, cortes[1:]):
            if lado is None or len(cortes) > 2:
                lado = meio_dentro(a, b, t0, t1)
            if lado:
                atual = atual or [ponto(a, b, t0)]
                if atual[-1] != ponto(a, b, t1):
                    atual.append(ponto(a, b, t1))
            else:
                fechar()
    fechar()
    return trechos


def ler_limite(local: Path) -> list[list[tuple[float, float]]]:
    dados = json.loads((local / "dados" / "osm" / "limite.geojson").read_text(encoding="utf-8"))
    geometria = dados["features"][0]["geometry"]
    return [[tuple(p) for p in anel] for anel in geometria["coordinates"]]


# ---------------------------------------------------------------- Nomes
SUFIXOS = {"filho", "filha", "neto", "neta", "junior", "júnior", "sobrinho", "sobrinha"}


def sobrenome_e_prenome(nome: str) -> tuple[str, str]:
    """"Rodrigo Smarzaro" -> ("Smarzaro", "Rodrigo"); "João Souza Filho" -> ("Souza Filho", "João");
    partículas ficam com o prenome ("João da Silva" -> ("Silva", "João da")), como na NBR 6023."""
    p = nome.split()
    n = 2 if len(p) > 2 and p[-1].lower() in SUFIXOS else 1
    return " ".join(p[-n:]), " ".join(p[:-n])


ABREVIACOES = {
    r"\be\.?\s*e\.?\b": "escola estadual",
    r"\be\.?\s*m\.?\b": "escola municipal",
    r"\bemef\b": "escola municipal de ensino fundamental",
    r"\bcmei\b": "centro municipal de educacao infantil",
    r"\bprof\.?\b": "professor",
    r"\bprofa\.?\b": "professora",
    r"\bdr\.?\b": "doutor",
    r"\bubs\b": "unidade basica de saude",
    r"\besf\b": "estrategia saude da familia",
    r"\bsta\.?\b": "santa",
    r"\bsto\.?\b": "santo",
    r"\bn\.?\s*s(ra)?\.?\b": "nossa senhora",
}


def normalizar_nome(nome: str) -> str:
    """Minúsculas, sem acentos e com as abreviações usuais expandidas. As letras de qualquer
    alfabeto ficam (sem elas, dois nomes em japonês virariam o mesmo texto vazio)."""
    t = re.sub("[\u0300-\u036f]", "", unicodedata.normalize("NFKD", nome))      # só os acentos
    t = unicodedata.normalize("NFC", t).casefold()
    for padrao, troca in ABREVIACOES.items():
        t = re.sub(padrao, troca, t)
    # Pontuação vira espaço; as marcas (vogais do hindi, do tailandês...) fazem parte da palavra.
    t = "".join(c if c.isalnum() or unicodedata.category(c)[0] == "M" else " " for c in t)
    return re.sub(r"\s+", " ", t).strip()
