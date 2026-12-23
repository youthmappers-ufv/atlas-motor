"""Mapas das pranchas (PNG), com layout cartográfico: limite, objetos do tema, legenda,
escala, norte e atribuição. Precisa do matplotlib (requirements.txt).

Dois mapas por recorte:
  desenhar             o tema no OpenStreetMap (pontos, linhas ou áreas, conforme o catálogo);
  desenhar_comparacao  as duas fontes, nos temas com base oficial: itens nas duas, só no
                       OpenStreetMap e só na base oficial (estes numerados, como na tabela).

Usado por construir.py; direto: python <motor>/scripts/mapas.py --local <município> --tema educacao
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib import font_manager  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402

from comparacao import CLASSES_RAZAO, CORES_NOMES, SEM_BASE  # noqa: E402
from comum import (Tema, area_m2, argumento_local, ler_config, ler_limite, ler_temas, linhas_de, poligonos_de,  # noqa: E402
                   ponto_representativo, regiao)
from indicadores import calcular, feicoes_do_tema, ler_feicoes  # noqa: E402

# Nomes em outros alfabetos: a DejaVu Sans não tem japonês, chinês, coreano, tailandês nem devanágari.
# Vale a primeira fonte instalada que tiver a letra.
FONTES_DE_RESERVA = ("Noto Sans CJK JP", "Noto Sans CJK SC", "Yu Gothic", "Microsoft YaHei", "Malgun Gothic", "Hiragino Sans",
                     "Noto Sans Devanagari", "Noto Sans Thai", "Nirmala UI", "Leelawadee UI", "Segoe UI", "Arial Unicode MS")
_instaladas = {f.name for f in font_manager.fontManager.ttflist}
plt.rcParams["font.family"] = ["DejaVu Sans"] + [f for f in FONTES_DE_RESERVA if f in _instaladas]

# Cores fixas do mapa (fundo, limite, textos); a cor dos objetos vem do tema (catálogo: cor).
BORDO, CINZA, CLARO, AGUA, VIA_FUNDO = "#7A1C1C", "#303030", "#F4F1E8", "#3A7BD5", "#C9C9C9"
FALTA = "#C62828"                                 # itens só na base oficial (lacunas do mapa)
ROTULOS_MAX = 40                                  # acima disso o mapa viraria uma lista de nomes
MUITOS_PONTOS = 150                               # acima disso os símbolos encolhem, para não virarem mancha
ALTURA_MAX = 9.0                                  # polegadas: município comprido no sentido norte-sul
ESCALAS_KM = (100, 50, 20, 10, 5, 2, 1, 0.5, 0.2, 0.1)
# Ordem em que os nomes das localidades disputam espaço no mapa.
ORDEM_LUGARES = ("city", "town", "village", "hamlet", "locality", "isolated_dwelling")
GRADE = "#8A8A8A"                                 # linhas e rótulos da grade de coordenadas
# Passos da grade, em segundos de arco: vale o maior que ainda dá pelo menos três linhas no mapa.
PASSOS_GRADE = (3600, 1800, 900, 600, 300, 120, 60, 30, 15, 10, 5)


def caixa(recorte: str, config: dict) -> tuple[float, float, float, float]:
    return tuple(config["municipio"]["sede_bbox" if recorte == "sede" else "bbox"])


def na_caixa(x: float, y: float, cx: tuple) -> bool:
    s, o, n, l = cx
    return o <= x <= l and s <= y <= n


def passo_da_grade(extensao_graus: float) -> int:
    """Passo da grade (em segundos de arco) para um mapa com essa extensão no menor lado."""
    return next((p for p in PASSOS_GRADE if extensao_graus * 3600 / p >= 2.5), PASSOS_GRADE[-1])


def rotulo_da_grade(segundos: int, eixo: str, passo: int) -> str:
    """Coordenada em graus e minutos (e segundos, se o passo pedir): -69300, "lat" -> 19°15′S."""
    letra = ("N" if segundos >= 0 else "S") if eixo == "lat" else ("E" if segundos >= 0 else "W")
    g, resto = divmod(abs(segundos), 3600)
    m, seg = divmod(resto, 60)
    return f"{g}°{m:02d}′" + (f"{seg:02d}″" if passo < 60 else "") + letra


def _grade(ax, cx: tuple) -> None:
    """Grade de coordenadas geográficas: linhas finas e os valores junto às bordas esquerda
    (latitude) e superior (longitude). Os cantos ficam livres para o norte e a escala."""
    s, o, n, l = cx
    passo = passo_da_grade(min(n - s, l - o))
    estilo = dict(color=GRADE, lw=0.3, alpha=0.55, zorder=1.2)
    texto = dict(fontsize=5, color=GRADE, zorder=7,
                 bbox=dict(boxstyle="round,pad=0.1", facecolor="white", edgecolor="none", alpha=0.7))
    for k in range(math.ceil(s * 3600 / passo), math.floor(n * 3600 / passo) + 1):
        y = k * passo / 3600
        ax.plot([o, l], [y, y], **estilo)
        if 0.1 < (y - s) / (n - s) < 0.97:         # acima da escala
            ax.text(o + (l - o) * 0.008, y, rotulo_da_grade(k * passo, "lat", passo), ha="left", va="center", **texto)
    for k in range(math.ceil(o * 3600 / passo), math.floor(l * 3600 / passo) + 1):
        x = k * passo / 3600
        ax.plot([x, x], [s, n], **estilo)
        if 0.05 < (x - o) / (l - o) < 0.88:        # antes do norte
            ax.text(x, n - (n - s) * 0.008, rotulo_da_grade(k * passo, "lon", passo), ha="center", va="top", **texto)


def ler_uf(local: Path) -> list:
    """Contorno do estado, para o encarte de localização (dados/oficiais/uf/, de baixar_bases.py
    --base uf). Sem o arquivo, lista vazia: o mapa do município sai sem encarte."""
    arq = local / "dados" / "oficiais" / "uf" / "uf.geojson"
    try:
        feicoes = json.loads(arq.read_text(encoding="utf-8"))["features"]
    except (OSError, ValueError, KeyError):
        return []
    return [p[0] for f in feicoes for p in poligonos_de(f["geometry"])]


def _encarte(ax, local: Path, recorte: str, config: dict) -> None:
    """Encarte de localização, no canto inferior direito: a sede dentro do município (mapa da
    sede) ou o município dentro do estado (mapa do município, se houver o contorno do estado)."""
    limite = ler_limite(local)
    if recorte == "sede":
        fundo, destaque = limite, None
        s, o, n, l = caixa("sede", config)
        marca = [(o, s), (l, s), (l, n), (o, n), (o, s)]
    else:
        fundo, destaque, marca = ler_uf(local), limite, None
        if not fundo:
            return
    xs = [x for anel in fundo for x, _ in anel]
    ys = [y for anel in fundo for _, y in anel]
    mx, my = (max(xs) - min(xs)) * 0.06, (max(ys) - min(ys)) * 0.06
    ins = ax.inset_axes([0.775, 0.05, 0.21, 0.21], zorder=8)
    ins.set_xlim(min(xs) - mx, max(xs) + mx)
    ins.set_ylim(min(ys) - my, max(ys) + my)
    ins.set_aspect(1 / math.cos(math.radians((min(ys) + max(ys)) / 2)), adjustable="box", anchor="SE")
    ins.set_xticks([])
    ins.set_yticks([])
    ins.set_facecolor("white")
    for lado in ins.spines.values():
        lado.set_edgecolor("#BBBBBB")
        lado.set_linewidth(0.6)
    for anel in fundo:
        ax_x, ax_y = zip(*anel)
        ins.fill(ax_x, ax_y, facecolor=CLARO, edgecolor=CINZA, linewidth=0.4)
    if destaque:                                   # o município no estado: pequeno demais sem um círculo em volta
        for anel in destaque:
            ax_x, ax_y = zip(*anel)
            ins.fill(ax_x, ax_y, facecolor=FALTA, edgecolor=FALTA, linewidth=0.3)
        cx = [x for anel in destaque for x, _ in anel]
        cy = [y for anel in destaque for _, y in anel]
        ins.scatter([(min(cx) + max(cx)) / 2], [(min(cy) + max(cy)) / 2], s=42, facecolors="none", edgecolors=FALTA,
                    linewidths=0.8)
        titulo = f"Localização em {regiao(config) or 'na região'}"
    else:
        ax_x, ax_y = zip(*marca)
        ins.fill(ax_x, ax_y, facecolor=FALTA, edgecolor=FALTA, linewidth=0.8, alpha=0.9)
        titulo = "Localização no município"
    ins.set_title(titulo, fontsize=5, color=CINZA, pad=2)


class Espaco:
    """Áreas do mapa já ocupadas por texto (em pontos tipográficos): um nome só entra onde cabe."""

    def __init__(self, ax, cx: tuple) -> None:
        self.s, self.o, self.n, self.l = cx
        largura, altura = ax.figure.get_size_inches() * 72
        self.px, self.py = largura / (self.l - self.o), altura / (self.n - self.s)
        self.largura, self.altura = largura, altura
        # norte (em cima, à direita) e escala (embaixo, à esquerda)
        self.ocupadas = [(largura * 0.92, altura * 0.86, largura, altura), (0, 0, largura * 0.32, altura * 0.08)]

    def ponto(self, x: float, y: float) -> tuple[float, float]:
        return (x - self.o) * self.px, (y - self.s) * self.py

    def reservar(self, x0: float, y0: float, x1: float, y1: float) -> bool:
        """Ocupa o retângulo se ele cabe no mapa e não encosta em outro."""
        if x0 < 0 or y0 < 0 or x1 > self.largura or y1 > self.altura:
            return False
        if any(x0 < c and a < x1 and y0 < d and b < y1 for a, b, c, d in self.ocupadas):
            return False
        self.ocupadas.append((x0, y0, x1, y1))
        return True


def largura_do_texto(texto: str, corpo: float) -> float:
    """Largura aproximada em pontos; letras de alfabetos largos (japonês, chinês, coreano) contam o dobro."""
    return sum(1.0 if ord(c) > 0x2E80 else 0.54 for c in texto) * corpo


def _base(local: Path, recorte: str, config: dict, vias_de_fundo: bool):
    """Figura com o limite, as vias de referência, os nomes das localidades (no município), a
    grade de coordenadas e o encarte de localização."""
    s, o, n, l = caixa(recorte, config)
    fx = math.cos(math.radians((s + n) / 2))
    largura = 7.0
    altura = largura * (n - s) / ((l - o) * fx)
    if altura > ALTURA_MAX:
        largura, altura = largura * ALTURA_MAX / altura, ALTURA_MAX
    fig, ax = plt.subplots(figsize=(largura, altura), dpi=200)
    ax.set_xlim(o, l)
    ax.set_ylim(s, n)
    ax.set_aspect(1 / fx)
    ax.set_axis_off()
    fig.subplots_adjust(0, 0, 1, 1)
    ax.add_patch(plt.Rectangle((o, s), l - o, n - s, color="#FFFFFF", zorder=0))
    for anel in ler_limite(local):
        xs, ys = zip(*anel)
        ax.fill(xs, ys, color=CLARO, zorder=1)
        ax.plot(xs, ys, color=BORDO, lw=1.2, ls=(0, (5, 2)), zorder=6)
    if vias_de_fundo:
        for f in ler_feicoes(local, "sistema-viario"):
            hw = f["properties"]["tags"].get("highway", "")
            if recorte != "sede" and not hw.startswith(("trunk", "primary", "secondary", "tertiary", "unclassified")):
                continue
            for linha in linhas_de(f["geometry"]):
                xs, ys = zip(*linha)
                ax.plot(xs, ys, color=VIA_FUNDO, lw=0.9 if recorte == "sede" else 0.35, zorder=1.5)
    espaco = Espaco(ax, (s, o, n, l))
    ax.espaco = espaco                             # os nomes dos objetos (_rotular) respeitam os das localidades
    if recorte == "sede" or ler_uf(local):
        espaco.reservar(espaco.largura * 0.76, 0, espaco.largura, espaco.altura * 0.3)        # encarte
    if recorte != "sede":
        lugares = [f for f in ler_feicoes(local, "localizacao")
                   if f["properties"]["tags"].get("name") and f["geometry"]["type"] == "Point"]
        def peso(f):
            lugar = f["properties"]["tags"].get("place")
            return ORDEM_LUGARES.index(lugar) if lugar in ORDEM_LUGARES else len(ORDEM_LUGARES)
        for f in sorted(lugares, key=peso):
            nome = f["properties"]["tags"]["name"]
            x, y = f["geometry"]["coordinates"]
            px, py = espaco.ponto(x, y)
            meia, base = largura_do_texto(nome, 6.5) / 2, py + espaco.altura * 0.012
            if espaco.reservar(px - meia, base, px + meia, base + 8):
                ax.text(x, y + (n - s) * 0.012, nome, ha="center", va="bottom", fontsize=6.5, color=CINZA,
                        style="italic", zorder=8)
    _grade(ax, (s, o, n, l))
    _encarte(ax, local, recorte, config)
    return fig, ax


def _legenda_de_fundo(itens: list, recorte: str, vias_de_fundo: bool) -> None:
    if vias_de_fundo:
        itens.append(Line2D([], [], color=VIA_FUNDO, lw=1.1, label="Vias (referência)"))
    if recorte != "sede":
        itens.append(Line2D([], [], color=BORDO, lw=1.2, ls=(0, (5, 2)), label="Limite do município"))


def _legenda(fig, ax, itens: list) -> None:
    """Legenda numa faixa abaixo do mapa: dentro dele, cobriria parte do município."""
    largura, altura = fig.get_size_inches()
    opcoes = dict(handles=itens, loc="lower left", bbox_to_anchor=(0.012, 0.0), fontsize=6.5, frameon=False,
                  labelcolor=CINZA, borderpad=0.5, columnspacing=1.6, handletextpad=0.6)
    for colunas in range(min(6, len(itens)), 0, -1):
        legenda = fig.legend(ncol=colunas, **opcoes)
        caixa_px = legenda.get_window_extent(fig.canvas.get_renderer())
        if caixa_px.width <= largura * fig.dpi * 0.98 or colunas == 1:
            break
        legenda.remove()
    faixa = caixa_px.height / fig.dpi
    fig.set_size_inches(largura, altura + faixa)
    ax.set_position([0, faixa / (altura + faixa), 1, altura / (altura + faixa)])


def _finalizar(fig, ax, itens: list, recorte: str, config: dict, saida: Path) -> Path:
    """Legenda (só do que aparece, abaixo do mapa), escala (até um quarto da largura), norte e atribuição."""
    s, o, n, l = caixa(recorte, config)
    fx = math.cos(math.radians((s + n) / 2))
    if itens:
        _legenda(fig, ax, itens)
    largura_km = (l - o) * 111.32 * fx
    km = next((k for k in ESCALAS_KM if k <= largura_km / 4), ESCALAS_KM[-1])
    dx = km / (111.32 * fx)
    x0, y0 = o + (l - o) * 0.04, s + (n - s) * 0.04
    ax.plot([x0, x0 + dx], [y0, y0], color=CINZA, lw=2, zorder=7)
    ax.text(x0 + dx / 2, y0 + (n - s) * 0.012, f"{km:g} km".replace(".", ","), ha="center", va="bottom",
            fontsize=7, color=CINZA, zorder=7)
    ax.annotate("N", xy=(l - (l - o) * 0.04, n - (n - s) * 0.04), xytext=(l - (l - o) * 0.04, n - (n - s) * 0.12),
                ha="center", fontsize=9, fontweight="bold", color=CINZA,
                arrowprops=dict(arrowstyle="-|>", color=CINZA, lw=1.2), zorder=7)
    ax.text(l - (l - o) * 0.01, s + (n - s) * 0.01, config["publicacao"]["atribuicao"], ha="right", va="bottom",
            fontsize=5.5, color="#666666", zorder=7)
    saida.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(saida, dpi=200)
    plt.close(fig)
    return saida


def _rotular(ax, pontos: list[tuple[float, float, str]], cx: tuple, cor: str = CINZA) -> None:
    """Nomes ao lado dos pontos, quando são poucos (ROTULOS_MAX). Cada um tenta quatro posições em
    volta do ponto; o que não acha lugar fica sem nome (a lista completa está no mapa do site)."""
    visiveis = [(x, y, t) for x, y, t in pontos if t and na_caixa(x, y, cx)]
    if not visiveis or len(visiveis) > ROTULOS_MAX:
        return
    espaco = ax.espaco
    for x, y, texto in visiveis:
        texto = texto if len(texto) <= 34 else texto[:32] + "…"
        px, py = espaco.ponto(x, y)
        largura = largura_do_texto(texto, 5.5) + 2
        for dx, dy in ((5, 4), (-5, 4), (5, -9), (-5, -9)):
            x0 = px + dx if dx > 0 else px + dx - largura
            if espaco.reservar(x0, py + dy - 1, x0 + largura, py + dy + 6.5):
                ax.annotate(texto, (x, y), xytext=(dx, dy), textcoords="offset points", ha="left" if dx > 0 else "right",
                            fontsize=5.5, color=cor, zorder=8,
                            bbox=dict(boxstyle="round,pad=0.15", facecolor="white", edgecolor="none", alpha=0.75))
                break


def desenhar(local: Path, tema: Tema, recorte: str, config: dict, saida: Path) -> Path:
    """O tema no OpenStreetMap, nas cores das classes do catálogo (ou só na do tema, sem classes)."""
    cx = caixa(recorte, config)
    fundo = tema.mapa != "linhas"
    fig, ax = _base(local, recorte, config, fundo)
    cor, OUTROS = tema.cor, "Outros"
    cor_de = {r: c for r, c, _ in tema.classes} | {OUTROS: cor}
    pontos: dict[str, list] = {}                   # classe -> [(x, y, nome)]
    em_linha, em_area, tem = set(), set(), set()   # o que foi desenhado, para a legenda
    opaco = 0.75 if tema.classes else 0.5          # com classes, a cor precisa se distinguir das vizinhas
    feicoes = feicoes_do_tema(local, tema)
    if tema.fundo_agua:                            # rios e represas da prancha de Hidrografia, só como referência
        for f in ler_feicoes(local, "hidrografia"):
            for linha in linhas_de(f["geometry"]):
                ax.plot(*zip(*linha), color=AGUA, lw=0.5, alpha=0.6, zorder=1.5)
            for poligono in poligonos_de(f["geometry"]):
                ax.fill(*zip(*poligono[0]), color=AGUA, alpha=0.4, lw=0, zorder=1.5)
            tem.add("agua")
    if tema.mapa == "areas":                       # as maiores primeiro: a área pequena fica por cima da que a contém
        feicoes = sorted(feicoes, key=lambda f: -area_m2(f["geometry"]) if poligonos_de(f["geometry"]) else 0)

    def visivel(partes) -> bool:                   # na legenda, só o que aparece neste recorte
        return any(na_caixa(p[0], p[1], cx) for parte in partes for p in parte)

    for f in feicoes:
        g, tags = f["geometry"], f["properties"]["tags"]
        achada = tema.classe(tags)
        classe = achada[0] if achada else OUTROS
        if linhas_de(g):
            agua = "waterway" in tags and not achada
            principal = tags.get("highway", "").startswith(("motorway", "trunk", "primary", "secondary"))
            rio = tags.get("waterway") == "river"
            for linha in linhas_de(g):
                xs, ys = zip(*linha)
                ax.plot(xs, ys, color=AGUA if agua else cor_de[classe] if achada or tema.mapa != "pontos" else "#9E9E9E",
                        lw=1.1 if principal or rio else 0.7 if "waterway" in tags or tema.mapa != "linhas" else 0.4,
                        zorder=2 if agua else 3)
            if visivel(linhas_de(g)):
                tem.add("agua") if agua else em_linha.add(classe)
            continue
        if poligonos_de(g):
            agua = (tags.get("natural") in ("water", "wetland") or "water" in tags) and not achada
            for poligono in poligonos_de(g):
                xs, ys = zip(*poligono[0])
                ax.fill(xs, ys, color=AGUA if agua else cor_de[classe], alpha=opaco if tema.mapa == "areas" else 0.35, lw=0, zorder=2)
            if tema.mapa == "areas":               # no mapa de áreas, a área é o objeto: sem ponto no centro
                if visivel([p[0] for p in poligonos_de(g)]):
                    tem.add("corpos") if agua else em_area.add(classe)
                continue
        x, y = ponto_representativo(g)
        if na_caixa(x, y, cx):
            pontos.setdefault(classe, []).append((x, y, tags.get("name", "")))
    # As classes mais numerosas por baixo e com símbolo menor: não escondem as outras.
    com_nome = sem_nome = False
    for k, (classe, lista) in enumerate(sorted(pontos.items(), key=lambda i: -len(i[1]))):
        fator = min(1.0, max(0.3, (MUITOS_PONTOS / len(lista)) ** 0.5))
        cheios, vazios = [p for p in lista if p[2]], [p for p in lista if not p[2]]
        if cheios:
            com_nome = True
            ax.scatter([p[0] for p in cheios], [p[1] for p in cheios], s=22 * fator, color=cor_de[classe], edgecolors="white",
                       linewidths=0.6 * fator, zorder=5 + k / 100)
        if vazios:
            sem_nome = True
            ax.scatter([p[0] for p in vazios], [p[1] for p in vazios], s=14 * fator, facecolors="white", edgecolors=cor_de[classe],
                       linewidths=0.9 * fator, zorder=5 + k / 100)
    if recorte == "sede":
        _rotular(ax, [p for lista in sorted(pontos.values(), key=len) for p in lista], cx)

    itens = []
    for classe in [r for r, _, _ in tema.classes] + [OUTROS]:
        if classe == OUTROS and not tema.classes:
            continue
        if classe in em_area:
            itens.append(Patch(facecolor=cor_de[classe], alpha=opaco, lw=0, label=classe))
        elif classe in pontos:
            itens.append(Line2D([], [], marker="o", ls="", color=cor_de[classe], markeredgecolor="white", markersize=5.5, label=classe))
        elif classe in em_linha:
            itens.append(Line2D([], [], color=cor_de[classe] if classe != OUTROS or tema.mapa != "pontos" else "#9E9E9E", lw=1.4, label=classe))
    if not tema.classes:
        if em_area:
            itens.append(Patch(facecolor=cor, alpha=opaco, lw=0, label="Áreas do tema"))
        if em_linha:
            itens.append(Line2D([], [], color=cor if tema.mapa != "pontos" else "#9E9E9E", lw=1.1,
                                label="Vias do tema" if tema.mapa == "linhas" else "Linhas do tema"))
    neutro = CINZA if tema.classes else cor        # com classes, cheio e vazado valem para todas as cores
    if com_nome:
        itens.append(Line2D([], [], marker="o", ls="", color=neutro, markeredgecolor="white", markersize=5.5, label="Com nome no mapa"))
    if sem_nome:
        itens.append(Line2D([], [], marker="o", ls="", markerfacecolor="white", markeredgecolor=neutro, markersize=4.5,
                            label="Sem nome no mapa"))
    if "corpos" in tem:
        itens.append(Patch(facecolor=AGUA, alpha=0.5, lw=0, label="Corpos d'água"))
    if "agua" in tem:
        itens.append(Line2D([], [], color=AGUA, lw=0.9, label="Cursos d'água"))
    _legenda_de_fundo(itens, recorte, fundo)
    return _finalizar(fig, ax, itens, recorte, config, saida)


def desenhar_comparacao(local: Path, tema: Tema, recorte: str, config: dict, comp: dict, saida: Path) -> Path:
    """As duas fontes: itens nas duas, só no OpenStreetMap e só na base oficial (numerados)."""
    cx = caixa(recorte, config)
    modo = comp.get("modo", "itens")
    if modo == "contagem":
        return _comparacao_por_unidade(local, recorte, config, comp, saida)
    if modo == "nomes":
        return _comparacao_por_nomes(local, recorte, config, comp, saida)
    fig, ax = _base(local, recorte, config, True)
    cor = tema.cor
    ambas = [(o["lon"], o["lat"]) for o in comp["oficiais"] if o["situacao"] == "ambas" and o["lat"] is not None]
    so_osm = [(o["lon"], o["lat"]) for o in comp["so_osm"]]
    faltam = [(o["lon"], o["lat"], o["n"]) for o in comp["oficiais"] if o["situacao"] == "so_oficial" and o["lat"] is not None]
    if ambas:
        ax.scatter(*zip(*ambas), s=26, color=cor, edgecolors="white", linewidths=0.6, zorder=5)
    if so_osm:
        ax.scatter(*zip(*so_osm), s=20, facecolors="white", edgecolors=cor, linewidths=1.1, zorder=5)
    if faltam:
        ax.scatter([p[0] for p in faltam], [p[1] for p in faltam], s=30, marker="D", color=FALTA, edgecolors="white",
                   linewidths=0.6, zorder=6)
        for x, y, numero in faltam:
            if na_caixa(x, y, cx):
                ax.annotate(str(numero), (x, y), xytext=(4.5, 3.5), textcoords="offset points", fontsize=6.5,
                            fontweight="bold", color=FALTA, zorder=8,
                            bbox=dict(boxstyle="round,pad=0.12", facecolor="white", edgecolor="none", alpha=0.8))
    itens = []
    if ambas:
        itens.append(Line2D([], [], marker="o", ls="", color=cor, markeredgecolor="white", markersize=5.5,
                            label="Nas duas fontes"))
    if so_osm:
        itens.append(Line2D([], [], marker="o", ls="", markerfacecolor="white", markeredgecolor=cor, markersize=5,
                            label="Só no OpenStreetMap"))
    if faltam:
        itens.append(Line2D([], [], marker="D", ls="", color=FALTA, markeredgecolor="white", markersize=5.5,
                            label="Só na base oficial (nº da tabela)"))
    _legenda_de_fundo(itens, recorte, True)
    return _finalizar(fig, ax, itens, recorte, config, saida)


def _comparacao_por_unidade(local: Path, recorte: str, config: dict, comp: dict, saida: Path) -> Path:
    """Contagem: cada setor na cor da sua razão OpenStreetMap ÷ base oficial, com o número da tabela
    nos de maior falta que cabem no recorte."""
    cx = caixa(recorte, config)
    fig, ax = _base(local, recorte, config, recorte == "sede")
    classes = {}
    # Do maior para o menor: o setor rural que envolve a cidade é desenhado antes dos urbanos, que
    # ficam por cima dele (o contorno externo do setor rural cobre a área da cidade).
    for u in sorted(comp["unidades"], key=lambda u: -area_m2(u["geometry"])):
        for poligono in poligonos_de(u["geometry"]):
            xs, ys = zip(*poligono[0])
            ax.fill(xs, ys, facecolor=u["cor"], edgecolor="white", linewidth=0.5, zorder=2)
        classes[u["classe"]] = u["cor"]
    numerados = 0
    for u in comp["unidades"]:                    # já em ordem de falta
        x, y = ponto_representativo(u["geometry"])
        if numerados < 12 and na_caixa(x, y, cx):
            numerados += 1
            ax.annotate(str(u["n"]), (x, y), ha="center", va="center", fontsize=6.5, fontweight="bold", color=CINZA, zorder=8,
                        bbox=dict(boxstyle="round,pad=0.15", facecolor="white", edgecolor="none", alpha=0.85))
    ordem = [rotulo for _, rotulo, _ in CLASSES_RAZAO] + [SEM_BASE[0]]
    itens = [Patch(facecolor=classes[r], edgecolor="white", label=f"{r} do total oficial" if "%" in r else r)
             for r in ordem if r in classes]
    _legenda_de_fundo(itens, recorte, recorte == "sede")
    return _finalizar(fig, ax, itens, recorte, config, saida)


def _comparacao_por_nomes(local: Path, recorte: str, config: dict, comp: dict, saida: Path) -> Path:
    """Nomes: as faces de logradouro da base oficial, na cor da situação do nome."""
    fig, ax = _base(local, recorte, config, True)
    presentes = set()
    for situacao, zorder in (("sem_nome", 3), ("ambas", 4), ("so_oficial", 5)):
        rotulo, cor = CORES_NOMES[situacao]
        for f in comp["faces"]:
            if f["situacao"] != situacao:
                continue
            for linha in linhas_de(f["geometry"]):
                xs, ys = zip(*linha)
                ax.plot(xs, ys, color=cor, lw=1.6 if situacao == "so_oficial" else 1.0, zorder=zorder)
            for poligono in poligonos_de(f["geometry"]):
                xs, ys = zip(*poligono[0])
                ax.fill(xs, ys, facecolor=cor, alpha=0.35, lw=0, zorder=zorder)
                ax.plot(xs, ys, color=cor, lw=1.2, zorder=zorder)
            presentes.add(situacao)
    itens = [Line2D([], [], color=CORES_NOMES[s][1], lw=1.6, label=CORES_NOMES[s][0])
             for s in ("ambas", "so_oficial", "sem_nome") if s in presentes]
    _legenda_de_fundo(itens, recorte, True)
    return _finalizar(fig, ax, itens, recorte, config, saida)


# Objetos por km²: limites das faixas e a rampa de um matiz só, do claro ao escuro.
FAIXAS_DENSIDADE = {"municipio": (10, 100, 500, 1500), "sede": (250, 1000, 2500, 5000)}
CORES_DENSIDADE = ("#CCE3FD", "#84B9F3", "#338CED", "#1757AC", "#0E3D7E")


def lado_da_quadricula(largura_km: float) -> float:
    """Lado em km: cerca de 45 quadrículas na largura do mapa, em medida redonda e nunca abaixo de 100 m
    (numa menor, um objeto só já daria uma densidade alta)."""
    return min((0.1, 0.2, 0.25, 0.5, 1, 2, 5), key=lambda k: abs(k - largura_km / 45))


def desenhar_densidade(local: Path, tema: Tema, recorte: str, config: dict, saida: Path) -> Path:
    """Objetos do tema por km², em quadrículas: mostra onde o mapa já tem dados e onde está vazio."""
    s, o, n, l = caixa(recorte, config)
    fig, ax = _base(local, recorte, config, True)
    fx = math.cos(math.radians((s + n) / 2))
    lado = lado_da_quadricula((l - o) * 111.32 * fx)
    dy, dx = lado / 111.32, lado / (111.32 * fx)
    conta: dict[tuple[int, int], int] = {}
    for f in feicoes_do_tema(local, tema):
        x, y = ponto_representativo(f["geometry"])
        if na_caixa(x, y, (s, o, n, l)):
            chave = (int((x - o) / dx), int((y - s) / dy))
            conta[chave] = conta.get(chave, 0) + 1
    presentes, faixas = set(), FAIXAS_DENSIDADE["sede" if recorte == "sede" else "municipio"]
    for (i, j), total in conta.items():
        faixa = sum(total / lado ** 2 >= limite for limite in faixas)
        presentes.add(faixa)
        ax.add_patch(plt.Rectangle((o + i * dx, s + j * dy), dx, dy, facecolor=CORES_DENSIDADE[faixa], lw=0, alpha=0.9, zorder=4))
    limites = ["0", *(f"{x:,}".replace(",", ".") for x in faixas)]
    rotulos = [f"{'menos de ' + limites[k + 1] if k == 0 else f'{limites[k]} a {limites[k + 1]}' if k < 4 else f'{limites[k]} ou mais'} por km²"
               for k in range(5)]
    itens = [Patch(facecolor=CORES_DENSIDADE[k], label=rotulos[k]) for k in sorted(presentes)]
    itens.append(Line2D([], [], ls="", label=(f"Quadrículas de {lado:g} km".replace(".", ",") if lado >= 1 else f"Quadrículas de {lado * 1000:.0f} m")))
    _legenda_de_fundo(itens, recorte, True)
    return _finalizar(fig, ax, itens, recorte, config, saida)


CORES_SERIES = ("#257DE0", "#F47230")             # par conferido para daltonismo


def desenhar_barras(series: list[str], linhas: list[tuple], saida: Path) -> Path:
    """Barras horizontais de área (ha), uma por série em cada classe, com o valor na ponta."""
    altura = 0.16 if len(series) > 1 else 0.2     # polegadas por barra
    passo = altura * len(series) + 0.18
    corpo, topo = passo * len(linhas), 0.4 if len(series) > 1 else 0.1
    fig = plt.figure(figsize=(7, corpo + topo + 0.1), dpi=200)
    ax = fig.add_axes([0.34, 0.1 / (corpo + topo + 0.1), 0.54, corpo / (corpo + topo + 0.1)])
    maximo = max(v for linha in linhas for v in linha[1:]) or 1
    ax.set_xlim(0, maximo)
    ax.set_ylim(corpo, 0)
    for k, (rotulo, *valores) in enumerate(linhas):
        centro = (k + 0.5) * passo
        ax.text(-0.015 * maximo, centro, rotulo, ha="right", va="center", fontsize=7.5, color=CINZA)
        for m, v in enumerate(valores):
            y = centro + (m - (len(valores) - 1) / 2) * altura
            ax.barh(y, v, height=altura - 0.02, color=CORES_SERIES[m], lw=0)
            ax.text(v + 0.012 * maximo, y, f"{v:,.0f} ha".replace(",", "."), ha="left", va="center", fontsize=6.5, color="#666666")
    ax.axvline(0, color="#999999", lw=0.8)
    ax.set_axis_off()
    if len(series) > 1:
        fig.legend(handles=[Patch(facecolor=CORES_SERIES[m], label=s) for m, s in enumerate(series)], loc="upper left",
                   bbox_to_anchor=(0.33, 1), ncol=2, fontsize=7.5, frameon=False, labelcolor=CINZA)
    saida.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(saida, dpi=200)
    plt.close(fig)
    return saida


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tema", action="append")
    argumento_local(ap)
    args = ap.parse_args()
    local = args.local.resolve()
    config = ler_config(local)
    for t in ler_temas(local):
        if args.tema and t.id not in args.tema:
            continue
        comp = calcular(local, t, config).get("comparacao")
        for rec in (("municipio", "sede") if t.recorte == "ambos" else (t.recorte,)):
            arq = desenhar(local, t, rec, config, local / "_construcao" / "figuras" / f"{t.id}-{rec}.png")
            print(arq.relative_to(local))
            if comp:
                arq = desenhar_comparacao(local, t, rec, config, comp,
                                          local / "_construcao" / "figuras" / f"{t.id}-{rec}-comparacao.png")
                print(arq.relative_to(local))
    return 0


if __name__ == "__main__":
    sys.exit(main())
