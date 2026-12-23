"""Testes da normalização de nomes e da correspondência OSM × base oficial."""
from __future__ import annotations

import sys
import unittest
from difflib import SequenceMatcher
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from comum import (IndiceDeBordas, area_dentro_m2, area_m2, data_br, dentro, distancia_geometria_m, distancia_m, normalizar_nome, numero,  # noqa: E402
                   porcentagem, recortar_linha)
from indicadores import correspondencias, motivos_lacunas, similaridade  # noqa: E402


def texto(a: str, b: str) -> float:
    """Semelhança só do texto normalizado inteiro (a regra anterior)."""
    return SequenceMatcher(None, normalizar_nome(a), normalizar_nome(b)).ratio()


def feicao(nome: str, lon: float, lat: float) -> dict:
    return {"geometry": {"type": "Point", "coordinates": [lon, lat]}, "properties": {"tags": {"name": nome}}}


class Nomes(unittest.TestCase):
    def test_abreviacoes_e_acentos(self):
        self.assertEqual(normalizar_nome("E.E. Prof. João Gonçalves"), "escola estadual professor joao goncalves")
        self.assertEqual(normalizar_nome("UBS Centro"), "unidade basica de saude centro")
        self.assertEqual(normalizar_nome("Igreja N. Sra. do Rosário"), "igreja nossa senhora do rosario")

    def test_outros_alfabetos(self):
        self.assertEqual(normalizar_nome("東京病院"), "東京病院")
        self.assertEqual(normalizar_nome("Київська лікарня №5"), normalizar_nome("київська лікарня no5"))
        self.assertLess(similaridade("東京病院", "京都学校"), 0.6)
        self.assertLess(similaridade("مستشفى", "مدرسة"), 0.6)
        self.assertEqual(similaridade("東京病院", "東京病院"), 1.0)
        self.assertEqual(similaridade("---", "***"), 0.0, "sem letras não há o que comparar")


class Correspondencia(unittest.TestCase):
    LON, LAT = -46.2411, -19.1965
    D100 = 100 / 111320          # ~100 m em latitude

    def test_mesmo_item_perto_e_nome_parecido(self):
        o = [{"nome": "EE Major Silvestre", "lon": self.LON, "lat": self.LAT}]
        f = [feicao("Escola Estadual Major Silvestre", self.LON, self.LAT + self.D100)]
        self.assertEqual(len(correspondencias(o, f, 150, 0.6)), 1)

    def test_longe_demais(self):
        o = [{"nome": "EE Major Silvestre", "lon": self.LON, "lat": self.LAT}]
        f = [feicao("Escola Estadual Major Silvestre", self.LON, self.LAT + 2 * self.D100)]
        self.assertEqual(correspondencias(o, f, 150, 0.6), [])

    def test_nome_diferente(self):
        o = [{"nome": "EE Major Silvestre", "lon": self.LON, "lat": self.LAT}]
        f = [feicao("Creche Municipal Maria Mãe de Deus", self.LON, self.LAT)]
        self.assertEqual(correspondencias(o, f, 150, 0.6), [])

    def test_um_para_um(self):
        o = [{"nome": "EE Major Silvestre", "lon": self.LON, "lat": self.LAT},
             {"nome": "E.E. Major Silvestre", "lon": self.LON, "lat": self.LAT}]
        f = [feicao("Escola Estadual Major Silvestre", self.LON, self.LAT)]
        self.assertEqual(len(correspondencias(o, f, 150, 0.6)), 1)

    def test_nome_curto_contido_no_oficial(self):
        o = [{"nome": "INSTITUTO EDUCACIONAL EQUIPE SG - ALEGRIA DE SABER", "lon": self.LON, "lat": self.LAT},
             {"nome": "COLEGIO DIMENSAO ENSINO FUNDAMENTAL E MEDIO", "lon": self.LON + 0.01, "lat": self.LAT}]
        f = [feicao("Alegria de Saber", self.LON, self.LAT + self.D100 / 4),
             feicao("Colégio Dimensão", self.LON + 0.01, self.LAT)]
        self.assertEqual([(i, j) for i, j, _, _ in correspondencias(o, f, 150, 0.6)], [(0, 0), (1, 1)])

    def test_palavras_sem_bonus(self):
        """Só tipo, palavra curta ou meia coincidência: fica a semelhança do texto inteiro."""
        for a, b in [("Escola Municipal", "Escola Municipal Santa Rita"),        # só palavras genéricas
                     ("EM Sol", "Escola Sol Nascente"),                         # uma palavra de 3 letras
                     ("EM Santa Rita", "EM Santa Luzia Maria")]:                # metade das palavras
            with self.subTest(a=a, b=b):
                self.assertEqual(similaridade(a, b), texto(a, b))

    def test_nome_do_municipio_nao_distingue(self):
        a, b = "COLEGIO GAMA DE SAO GOTARDO", "Centro de Ensino Superior de São Gotardo"
        self.assertGreater(similaridade(a, b), texto(a, b))                     # "sao gotardo" em comum
        self.assertEqual(similaridade(a, b, frozenset({"sao", "gotardo"})), texto(a, b))
        o = [{"nome": a, "lon": self.LON, "lat": self.LAT}]
        f = [feicao(b, self.LON, self.LAT)]
        self.assertEqual(correspondencias(o, f, 150, 0.62, "São Gotardo"), [])
        self.assertEqual(len(correspondencias(o, f, 150, 0.62)), 1)

    def test_nome_igual_tem_preferencia_sobre_contido(self):
        o = [{"nome": "EM Alegria de Saber", "lon": self.LON, "lat": self.LAT}]
        f = [feicao("Alegria", self.LON, self.LAT), feicao("Escola Municipal Alegria de Saber", self.LON, self.LAT + self.D100)]
        self.assertEqual([j for _, j, _, _ in correspondencias(o, f, 150, 0.6)], [1])

    def test_nome_contido_mas_longe_nao_corresponde(self):
        o = [{"nome": "COLEGIO DIMENSAO ENSINO FUNDAMENTAL E MEDIO", "lon": self.LON, "lat": self.LAT}]
        f = [feicao("Colégio Dimensão", self.LON, self.LAT + 2 * self.D100)]
        self.assertEqual(correspondencias(o, f, 150, 0.6), [])

    def test_item_sem_coordenada_nao_corresponde(self):
        o = [{"nome": "EE Major Silvestre", "lon": None, "lat": None}]
        f = [feicao("Escola Estadual Major Silvestre", self.LON, self.LAT)]
        self.assertEqual(correspondencias(o, f, 150, 0.6), [])


class MotivosLacunas(unittest.TestCase):
    """Motivo provável de cada item oficial sem correspondente (casos reais de Rio Paranaíba e São Gotardo)."""
    LON, LAT = -46.2411, -19.1965
    D100 = 100 / 111320
    LIMITE = [[(-46.30, -19.25), (-46.20, -19.25), (-46.20, -19.15), (-46.30, -19.15), (-46.30, -19.25)]]

    def motivo(self, oficial: dict, feicoes: list[dict], outros: list[dict] = ()) -> str:
        oficiais = [*outros, oficial]
        pares = correspondencias(oficiais, feicoes, 150, 0.6, "São Gotardo")
        m = motivos_lacunas(oficiais, feicoes, pares, 150, 0.6, "São Gotardo", self.LIMITE)
        self.assertEqual(set(m), {len(oficiais) - 1}, "só o item sem correspondente recebe motivo")
        return m[len(oficiais) - 1]

    def oficial(self, nome: str, dlat: float = 0.0, lon: float | None = None) -> dict:
        return {"nome": nome, "lon": self.LON if lon is None else lon, "lat": self.LAT + dlat}

    def test_sem_coordenada(self):
        o = {"nome": "EM Professor José Luiz de Araújo", "lon": None, "lat": None}
        self.assertEqual(self.motivo(o, []), "sem coordenada na base oficial")
        m = self.motivo(o, [feicao("Escola Estadual Professor José Luiz de Araújo", self.LON, self.LAT)])
        self.assertIn("no OSM há \"Escola Estadual Professor José Luiz de Araújo\"", m)

    def test_fora_do_municipio(self):
        self.assertEqual(self.motivo(self.oficial("Creche Municipal", lon=-46.10), []),
                         "coordenada oficial fora do município")

    def test_mesmo_nome_longe(self):
        f = [feicao("Centro Educacional Paulo Freire", self.LON, self.LAT + 8.26 * self.D100),
             feicao("Centro Vocacional Tecnológico", self.LON, self.LAT + 5.18 * self.D100)]
        m = self.motivo(self.oficial("CENTRO EDUCACIONAL PAULO FREIRE"), f)
        self.assertRegex(m, r"^nome semelhante no OSM a 8\d\d m \(\"Centro Educacional Paulo Freire\"; limite 150 m\)")

    def test_so_palavras_genericas_nao_sao_pista_de_longe(self):
        """O texto inteiro inflado pelas genéricas não aponta outra escola longe."""
        f = [feicao("Centro Vocacional Tecnológico", self.LON, self.LAT + 5 * self.D100),
             feicao("Colégio Dimensão", self.LON, self.LAT + 13 * self.D100)]
        for nome in ("CENTRO EDUCACIONAL PAULO FREIRE", "COLEGIO GAMA DE SAO GOTARDO"):
            with self.subTest(nome=nome):
                self.assertTrue(self.motivo(self.oficial(nome), f).endswith("não mapeado"))

    def test_objeto_perto_ja_pareado(self):
        outro = self.oficial("EE Major Silvestre")
        m = self.motivo(self.oficial("E.E. Major Silvestre", 0.1 * self.D100),
                        [feicao("Escola Estadual Major Silvestre", self.LON, self.LAT)], [outro])
        self.assertIn("já corresponde a outro item da base (EE Major Silvestre)", m)

    def test_pareado_com_nome_diferente_nao_e_candidato(self):
        outro = self.oficial("INSTITUTO EDUCACIONAL EQUIPE SG - ALEGRIA DE SABER")
        m = self.motivo(self.oficial("CESEC MARIA COELI FRANCO", 1.27 * self.D100),
                        [feicao("Alegria de Saber", self.LON, self.LAT)], [outro])
        self.assertTrue(m.endswith("não mapeado"), m)

    def test_objeto_perto_sem_nome(self):
        f = [{"geometry": {"type": "Point", "coordinates": [self.LON, self.LAT + 0.09 * self.D100]},
              "properties": {"tags": {"amenity": "school"}}}]
        self.assertEqual(self.motivo(self.oficial("EM Pres Tancredo Neves"), f),
                         "objeto sem nome no OSM a 9 m: provavelmente este, falta o nome")

    def test_objeto_perto_com_nome_diferente(self):
        f = [feicao("Centro Municipal de Educação Infantil Joana Darc", self.LON, self.LAT + 0.23 * self.D100)]
        m = self.motivo(self.oficial("CRECHE MUNICIPAL MARIA MAE DE DEUS"), f)
        self.assertTrue(m.startswith("\"Centro Municipal de Educação Infantil Joana Darc\" no OSM a 23 m, "
                                     "com nome diferente (semelhança 0,"), m)

    def test_nada_por_perto(self):
        self.assertEqual(self.motivo(self.oficial("EM Sonho Meu"), [feicao("EM Outra", self.LON, self.LAT + 3 * self.D100)]),
                         "nada deste tema no OSM até 150 m: não mapeado")

    def test_sem_limite_nao_acusa_fora(self):
        oficiais = [self.oficial("Creche Municipal", lon=-46.10)]
        self.assertTrue(motivos_lacunas(oficiais, [], [], 150, 0.6)[0].endswith("não mapeado"))


class Geometria(unittest.TestCase):
    def test_distancia(self):
        self.assertAlmostEqual(distancia_m(-46.0, -19.0, -46.0, -19.01), 1112, delta=3)

    def test_ponto_no_poligono(self):
        quadrado = [[(0, 0), (1, 0), (1, 1), (0, 1), (0, 0)]]
        self.assertTrue(dentro(0.5, 0.5, quadrado))
        self.assertFalse(dentro(1.5, 0.5, quadrado))


if __name__ == "__main__":
    unittest.main()


QUADRADO = [[[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0], [0.0, 0.0]]]


class Recorte(unittest.TestCase):
    """Vias e rios são cortados no limite do município."""

    def setUp(self):
        self.indice = IndiceDeBordas(QUADRADO)

    def test_linha_toda_dentro_fica_inteira(self):
        linha = [[0.2, 0.2], [0.5, 0.5], [0.8, 0.2]]
        self.assertEqual(recortar_linha(linha, self.indice), [linha])

    def test_linha_toda_fora_some(self):
        self.assertEqual(recortar_linha([[1.5, 0.2], [2.0, 0.5]], self.indice), [])

    def test_linha_que_sai_e_cortada_no_limite(self):
        self.assertEqual(recortar_linha([[0.5, 0.5], [1.5, 0.5]], self.indice), [[[0.5, 0.5], [1.0, 0.5]]])

    def test_linha_que_atravessa_sem_vertice_dentro(self):
        self.assertEqual(recortar_linha([[-1.0, 0.5], [2.0, 0.5]], self.indice), [[[0.0, 0.5], [1.0, 0.5]]])

    def test_linha_que_sai_e_volta_vira_dois_trechos(self):
        linha = [[0.5, 0.5], [1.5, 0.5], [1.5, 0.8], [0.5, 0.8]]
        self.assertEqual(recortar_linha(linha, self.indice),
                         [[[0.5, 0.5], [1.0, 0.5]], [[1.0, 0.8], [0.5, 0.8]]])


class AreaDentro(unittest.TestCase):
    LIMITE = [[(0.0, 0.0), (0.1, 0.0), (0.1, 0.1), (0.0, 0.1), (0.0, 0.0)]]

    @staticmethod
    def quadro(x0, y0, x1, y1):
        return [[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]

    def fracao(self, *aneis):
        g = {"type": "Polygon", "coordinates": list(aneis)}
        return area_dentro_m2(g, IndiceDeBordas(self.LIMITE)) / area_m2(g)

    def test_dentro_fora_e_cortado(self):
        self.assertEqual(self.fracao(self.quadro(0.04, 0.04, 0.05, 0.05)), 1)
        self.assertEqual(self.fracao(self.quadro(0.3, 0.3, 0.4, 0.4)), 0)
        self.assertAlmostEqual(self.fracao(self.quadro(0.08, 0.04, 0.12, 0.05)), 0.5, places=3)
        self.assertAlmostEqual(self.fracao(self.quadro(0.04, 0.08, 0.05, 0.12)), 0.5, places=2)

    def test_borda_na_propria_divisa(self):
        self.assertAlmostEqual(self.fracao(self.quadro(0.0, 0.0, 0.05, 0.05)), 1, places=6)
        self.assertAlmostEqual(self.fracao(self.quadro(0.1, 0.0, 0.15, 0.05)), 0, places=6)

    def test_maior_que_o_municipio_e_com_furo(self):
        self.assertAlmostEqual(self.fracao(self.quadro(-0.1, -0.1, 0.2, 0.2)), 1 / 9, places=2)
        # metade fora; o furo está na metade de dentro
        self.assertAlmostEqual(self.fracao(self.quadro(0.06, 0.02, 0.14, 0.06), self.quadro(0.07, 0.03, 0.09, 0.05)),
                               (0.04 * 0.04 - 0.02 * 0.02) / (0.08 * 0.04 - 0.02 * 0.02), places=3)


class DistanciaAoObjeto(unittest.TestCase):
    """A distância da correspondência é até o objeto, não até o centro dele."""

    def test_ponto_dentro_do_poligono_tem_distancia_zero(self):
        lote = {"type": "Polygon", "coordinates": [[[-46.0, -19.0], [-45.99, -19.0], [-45.99, -18.99],
                                                    [-46.0, -18.99], [-46.0, -19.0]]]}
        self.assertEqual(distancia_geometria_m(-45.9999, -18.9999, lote), 0.0, "canto do lote: longe do centro")
        fora = distancia_geometria_m(-46.001, -18.995, lote)
        self.assertAlmostEqual(fora, distancia_m(-46.001, -18.995, -46.0, -18.995), delta=1)

    def test_ponto_e_linha(self):
        self.assertAlmostEqual(distancia_geometria_m(-46.0, -19.0, {"type": "Point", "coordinates": [-46.0, -19.001]}),
                               111.2, delta=0.5)
        via = {"type": "LineString", "coordinates": [[-46.01, -19.0], [-45.99, -19.0]]}
        self.assertAlmostEqual(distancia_geometria_m(-46.0, -19.001, via), 111.2, delta=0.5)


class Formatos(unittest.TestCase):
    def test_numeros_e_datas_em_portugues(self):
        self.assertEqual(numero(3213.64), "3.213,6")
        self.assertEqual(numero(0.44, 2), "0,44")
        self.assertEqual(porcentagem(88.9), "88,9%")
        self.assertEqual(porcentagem(100.0), "100%")
        self.assertEqual(porcentagem(None), "—")
        self.assertEqual(data_br("2026-10-21T20:01:36Z"), "21/10/2026")
        self.assertEqual(data_br(""), "")
