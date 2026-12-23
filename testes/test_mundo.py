"""Testes da v0.16.0 (sem rede): municípios de qualquer país, bases por país, WorldCover, quadros de
contexto, perfil, objetos por classe, texto-modelo, dados da equipe e legibilidade dos mapas."""
from __future__ import annotations

import io
import json
import shutil
import struct
import sys
import tempfile
import unittest
import zlib
from dataclasses import replace
from pathlib import Path
from unittest import mock

MOTOR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(MOTOR / "scripts"))

import baixar_bases  # noqa: E402
import construir  # noqa: E402
import conteudo  # noqa: E402
import novo_local  # noqa: E402
import worldcover  # noqa: E402
from comparacao import chaves_do_nome, montar_nomes, quadro, resumo_curto, tabela_faltas  # noqa: E402
from comum import casa_regras, ler_config, ler_temas, ler_toml  # noqa: E402
from identidade import tex_cjk  # noqa: E402
from indicadores import calcular  # noqa: E402
from validar import verificar  # noqa: E402

EXEMPLO = MOTOR / "testes" / "exemplo"
FONTE = {"nome": "Teste", "orgao": "Órgão", "url": "https://exemplo.org", "licenca": "Aberta"}


class ComExemplo(unittest.TestCase):
    """Uma cópia do município de exemplo, para gravar bases nela."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.local = Path(self._tmp.name) / "exemplo"
        shutil.copytree(EXEMPLO, self.local, ignore=shutil.ignore_patterns("_construcao"))
        self.config = ler_config(self.local)

    def tearDown(self):
        self._tmp.cleanup()

    def tema(self, tid):
        return next(t for t in ler_temas(self.local) if t.id == tid)


class Paises(ComExemplo):
    def fora_do_brasil(self):
        arq = self.local / "atlas.toml"
        texto = arq.read_text(encoding="utf-8").replace('uf = "MG"\nibge = "9999999"', 'pais = "PT"\nregiao = "Leiria"')
        arq.write_text(texto, encoding="utf-8")
        self.config = ler_config(self.local)

    def test_bases_do_pais(self):
        self.assertIn("cnes", baixar_bases.bases_do_pais("BR"))
        self.assertEqual(baixar_bases.bases_do_pais("PT"), ["uf", "perfil", "worldcover"])

    def test_base_de_outro_pais_vira_interno(self):
        self.assertEqual(self.tema("saude").referencia, "cnes")
        self.fora_do_brasil()
        self.assertEqual(self.tema("saude").referencia, "interno")

    def test_municipio_fora_do_brasil_e_valido_sem_codigo_ibge(self):
        self.fora_do_brasil()
        self.assertEqual(verificar(self.local).erros, [])

    def test_regiao_usa_o_nivel_seguinte_quando_falta_o_quatro(self):
        def area(nivel, nome, rel, **t):
            return {"type": "area", "id": 3_600_000_000 + rel, "tags": {"admin_level": nivel, "name": nome, **t}}
        portugal = [area("2", "Portugal", 1, **{"ISO3166-1": "PT"}), area("7", "Oeste", 9), area("6", "Leiria", 2)]
        with mock.patch.object(novo_local, "_elementos", return_value=portugal):
            self.assertEqual(novo_local.pais_e_regiao(39.4, -9.2), ("PT", "Leiria", 2))
        brasil = [area("2", "Brasil", 1, **{"ISO3166-1": "BR"}), area("4", "Minas Gerais", 3, **{"ISO3166-2": "BR-MG"}), area("5", "Outra", 4)]
        with mock.patch.object(novo_local, "_elementos", return_value=brasil):
            self.assertEqual(novo_local.pais_e_regiao(-19.2, -46.2), ("BR", "MG", 3))

    def test_simplificar_guarda_os_cantos(self):
        reta = [[0, 0], [0.5, 0.0001], [1, 0], [1, 1], [0, 1], [0, 0]]
        self.assertEqual(baixar_bases.simplificar(reta, 0.01), [[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]])

    def test_pdf_com_nomes_japoneses(self):
        self.assertEqual(tex_cjk("Óbidos, Ağrı"), "")
        tex = tex_cjk("Atlas de 日光市")
        self.assertIn("\\newfontfamily\\atlascjk", tex)
        self.assertEqual(tex.count("{"), tex.count("}"))


def tiff(classes: list[bytes], lado: int, bloco: int) -> bytes:
    """GeoTIFF mínimo, no formato das folhas do WorldCover: uma imagem em blocos comprimidos."""
    dados = [zlib.compress(b) for b in classes]
    n = len(dados)
    ifd, extra = 8, 8 + 2 + 12 * 7 + 4
    inicio, desloc = extra + 8 * n, []
    for d in dados:
        desloc.append(inicio)
        inicio += len(d)
    etiquetas = [(256, 4, 1, lado), (257, 4, 1, lado), (259, 3, 1, 8), (322, 4, 1, bloco), (323, 4, 1, bloco),
                 (324, 4, n, extra), (325, 4, n, extra + 4 * n)]
    return (b"II*\0" + struct.pack("<I", ifd) + struct.pack("<H", 7) + b"".join(struct.pack("<HHII", *e) for e in etiquetas)
            + bytes(4) + struct.pack(f"<{n}I", *desloc) + struct.pack(f"<{n}I", *map(len, dados)) + b"".join(dados))


class CoberturaDoSolo(unittest.TestCase):
    def test_folhas(self):
        self.assertEqual(worldcover.folhas([-19.4, -46.5, -19.0, -46.1]), [(-21, -48)])
        self.assertEqual(worldcover.nome_da_folha(-21, -48), "S21W048")
        self.assertEqual(worldcover.nome_da_folha(36, 138), "N36E138")
        self.assertEqual(len(worldcover.folhas([-1, -1, 1, 1])), 4)

    def test_area_por_classe(self):
        # folha de 3 x 3 graus com 60 x 60 pixels em 4 blocos: oeste árvores (10), leste lavoura (40)
        bruto = tiff([bytes([10]) * 900, bytes([40]) * 900] * 2, 60, 30)
        anel = [[0.5, 0.5], [2.5, 0.5], [2.5, 2.5], [0.5, 2.5], [0.5, 0.5]]
        furo = [[1.6, 1.0], [1.9, 1.0], [1.9, 2.0], [1.6, 2.0], [1.6, 1.0]]
        ler = lambda i, t: bruto[i:i + t]  # noqa: E731
        areas = worldcover.areas_na_folha(ler, (0, 0), [0.5, 0.5, 2.5, 2.5], [anel])
        self.assertAlmostEqual(areas[10] / 1e6, 2 * 1 * 111.195 ** 2, delta=30)
        self.assertAlmostEqual(areas[10], areas[40], delta=1)
        com_furo = worldcover.areas_na_folha(ler, (0, 0), [0.5, 0.5, 2.5, 2.5], [anel, furo])
        self.assertAlmostEqual(com_furo[40] / areas[40], 1 - 0.3 / 2, delta=0.01)
        self.assertEqual(com_furo[10], areas[10])

    def test_formato_estranho(self):
        with self.assertRaises(ValueError):
            worldcover.imagens(lambda i, t: b"MM\0*" + bytes(t))

    def test_folha_so_de_mar(self):
        self.assertEqual(worldcover.areas_por_classe(lambda *a: None, [0.5, 0.5, 1, 1], []), {})


class BasesNovas(ComExemplo):
    def test_usinas(self):
        texto = io.StringIO("SigTipoGeracao;DscFaseUsina;MdaPotenciaFiscalizadaKw;DscMuninicpios\n"
                            "UFV;Operação;1.500,50;Exemplo - MG\nUFV;Operação;1000;Outra - SP, Exemplo - MG\n"
                            "PCH;Construção;900;Exemplo - MG\nUTE;Operação;10;Exemplo - BA\nUTE;Operação;10;Novo Exemplo - MG\n")
        self.assertEqual(baixar_bases.usinas_siga(texto, "Exemplo - MG"), {"UFV": [2, 2500.5]})

    def test_populacao_do_wikidata_e_a_mais_recente(self):
        def decl(valor, ano, rank="normal"):
            return {"rank": rank, "mainsnak": {"datavalue": {"value": {"amount": valor}}},
                    "qualifiers": {"P585": [{"datavalue": {"value": {"time": f"+{ano}-01-01T00:00:00Z"}}}]}}
        resposta = {"entities": {"Q1": {"claims": {"P1082": [decl("+900", 2011), decl("+950", 2021), decl("+1", 2024, "deprecated")]}}}}
        with mock.patch.object(baixar_bases, "abrir", return_value=io.BytesIO(json.dumps(resposta).encode())):
            self.assertEqual(baixar_bases._perfil_wikidata("Q1")[0][2:], [950, "habitantes", "2021"])
        with self.assertRaises(ValueError):
            baixar_bases._perfil_wikidata("")

    def test_sem_dados_nao_e_falha(self):
        def nada(*a):
            raise baixar_bases.SemDados("nada aqui")
        with mock.patch.dict(baixar_bases.BASES, {"aneel": nada}), \
                mock.patch.object(sys, "argv", ["baixar_bases.py", "--base", "aneel", "--local", str(self.local)]):
            self.assertFalse(baixar_bases.main())

    def test_cursos_dagua_por_nome(self):
        self.assertIn("ribeirao curtume", chaves_do_nome("Ribeirão da Cachoeira ou Curtume"))
        rio = {"type": "Feature", "properties": {"osm": "way/1", "tags": {"waterway": "stream", "name": "Ribeirão Curtume"}},
               "geometry": {"type": "LineString", "coordinates": [[-46.0, -19.0], [-46.01, -19.0]]}}
        comp = montar_nomes({"nome": "BC250", "orgao": "IBGE", "assunto": "cursos-dagua"},
                            [{"nome": "Ribeirão da Cachoeira ou Curtume", "km": 2.0}, {"nome": "Córrego Salsa", "km": 1.0}], [rio], [])
        self.assertEqual(comp["resumo"]["ambas"], 1)
        self.assertIn("Cursos d'água com nome na base oficial (IBGE)", quadro(comp))
        self.assertIn("nenhum curso d'água com este nome", tabela_faltas(comp))


class Conteudo(ComExemplo):
    def test_regra_negativa(self):
        self.assertTrue(casa_regras({"highway": "track"}, ["!name"]))
        self.assertFalse(casa_regras({"name": "Rua A"}, ["!name"]))

    def test_perfil(self):
        self.assertIn("km²", conteudo.perfil(self.local, self.config))
        pasta = self.local / "dados" / "oficiais" / "perfil"
        baixar_bases.gravar_csv(pasta / "perfil.csv", ["chave", "indicador", "valor", "unidade", "ano"],
                                [["populacao", "População no Censo", 1000, "habitantes", 2022]])
        baixar_bases.gravar_fonte(pasta, {**FONTE, "data_acesso": __import__("datetime").date(2026, 12, 23),
                                          "arquivo": "perfil.csv", "papel": "perfil"})
        texto = conteudo.perfil(self.local, self.config)
        self.assertIn("| População no Censo (2022) | 1.000 habitantes |", texto)
        self.assertIn("Densidade", texto)
        self.assertEqual(verificar(self.local).erros, [])

    def quadro_de_teste(self, **extra):
        baixar_bases.gravar_contexto(self.local, "quadro", {**FONTE, "tema": "educacao", "titulo": "Quadro", **extra},
                                     [{"coluna": "classe", "titulo": "Classe"}, {"coluna": "hectares", "titulo": "Área (ha)", "casas": 0},
                                      {"coluna": "filtro_osm"}], [["Escolas", 1000, "amenity=school"], ["Neve", 5, ""]])

    def test_quadro_de_contexto(self):
        self.quadro_de_teste()
        texto = conteudo.contexto(self.local, self.tema("educacao"))
        self.assertIn("| Escolas | 1.000 |", texto)
        self.assertNotIn("filtro_osm", texto)
        self.assertEqual(conteudo.contexto(self.local, self.tema("saude")), "", "só na prancha do tema")
        self.assertEqual(verificar(self.local).erros, [])

    def test_quadro_com_area_do_osm(self):
        self.quadro_de_teste(medida_osm="ha")
        texto = conteudo.contexto(self.local, self.tema("educacao"))
        self.assertIn("OpenStreetMap (ha)", texto)
        self.assertIn("| Neve | 5 | — | — |", texto)

    def test_validador_confere_o_quadro(self):
        self.quadro_de_teste()
        arq = self.local / "dados" / "oficiais" / "quadro" / "fonte.toml"
        arq.write_text(arq.read_text(encoding="utf-8").replace('coluna = "hectares"', 'coluna = "area"'), encoding="utf-8")
        self.assertTrue(any("'area'" in e for e in verificar(self.local).erros))

    def test_classes_somam_o_total(self):
        for tid in ("educacao", "sistema-viario"):
            tema = self.tema(tid)
            linhas = [l.split("|") for l in conteudo.classes(self.local, tema).splitlines()[3:] if l]
            self.assertEqual(sum(int(l[2]) for l in linhas), calcular(self.local, tema, self.config)["total"], tid)

    def test_prioridades_e_abertura(self):
        tema = self.tema("educacao")
        res = calcular(self.local, tema, self.config)
        self.assertIn("Conferir com a base oficial", conteudo.prioridades(self.local, tema, res))
        texto = conteudo.abertura(tema, res, self.config)
        self.assertIn(tema.texto, texto)
        self.assertIn("ainda não conferido", texto)
        self.assertIn("conferido pela equipe em 23/12/2026", conteudo.abertura(replace(tema, revisado="2026-12-23"), res, self.config))

    def test_catalogo_tem_texto_para_todos(self):
        for t in ler_toml(MOTOR / "catalogo" / "temas.toml")["tema"]:
            self.assertGreater(len(t.get("texto", "")), 30, t["id"])

    def test_campo_e_eventos(self):
        curados = self.local / "dados" / "curados"
        for nome, linha in (("levantamentos-campo.csv", {"id": "LC-2026-001", "data": "2026-12-01", "tema": "educacao", "item": "Escola | A",
                                                         "situacao": "confirmado", "osm": "way/1"}),
                            ("eventos-culturais.csv", {"nome": "Festa do Café", "tipo": "festa-popular", "mes": "7", "fonte": "Prefeitura"})):
            cab = (curados / nome).read_text(encoding="utf-8-sig").splitlines()[0].split(",")
            self.assertLessEqual(set(linha), set(cab), nome)
            baixar_bases.gravar_csv(curados / nome, cab, [[linha.get(c, "") for c in cab]])
        campo = conteudo.campo(self.local, self.tema("educacao"))
        self.assertIn("| 01/12/2026 |", campo)
        self.assertIn("openstreetmap.org/way/1", campo)
        self.assertEqual(conteudo.campo(self.local, self.tema("saude")), "")
        self.assertIn("| Julho | Festa do Café | Festa popular |", conteudo.eventos(self.local, self.tema("cultura-turismo")))


class SemRepeticao(ComExemplo):
    def objeto(self, geometria, **tags):
        return {"type": "Feature", "properties": {"osm": "way/9", "tags": tags}, "geometry": geometria}

    def test_o_que_esta_em_outra_prancha_sai(self):
        linha = {"type": "LineString", "coordinates": [[-46.25, -19.2], [-46.24, -19.2]]}
        ponto = {"type": "Point", "coordinates": [-46.25, -19.2]}
        dados = {"type": "FeatureCollection", "features": [self.objeto(linha, highway="track"), self.objeto(ponto, place="hamlet", name="Vila")]}
        (self.local / "dados" / "osm" / "area-rural.geojson").write_text(json.dumps(dados), encoding="utf-8")
        self.assertEqual(calcular(self.local, self.tema("area-rural"), self.config)["total"], 1, "a estrada está no Sistema viário")

    def test_consultas_nao_trazem_o_que_o_tema_exclui(self):
        def consulta(tid):
            return (MOTOR / "catalogo" / "consultas" / f"{tid}.overpassql").read_text(encoding="utf-8")
        self.assertNotIn("[highway", consulta("area-rural"))
        self.assertNotIn("waterway", consulta("meio-ambiente"))
        self.assertNotIn("wetland", consulta("hidrografia"))

    def test_vista_de_pavimento(self):
        (vid, _, classes), = self.tema("sistema-viario").vistas
        self.assertEqual(vid, "pavimento")
        tema = replace(self.tema("sistema-viario"), classes=classes)
        self.assertEqual([tema.classe(t)[0] for t in ({"surface": "asphalt"}, {"surface": "dirt"}, {})],
                         ["Pavimentada", "Sem pavimento", "Pavimento não informado"])
        self.assertIsNone(tema.classe({"surface": "terra_batida"}), "valor fora do padrão do OSM fica em Outros")

    def test_validador_confere_a_vista(self):
        from validar import erros_visuais
        self.assertTrue(erros_visuais({"vista": [{"id": "Com Espaço", "titulo": "x", "classe": []}]}))
        self.assertTrue(erros_visuais({"vista": [{"id": "ok", "titulo": "x", "classe": [{"rotulo": "a", "cor": "azul", "filtro": ["b"]}]}]}))


class UnidadesDeConservacao(ComExemplo):
    def baixar(self, **propriedades):
        quadra = [[[[-46.26, -19.21], [-46.24, -19.21], [-46.24, -19.19], [-46.26, -19.19], [-46.26, -19.21]]]]
        uc = {"type": "Feature", "geometry": {"type": "MultiPolygon", "coordinates": quadra},
              "properties": {"nome_uc": "RESERVA PARTICULAR DO PATRIMÔNIO NATURAL MATA FRIA", "situacao": "Ativo", **propriedades}}
        with mock.patch.object(baixar_bases, "abrir", return_value=io.BytesIO(json.dumps({"features": [uc]}).encode())):
            baixar_bases.base_cnuc(self.local, self.config, False)
        osm = {"type": "Feature", "geometry": {"type": "Polygon", "coordinates": quadra[0]},
               "properties": {"osm": "way/9", "tags": {"boundary": "protected_area", "name": "RPPN Mata Fria"}}}
        (self.local / "dados" / "osm" / "meio-ambiente.geojson").write_text(
            json.dumps({"type": "FeatureCollection", "features": [osm]}), encoding="utf-8")
        self.assertEqual([e for e in verificar(self.local).erros if "[oficiais]" in e], [])
        return calcular(self.local, self.tema("meio-ambiente"), self.config)["comparacao"]

    def test_sigla_e_nome_por_extenso_sao_a_mesma(self):
        comp = self.baixar()
        self.assertEqual((comp["resumo"]["ambas"], comp["resumo"]["cobertura"]), (1, 100.0))
        self.assertIn("Unidades de conservação com nome na base oficial (MMA)", quadro(comp))

    def test_nenhuma_no_municipio(self):
        comp = self.baixar(situacao="Inativo")
        self.assertIn("não tem itens neste município", quadro(comp))
        self.assertNotIn("|", quadro(comp))
        self.assertEqual(resumo_curto(comp), "sem itens na base")
        item, = construir.indice_geral([(self.tema("meio-ambiente"), {"comparacao": comp})], self.local / "dados" / "osm")["temas"]
        self.assertNotIn("comparacao", item, "sem itens não há arquivo de comparação para o mapa geral")


class Figuras(ComExemplo):
    def test_grafico_so_com_o_osm(self):
        quadra = {"type": "Polygon", "coordinates": [[[-46.26, -19.21], [-46.24, -19.21], [-46.24, -19.19], [-46.26, -19.19], [-46.26, -19.21]]]}
        dados = {"type": "FeatureCollection", "features": [
            {"type": "Feature", "geometry": quadra, "properties": {"osm": f"way/{k}", "tags": {"landuse": uso}}}
            for k, uso in enumerate(("farmland", "farmland", "meadow", "farmyard"))]}
        (self.local / "dados" / "osm" / "uso-do-solo.geojson").write_text(json.dumps(dados), encoding="utf-8")
        _, series, linhas = conteudo.areas_para_grafico(self.local, self.tema("uso-do-solo"))
        self.assertEqual((series, [l[0] for l in linhas]), (["OpenStreetMap"], ["Lavoura", "Pastagem e campo", "Sede de fazenda"]))
        self.assertIsNone(conteudo.areas_para_grafico(self.local, self.tema("educacao")))

    def test_quadricula(self):
        try:
            import mapas
        except ImportError:                       # sem matplotlib
            self.skipTest("matplotlib não instalado")
        self.assertEqual(mapas.lado_da_quadricula(48), 1)
        self.assertEqual(mapas.lado_da_quadricula(3.5), 0.1)


class MapasLegiveis(unittest.TestCase):
    def test_nomes_nao_se_sobrepoem(self):
        try:
            import mapas
        except ImportError:                       # sem matplotlib
            self.skipTest("matplotlib não instalado")
        fig, ax = mapas.plt.subplots(figsize=(5, 5))
        espaco = mapas.Espaco(ax, (0, 0, 1, 1))
        mapas.plt.close(fig)
        self.assertTrue(espaco.reservar(100, 100, 150, 108))
        self.assertFalse(espaco.reservar(140, 104, 190, 112), "encosta no primeiro")
        self.assertTrue(espaco.reservar(151, 100, 190, 108))
        self.assertFalse(espaco.reservar(340, 100, 400, 108), "sai do mapa")
        self.assertGreater(mapas.largura_do_texto("日光市", 10), mapas.largura_do_texto("abc", 10))


if __name__ == "__main__":
    unittest.main()
