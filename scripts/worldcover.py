"""Área por classe de cobertura do solo de um município, lida do ESA WorldCover 2021 (10 m, mundial).

Cada folha do WorldCover é um GeoTIFF de 3 x 3 graus (até 150 MB) dividido em blocos comprimidos.
Só o cabeçalho e os blocos que tocam o município são baixados, por pedidos de intervalo (HTTP
Range). Municípios muito grandes usam uma versão reduzida (overview) do próprio arquivo.
Usado por baixar_bases.py --base worldcover. Só biblioteca padrão.
"""
from __future__ import annotations

import math
import struct
import zlib
from concurrent.futures import ThreadPoolExecutor

URL = "https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/ESA_WorldCover_10m_2021_v200_{folha}_Map.tif"
GRAUS = 3                                         # lado de cada folha
BLOCOS_MAX = 400                                  # acima disso, passa para a versão reduzida seguinte
RAIO_M = 111_194.9                                # metros por grau

TIPOS = {1: ("B", 1), 2: ("c", 1), 3: ("H", 2), 4: ("I", 4), 12: ("d", 8), 16: ("Q", 8)}


def folhas(bbox: list[float]) -> list[tuple[int, int]]:
    """(latitude, longitude) do canto sudoeste das folhas que a caixa toca."""
    s, o, n, l = bbox
    def passos(a, b):
        return range(math.floor(a / GRAUS) * GRAUS, math.ceil(b / GRAUS) * GRAUS, GRAUS)
    return [(lat, lon) for lat in passos(s, n) for lon in passos(o, l)]


def nome_da_folha(lat: int, lon: int) -> str:
    return f"{'N' if lat >= 0 else 'S'}{abs(lat):02d}{'E' if lon >= 0 else 'W'}{abs(lon):03d}"


def imagens(ler) -> list[dict]:
    """As imagens (a completa e as reduzidas) de um TIFF: dimensões e posição dos blocos.
    ler(inicio, tamanho) devolve os bytes."""
    cab = ler(0, 8)
    if cab[:4] != b"II*\0":
        raise ValueError("WorldCover: não é um TIFF no formato esperado")
    pos, saida = struct.unpack("<I", cab[4:])[0], []
    while pos:
        n = struct.unpack("<H", ler(pos, 2))[0]
        corpo = ler(pos + 2, 12 * n + 4)
        etiquetas = {}
        for i in range(n):
            chave, tipo, quantos = struct.unpack("<HHI", corpo[12 * i:12 * i + 8])
            if tipo not in TIPOS or chave not in (256, 257, 259, 317, 322, 323, 324, 325):
                continue
            letra, tam = TIPOS[tipo]
            bruto = corpo[12 * i + 8:12 * i + 12]
            if quantos * tam > 4:
                bruto = ler(struct.unpack("<I", bruto)[0], quantos * tam)
            etiquetas[chave] = struct.unpack(f"<{quantos}{letra}", bruto[:quantos * tam])
        if etiquetas.get(259, (0,))[0] not in (8, 32946) or etiquetas.get(317, (1,))[0] != 1:
            raise ValueError("WorldCover: compressão não suportada")
        saida.append({"largura": etiquetas[256][0], "altura": etiquetas[257][0], "bloco_x": etiquetas[322][0],
                      "bloco_y": etiquetas[323][0], "inicio": etiquetas[324], "tamanho": etiquetas[325]})
        pos = struct.unpack("<I", corpo[-4:])[0]
    return saida


def trechos_da_linha(aneis: list, lat: float) -> list[tuple[float, float]]:
    """Intervalos de longitude em que a linha de latitude lat está dentro dos anéis (par-ímpar)."""
    xs = sorted(x1 + (lat - y1) * (x2 - x1) / (y2 - y1) for anel in aneis
                for (x1, y1), (x2, y2) in zip(anel, anel[1:]) if (y1 > lat) != (y2 > lat))
    return list(zip(xs[::2], xs[1::2]))


def areas_na_folha(ler, canto: tuple[int, int], bbox: list[float], aneis: list) -> dict[int, float]:
    """Metros quadrados por classe, dentro dos anéis, numa folha."""
    lat0, lon0 = canto
    s, o, n, l = max(bbox[0], lat0), max(bbox[1], lon0), min(bbox[2], lat0 + GRAUS), min(bbox[3], lon0 + GRAUS)
    if s >= n or o >= l:
        return {}
    for img in imagens(ler):
        px = GRAUS / img["largura"]
        c0, c1 = int((o - lon0) / px), min(img["largura"] - 1, int((l - lon0) / px))
        r0, r1 = int((lat0 + GRAUS - n) / px), min(img["altura"] - 1, int((lat0 + GRAUS - s) / px))
        blocos = [(by, bx) for by in range(r0 // img["bloco_y"], r1 // img["bloco_y"] + 1)
                  for bx in range(c0 // img["bloco_x"], c1 // img["bloco_x"] + 1)]
        if len(blocos) <= BLOCOS_MAX:
            break
    por_linha = -(-img["largura"] // img["bloco_x"])

    def bloco(chave):
        i = chave[0] * por_linha + chave[1]
        tam = img["tamanho"][i]
        return chave, zlib.decompress(ler(img["inicio"][i], tam)) if tam else b""

    areas: dict[int, float] = {}
    linhas_de_blocos = sorted({by for by, _ in blocos})
    with ThreadPoolExecutor(8) as ex:
        for by in linhas_de_blocos:               # uma fileira de blocos por vez: pouca memória
            dados = dict(ex.map(bloco, [b for b in blocos if b[0] == by]))
            for r in range(max(r0, by * img["bloco_y"]), min(r1, (by + 1) * img["bloco_y"] - 1) + 1):
                lat = lat0 + GRAUS - (r + 0.5) * px
                pixel_m2 = (px * RAIO_M) ** 2 * math.cos(math.radians(lat))
                desloc = (r - by * img["bloco_y"]) * img["bloco_x"]
                for x0, x1 in trechos_da_linha(aneis, lat):
                    # entram os pixels com o centro dentro do trecho
                    a, b = max(c0, math.ceil((x0 - lon0) / px - 0.5)), min(c1 + 1, math.ceil((x1 - lon0) / px - 0.5))
                    while a < b:
                        bx = a // img["bloco_x"]
                        fim = min(b, (bx + 1) * img["bloco_x"])
                        base = desloc - bx * img["bloco_x"]
                        fatia = dados[(by, bx)][base + a:base + fim]
                        for classe in set(fatia):
                            areas[classe] = areas.get(classe, 0.0) + fatia.count(classe) * pixel_m2
                        a = fim
    return areas


def areas_por_classe(ler_url, bbox: list[float], aneis: list) -> dict[int, float]:
    """Metros quadrados por classe no município. ler_url(url, inicio, tamanho) devolve os bytes, ou
    None se a folha não existe (só mar)."""
    total: dict[int, float] = {}
    for canto in folhas(bbox):
        url = URL.format(folha=nome_da_folha(*canto))
        if ler_url(url, 0, 8) is None:
            continue
        for classe, m2 in areas_na_folha(lambda i, t: ler_url(url, i, t), canto, bbox, aneis).items():
            total[classe] = total.get(classe, 0.0) + m2
    total.pop(0, None)                            # sem dado
    return total
