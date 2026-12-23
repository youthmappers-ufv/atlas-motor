"""Baixa as bases oficiais abertas usadas na comparação com o OpenStreetMap e as prepara
para dados/oficiais/<base>/ do município (CSV ou GeoJSON e o fonte.toml).

Bases (todas públicas, de órgãos federais; nada é copiado delas para o OpenStreetMap):
  cnes     Cadastro Nacional de Estabelecimentos de Saúde (API de dados abertos do Ministério
           da Saúde): estabelecimentos ativos do município. Comparação por itens (Saúde).
  setores  Malha de setores censitários do Censo 2022 (IBGE): os setores do município, que
           são as unidades das comparações por contagem.
  cnefe    Cadastro Nacional de Endereços para Fins Estatísticos, Censo 2022 (IBGE): número
           de endereços por setor censitário. Comparação por contagem (Edificações); as contagens de
           estabelecimentos agropecuários, religiosos e de outras finalidades atendem às pranchas
           Área rural, Cultura e Comércio (cnefe-rural, cnefe-religioso, cnefe-comercio).
  faces    Base de Faces de Logradouros do Censo 2022 (IBGE): os logradouros com nome do
           município. Comparação por nomes (Logradouros e endereços).
  suas     Censo SUAS (MDS): CRAS, CREAS, centros de convivência e unidades de acolhimento para
           pessoas idosas. Comparação por itens (Assistência social). As unidades de acolhimento
           de outros públicos (crianças e adolescentes, mulheres em situação de violência etc.)
           nunca são gravadas: a localização delas não deve ser divulgada.
  bc250    Base Cartográfica Contínua 1:250.000 (IBGE): os cursos d'água com nome. Comparação
           por nomes (Hidrografia).
  cnuc     Unidades de conservação ativas (MMA). Comparação por nomes (Meio ambiente).
  uf       Contorno do estado, para o encarte de localização dos mapas: do IBGE no Brasil; fora
           dele, do OpenStreetMap (municipio.regiao_osm no atlas.toml).
  perfil   População do município: IBGE no Brasil; Wikidata nos demais países (prancha 1).
  pam      Produção Agrícola Municipal (IBGE): área plantada por cultura (quadro da prancha 11).
  aneel    Usinas de geração do SIGA (ANEEL), somadas por fonte (quadro da prancha 17).
  worldcover  Cobertura do solo por satélite (ESA WorldCover 2021, mundial), somada por classe
           (quadro da prancha 11).
Sem --base, são baixadas as que valem no país do município (municipio.pais no atlas.toml).

O que entra no repositório é só o recorte do município e só o que a comparação usa:
do CNES saem código, nome fantasia, tipo e coordenada (nunca razão social, CNPJ ou CPF,
telefone e e-mail; consultório de pessoa física fica sem o nome do profissional); do Censo SUAS, nome, tipo, endereço e coordenada; do CNEFE, só as contagens por setor (nenhum endereço).

Os arquivos originais ficam num cache fora do repositório (~/.cache/atlas-motor/bases ou
ATLAS_MOTOR_CACHE), para não serem baixados de novo; os do estado inteiro (setores, faces)
servem a todos os municípios da mesma UF.

Uso (de dentro do repositório do município):
  python ../atlas-motor/scripts/baixar_bases.py                    # todas
  python ../atlas-motor/scripts/baixar_bases.py --base cnes        # só uma (pode repetir)
  python ../atlas-motor/scripts/baixar_bases.py --de-novo          # ignora o cache
Depois: validar.py e construir.py. Só biblioteca padrão.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import io
import json
import re
import sqlite3
import struct
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

import worldcover
from comum import (CACHE_VERSOES, aneis_externos, argumento_local, dentro, distancia_m, ler_config, ler_csv, ler_limite, linhas_de, nome_completo,
                   pais, poligonos_de)

USER_AGENT = "atlas-motor (Programa Youthmappers UFV)"
CACHE = CACHE_VERSOES.parent / "bases" if CACHE_VERSOES.name != "atlas-motor" else CACHE_VERSOES / "bases"
IBGE_LICENCA = ("Uso livre com citação da fonte (IBGE: https://www.ibge.gov.br/acesso-informacao/"
                "institucional/politica-de-dados-abertos.html)")
URL_CNES = "https://apidadosabertos.saude.gov.br/cnes/estabelecimentos"
ESPERA_CNES = 2                                   # segundos entre as tentativas
URL_CNEFE = ("https://ftp.ibge.gov.br/Cadastro_Nacional_de_Enderecos_para_Fins_Estatisticos/"
             "Censo_Demografico_2022/Arquivos_CNEFE/CSV/Municipio/")
URL_SETORES = ("https://ftp.ibge.gov.br/Censos/Censo_Demografico_2022/Agregados_por_Setores_Censitarios/"
               "malha_com_atributos/setores/gpkg/UF/{uf}/{uf}_setores_CD2022.gpkg")
URL_FACES = ("https://geoftp.ibge.gov.br/recortes_para_fins_estatisticos/malha_de_setores_censitarios/censo_2022/"
             "base_de_faces_de_logradouros_versao_2022_censo_demografico/shp/{uf}_faces_de_logradouros_2022_shp.zip")
URL_SUAS = "https://redesuas.mds.gov.br/censosuas/{ano}/"
ANO_SUAS = 2025
# Arquivos do Censo SUAS: (nome no site, tipo da unidade)
ARQUIVOS_SUAS = (("1_CRAS.zip", "CRAS"), ("2_CREAS.zip", "CREAS"), ("4_UNIDADE_DE_ACOLHIMENTO.zip", "Unidade de acolhimento"),
                 ("5_CENTRO_DE_CONVIVÊNCIA.zip", "Centro de convivência"))
# Espécies de endereço do CNEFE (COD_ESPECIE)
ESPECIES = {"1": "domicilios", "2": "domicilios", "3": "agropecuarios", "4": "ensino", "5": "saude",
            "6": "outras_finalidades", "7": "em_construcao", "8": "religiosos"}


class SemDados(Exception):
    """A fonte respondeu, mas não tem nada para este município: não é falha."""


# ---------------------------------------------------------------- Rede e cache
def abrir(url: str, tempo: int = 120):
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": USER_AGENT}), timeout=tempo)


def baixar(url: str, destino: Path, de_novo: bool = False) -> Path:
    """Baixa para o cache (se ainda não estiver lá) e devolve o caminho."""
    if destino.exists() and destino.stat().st_size and not de_novo:
        print(f"  no cache: {destino.name}")
        return destino
    destino.parent.mkdir(parents=True, exist_ok=True)
    parcial = destino.with_name(destino.name + ".parcial")
    print(f"  baixando {url}")
    with abrir(url, 600) as r, parcial.open("wb") as f:
        total = 0
        while bloco := r.read(1 << 20):
            f.write(bloco)
            total += len(bloco)
    parcial.replace(destino)
    print(f"  {total / 1e6:.1f} MB em {destino}")
    return destino


def gravar_fonte(pasta: Path, campos: dict, colunas: dict | None = None) -> None:
    """fonte.toml da base (texto simples: os valores são cadeias, datas ou listas de cadeias)."""
    def valor(v):
        if isinstance(v, list):
            return "[" + ", ".join(valor(x) for x in v) + "]"
        if isinstance(v, dict):
            return "{" + ", ".join(f"{k} = {valor(x)}" for k, x in v.items()) + "}"
        return v.isoformat() if isinstance(v, date) else json.dumps(v, ensure_ascii=False)
    linhas = [f"{k} = {valor(v)}" for k, v in campos.items()]
    if colunas:
        linhas += ["", "[colunas]"] + [f"{k} = {json.dumps(v)}" for k, v in colunas.items()]
    (pasta / "fonte.toml").write_text("\n".join(linhas) + "\n", encoding="utf-8", newline="\n")


def gravar_csv(arquivo: Path, cabecalho: list[str], linhas: list[list]) -> None:
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    with arquivo.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(cabecalho)
        w.writerows(linhas)


def gravar_geojson(arquivo: Path, feicoes: list[dict]) -> None:
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    linhas = ",\n".join(json.dumps(f, ensure_ascii=False, separators=(",", ":")) for f in feicoes)
    arquivo.write_text('{"type":"FeatureCollection","features":[\n' + linhas + "\n]}\n", encoding="utf-8", newline="\n")


def r7(v: float) -> float:
    return round(v, 7)


# ---------------------------------------------------------------- CNES
# Palavras que descrevem o serviço: o que sobra do nome de um consultório de pessoa física.
PALAVRAS_DE_SERVICO = frozenset("""
    a ambulatorio ambulatorial analises assistencia atendimento avancado bucal cardiologia centro clinica clinicas
    clinico clinicos cons consultorio consultorios da das de dental dentaria dentario dermatologia diagnostico do dos e
    em enfermagem especialidades especializado especializada estetica exames farmacia fisioterapia fisioterapico
    fonoaudiologia geral ginecologia imagem infantil integrada integrado laboratorio medica medicas medicina medico
    medicos nutricao nutricional oculista odonto odontologia odontologica odontologicas odontologico odontologicos
    oftalmologia oftalmologico ortodontia ortopedia pediatria pediatrico policlinica posto pronto protese psicologia
    psicologico psicopedagogia psiquiatria radiologia reabilitacao saude servico servicos terapia terapias unidade
    vacinas veterinaria""".split())
LIGACOES = frozenset("a da das de do dos e em".split())
TITULOS = frozenset("dr dra drs dras doutor doutora".split())


def simples(texto: str) -> list[str]:
    """As palavras do texto em minúsculas e sem acento."""
    sem_acento = unicodedata.normalize("NFD", texto.lower())
    return re.findall(r"[a-z0-9]+", "".join(c for c in sem_acento if not unicodedata.combining(c)))


def nome_sem_profissional(e: dict) -> str:
    """Nome fantasia do CNES sem o nome do profissional.

    Pessoa física (natureza jurídica 4xxx, ou sem natureza nem CNPJ): ficam só as palavras de serviço do
    começo; na dúvida, um nome comercial também sai. Empresário individual (2135): corta na primeira palavra
    que também está na razão social, que é o nome da pessoa. Empresas (2xxx): corta no título (Dr., Dra.).
    Órgãos públicos e entidades ficam como estão: "UBS Dr. Fulano" é homenagem, e o nome do lugar.
    """
    nome = (e.get("nome_fantasia") or "").strip()
    natureza = str(e.get("descricao_natureza_juridica_estabelecimento") or "").strip()
    fisica = natureza.startswith("4") or not (natureza or e.get("numero_cnpj") or e.get("numero_cnpj_entidade"))
    if not fisica and not natureza.startswith("2"):
        return nome

    dono = set(simples(e.get("nome_razao_social") or "")) if natureza == "2135" else set()
    palavras, fica = nome.split(), []
    for palavra in palavras:
        partes = simples(palavra)
        servico = all(p in PALAVRAS_DE_SERVICO for p in partes)
        if any(p in TITULOS or (p in dono and p not in PALAVRAS_DE_SERVICO) for p in partes) or (fisica and not servico):
            break
        fica.append(palavra)
    if len(fica) == len(palavras):
        return nome
    while fica and all(p in LIGACOES for p in simples(fica[-1])):
        fica.pop()
    return " ".join(fica) or ("CONSULTORIO" if str(e.get("codigo_tipo_unidade")) == "22" else "ESTABELECIMENTO DE SAUDE")


def base_cnes(local: Path, config: dict, de_novo: bool) -> str:
    ibge6 = str(config["municipio"]["ibge"])[:6]
    itens, inicio = [], 0
    while True:
        url = f"{URL_CNES}?{urllib.parse.urlencode({'codigo_municipio': ibge6, 'limit': 20, 'offset': inicio})}"
        pagina = []
        # Página incompleta é o fim da lista, mas a API às vezes a devolve vazia sem ser: confirma.
        for tentativa in range(3):
            if tentativa:
                time.sleep(ESPERA_CNES)
            with abrir(url) as r:
                pagina = max(pagina, json.load(r).get("estabelecimentos", []), key=len)
            if len(pagina) == 20:
                break
        # Com um código que não existe, a API ignora o filtro e devolve o país inteiro.
        if any(str(e.get("codigo_municipio", "")) != ibge6 for e in pagina):
            raise ValueError(f"o CNES devolveu estabelecimentos de outros municípios: confira municipio.ibge ({ibge6})")
        itens += pagina
        if len(pagina) < 20:
            break
        inicio += 20
    if not itens:
        raise ValueError(f"nenhum estabelecimento do município {ibge6} no CNES: confira municipio.ibge")
    ativos = [e for e in itens if not e.get("codigo_motivo_desabilitacao_estabelecimento")]
    linhas, sem_nome = [], 0
    for e in sorted(ativos, key=lambda e: int(e["codigo_cnes"])):
        lat, lon = e.get("latitude_estabelecimento_decimo_grau"), e.get("longitude_estabelecimento_decimo_grau")
        endereco = " ".join(str(x).strip() for x in (e.get("endereco_estabelecimento"), e.get("numero_estabelecimento")) if x)
        nome = nome_sem_profissional(e)
        sem_nome += nome != (e.get("nome_fantasia") or "").strip()
        linhas.append([e["codigo_cnes"], nome, e.get("codigo_tipo_unidade") or "",
                       e.get("descricao_esfera_administrativa") or "", endereco, (e.get("bairro_estabelecimento") or "").strip(),
                       "" if lat is None else r7(float(lat)), "" if lon is None else r7(float(lon))])
    pasta = local / "dados" / "oficiais" / "cnes"
    anterior = pasta / "estabelecimentos.csv"
    antes = len(ler_csv(anterior)[1]) if anterior.exists() else 0
    gravar_csv(pasta / "estabelecimentos.csv",
               ["codigo_cnes", "estabelecimento", "tipo_unidade", "esfera", "endereco", "bairro", "latitude", "longitude"], linhas)
    gravar_fonte(pasta, {
        "nome": "Cadastro Nacional de Estabelecimentos de Saúde", "orgao": "CNES",
        "url": "https://apidadosabertos.saude.gov.br/v1/#/CNES", "data_acesso": date.today(),
        "licenca": ("Livre utilização: dados abertos do Poder Executivo federal (Decreto nº 8.777/2016, art. 4º); "
                    "a API do Ministério da Saúde não declara uma licença específica"),
        "arquivo": "estabelecimentos.csv",
        "observacao": (f"Baixado pela API para o município {ibge6} por baixar_bases.py: {len(itens)} estabelecimentos, "
                       f"mantidos os {len(ativos)} sem motivo de desabilitação. Ficam só código, nome fantasia, tipo, esfera, "
                       "endereço e coordenada (saem razão social, CNPJ/CPF, telefone e e-mail)."
                       + (f" Em {sem_nome}, de pessoa física ou com nome de profissional, ficou só a descrição genérica."
                          if sem_nome else "")),
    }, {"id": "codigo_cnes", "nome": "estabelecimento", "lat": "latitude", "lon": "longitude"})
    return (f"cnes: {len(ativos)} estabelecimentos ativos (de {len(itens)})"
            + (f"; {sem_nome} sem o nome do profissional: confira se restou algum" if sem_nome else "")
            + (f"; antes eram {antes}: confira a diferença antes do commit" if antes and antes != len(ativos) else ""))


# ---------------------------------------------------------------- Setores censitários (GeoPackage)
def _aneis_wkb(dados: bytes, pos: int) -> tuple[list, int]:
    """Lê uma geometria WKB (Polygon ou MultiPolygon, 2D) e devolve a lista de polígonos."""
    ordem = "<" if dados[pos] == 1 else ">"
    tipo = struct.unpack_from(ordem + "I", dados, pos + 1)[0] % 1000
    pos += 5
    if tipo == 3:
        n_aneis = struct.unpack_from(ordem + "I", dados, pos)[0]
        pos += 4
        aneis = []
        for _ in range(n_aneis):
            n = struct.unpack_from(ordem + "I", dados, pos)[0]
            pos += 4
            pts = struct.unpack_from(f"{ordem}{2 * n}d", dados, pos)
            pos += 16 * n
            aneis.append([[r7(pts[i]), r7(pts[i + 1])] for i in range(0, 2 * n, 2)])
        return [aneis], pos
    if tipo == 6:
        n_pol = struct.unpack_from(ordem + "I", dados, pos)[0]
        pos += 4
        poligonos = []
        for _ in range(n_pol):
            parte, pos = _aneis_wkb(dados, pos)
            poligonos += parte
        return poligonos, pos
    raise ValueError(f"geometria WKB não suportada: tipo {tipo}")


def geometria_gpkg(blob: bytes) -> dict:
    """Geometria de um GeoPackage (cabeçalho GP + WKB) como GeoJSON (Polygon ou MultiPolygon)."""
    if blob[:2] != b"GP":
        raise ValueError("não é uma geometria de GeoPackage")
    envelope = {0: 0, 1: 32, 2: 48, 3: 48, 4: 64}[(blob[3] >> 1) & 7]
    poligonos, _ = _aneis_wkb(blob, 8 + envelope)
    if len(poligonos) == 1:
        return {"type": "Polygon", "coordinates": poligonos[0]}
    return {"type": "MultiPolygon", "coordinates": poligonos}


def _coluna(colunas: list[str], *candidatas: str) -> str | None:
    por_nome = {c.upper(): c for c in colunas}
    return next((por_nome[c] for c in candidatas if c in por_nome), None)


def base_setores(local: Path, config: dict, de_novo: bool) -> str:
    mun, uf = str(config["municipio"]["ibge"]), config["municipio"]["uf"]
    arq = baixar(URL_SETORES.format(uf=uf), CACHE / f"{uf}_setores_CD2022.gpkg", de_novo)
    con = sqlite3.connect(arq)
    try:
        tabela, geom = con.execute("SELECT table_name, column_name FROM gpkg_geometry_columns").fetchone()
        colunas = [l[1] for l in con.execute(f'PRAGMA table_info("{tabela}")')]
        c_setor, c_mun = _coluna(colunas, "CD_SETOR"), _coluna(colunas, "CD_MUN")
        c_sit, c_bairro = _coluna(colunas, "SITUACAO", "CD_SIT"), _coluna(colunas, "NM_BAIRRO", "NM_DIST")
        if not c_setor or not c_mun:
            raise SystemExit(f"O formato da malha de setores mudou: colunas {colunas}")
        extras = [c for c in (c_sit, c_bairro) if c]
        consulta = f'SELECT "{c_setor}", "{geom}"' + "".join(f', "{c}"' for c in extras) + f' FROM "{tabela}" WHERE "{c_mun}" = ?'
        feicoes = []
        for linha in con.execute(consulta, (mun,)):
            props = {"setor": str(linha[0])}
            for nome, v in zip(("situacao", "local")[:len(extras)] if c_sit else ("local",), linha[2:]):
                props[nome] = "" if v is None else str(v)
            feicoes.append({"type": "Feature", "properties": props, "geometry": geometria_gpkg(linha[1])})
    finally:
        con.close()
    if not feicoes:
        raise SystemExit(f"Nenhum setor do município {mun} na malha de {uf}.")
    feicoes.sort(key=lambda f: f["properties"]["setor"])
    pasta = local / "dados" / "oficiais" / "setores"
    gravar_geojson(pasta / "setores.geojson", feicoes)
    gravar_fonte(pasta, {
        "nome": "Malha de setores censitários do Censo Demográfico 2022", "orgao": "IBGE",
        "url": URL_SETORES.format(uf=uf), "data_acesso": date.today(), "licenca": IBGE_LICENCA,
        "arquivo": "setores.geojson", "papel": "unidades",
        "observacao": f"Setores do município {mun}, extraídos da malha de {uf} por baixar_bases.py. Unidades das comparações por contagem.",
    })
    return f"setores: {len(feicoes)} setores censitários"


# ---------------------------------------------------------------- CNEFE
# Pranchas que também se comparam com o CNEFE: (pasta, espécie de endereço, campos do fonte.toml)
CNEFE_POR_TEMA = (
    ("cnefe-rural", "agropecuarios", {
        "rotulo_oficial": "Estabelecimentos agropecuários (Censo 2022)", "rotulo_osm": "Fazendas e sítios no OpenStreetMap",
        "filtro_osm": ["place=farm|isolated_dwelling", "landuse=farmyard"]}),
    ("cnefe-religioso", "religiosos", {
        "rotulo_oficial": "Estabelecimentos religiosos (Censo 2022)", "rotulo_osm": "Igrejas e templos no OpenStreetMap",
        "filtro_osm": ["amenity=place_of_worship"]}),
    ("cnefe-comercio", "outras_finalidades", {
        "rotulo_oficial": "Estabelecimentos de outras finalidades (Censo 2022)",
        "rotulo_osm": "Comércio e serviços no OpenStreetMap",
        "nota": ("O Censo conta juntos comércio, serviços, escritórios e órgãos públicos, abertos ou não: a razão mostra a ordem "
                 "de grandeza do que falta, não uma meta exata.")}),
)


def base_cnefe(local: Path, config: dict, de_novo: bool) -> str:
    mun = str(config["municipio"]["ibge"])
    arq = CACHE / f"cnefe_{mun}.zip"
    if not arq.exists() or de_novo:
        with abrir(URL_CNEFE) as r:
            pasta_uf = re.search(rf'href="({mun[:2]}_[A-Z]{{2}}/)"', r.read().decode("latin-1"))
        if not pasta_uf:
            raise SystemExit("Não achei a pasta do estado na página do CNEFE (o endereço mudou?).")
        with abrir(URL_CNEFE + pasta_uf[1]) as r:
            nome = re.search(rf'href="({mun}_[^"]+\.zip)"', r.read().decode("latin-1"))
        if not nome:
            raise SystemExit(f"Não achei o arquivo do município {mun} no CNEFE.")
        url = URL_CNEFE + pasta_uf[1] + nome[1]
    else:
        url = URL_CNEFE
    baixar(url, arq, de_novo)
    # Cada endereço é contado no setor da malha publicada em que a sua coordenada cai. O código de
    # setor do próprio CNEFE é o da coleta, e a malha publicada às vezes divide ou junta setores:
    # pela coordenada, as contagens casam com os polígonos. Sem a malha (base "setores"), ou para
    # o endereço sem coordenada ou fora de todos os setores, vale o código do CNEFE.
    formas = []
    arq_setores = local / "dados" / "oficiais" / "setores" / "setores.geojson"
    if arq_setores.is_file():
        for f in json.loads(arq_setores.read_text(encoding="utf-8"))["features"]:
            pols = poligonos_de(f["geometry"])
            xs = [p[0] for pol in pols for p in pol[0]]
            ys = [p[1] for pol in pols for p in pol[0]]
            formas.append((f["properties"]["setor"], pols, (min(xs), min(ys), max(xs), max(ys))))

    def setor_da_coordenada(x: float, y: float) -> str | None:
        for setor, pols, (x0, y0, x1, y1) in formas:
            if x0 <= x <= x1 and y0 <= y <= y1 and any(
                    dentro(x, y, pol[:1]) and not any(dentro(x, y, [furo]) for furo in pol[1:]) for pol in pols):
                return setor
        return None

    por_setor: dict[str, Counter] = defaultdict(Counter)
    pelo_codigo = 0
    with zipfile.ZipFile(arq) as z:
        interno = next(i for i in z.infolist() if i.filename.lower().endswith(".csv"))
        leitor = csv.DictReader(io.TextIOWrapper(z.open(interno), encoding="utf-8"), delimiter=";")
        for linha in leitor:
            setor = None
            try:
                setor = setor_da_coordenada(float(linha["LONGITUDE"]), float(linha["LATITUDE"]))
            except (KeyError, ValueError):
                pass
            if setor is None:
                pelo_codigo += 1
                setor = "".join(c for c in linha["COD_SETOR"] if c.isdigit())[:15]
            por_setor[setor]["enderecos"] += 1
            por_setor[setor][ESPECIES.get(linha["COD_ESPECIE"], "outras_finalidades")] += 1
    especies = sorted(set(ESPECIES.values()))
    linhas = [[s, c["enderecos"], c["enderecos"] - c["em_construcao"]] + [c[e] for e in especies]
              for s, c in sorted(por_setor.items())]
    pasta = local / "dados" / "oficiais" / "cnefe"
    gravar_csv(pasta / "enderecos-por-setor.csv", ["setor", "enderecos", "enderecos_existentes"] + especies, linhas)
    total = sum(c["enderecos"] for c in por_setor.values())
    gravar_fonte(pasta, {
        "nome": "Cadastro Nacional de Endereços para Fins Estatísticos (Censo 2022)", "orgao": "IBGE",
        "url": URL_CNEFE, "data_acesso": date.today(), "licenca": IBGE_LICENCA,
        "arquivo": "enderecos-por-setor.csv", "comparacao": "contagem", "unidades": "setores",
        "rotulo_oficial": "Endereços (Censo 2022)", "rotulo_osm": "Edificações no OpenStreetMap",
        "observacao": (f"Contagem dos {total} endereços do município {mun} por setor censitário, feita por baixar_bases.py; "
                       "nenhum endereço é guardado. Cada endereço é contado no setor da malha publicada em que a sua coordenada cai. A comparação usa os endereços existentes (sem os de edificação em "
                       "construção). Endereço não é edificação: um prédio tem vários endereços, e a razão é uma aproximação."),
    }, {"unidade": "setor", "total": "enderecos_existentes"})
    for base, especie, campos in CNEFE_POR_TEMA:  # as outras pranchas que o mesmo cadastro atende
        quantos = sum(c[especie] for c in por_setor.values())
        destino = local / "dados" / "oficiais" / base
        gravar_csv(destino / "enderecos-por-setor.csv", ["setor", especie],
                   [[s, c[especie]] for s, c in sorted(por_setor.items()) if c[especie]])
        gravar_fonte(destino, {
            "nome": "Cadastro Nacional de Endereços para Fins Estatísticos (Censo 2022)", "orgao": "IBGE",
            "url": URL_CNEFE, "data_acesso": date.today(), "licenca": IBGE_LICENCA,
            "arquivo": "enderecos-por-setor.csv", "comparacao": "contagem", "unidades": "setores", **campos,
            "observacao": (f"{quantos} endereços do município {mun}, contados por setor censitário por baixar_bases.py. Só a "
                           "contagem: nenhum nome nem endereço."),
        }, {"unidade": "setor", "total": especie})
    return f"cnefe: {total} endereços em {len(por_setor)} setores"


# ---------------------------------------------------------------- Faces de logradouro (shapefile)
def ler_dbf(f) -> tuple[list[tuple[str, int]], int, int, int]:
    """Cabeçalho de um .dbf: campos (nome, tamanho), nº de registros, tamanho do cabeçalho e do registro."""
    cab = f.read(32)
    n, tam_cab, tam_reg = struct.unpack("<IHH", cab[4:12])
    campos = []
    while (d := f.read(32))[0] != 0x0D:
        campos.append((d[:11].split(b"\0")[0].decode("ascii"), d[16]))
        if len(campos) > 255:
            raise ValueError("cabeçalho de .dbf inválido")
    return campos, n, tam_cab, tam_reg


def linhas_shp(registro: bytes) -> list[list[list[float]]]:
    """Partes de um registro PolyLine (tipos 3, 13, 23) de um .shp, como listas de [lon, lat]."""
    tipo = struct.unpack_from("<i", registro, 0)[0]
    if tipo not in (3, 13, 23):
        return []
    n_partes, n_pontos = struct.unpack_from("<ii", registro, 36)
    inicios = list(struct.unpack_from(f"<{n_partes}i", registro, 44)) + [n_pontos]
    base = 44 + 4 * n_partes
    pts = struct.unpack_from(f"<{2 * n_pontos}d", registro, base)
    return [[[r7(pts[2 * i]), r7(pts[2 * i + 1])] for i in range(a, b)] for a, b in zip(inicios, inicios[1:])]


def base_faces(local: Path, config: dict, de_novo: bool) -> str:
    mun, uf = str(config["municipio"]["ibge"]), config["municipio"]["uf"]
    arq = baixar(URL_FACES.format(uf=uf), CACHE / f"{uf}_faces_de_logradouros_2022_shp.zip", de_novo)
    # O arquivo do estado traz um shapefile por município: só os três arquivos deste saem do zip.
    pasta_cache = CACHE / f"faces_{mun}"
    if not any(pasta_cache.glob("*.shp")) or de_novo:
        pasta_cache.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(arq) as z:
            for i in z.infolist():
                nome = Path(i.filename).name
                if nome.startswith(mun) and Path(nome).suffix.lower() in (".shp", ".shx", ".dbf") and not i.is_dir():
                    (pasta_cache / nome).write_bytes(z.read(i))
    if not any(pasta_cache.glob("*.shp")):
        raise SystemExit(f"Nenhum arquivo do município {mun} na base de faces de {uf}.")
    shp = next(pasta_cache.glob("*.shp"))
    feicoes, nomes = [], defaultdict(float)
    with shp.with_suffix(".dbf").open("rb") as dbf, shp.with_suffix(".shx").open("rb") as shx, shp.open("rb") as f:
        campos, n, tam_cab, tam_reg = ler_dbf(dbf)
        posicoes, p = {}, 1
        for nome, tam in campos:
            posicoes[nome.upper()] = (p, tam)
            p += tam
        c_setor = next((c for c in ("CD_SETOR", "CD_GEO", "CD_FACE") if c in posicoes), None)
        c_nome = [c for c in ("NM_TIP_LOG", "NM_TIT_LOG", "NM_LOG") if c in posicoes]
        if not c_setor or "NM_LOG" not in posicoes:
            raise SystemExit(f"O formato da base de faces mudou: campos {[c for c, _ in campos]}")
        a, tam = posicoes[c_setor]
        for i in range(n):
            dbf.seek(tam_cab + i * tam_reg)
            reg = dbf.read(tam_reg)
            if not reg[a:a + tam].startswith(mun.encode()):
                continue
            def campo(c):
                ini, t = posicoes[c]
                return reg[ini:ini + t].decode("latin-1").strip()
            nome = " ".join(x for x in (campo(c) for c in c_nome) if x)
            shx.seek(100 + 8 * i)
            desloc, tamanho = struct.unpack(">ii", shx.read(8))
            f.seek(desloc * 2 + 8)
            partes = linhas_shp(f.read(tamanho * 2))
            if not partes:
                continue
            km = sum(distancia_m(*p1, *p2) for parte in partes for p1, p2 in zip(parte, parte[1:])) / 1000
            if nome:
                nomes[nome] += km
            geometria = ({"type": "LineString", "coordinates": partes[0]} if len(partes) == 1
                         else {"type": "MultiLineString", "coordinates": partes})
            feicoes.append({"type": "Feature", "properties": {"nome": nome, "setor": campo(c_setor)[:15]}, "geometry": geometria})
    if not feicoes:
        raise SystemExit(f"Nenhuma face de logradouro do município {mun} na base de {uf}.")
    pasta = local / "dados" / "oficiais" / "faces"
    gravar_geojson(pasta / "faces.geojson", feicoes)
    gravar_csv(pasta / "logradouros.csv", ["logradouro", "faces_km"],
               [[nome, round(km, 2)] for nome, km in sorted(nomes.items())])
    gravar_fonte(pasta, {
        "nome": "Base de Faces de Logradouros do Censo Demográfico 2022", "orgao": "IBGE",
        "url": URL_FACES.format(uf=uf), "data_acesso": date.today(), "licenca": IBGE_LICENCA,
        "arquivo": "logradouros.csv", "comparacao": "nomes", "geometrias": "faces.geojson", "assunto": "logradouros",
        "filtro_osm": ["highway"],
        "observacao": (f"Faces de logradouro do município {mun}, extraídas da base de {uf} por baixar_bases.py: "
                       f"{len(feicoes)} faces, {len(nomes)} logradouros com nome. logradouros.csv lista cada nome e a soma "
                       "do comprimento das suas faces (cada lado de quadra é uma face: uma rua costuma ter duas)."),
    }, {"nome": "logradouro"})
    return f"faces: {len(feicoes)} faces, {len(nomes)} logradouros com nome"


# ---------------------------------------------------------------- Contorno do estado (encarte dos mapas)
URL_UF = "https://servicodados.ibge.gov.br/api/v3/malhas/estados/{uf}?formato=application/vnd.geo%2Bjson&qualidade=minima"


def simplificar(pontos: list, tolerancia: float) -> list:
    """Douglas-Peucker (sem recursão), em graus: o contorno do encarte não precisa de mais."""
    manter, pilha = {0, len(pontos) - 1}, [(0, len(pontos) - 1)]
    while pilha:
        i, j = pilha.pop()
        (x1, y1), (x2, y2) = pontos[i], pontos[j]
        dx, dy = x2 - x1, y2 - y1
        norma = (dx * dx + dy * dy) ** 0.5
        maior, k = 0.0, None
        for m in range(i + 1, j):
            x, y = pontos[m]
            d = abs(dy * (x - x1) - dx * (y - y1)) / norma if norma else ((x - x1) ** 2 + (y - y1) ** 2) ** 0.5
            if d > maior:
                maior, k = d, m
        if k is not None and maior > tolerancia:
            manter.add(k)
            pilha += [(i, k), (k, j)]
    return [pontos[i] for i in sorted(manter)]


def _regiao_do_osm(local: Path, config: dict) -> str:
    """Fora do Brasil: o contorno da região vem do OpenStreetMap, simplificado."""
    from baixar_osm import consultar
    relacao = config["municipio"].get("regiao_osm")
    if not relacao:
        raise SemDados("falta municipio.regiao_osm no atlas.toml (relação da região no OSM); sem ela o mapa sai sem encarte")
    bruto, _ = consultar(config, f"relation({relacao});")
    aneis = [a for a in aneis_externos(next(e for e in bruto["elements"] if e["type"] == "relation")) if a[0] == a[-1]]
    if not aneis:
        raise ValueError(f"a relação {relacao} veio sem contorno fechado")
    lado = max(max(p[0] for a in aneis for p in a) - min(p[0] for a in aneis for p in a),
               max(p[1] for a in aneis for p in a) - min(p[1] for a in aneis for p in a))
    leves = [[[round(x, 4), round(y, 4)] for x, y in simplificar(a, lado / 500)] for a in aneis]
    leves = [a for a in leves if len(a) >= 4]     # ilhotas menores que a tolerância somem
    nome = config["municipio"].get("regiao", "")
    pasta = local / "dados" / "oficiais" / "uf"
    gravar_geojson(pasta / "uf.geojson", [{"type": "Feature", "properties": {"uf": nome},
                                           "geometry": {"type": "MultiPolygon", "coordinates": [[a] for a in leves]}}])
    gravar_fonte(pasta, {
        "nome": f"Contorno da região ({nome or relacao})", "orgao": "OpenStreetMap",
        "url": f"https://www.openstreetmap.org/relation/{relacao}", "data_acesso": date.today(), "licenca": "ODbL 1.0",
        "arquivo": "uf.geojson", "papel": "encarte",
        "observacao": "Contorno simplificado, usado só no encarte de localização dos mapas (baixar_bases.py).",
    })
    return f"uf: contorno de {nome or relacao} (OpenStreetMap)"


def base_uf(local: Path, config: dict, de_novo: bool) -> str:
    """Contorno simplificado do estado (API de malhas do IBGE, poucos KB): mapas.py o usa no encarte
    de localização dos mapas do município. Não é base de comparação."""
    if pais(config) != "BR":
        return _regiao_do_osm(local, config)
    uf = config["municipio"]["uf"]
    arq = baixar(URL_UF.format(uf=uf), CACHE / f"{uf}_contorno.geojson", de_novo)
    bruto = arq.read_bytes()
    if bruto[:2] == bytes([0x1F, 0x8B]):          # gzip: a API responde compactada mesmo sem o pedido
        bruto = gzip.decompress(bruto)
    dados = json.loads(bruto.decode("utf-8"))
    feicoes = [{"type": "Feature", "properties": {"uf": uf}, "geometry": f["geometry"]}
               for f in dados.get("features", []) if f.get("geometry", {}).get("type") in ("Polygon", "MultiPolygon")]
    if not feicoes:
        raise ValueError(f"a malha de {uf} veio sem polígono")
    pasta = local / "dados" / "oficiais" / "uf"
    gravar_geojson(pasta / "uf.geojson", feicoes)
    gravar_fonte(pasta, {
        "nome": f"Malha estadual ({uf}), qualidade mínima", "orgao": "IBGE",
        "url": URL_UF.format(uf=uf), "data_acesso": date.today(), "licenca": IBGE_LICENCA,
        "arquivo": "uf.geojson", "papel": "encarte",
        "observacao": "Contorno simplificado do estado, usado só no encarte de localização dos mapas (baixar_bases.py).",
    })
    return f"uf: contorno de {uf}"


# ---------------------------------------------------------------- Censo SUAS
def coordenada_suas(texto: str, minimo: float, maximo: float) -> float | None:
    """Coordenada do Censo SUAS. Parte da base saiu do Excel sem a vírgula decimal
    ("-1918973779909500", "-4,62480103969574E+16"): o valor é dividido por potências de 10 até cair
    entre minimo e maximo (a caixa do município). None se nenhuma potência serve."""
    try:
        valor = float(texto.strip().replace(",", "."))
    except ValueError:
        return None
    for _ in range(20):
        if minimo <= valor <= maximo:
            return r7(valor)
        valor /= 10
    return None


def unidades_suas(arquivo: Path, ibge6: str, tipo: str, bbox: list[float]) -> list[list]:
    """Unidades do município na planilha "Dados Gerais" de um arquivo do Censo SUAS. A planilha de
    trabalhadores (RH) nunca é lida. Das unidades de acolhimento, só as para pessoas idosas."""
    with zipfile.ZipFile(arquivo) as z:
        nome = next((n for n in z.namelist() if n.lower().endswith("dados_gerais.csv")), None)
        if not nome:
            raise ValueError(f"{arquivo.name}: sem a planilha de dados gerais em CSV")
        bruto = z.read(nome)
    try:
        texto = bruto.decode("utf-8-sig")
    except UnicodeDecodeError:
        texto = bruto.decode("cp1252", "replace")
    leitor = csv.reader(io.StringIO(texto), delimiter=";")
    coluna = {c.strip().lower(): i for i, c in enumerate(next(leitor))}
    acolhimento = tipo == "Unidade de acolhimento"
    precisa = {"ibge", "nu_identificador", "latitude", "longitude", "q0_1", "q0_2", "q0_3", "q0_4", "q0_6"}
    faltam = (precisa | ({"q1_1"} if acolhimento else set())) - coluna.keys()
    if faltam:
        raise ValueError(f"{arquivo.name}: o formato mudou, faltam as colunas {sorted(faltam)}")
    s, o, n, l = bbox
    saida = []
    for linha in leitor:
        def campo(c):
            return " ".join(linha[coluna[c]].split()) if coluna[c] < len(linha) else ""
        if campo("ibge")[:6] != ibge6:
            continue
        if acolhimento and "idosa" not in campo("q1_1").lower():
            continue                              # localização protegida: não entra no repositório
        lat, lon = coordenada_suas(campo("latitude"), s, n), coordenada_suas(campo("longitude"), o, l)
        if lat is None or lon is None:
            lat = lon = ""
        saida.append([campo("nu_identificador"), campo("q0_1"), "Acolhimento para pessoas idosas" if acolhimento else tipo,
                      " ".join(x for x in (campo("q0_2"), campo("q0_3"), campo("q0_4")) if x), campo("q0_6"), lat, lon])
    return saida


def base_suas(local: Path, config: dict, de_novo: bool) -> str:
    ibge6 = str(config["municipio"]["ibge"])[:6]
    raiz, linhas = URL_SUAS.format(ano=ANO_SUAS), []
    for nome, tipo in ARQUIVOS_SUAS:
        arq = baixar(raiz + urllib.parse.quote(nome), CACHE / f"suas_{ANO_SUAS}_{nome}", de_novo)
        linhas += unidades_suas(arq, ibge6, tipo, config["municipio"]["bbox"])
    if not linhas:
        raise SemDados(f"nenhuma unidade do município {ibge6} no Censo SUAS {ANO_SUAS}")
    pasta = local / "dados" / "oficiais" / "suas"
    gravar_csv(pasta / "unidades.csv", ["codigo_suas", "unidade", "tipo", "endereco", "bairro", "latitude", "longitude"], linhas)
    gravar_fonte(pasta, {
        "nome": f"Censo SUAS {ANO_SUAS}", "orgao": "MDS", "url": "https://redesuas.mds.gov.br/vigilancia/censo-suas",
        "data_acesso": date.today(),
        "licenca": ("Livre utilização: dados abertos do Poder Executivo federal (Decreto nº 8.777/2016, art. 4º); "
                    "a página do Censo SUAS não declara uma licença específica"),
        "arquivo": "unidades.csv",
        "observacao": ("CRAS, CREAS, centros de convivência e unidades de acolhimento para pessoas idosas, extraídos por "
                       "baixar_bases.py. As unidades de acolhimento de outros públicos ficam de fora, existam ou não no "
                       "município: a localização delas não deve ser divulgada. Saem telefone, e-mail e dados de trabalhadores."),
        "filtro_osm": ["amenity=social_facility|nursing_home", "social_facility"],
    }, {"id": "codigo_suas", "nome": "unidade", "lat": "latitude", "lon": "longitude"})
    return f"suas: {len(linhas)} unidades"


# ---------------------------------------------------------------- Cursos d'água (IBGE, BC250)
URL_BC250 = "https://geoservicos.ibge.gov.br/geoserver/ows"
CAMADA_BC250 = "CCAR:BC250_2025_hid_trecho_drenagem_l"
PAGINA_BC250 = 2000


def base_bc250(local: Path, config: dict, de_novo: bool) -> str:
    """Cursos d'água com nome da base cartográfica do IBGE, cortados no limite do município."""
    from comum import IndiceDeBordas, recortar_linha
    s, o, n, l = config["municipio"]["bbox"]
    indice, feicoes, nomes, inicio = IndiceDeBordas(ler_limite(local)), [], defaultdict(float), 0
    while True:
        consulta = urllib.parse.urlencode({
            "service": "WFS", "version": "2.0.0", "request": "GetFeature", "typeNames": CAMADA_BC250, "srsName": "EPSG:4326",
            "outputFormat": "application/json", "bbox": f"{o},{s},{l},{n},EPSG:4326", "count": PAGINA_BC250,
            "startIndex": inicio, "sortBy": "nome"})
        with abrir(f"{URL_BC250}?{consulta}") as r:
            pagina = json.load(r)["features"]
        for f in pagina:
            nome = " ".join((f["properties"].get("nome") or "").split())
            partes = [t for c in linhas_de(f["geometry"]) for t in recortar_linha([[r7(p[0]), r7(p[1])] for p in c], indice)]
            partes = [p for p in partes if sum(distancia_m(*a, *b) for a, b in zip(p, p[1:])) >= 50]
            if not partes:                        # fora do município, ou só encosta na divisa
                continue
            if nome:
                nomes[nome] += sum(distancia_m(*a, *b) for c in partes for a, b in zip(c, c[1:])) / 1000
            feicoes.append({"type": "Feature", "properties": {"nome": nome}, "geometry": (
                {"type": "LineString", "coordinates": partes[0]} if len(partes) == 1
                else {"type": "MultiLineString", "coordinates": partes})})
        inicio += len(pagina)
        if len(pagina) < PAGINA_BC250:
            break
    if not nomes:
        raise SemDados("nenhum curso d'água com nome no município")
    pasta = local / "dados" / "oficiais" / "bc250"
    gravar_geojson(pasta / "cursos-dagua.geojson", feicoes)
    gravar_csv(pasta / "cursos-dagua.csv", ["curso_dagua", "km"], [[nome, round(km, 2)] for nome, km in sorted(nomes.items())])
    gravar_fonte(pasta, {
        "nome": "Base Cartográfica Contínua do Brasil 1:250.000 (BC250, 2025)", "orgao": "IBGE",
        "url": "https://www.ibge.gov.br/geociencias/cartas-e-mapas/bases-cartograficas-continuas/15759-brasil.html",
        "data_acesso": date.today(), "licenca": IBGE_LICENCA, "arquivo": "cursos-dagua.csv", "comparacao": "nomes",
        "geometrias": "cursos-dagua.geojson", "filtro_osm": ["waterway"], "assunto": "cursos-dagua",
        "observacao": (f"Trechos de drenagem no município, baixados do serviço WFS do IBGE por baixar_bases.py: {len(feicoes)} "
                       f"trechos, {len(nomes)} cursos d'água com nome. Escala 1:250.000: o traçado é generalizado."),
    }, {"nome": "curso_dagua", "km": "km"})
    return f"bc250: {len(nomes)} cursos d'água com nome"


# ---------------------------------------------------------------- Unidades de conservação (MMA, CNUC)
URL_CNUC = "https://geoservicos.inde.gov.br/geoserver/MMA/ows"
CAMADA_CNUC, EDICAO_CNUC = "MMA:cnuc_26_07_31", "julho de 2026"


def base_cnuc(local: Path, config: dict, de_novo: bool) -> str:
    """Unidades de conservação ativas com área no município. Sem nenhuma, a base é gravada vazia:
    a prancha diz que a consulta foi feita, em vez de parecer que falta carregar."""
    from comum import IndiceDeBordas, area_dentro_m2
    s, o, n, l = config["municipio"]["bbox"]
    consulta = urllib.parse.urlencode({
        "service": "WFS", "version": "2.0.0", "request": "GetFeature", "typeNames": CAMADA_CNUC, "srsName": "EPSG:4326",
        "outputFormat": "application/json", "bbox": f"{o},{s},{l},{n},EPSG:4326"})
    with abrir(f"{URL_CNUC}?{consulta}") as r:
        resposta = json.load(r)["features"]
    indice, feicoes, linhas = IndiceDeBordas(ler_limite(local)), [], []
    for f in resposta:
        p, g = f["properties"], f["geometry"]
        nome = " ".join((p.get("nome_uc") or "").split())
        ha = area_dentro_m2(g, indice) / 10_000 if g else 0
        if not nome or p.get("situacao") != "Ativo" or ha < 0.5:      # menos que isso é erro de divisa
            continue
        linhas.append([p.get("cd_cnuc") or "", nome, p.get("categoria") or "", p.get("esfera") or "", round(ha, 1)])
        leves = [[[[r7(x), r7(y)] for x, y, *_ in simplificar(anel, 0.0001)] for anel in pol] for pol in poligonos_de(g)]
        leves = [pol for pol in leves if len(pol[0]) >= 4]
        feicoes.append({"type": "Feature", "properties": {"nome": nome}, "geometry": {"type": "MultiPolygon", "coordinates": leves}})
    pasta = local / "dados" / "oficiais" / "cnuc"
    gravar_geojson(pasta / "unidades.geojson", feicoes)
    gravar_csv(pasta / "unidades.csv", ["codigo_cnuc", "unidade", "categoria", "esfera", "hectares"], sorted(linhas, key=lambda i: i[1]))
    gravar_fonte(pasta, {
        "nome": f"Cadastro Nacional de Unidades de Conservação (CNUC, {EDICAO_CNUC})", "orgao": "MMA",
        "url": "https://dados.mma.gov.br/dataset/unidadesdeconservacao", "data_acesso": date.today(), "licenca": "Creative Commons Atribuição",
        "arquivo": "unidades.csv", "comparacao": "nomes", "geometrias": "unidades.geojson", "assunto": "unidades-de-conservacao",
        "filtro_osm": ["boundary=protected_area|national_park", "leisure=nature_reserve"],
        "observacao": (f"{len(linhas)} unidades ativas com área no município, baixadas do serviço WFS do MMA (INDE) por baixar_bases.py. "
                       "Contorno simplificado; área calculada dentro do limite do município."),
    }, {"nome": "unidade", "km": "hectares"})
    return f"cnuc: {len(linhas)} unidades de conservação no município"


# ---------------------------------------------------------------- Perfil do município
AGREGADOS = "https://servicodados.ibge.gov.br/api/v3/agregados"


def _serie_ibge(tabela: int, periodo: str, variavel: str, ibge: str, extra: str = "") -> list[tuple[str, str, str, str]]:
    """(variável, categoria, período, valor) de uma tabela do SIDRA, pela API de agregados."""
    with abrir(f"{AGREGADOS}/{tabela}/periodos/{periodo}/variaveis/{variavel}?localidades=N6[{ibge}]{extra}") as r:
        bruto = r.read()
    if bruto[:2] == bytes([0x1F, 0x8B]):
        bruto = gzip.decompress(bruto)
    saida = []
    for v in json.loads(bruto.decode("utf-8")):
        for res in v["resultados"]:
            categorias = [c for cl in res.get("classificacoes", []) for c in cl["categoria"].values()]
            for serie in res["series"]:
                saida += [(v["variavel"], categorias[0] if categorias else "", p, x) for p, x in serie["serie"].items()]
    return saida


def _numero_ibge(texto: str) -> float | None:
    try:
        return float(texto)
    except ValueError:                            # "-", "..", "...", "X": zero, não se aplica, sem dado, sigilo
        return None


def _perfil_wikidata(item: str) -> list[list]:
    """População mais recente do município no Wikidata (P1082, com a data em P585)."""
    if not re.fullmatch(r"Q\d+", item or ""):
        raise ValueError("falta municipio.wikidata no atlas.toml (ex.: \"Q275862\"), de onde vem a população fora do Brasil")
    consulta = urllib.parse.urlencode({"action": "wbgetentities", "ids": item, "props": "claims", "format": "json"})
    with abrir(f"https://www.wikidata.org/w/api.php?{consulta}") as r:
        declaracoes = json.load(r)["entities"][item]["claims"].get("P1082", [])
    valores = []
    for d in declaracoes:
        if d.get("rank") == "deprecated" or "datavalue" not in d["mainsnak"]:
            continue
        quando = [q["datavalue"]["value"]["time"][1:5] for q in d.get("qualifiers", {}).get("P585", []) if "datavalue" in q]
        valores.append((quando[0] if quando else "", d["rank"] == "preferred", d["mainsnak"]["datavalue"]["value"]["amount"]))
    if not valores:
        raise ValueError(f"o Wikidata não tem a população de {item}")
    ano, _, total = max(valores)
    return [["populacao", "População", int(float(total)), "habitantes", ano]]


def base_perfil(local: Path, config: dict, de_novo: bool) -> str:
    mun = config["municipio"]
    if pais(config) == "BR":
        censo = _serie_ibge(4714, "2022", "93", str(mun["ibge"]))
        estimada = _serie_ibge(6579, "-1", "9324", str(mun["ibge"]))
        linhas = [[chave, rotulo, int(v), "habitantes", periodo] for chave, rotulo, serie in (
                      ("populacao", "População no Censo", censo), ("populacao_estimada", "População estimada", estimada))
                  for _, _, periodo, x in serie[:1] if (v := _numero_ibge(x)) is not None]
        fonte = {"nome": "Censo Demográfico 2022 e Estimativas da População", "orgao": "IBGE",
                 "url": "https://sidra.ibge.gov.br/tabela/4714", "licenca": IBGE_LICENCA}
    else:
        linhas = _perfil_wikidata(mun.get("wikidata", ""))
        fonte = {"nome": "Wikidata, população (P1082)", "orgao": "Wikidata",
                 "url": f"https://www.wikidata.org/wiki/{mun['wikidata']}", "licenca": "CC0 1.0"}
    if not linhas:
        raise ValueError("a fonte não trouxe a população")
    pasta = local / "dados" / "oficiais" / "perfil"
    gravar_csv(pasta / "perfil.csv", ["chave", "indicador", "valor", "unidade", "ano"], linhas)
    gravar_fonte(pasta, {**{k: fonte[k] for k in ("nome", "orgao", "url")}, "data_acesso": date.today(), "licenca": fonte["licenca"],
                         "arquivo": "perfil.csv", "papel": "perfil",
                         "observacao": "População para o perfil da prancha 1. A área e a densidade são calculadas pelo limite do OpenStreetMap."})
    return "perfil: " + "; ".join(f"{l[1].lower()} {l[2]} ({l[4]})" for l in linhas)


# ---------------------------------------------------------------- Quadros de contexto
def gravar_contexto(local: Path, base: str, fonte: dict, colunas: list[dict], linhas: list[list]) -> None:
    """Base de contexto: uma tabela pronta para uma prancha (papel = "contexto" no fonte.toml), ao
    lado dos dados do OpenStreetMap. colunas: [{"coluna", "titulo", "casas"}, ...]; a coluna
    filtro_osm, se houver, diz que objetos do OSM medir na mesma linha."""
    pasta = local / "dados" / "oficiais" / base
    gravar_csv(pasta / "tabela.csv", [c["coluna"] for c in colunas], linhas)
    visiveis = [c for c in colunas if c["coluna"] != "filtro_osm"]
    gravar_fonte(pasta, {**fonte, "data_acesso": date.today(), "arquivo": "tabela.csv", "papel": "contexto", "tabela": visiveis})


def base_pam(local: Path, config: dict, de_novo: bool) -> str:
    serie = _serie_ibge(5457, "-1", "8331", str(config["municipio"]["ibge"]), "&classificacao=782[all]")
    valores = {cat: (ano, v) for _, cat, ano, x in serie if (v := _numero_ibge(x))}
    total = valores.pop("Total", None)
    # "Café (em grão) Total" soma Arábica e Canephora: ficam só as parcelas
    culturas = sorted(((v, c.rstrip("*")) for c, (_, v) in valores.items() if not c.endswith(" Total")), reverse=True)
    if not culturas or not total:
        raise SemDados("sem área plantada para o município")
    gravar_contexto(local, "pam", {
        "nome": f"Produção Agrícola Municipal {total[0]}", "orgao": "IBGE", "url": "https://sidra.ibge.gov.br/tabela/5457",
        "licenca": IBGE_LICENCA, "tema": "uso-do-solo", "titulo": f"Área plantada ou destinada à colheita, por cultura ({total[0]})",
        "nota": ("A mesma terra pode ter mais de uma safra no ano e contar em mais de uma cultura: a soma não é a área física "
                 "de lavoura."),
        "observacao": "Tabela 5457 do SIDRA, baixada pela API do IBGE (baixar_bases.py)."},
        [{"coluna": "cultura", "titulo": "Cultura"}, {"coluna": "hectares", "titulo": "Área (ha)", "casas": 0}],
        [[c, v] for v, c in culturas[:12]]
        + ([[f"Outras ({len(culturas) - 12})", sum(v for v, _ in culturas[12:])]] if len(culturas) > 12 else []) + [["Total", total[1]]])
    return f"pam: {len(culturas)} culturas em {total[0]}, {total[1]:.0f} ha"


URL_SIGA = ("https://dadosabertos.aneel.gov.br/dataset/6d90b77c-c5f5-4d81-bdec-7bc619494bb9/resource/"
            "11ec447d-698d-4ab8-977f-b424d5deee6a/download/siga-empreendimentos-geracao.csv")
FONTES_SIGA = {"UFV": "Solar fotovoltaica", "EOL": "Eólica", "UHE": "Hidrelétrica (UHE)", "PCH": "Pequena central hidrelétrica (PCH)",
               "CGH": "Central geradora hidrelétrica (CGH)", "UTE": "Termelétrica", "UTN": "Termonuclear"}


def usinas_siga(texto, municipio: str) -> dict[str, list]:
    """tipo -> [usinas, kW] das usinas em operação no município ("Rio Paranaíba - MG")."""
    soma: dict[str, list] = {}
    procurado = simples(municipio)
    for linha in csv.DictReader(texto, delimiter=";"):
        if procurado not in [simples(m) for m in re.split(r"[,;/]", linha["DscMuninicpios"])]:
            continue
        if simples(linha["DscFaseUsina"]) != ["operacao"]:
            continue
        kw = float((linha["MdaPotenciaFiscalizadaKw"] or "0").replace(".", "").replace(",", ".") or 0)
        s = soma.setdefault(linha["SigTipoGeracao"], [0, 0.0])
        s[0] += 1
        s[1] += kw
    return soma


def base_aneel(local: Path, config: dict, de_novo: bool) -> str:
    mun = config["municipio"]
    arq = baixar(URL_SIGA, CACHE / "aneel_siga.csv", de_novo)
    bruto = arq.read_bytes()
    try:
        texto = bruto.decode("utf-8-sig")
    except UnicodeDecodeError:
        texto = bruto.decode("cp1252")
    soma = usinas_siga(io.StringIO(texto), f"{mun['nome']} - {mun['uf']}")
    if not soma:
        raise SemDados(f"nenhuma usina em operação em {nome_completo(config)} no SIGA")
    linhas = [[FONTES_SIGA.get(t, t), n, round(kw / 1000, 3)] for t, (n, kw) in sorted(soma.items(), key=lambda i: -i[1][1])]
    if len(linhas) > 1:
        linhas.append(["Total", sum(l[1] for l in linhas), round(sum(l[2] for l in linhas), 3)])
    gravar_contexto(local, "aneel", {
        "nome": "Sistema de Informações de Geração da ANEEL (SIGA)", "orgao": "ANEEL",
        "url": "https://dadosabertos.aneel.gov.br/dataset/siga-sistema-de-informacoes-de-geracao-da-aneel",
        "licenca": "Dados abertos da ANEEL (Decreto nº 8.777/2016)", "tema": "infraestrutura", "titulo": "Usinas de geração em operação",
        "nota": "Não inclui a geração distribuída (painéis em telhados e pequenas usinas ligadas à rede de distribuição).",
        "observacao": "Usinas em operação, somadas por fonte; nomes de empreendimentos e de proprietários não entram (baixar_bases.py)."},
        [{"coluna": "fonte", "titulo": "Fonte"}, {"coluna": "usinas", "titulo": "Usinas", "casas": 0},
         {"coluna": "mw", "titulo": "Potência (MW)", "casas": 1}], linhas)
    return f"aneel: {sum(n for n, _ in soma.values())} usinas em operação"


CLASSES_WORLDCOVER = {
    10: ("Árvores (nativas, plantadas ou pomares)", "natural=wood;landuse=forest|orchard"), 20: ("Arbustos", "natural=scrub|heath"),
    30: ("Campo e pastagem", "landuse=meadow;natural=grassland"),
    40: ("Lavoura", "landuse=farmland|greenhouse_horticulture|plant_nursery|vineyard"),
    50: ("Área construída", "landuse=residential|industrial|commercial|farmyard"), 60: ("Solo exposto ou vegetação esparsa", ""),
    70: ("Neve e gelo", ""), 80: ("Água permanente", ""), 90: ("Área úmida herbácea", ""), 95: ("Manguezal", ""), 100: ("Musgos e líquens", "")}


def base_worldcover(local: Path, config: dict, de_novo: bool) -> str:
    def ler_url(url, inicio, tamanho):
        for tentativa in range(3):
            pedido = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Range": f"bytes={inicio}-{inicio + tamanho - 1}"})
            try:
                with urllib.request.urlopen(pedido, timeout=60) as r:
                    if r.status != 206:           # sem suporte a intervalo viria o arquivo inteiro
                        raise ValueError("o servidor do WorldCover não aceitou baixar só um trecho")
                    return r.read()
            except urllib.error.HTTPError as erro:
                if erro.code in (403, 404):
                    return None                   # folha só de mar: não existe
                if tentativa == 2:
                    raise
            except OSError:
                if tentativa == 2:
                    raise
            time.sleep(2)

    areas = worldcover.areas_por_classe(ler_url, config["municipio"]["bbox"], ler_limite(local))
    if not areas:
        raise ValueError("o WorldCover não cobre este município")
    linhas = [[*CLASSES_WORLDCOVER.get(c, (f"Classe {c}", ""))[:1], round(m2 / 10_000, 1), CLASSES_WORLDCOVER.get(c, ("", ""))[1]]
              for c, m2 in sorted(areas.items(), key=lambda i: -i[1])]
    gravar_contexto(local, "worldcover", {
        "nome": "ESA WorldCover 10 m 2021 (v200)", "orgao": "ESA", "url": "https://esa-worldcover.org", "licenca": "CC BY 4.0",
        "tema": "uso-do-solo", "titulo": "Cobertura do solo por satélite (2021) e o que já está desenhado no OpenStreetMap",
        "medida_osm": "ha", "nota": ("A classificação por satélite é automática e tem erros; as classes das duas fontes não são idênticas. "
                                     "Serve para ver a ordem de grandeza do que falta desenhar."),
        "observacao": "© ESA WorldCover project 2021, contém dados Copernicus Sentinel modificados (2021), processados pelo consórcio ESA WorldCover. "
                      "Área por classe dentro do limite do município (baixar_bases.py)."},
        [{"coluna": "classe", "titulo": "Classe"}, {"coluna": "hectares", "titulo": "Satélite (ha)", "casas": 0}, {"coluna": "filtro_osm"}],
        linhas)
    return f"worldcover: {sum(areas.values()) / 10_000:.0f} ha em {len(areas)} classes"


# Bases e os países em que valem (None: qualquer um). A ordem importa: cnefe usa os setores.
BASES = {"cnes": base_cnes, "setores": base_setores, "cnefe": base_cnefe, "faces": base_faces, "suas": base_suas,
         "bc250": base_bc250, "cnuc": base_cnuc, "pam": base_pam, "aneel": base_aneel, "uf": base_uf, "perfil": base_perfil, "worldcover": base_worldcover}
MUNDIAIS = ("uf", "perfil", "worldcover")
PAISES = {nome: (None if nome in MUNDIAIS else ("BR",)) for nome in BASES}


def bases_do_pais(codigo: str) -> list[str]:
    return [nome for nome, onde in PAISES.items() if onde is None or codigo in onde]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", action="append", choices=list(BASES), help="só esta base (pode repetir; padrão: todas as do país)")
    ap.add_argument("--de-novo", action="store_true", help="baixar de novo, mesmo com o arquivo no cache")
    argumento_local(ap)
    args = ap.parse_args()
    local = args.local.resolve()
    config = ler_config(local)
    falhas, do_pais = 0, bases_do_pais(pais(config))
    fora = [b for b in args.base or [] if b not in do_pais]
    if fora:
        sys.exit(f"Base(s) que não existem para {pais(config)}: {', '.join(fora)}. Disponíveis: {', '.join(do_pais)}")
    for nome in args.base or do_pais:
        print(f"{nome}...")
        try:
            print("  " + BASES[nome](local, config, args.de_novo))
        except SemDados as aviso:
            print(f"  nada a gravar: {aviso}")
        except (OSError, ValueError, KeyError, sqlite3.Error, zipfile.BadZipFile) as erro:
            falhas += 1
            print(f"  FALHOU: {erro}", file=sys.stderr)
    print("Bases gravadas em dados/oficiais/. Próximo: validar.py e construir.py." if not falhas
          else f"{falhas} base(s) falharam; as demais foram gravadas.")
    return 1 if falhas else 0


if __name__ == "__main__":
    sys.exit(main())
