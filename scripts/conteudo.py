"""Partes das pranchas que não são mapa, indicador nem comparação: perfil do município, quadros de
contexto, objetos por classe, texto-modelo de abertura, o que falta mapear, conferência em campo e
calendário de eventos. Todas em Markdown; vazias quando não há dado. Usado por construir.py.

O texto-modelo (abertura) serve para a prancha nascer legível: vem do catálogo (texto) e de frases
escolhidas pelos números. Enquanto a equipe não o confere, a página diz que ele é automático; com
revisado = AAAA-MM-DD no temas.toml, diz a data da conferência.

Só biblioteca padrão.
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from comum import (IndiceDeBordas, area_dentro_m2, area_m2, casa_regras, data_br, ler_csv, ler_limite, ler_toml, linhas_de, numero,
                   porcentagem, regiao, texto_md)
from indicadores import comprimento_m, feicoes_do_tema

MESES = ("janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro")
SITUACOES_CAMPO = {"confirmado": "Confirmado", "corrigido-no-osm": "Corrigido no mapa", "acrescentado-ao-osm": "Acrescentado ao mapa",
                   "inexistente": "Não existe mais", "pendente": "Pendente"}
TIPOS_EVENTO = {"festa-religiosa": "Festa religiosa", "festa-popular": "Festa popular", "evento-esportivo": "Evento esportivo",
                "feira": "Feira", "exposicao": "Exposição", "outro": "Outro"}


def _fontes(local: Path, papel: str) -> list[tuple[Path, dict]]:
    achadas = []
    for arq in sorted((local / "dados" / "oficiais").glob("*/fonte.toml")):
        fonte = ler_toml(arq)
        if fonte.get("papel") == papel:
            achadas.append((arq.parent, fonte))
    return achadas


def _valor(texto: str, casas: int | None) -> str:
    if casas is None:
        return texto_md(texto)
    try:
        return numero(float(texto), casas)
    except ValueError:
        return texto_md(texto) or "—"


def _credito(fonte: dict) -> str:
    orgao = "" if fonte["orgao"] in fonte["nome"] else f"{texto_md(fonte['orgao'])}, "
    return f"*Fonte: {orgao}{texto_md(fonte['nome'])}, acesso em {data_br(str(fonte['data_acesso']))}.*\n"


# ---------------------------------------------------------------- Perfil
def perfil(local: Path, config: dict) -> str:
    """Quadro do município: região, área (do limite no OpenStreetMap), população e densidade."""
    arq = local / "dados" / "osm" / "limite.geojson"
    if not arq.exists():
        return ""
    # par-ímpar: um anel dentro do outro é um buraco (enclave)
    km2 = area_dentro_m2({"type": "MultiPolygon", "coordinates": [[a] for a in ler_limite(local)]},
                         IndiceDeBordas(ler_limite(local))) / 1e6
    linhas = [("Estado ou região", texto_md(regiao(config)))] if regiao(config) else []
    linhas.append(("Área (limite do OpenStreetMap)", f"{numero(km2)} km²"))
    credito = ""
    for pasta, fonte in _fontes(local, "perfil")[:1]:
        _, dados = ler_csv(pasta / fonte["arquivo"])
        for d in dados:
            linhas.append((f"{texto_md(d['indicador'])} ({d['ano']})" if d["ano"] else texto_md(d["indicador"]),
                           f"{_valor(d['valor'], 0)} {texto_md(d['unidade'])}"))
        base = next((d for d in dados if d["chave"] == "populacao"), None)
        if base and km2:
            linhas.append(("Densidade demográfica", f"{numero(float(base['valor']) / km2)} hab./km²"))
        credito = "\n" + _credito(fonte)
    corpo = "\n".join(f"| {a} | {b} |" for a, b in linhas)
    return f"\n| O município | |\n|:--|--:|\n{corpo}\n{credito}"


# ---------------------------------------------------------------- Quadros de contexto
def areas_para_grafico(local: Path, tema) -> tuple[str, list[str], list[tuple]] | None:
    """(título, séries, [(rótulo, valor, ...)]) do gráfico de área por classe: a base de contexto com
    medida_osm ao lado do OpenStreetMap ou, sem ela, só as classes do tema no OpenStreetMap."""
    if not tema.classes or "areas" not in tema.indicadores:
        return None
    indice = IndiceDeBordas(ler_limite(local))
    areas = [(f["properties"]["tags"], area_dentro_m2(f["geometry"], indice) / 10_000) for f in feicoes_do_tema(local, tema)]
    for pasta, fonte in _fontes(local, "contexto"):
        if fonte.get("tema") == tema.id and fonte.get("medida_osm") == "ha":
            rotulo, valor = (c["coluna"] for c in fonte["tabela"][:2])
            linhas = []
            for l in ler_csv(pasta / fonte["arquivo"])[1]:
                regras = [r for r in (l.get("filtro_osm") or "").split(";") if r]
                if regras:                        # sem regra não há o que comparar
                    linhas.append((l[rotulo], float(l[valor]), sum(a for tags, a in areas if casa_regras(tags, regras))))
            return f"{tema.titulo}: área por classe nas duas fontes", [fonte["tabela"][1]["titulo"].removesuffix(" (ha)"), "OpenStreetMap"], linhas
    soma: dict[str, float] = {}
    for tags, a in areas:
        c = tema.classe(tags)
        soma[c[0] if c else "Outros"] = soma.get(c[0] if c else "Outros", 0) + a
    linhas = sorted(((r, a) for r, a in soma.items() if a >= 0.05), key=lambda l: -l[1])
    return (f"{tema.titulo}: área por classe no OpenStreetMap", ["OpenStreetMap"], linhas) if len(linhas) > 2 else None   # com duas, a tabela basta


def contexto(local: Path, tema) -> str:
    """Tabelas das bases com papel = "contexto" que apontam para este tema. Com medida_osm = "ha" e a
    coluna filtro_osm, cada linha ganha a área que os objetos do tema já cobrem no OpenStreetMap."""
    partes = []
    for pasta, fonte in _fontes(local, "contexto"):
        if fonte.get("tema") != tema.id:
            continue
        _, linhas = ler_csv(pasta / fonte["arquivo"])
        colunas = fonte["tabela"]
        medir = fonte.get("medida_osm") == "ha"
        titulos = [c["titulo"] for c in colunas] + (["OpenStreetMap (ha)", "Desenhado"] if medir else [])
        if medir:
            feicoes, indice = feicoes_do_tema(local, tema), IndiceDeBordas(ler_limite(local))
            areas = [(f["properties"]["tags"], area_dentro_m2(f["geometry"], indice) / 10_000) for f in feicoes]
        corpo = []
        for linha in linhas:
            celulas = [_valor(linha[c["coluna"]], c.get("casas")) for c in colunas]
            if medir:
                regras = [r for r in (linha.get("filtro_osm") or "").split(";") if r]
                if regras:
                    ha = sum(a for tags, a in areas if casa_regras(tags, regras))
                    base = float(linha[colunas[1]["coluna"]])
                    celulas += [numero(ha, 0), porcentagem(round(100 * ha / base, 1)) if base else "—"]
                else:
                    celulas += ["—", "—"]
            corpo.append("| " + " | ".join(celulas) + " |")
        nota = f"\n{fonte['nota']}\n" if fonte.get("nota") else ""
        partes.append(f"\n**{texto_md(fonte['titulo'])}.**\n\n| " + " | ".join(titulos) + " |\n|:--|" + "--:|" * (len(titulos) - 1)
                      + "\n" + "\n".join(corpo) + f"\n{nota}\n" + _credito(fonte))
    return "\n".join(partes)


# ---------------------------------------------------------------- Objetos por classe
def classes(local: Path, tema) -> str:
    """Quantos objetos há em cada classe de cor do mapa e, conforme o tema, quantos km ou ha."""
    if not tema.classes:
        return ""
    feicoes = feicoes_do_tema(local, tema)
    if not feicoes:
        return ""
    # Área só onde o tema a mede: num tema de pontos, o terreno de uma escola não diz nada.
    com_area = "areas" in tema.indicadores
    com_km = bool({"vias", "linhas"} & set(tema.indicadores))
    indice = IndiceDeBordas(ler_limite(local)) if com_area else None
    soma: dict[str, list] = {}
    for f in feicoes:
        c = tema.classe(f["properties"]["tags"])
        s = soma.setdefault(c[0] if c else "Outros", [0, 0.0, 0.0])
        s[0] += 1
        if com_km and linhas_de(f["geometry"]):
            s[1] += comprimento_m(f["geometry"]) / 1000
        if com_area:
            s[2] += area_dentro_m2(f["geometry"], indice) / 10_000
    ordem = [r for r, _, _ in tema.classes if r in soma] + (["Outros"] if "Outros" in soma else [])
    cab = ["Classe", "Objetos"] + (["Extensão (km)"] if com_km else []) + (["Área (ha)"] if com_area else [])
    corpo = "\n".join("| " + " | ".join([texto_md(r), numero(soma[r][0], 0)] + ([numero(soma[r][1]) if soma[r][1] else "—"] if com_km else [])
                                        + ([numero(soma[r][2]) if soma[r][2] else "—"] if com_area else [])) + " |" for r in ordem)
    return "\n| " + " | ".join(cab) + " |\n|:--|" + "--:|" * (len(cab) - 1) + f"\n{corpo}\n"


# ---------------------------------------------------------------- O que falta mapear
def prioridades(local: Path, tema, res: dict) -> str:
    """Lista curta do que mais falta no mapa, tirada dos números da prancha."""
    itens, comp = [], res.get("comparacao")
    if comp and comp["resumo"]["oficial"]:
        r, modo = comp["resumo"], comp.get("modo", "itens")
        orgao = texto_md(comp["fonte"]["orgao"] or "base oficial")
        if modo == "contagem" and r["cobertura"] is not None and r["cobertura"] < 100:
            itens.append(f"**Objetos a desenhar:** o mapa tem {porcentagem(r['cobertura'])} do total de referência ({orgao}); "
                         f"{r['abaixo_da_metade']} de {r['unidades']} setores estão abaixo da metade.")
        elif modo != "contagem" and r["so_oficial"]:
            que = comp["assunto"]["itens"].lower() if modo == "nomes" else "itens"
            itens.append(f"**Conferir com a base oficial:** {numero(r['so_oficial'], 0)} {que} da base ({orgao}) ainda sem "
                         "correspondente no mapa.")
    feicoes = feicoes_do_tema(local, tema)
    tags = [f["properties"]["tags"] for f in feicoes]
    if "vias" in tema.indicadores and res.get("km_vias"):
        falta = res["km_vias"] - res["km_pavimento"]
        if falta >= 0.1:
            itens.append(f"**Tipo de pavimento:** falta em {numero(falta)} km de vias ({porcentagem(round(100 * falta / res['km_vias'], 1))}).")
    # Nome só se cobra de quem costuma ter: casa, árvore ou travessia não têm.
    if tema.cobra_nome and tags:
        sem = sum(1 for t in tags if not t.get("name"))
        if sem:
            itens.append(f"**Nome:** falta em {numero(sem, 0)} de {numero(len(tags), 0)} objetos ({porcentagem(round(100 * sem / len(tags), 1))}).")
    if "servico" in tema.indicadores and tags:
        sem = sum(1 for t in tags if not t.get("opening_hours"))
        if sem:
            itens.append(f"**Horário de funcionamento:** falta em {numero(sem, 0)} de {numero(len(tags), 0)} objetos.")
    if not feicoes:
        itens = ["**Tudo:** ainda não há objetos deste tema no OpenStreetMap."] + itens
    return "\n**O que falta mapear**\n\n" + "\n".join(f"- {i}" for i in itens) + "\n" if itens else ""


# ---------------------------------------------------------------- Texto-modelo
def abertura(tema, res: dict, config: dict) -> str:
    """Parágrafo de abertura: o texto do catálogo e uma frase com o que o mapa já tem."""
    nome, total = config["municipio"]["nome"], res["total"]
    if total:
        frase = (f"O OpenStreetMap tem {numero(total, 0)} {'objeto' if total == 1 else 'objetos'} deste tema em {nome}")
        com_nome = next((v for r, v in res["linhas"] if r == "Com nome"), "")
        frase += f", {com_nome.split(' ')[0]} com nome." if tema.cobra_nome and com_nome not in ("", "—") else "."
    else:
        frase = f"Ainda não há objetos deste tema no OpenStreetMap em {nome}: a prancha mostra por onde começar."
    comp = res.get("comparacao")
    if comp:
        frase += f" A comparação usa {texto_md(comp['fonte']['nome'])} ({texto_md(comp['fonte']['orgao'])})."
    if tema.revisado:
        nota = f"Texto gerado por modelo e conferido pela equipe em {data_br(tema.revisado)}."
    else:
        nota = "Texto gerado por modelo, ainda não conferido pela equipe do atlas."
    return f"{tema.texto} {frase}".strip() + f"\n\n*{nota}*\n"


# ---------------------------------------------------------------- Dados da equipe
def campo(local: Path, tema, maximo: int = 40) -> str:
    """Conferência em campo deste tema (dados/curados/levantamentos-campo.csv), da mais recente."""
    arq = local / "dados" / "curados" / "levantamentos-campo.csv"
    if not arq.exists():
        return ""
    linhas = sorted((l for l in ler_csv(arq)[1] if l["tema"] == tema.id), key=lambda l: (l["data"], l["id"]), reverse=True)
    if not linhas:
        return ""
    conta = {s: sum(1 for l in linhas if l["situacao"] == s) for s in SITUACOES_CAMPO}
    resumo = "; ".join(f"{r.lower()}: {conta[s]}" for s, r in SITUACOES_CAMPO.items() if conta[s])

    def item(l):
        nome = texto_md(l["item"])
        return f"[{nome}](https://www.openstreetmap.org/{l['osm']})" if l.get("osm") else nome
    corpo = "\n".join(f"| {data_br(l['data'])} | {item(l)} | {SITUACOES_CAMPO.get(l['situacao'], texto_md(l['situacao']))} | "
                      f"{texto_md(l.get('observacao') or '')} |" for l in linhas[:maximo])
    resto = f"\n… e mais {len(linhas) - maximo}.\n" if len(linhas) > maximo else ""
    return (f"\n**Conferência em campo** ({len(linhas)} registros; {resumo}).\n\n| Data | Item | Situação | Observação |\n"
            f"|:--|:-----|:---|:-----|\n{corpo}\n{resto}")


def eventos(local: Path, tema) -> str:
    """Calendário de festas e eventos (dados/curados/eventos-culturais.csv), na prancha de cultura."""
    arq = local / "dados" / "curados" / "eventos-culturais.csv"
    if tema.id != "cultura-turismo" or not arq.exists():
        return ""
    linhas = sorted(ler_csv(arq)[1], key=lambda l: (int(l["mes"]), l["nome"]))
    if not linhas:
        return ""
    def nome(l):
        return f"[{texto_md(l['nome'])}]({l['url']})" if l.get("url") else texto_md(l["nome"])
    corpo = "\n".join(f"| {MESES[int(l['mes']) - 1].capitalize()} | {nome(l)} | {TIPOS_EVENTO.get(l['tipo'], texto_md(l['tipo']))} | "
                      f"{texto_md(l.get('local') or '')} | {texto_md(l['fonte'])} |" for l in linhas)
    return f"\n**Calendário de festas e eventos**\n\n| Mês | Evento | Tipo | Local | Fonte |\n|:--|:-----|:---|:---|:---|\n{corpo}\n"
