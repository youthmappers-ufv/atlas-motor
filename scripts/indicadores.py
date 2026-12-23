"""Indicadores de completude e de preenchimento de cada tema.

Temas com base oficial (temas.toml: referencia = <pasta em dados/oficiais/>):
  C_t = itens oficiais com correspondente no OSM / itens oficiais
  Q_t = correspondidos com os atributos essenciais (nome e endereço) / correspondidos
  Correspondência: mesmo item a até distancia_max_m (medidos até o objeto: zero se a coordenada
  oficial cai dentro do polígono; senão, até a borda) e similaridade de nome >= similaridade_min
  (atlas.toml), pareando cada objeto do OSM no máximo uma vez. A similaridade é a maior entre a
  do nome normalizado inteiro e a das palavras distintivas (nome contido no outro: 0,95).
  Cada item sem correspondente (lacuna) recebe um motivo provável (motivos_lacunas).
Todos os temas: total de objetos e proporção com nome. Com indicadores = ["servico"] no catálogo:
  endereço e horário; com ["vias"]: comprimento total e proporção com pavimento informado.

Uso como módulo (construir.py) ou direto, para conferir no terminal:
  python <motor>/scripts/indicadores.py --local <município> [--tema educacao]
"""
from __future__ import annotations

import argparse
import json
import sys
from difflib import SequenceMatcher
from pathlib import Path

from comparacao import montar, montar_contagem, montar_nomes, no_escopo
from comum import (IndiceDeBordas, Tema, area_dentro_m2, area_m2, argumento_local, casa_regras, dentro, distancia_geometria_m, distancia_m, ler_config, ler_csv, ler_limite,
                   ler_temas, ler_toml, linhas_de, normalizar_nome, numero, porcentagem)


def ler_feicoes(local: Path, tema_id: str) -> list[dict]:
    arq = local / "dados" / "osm" / f"{tema_id}.geojson"
    if not arq.exists():
        return []
    return json.loads(arq.read_text(encoding="utf-8"))["features"]


def feicoes_do_tema(local: Path, tema: Tema) -> list[dict]:
    """Os objetos da prancha: os do retrato, menos os que o tema exclui por já estarem em outra
    (retratos antigos ainda os trazem)."""
    return [f for f in ler_feicoes(local, tema.id) if not casa_regras(f["properties"]["tags"], tema.excluir)]


# Palavras que dizem o tipo do lugar ou ligam o nome, não qual lugar é ("Colégio Dimensão" e
# "COLEGIO DIMENSAO ENSINO FUNDAMENTAL E MEDIO" têm a mesma palavra distintiva: dimensao).
GENERICAS = set("""
a as o os e de da das do dos em no na
escola escolas estadual municipal particular privada publica colegio instituto centro educacional
educacao ensino infantil fundamental medio tecnica creche unidade basica saude posto hospital
""".split())


def palavras_distintivas(nome: str, ignorar: frozenset[str] = frozenset()) -> set[str]:
    return {p for p in normalizar_nome(nome).split() if p not in GENERICAS | ignorar and len(p) > 1}


def similaridade(a: str, b: str, ignorar: frozenset[str] = frozenset()) -> float:
    """Semelhança de dois nomes, de 0 a 1: a maior entre a do texto normalizado inteiro e a das
    palavras distintivas (fração das palavras do nome mais curto que estão no outro).

    Um nome contido no outro (palavras do mais curto todas no mais longo) vale 0,95, abaixo de
    um nome igual (1,0), que tem a preferência quando os dois disputam o mesmo objeto. Uma única
    palavra em comum só conta se tiver 4 letras ou mais. `ignorar`: palavras que não distinguem
    neste município (as do nome dele: "Colégio Gama de São Gotardo" não é o "Centro de Ensino
    Superior de São Gotardo").
    """
    na, nb = normalizar_nome(a), normalizar_nome(b)
    if not na or not nb:                          # nome só de símbolos: nada a comparar
        return 0.0
    texto = SequenceMatcher(None, na, nb).ratio()
    return max(texto, semelhanca_palavras(a, b, ignorar))


def semelhanca_palavras(a: str, b: str, ignorar: frozenset[str] = frozenset()) -> float:
    """Só a parte das palavras distintivas de similaridade (0 quando não há o que comparar)."""
    pa, pb = palavras_distintivas(a, ignorar), palavras_distintivas(b, ignorar)
    menor = min(len(pa), len(pb))
    comuns = pa & pb
    if not menor or (menor == 1 and max(map(len, comuns), default=0) < 4):
        return 0.0
    return 0.95 * len(comuns) / menor


def correspondencias(oficiais: list[dict], feicoes: list[dict], dist_max: float, sim_min: float,
                     municipio: str = "") -> list[tuple]:
    """Pares (índice oficial, índice feição, distância, similaridade), um para um.

    oficiais: dicts com 'nome', 'lat', 'lon' (floats ou None). municipio: nome do município,
    cujas palavras não contam como distintivas.
    """
    ignorar = frozenset(normalizar_nome(municipio).split())
    candidatos = []
    for i, o in enumerate(oficiais):
        if o.get("lat") is None or o.get("lon") is None:
            continue
        for j, f in enumerate(feicoes):
            nome = f["properties"]["tags"].get("name", "")
            if not nome:
                continue
            d = distancia_geometria_m(o["lon"], o["lat"], f["geometry"])
            if d > dist_max:
                continue
            s = similaridade(o["nome"], nome, ignorar)
            if s >= sim_min:
                candidatos.append((i, j, d, s))
    pares, usados_o, usados_f = [], set(), set()
    for i, j, d, s in sorted(candidatos, key=lambda c: (-c[3], c[2])):
        if i not in usados_o and j not in usados_f:
            pares.append((i, j, d, s))
            usados_o.add(i)
            usados_f.add(j)
    return sorted(pares)


def a_distancia(d: float) -> str:
    """"a 23 m", "a 1,2 km" ou, dentro do polígono do objeto, "no mesmo lugar"."""
    return "no mesmo lugar" if d < 1 else f"a {metros(d)}"


def metros(d: float) -> str:
    return f"{numero(d / 1000)} km" if d >= 1000 else f"{d:.0f} m"


def motivos_lacunas(oficiais: list[dict], feicoes: list[dict], pares: list[tuple], dist_max: float,
                    sim_min: float, municipio: str = "", limite: list | None = None) -> dict[int, str]:
    """Motivo provável de cada item oficial sem correspondente, por índice, para orientar a correção.

    Na ordem: sem coordenada; coordenada fora do município; mesmo nome no OSM, mas longe
    (coordenada oficial ou posição no OSM a conferir); objeto perto já pareado com outro item;
    objeto perto sem nome; objeto perto com nome diferente; nada do tema por perto (não mapeado).
    "Mesmo nome longe" exige palavras distintivas em comum: a semelhança do texto inteiro, inflada
    pelas genéricas ("Centro Educacional Paulo Freire" e "Centro Vocacional Tecnológico"), daria
    pistas falsas a qualquer distância. Objetos pareados com outro item e de nome diferente não
    são candidatos.
    """
    ignorar = frozenset(normalizar_nome(municipio).split())
    nomes = [f["properties"]["tags"].get("name", "") for f in feicoes]
    par_de = {j: i for i, j, _, _ in pares}
    motivos = {}
    for i, o in enumerate(oficiais):
        if i in {p[0] for p in pares}:
            continue
        if o.get("lat") is None or o.get("lon") is None:
            mesmo = sorted((-semelhanca_palavras(o["nome"], n, ignorar), j) for j, n in enumerate(nomes)
                           if n and j not in par_de and semelhanca_palavras(o["nome"], n, ignorar) >= sim_min)
            motivos[i] = "sem coordenada na base oficial" + (
                f"; no OSM há \"{nomes[mesmo[0][1]]}\": conferir se é o mesmo" if mesmo else "")
            continue
        if limite and not dentro(o["lon"], o["lat"], limite):
            motivos[i] = "coordenada oficial fora do município"
            continue
        dist = [distancia_geometria_m(o["lon"], o["lat"], f["geometry"]) for f in feicoes]
        sims = [similaridade(o["nome"], n, ignorar) if n else 0.0 for n in nomes]
        palavras = [semelhanca_palavras(o["nome"], n, ignorar) if n else 0.0 for n in nomes]
        longe = sorted((-palavras[j], dist[j], j) for j in range(len(feicoes))
                       if palavras[j] >= sim_min and dist[j] > dist_max and j not in par_de)
        perto = sorted((dist[j], j) for j in range(len(feicoes)) if dist[j] <= dist_max)
        ocupado = [(d, j) for d, j in perto if sims[j] >= sim_min and j in par_de]
        perto = [(d, j) for d, j in perto if j not in par_de]
        sem_nome = [(d, j) for d, j in perto if not nomes[j]]
        if longe:
            _, d, j = longe[0]
            motivos[i] = (f"nome semelhante no OSM {a_distancia(d)} (\"{nomes[j]}\"; limite {metros(dist_max)}): "
                          "conferir a coordenada oficial e a posição no mapa")
        elif ocupado:
            d, j = ocupado[0]
            motivos[i] = (f"\"{nomes[j]}\", {a_distancia(d)}, já corresponde a outro item da base "
                          f"({oficiais[par_de[j]]['nome']}): item repetido na base ou falta um objeto no mapa")
        elif sem_nome:
            motivos[i] = f"objeto sem nome no OSM {a_distancia(sem_nome[0][0])}: provavelmente este, falta o nome"
        elif perto:
            d, j = perto[0]
            motivos[i] = (f"\"{nomes[j]}\" no OSM {a_distancia(d)}, com nome diferente "
                          f"(semelhança {numero(sims[j], 2)})" + ": conferir qual é o nome correto")
        else:
            motivos[i] = f"nada deste tema no OSM até {metros(dist_max)}: não mapeado"
    return motivos


def ler_oficial(local: Path, base: str) -> tuple[dict, list[dict]] | None:
    pasta = local / "dados" / "oficiais" / base
    if not (pasta / "fonte.toml").exists():
        return None
    fonte = ler_toml(pasta / "fonte.toml")
    col = fonte["colunas"]
    _, linhas = ler_csv(pasta / fonte["arquivo"])
    if fonte.get("comparacao", "itens") != "itens":   # contagem e nomes: as linhas como estão no CSV
        return fonte, linhas
    itens = []
    for linha in linhas:
        def num(chave):
            try:
                return float(linha[col[chave]])
            except (TypeError, ValueError, KeyError):
                return None
        itens.append({"id": linha.get(col["id"], ""), "nome": linha.get(col["nome"], ""),
                      "lat": num("lat"), "lon": num("lon")})
    return fonte, itens


def comparar_por_modo(local: Path, fonte: dict, linhas: list[dict], feicoes: list[dict]) -> dict:
    """Comparação por contagem (totais por unidade territorial) ou por nomes (logradouros)."""
    col, pasta = fonte["colunas"], local / "dados" / "oficiais"
    no_filtro = [f for f in feicoes if no_escopo(f["properties"]["tags"], fonte.get("filtro_osm"))]
    if fonte["comparacao"] == "contagem":
        unidades_fonte = ler_toml(pasta / fonte["unidades"] / "fonte.toml")
        unidades = json.loads((pasta / fonte["unidades"] / unidades_fonte["arquivo"]).read_text(encoding="utf-8"))["features"]
        totais = {}
        for linha in linhas:
            try:
                totais[linha[col["unidade"]]] = float(linha[col["total"]])
            except (TypeError, ValueError):
                continue
        return montar_contagem(fonte, totais, unidades, no_filtro)
    geometrias = []
    if fonte.get("geometrias"):
        arq = next((p / fonte["geometrias"] for p in pasta.iterdir() if (p / fonte["geometrias"]).is_file()), None)
        if arq:
            geometrias = json.loads(arq.read_text(encoding="utf-8"))["features"]
    oficiais = []
    for linha in linhas:
        try:
            km = float(linha.get(col.get("km", "faces_km")) or 0)
        except ValueError:
            km = 0.0
        oficiais.append({"nome": linha[col["nome"]], "km": km})
    return montar_nomes(fonte, oficiais, no_filtro, geometrias)


def comprimento_m(geometria: dict) -> float:
    return sum(distancia_m(*a, *b) for c in linhas_de(geometria) for a, b in zip(c, c[1:]))


def calcular(local: Path, tema: Tema, config: dict) -> dict:
    feicoes = feicoes_do_tema(local, tema)
    tags = [f["properties"]["tags"] for f in feicoes]
    total = len(feicoes)
    res = {"tema": tema.id, "total": total, "com_nome": sum(1 for t in tags if t.get("name")), "linhas": []}

    def pct(n, d):
        return round(100 * n / d, 1) if d else None

    com_nome = sum(1 for t in tags if t.get("name"))
    res["linhas"].append(("Objetos no OpenStreetMap", str(total)))
    def parte(n, d):
        return f"{n} ({porcentagem(pct(n, d))})" if d else "—"

    res["linhas"].append(("Com nome", parte(com_nome, total)))
    if "servico" in tema.indicadores:
        com_horario = sum(1 for t in tags if t.get("opening_hours"))
        com_endereco = sum(1 for t in tags if t.get("addr:street"))
        res["linhas"].append(("Com endereço (rua)", parte(com_endereco, total)))
        res["linhas"].append(("Com horário de funcionamento", parte(com_horario, total)))
    if "vias" in tema.indicadores:
        vias = [f for f in feicoes if "highway" in f["properties"]["tags"]]
        km = sum(comprimento_m(f["geometry"]) for f in vias) / 1000
        km_pav = sum(comprimento_m(f["geometry"]) for f in vias if f["properties"]["tags"].get("surface")) / 1000
        res["linhas"].append(("Comprimento de vias (dentro do município)", f"{numero(km)} km"))
        res["linhas"].append(("Com tipo de pavimento informado",
                              f"{numero(km_pav)} km ({porcentagem(pct(km_pav, km))})" if km else "—"))
        res["km_vias"], res["km_pavimento"] = round(km, 2), round(km_pav, 2)
    if "linhas" in tema.indicadores:
        km = sum(comprimento_m(f["geometry"]) for f in feicoes) / 1000
        km_nome = sum(comprimento_m(f["geometry"]) for f in feicoes if f["properties"]["tags"].get("name")) / 1000
        res["linhas"].append(("Comprimento das linhas (dentro do município)", f"{numero(km)} km"))
        res["linhas"].append(("Comprimento com nome", f"{numero(km_nome)} km ({porcentagem(pct(km_nome, km))})" if km else "—"))
        res["km_linhas"] = round(km, 2)
    if "areas" in tema.indicadores:
        limite = ler_limite(local) if (local / "dados" / "osm" / "limite.geojson").exists() else []
        indice = IndiceDeBordas(limite)
        # Uma mata ou represa pode passar da divisa: só conta a parte de dentro do município.
        ha = sum(area_dentro_m2(f["geometry"], indice) if limite else area_m2(f["geometry"]) for f in feicoes) / 10_000
        ha_mun = sum(area_m2({"type": "Polygon", "coordinates": [anel]}) for anel in limite) / 10_000
        res["linhas"].append(("Área mapeada", f"{numero(ha)} ha" + (f" ({porcentagem(pct(ha, ha_mun))} do município)" if ha_mun else "")))
        res["ha_areas"] = round(ha, 1)

    if tema.referencia != "interno":
        oficial = ler_oficial(local, tema.referencia)
        if oficial is None:
            res["completude"] = None
            res["linhas"].append(("Completude em relação à base oficial", f"base '{tema.referencia}' ainda não carregada"))
        elif oficial[0].get("comparacao", "itens") != "itens":
            fonte, linhas_csv = oficial
            comp = comparar_por_modo(local, fonte, linhas_csv, feicoes)
            res["comparacao"] = comp
            res["completude"] = {"C_t": comp["resumo"]["cobertura"], "Q_t": None, "oficiais": comp["resumo"]["oficial"],
                                 "correspondidos": comp["resumo"].get("ambas", comp["resumo"]["osm"]), "sem_coordenada": 0,
                                 "fonte": fonte["nome"], "data_acesso": str(fonte["data_acesso"])}
        else:
            fonte, itens = oficial
            cc = config["completude"]
            # Só entram na comparação os objetos do tipo que a base cobre (fonte.toml: filtro_osm).
            todas = feicoes
            feicoes = [f for f in todas if no_escopo(f["properties"]["tags"], fonte.get("filtro_osm"))]
            tags = [f["properties"]["tags"] for f in feicoes]
            pares = correspondencias(itens, feicoes, cc["distancia_max_m"], cc["similaridade_min"],
                                     config["municipio"]["nome"])
            correspondidos = {i for i, _, _, _ in pares}
            completos = sum(1 for _, j, _, _ in pares
                            if tags[j].get("name") and tags[j].get("addr:street"))
            sem_coord = sum(1 for o in itens if o["lat"] is None or o["lon"] is None)
            c_t, q_t = pct(len(pares), len(itens)), pct(completos, len(pares))
            res["completude"] = {"C_t": c_t, "Q_t": q_t, "oficiais": len(itens), "correspondidos": len(pares),
                                 "sem_coordenada": sem_coord, "fonte": fonte["nome"], "data_acesso": str(fonte["data_acesso"])}
            res["linhas"].append(("Encontrados na base oficial que têm nome e endereço no mapa", parte(completos, len(pares))))
            arq_limite = local / "dados" / "osm" / "limite.geojson"
            motivos = motivos_lacunas(itens, feicoes, pares, cc["distancia_max_m"], cc["similaridade_min"],
                                      config["municipio"]["nome"], ler_limite(local) if arq_limite.exists() else None)
            res["lacunas"] = [dict(o, motivo=motivos[i]) for i, o in enumerate(itens) if i not in correspondidos]
            # As duas fontes juntas: quadro-resumo, tabelas, mapa de comparação e downloads saem daqui.
            res["comparacao"] = montar(fonte, itens, feicoes, pares, motivos, fora_escopo=len(todas) - len(feicoes))
    return res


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
        r = calcular(local, t, config)
        print(f"\n{t.numero}. {t.titulo}")
        for rotulo, valor in r["linhas"]:
            print(f"  {rotulo}: {valor}")
        if r.get("lacunas"):
            print("  Sem correspondente no OSM (motivo provável):")
            for o in r["lacunas"]:
                print(f"    {o['id']} {o['nome']}: {o['motivo']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
