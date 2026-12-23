"""Testes de baixar_firms_2026.py e estender_2026.py, sem rede e sem tocar nos dados do repositorio.

Uso: python3 -B Scripts/testes/test_serie_2026.py
"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from datetime import date, timedelta
from unittest import mock

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SCRIPTS)
import baixar_firms_2026 as baixar  # noqa: E402
import conferir_atualizacao as conferir  # noqa: E402
import estender_2026 as estender  # noqa: E402

CAB = "latitude,longitude,acq_date,acq_time,confidence"


class Estender(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.d26, self.site, self.pub = (os.path.join(self.tmp, n) for n in ("firms", "site", "pub"))
        os.makedirs(self.d26)
        os.makedirs(self.pub)
        shutil.copytree(os.path.join(os.path.dirname(SCRIPTS), "Dados", "site"), self.site)
        for nome, valor in (("DIR_2026", self.d26), ("DIR_SITE", self.site), ("DIR_PUB", self.pub)):
            p = mock.patch.object(estender, nome, valor)
            p.start()
            self.addCleanup(p.stop)

    def disp(self, **faixas):
        with open(os.path.join(self.d26, "disponibilidade.json"), "w") as f:
            json.dump({"VIIRS_" + k: v for k, v in faixas.items()}, f)

    def focos(self, produto, ini, fim, por_dia, lat=-12.0, tipo=None):
        d, linhas = date.fromisoformat(ini), [CAB + (",type" if tipo is not None else "")]
        while d <= date.fromisoformat(fim):
            linhas += ["%.5f,-42.0,%s,%d,n%s" % (lat, d, k, "" if tipo is None else ",%d" % tipo) for k in range(por_dia)]
            d += timedelta(days=1)
        with open(os.path.join(self.d26, "VIIRS_%s_%s.csv" % (produto, ini)), "w") as f:
            f.write("\n".join(linhas) + "\n")

    def rodar(self):
        with mock.patch("builtins.print"):
            estender.main()
        cal = json.load(open(os.path.join(self.pub, "calendario_bahia.json")))
        return cal, {m["mes"]: m for m in cal["meses"]}

    def test_sem_disponibilidade_nao_grava(self):
        with self.assertRaises(SystemExit):
            estender.main()
        self.assertEqual(os.listdir(self.pub), [])

    def test_mes_pela_metade_ou_com_buraco_fica_fora(self):
        casos = [("2026-11-15", "2026-08-01", "2026-10"), ("2026-11-30", "2026-08-01", "2026-10"),
                 ("2026-12-01", "2026-08-01", "2026-11"), ("2026-12-01", "2026-08-04", "2026-07")]
        for fim_nrt, ini_nrt, esperado in casos:
            meses, _ = estender.meses_completos({"VIIRS_NOAA20_SP": ["2026-01-01", "2026-07-31"],
                                                 "VIIRS_NOAA20_NRT": [ini_nrt, fim_nrt]})
            self.assertEqual(meses[-1], esperado)

    def test_dia_do_padrao_ignora_quase_tempo_real(self):
        # mesma deteccao com coordenada um pouco diferente: contaria em dobro
        self.disp(SNPP_SP=["2026-01-01", "2026-01-31"], NOAA20_SP=["2026-01-01", "2026-01-31"],
                  SNPP_NRT=["2026-01-01", "2026-02-02"], NOAA20_NRT=["2026-01-01", "2026-02-02"])
        for sat in ("SNPP", "NOAA20"):
            self.focos(sat + "_SP", "2026-01-01", "2026-01-31", 10, tipo=0)
            self.focos(sat + "_NRT", "2026-01-01", "2026-02-02", 10, lat=-12.0002)
        _, meses = self.rodar()
        self.assertEqual((meses["2026-01"]["focos"], meses["2026-01"]["qualidade"]), (310, "completo"))
        self.assertNotIn("2026-02", meses)

    def test_fim_do_snpp_e_virada_para_2027(self):
        self.disp(SNPP_SP=["2026-01-01", "2026-11-02"], NOAA20_SP=["2026-01-01", "2026-11-30"],
                  NOAA20_NRT=["2026-12-01", "2027-02-01"])
        self.focos("SNPP_SP", "2026-01-01", "2026-11-02", 10, tipo=0)
        self.focos("NOAA20_SP", "2026-01-01", "2026-11-30", 10, tipo=0)
        self.focos("NOAA20_NRT", "2026-12-01", "2027-02-01", 10)
        cal, meses = self.rodar()
        razao = cal["metodo"]["razao_snpp_noaa20_por_mes"]["11"]
        self.assertEqual(meses["2026-10"]["origem"], "VIIRS")
        self.assertEqual((meses["2026-11"]["focos"], meses["2026-11"]["qualidade"]), (round(300 * razao), "corrigido"))
        self.assertEqual((meses["2027-01"]["ano"], meses["2027-01"]["qualidade"]), (2027, "provisorio"))
        self.assertIsNone(meses["2027-01"]["viirs_real"])
        self.assertEqual([(t["ano"], t["meses"]) for t in cal["totais_por_ano"][-2:]], [(2026, 12), (2027, 1)])
        self.assertIn("janeiro de 2027", cal["periodo"]["observacao"])
        cel = json.load(open(os.path.join(self.pub, "celulas_bahia.json")))
        self.assertTrue(all(len(c["f"]) == len(cel["meses"]) == len(cal["meses"]) for c in cel["celulas"]))
        antes = open(os.path.join(self.pub, "calendario_bahia.json")).read()
        self.rodar()
        self.assertEqual(open(os.path.join(self.pub, "calendario_bahia.json")).read(), antes)


class Baixar(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.saida = os.path.join(self.tmp, "firms_2026")
        os.makedirs(self.saida)
        with open(os.path.join(self.saida, "VIIRS_NOAA20_NRT_2026-01-01.csv"), "w") as f:
            f.write("velho")

    def rodar(self, falha=False):
        def pedir(url):
            if "data_availability" in url:
                return "data_id,min_date,max_date\nVIIRS_NOAA20_NRT,2026-01-01,2026-01-07\n"
            return "erro" if falha else "latitude\n"
        with mock.patch.object(baixar, "SAIDA", self.saida), mock.patch.object(baixar, "pedir", pedir), \
                mock.patch.object(baixar.time, "sleep"), mock.patch("builtins.print"), \
                mock.patch.dict(os.environ, FIRMS_MAP_KEY="x" * 32):
            baixar.main()

    def test_refaz_tudo_e_aceita_produto_ausente(self):
        self.rodar()
        self.assertEqual(sorted(os.listdir(self.saida)), ["VIIRS_NOAA20_NRT_2026-01-01.csv",
                                                          "VIIRS_NOAA20_NRT_2026-01-06.csv", "disponibilidade.json"])
        self.assertEqual(open(os.path.join(self.saida, "VIIRS_NOAA20_NRT_2026-01-01.csv")).read(), "latitude\n")

    def test_falha_no_meio_mantem_a_pasta_antiga(self):
        with self.assertRaises(RuntimeError):
            self.rodar(falha=True)
        self.assertEqual(open(os.path.join(self.saida, "VIIRS_NOAA20_NRT_2026-01-01.csv")).read(), "velho")


class Conferir(unittest.TestCase):
    def test_recusa_mudanca_suspeita(self):
        def serie(**m):
            return {"meses": [{"mes": k[1:].replace("_", "-"), "focos": v} for k, v in m.items()]}
        velho = serie(m2025_12=100, m2026_10=1000)
        self.assertEqual(conferir.problemas(velho, serie(m2025_12=100, m2026_10=1040, m2026_11=50)), [])
        for ruim in (serie(m2025_12=100), serie(m2025_12=101, m2026_10=1000), serie(m2025_12=100, m2026_10=2000),
                     serie(m2025_12=100, m2026_10=1000, m2026_11=0)):
            self.assertEqual(len(conferir.problemas(velho, ruim)), 1)


if __name__ == "__main__":
    unittest.main()
