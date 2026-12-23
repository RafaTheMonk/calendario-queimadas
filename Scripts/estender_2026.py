#!/usr/bin/env python3
"""Acrescenta os meses completos de 2026 em diante a serie do site (rodar depois de gerar_json_site.py).

De 2012 em diante a serie e o VIIRS medido, sem conversao, entao 2026 em diante so precisa da contagem:
- S-NPP com os mesmos filtros (retangulo estrito, sem confianca baixa, so vegetacao quando o arquivo
  traz o tipo do foco);
- mes com 3 dias ou mais sem S-NPP (dia em que o NOAA-20 viu fogo e o S-NPP nao viu nada) usa o
  NOAA-20 vezes a razao S-NPP/NOAA-20 do mes, como de 2012 a 2025;
- o S-NPP parou em 02/11/2026: de novembro de 2026 em diante e sempre o NOAA-20 vezes a razao;
- cada dia vem de um produto so: processamento padrao (SP) ate onde ele vai, quase tempo real (NRT) depois;
- so meses completos: o mes entra quando o NOAA-20 cobre todos os dias dele e ja tem dado do mes
  seguinte, pelas datas de disponibilidade.json. A serie para no primeiro mes incompleto;
- meses vindos do quase tempo real (NRT) ficam marcados como provisorios: nao tem o tipo do foco e
  mudam quando sair o processamento padrao.
O normal de cada mes continua com os anos de 2012 a 2025.

Entrada: Dados/firms_2026/*.csv e disponibilidade.json (Scripts/baixar_firms_2026.py), Dados/site/calendario_bahia.json,
         Dados/site/celulas_bahia.json e Dados/site/calendario_bahia.csv
Saida: os mesmos tres arquivos, regravados com os meses novos, e copia em site/data/

Uso: python3 -I Scripts/estender_2026.py
"""
import calendar
import csv
import glob
import json
import os
import shutil
import sys
from collections import Counter, defaultdict

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIR_2026 = os.path.join(RAIZ, "Dados", "firms_2026")
DIR_SITE = os.path.join(RAIZ, "Dados", "site")
DIR_PUB = os.path.join(RAIZ, "site", "data")
LON_MIN, LON_MAX, LAT_MIN, LAT_MAX = -46.62, -37.34, -18.35, -8.53
LON0, DLON, NLON = -46.875, 0.625, 16
LAT0, DLAT, NLAT = -18.5, 0.5, 21
LIMITE_DIAS_SEM_DADO = 3
MIN_FOCOS_DIA_N20 = 5
PRIMEIRO_ANO = 2026
FIM_SNPP = "2026-11-02"
MESES_PT = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro",
            "novembro", "dezembro"]


def celula(lat, lon):
    i = min(max(int(round((lat - LAT0) / DLAT)), 0), NLAT - 1)
    j = min(max(int(round((lon - LON0) / DLON)), 0), NLON - 1)
    return "L%02dC%02d" % (i, j)


def ler_disponibilidade():
    arq = os.path.join(DIR_2026, "disponibilidade.json")
    if not os.path.exists(arq):
        sys.exit("falta %s: rode Scripts/baixar_firms_2026.py antes" % os.path.relpath(arq, RAIZ))
    return json.load(open(arq, encoding="utf-8"))


def dias_do_mes(mes):
    ano, k = int(mes[:4]), int(mes[5:7])
    return ["%s-%02d" % (mes, d) for d in range(1, calendar.monthrange(ano, k)[1] + 1)]


def meses_completos(disp):
    """Meses seguidos, desde janeiro de 2026, em que o NOAA-20 cobre todos os dias. O ultimo dia que a API
    informa ainda pode estar chegando, entao o mes so fecha quando ha dado do mes seguinte."""
    faixas = [disp[p] for p in ("VIIRS_NOAA20_SP", "VIIRS_NOAA20_NRT") if p in disp]
    ultimo = max((fim for _, fim in faixas), default="")
    meses, ano, k = [], PRIMEIRO_ANO, 1
    while True:
        mes = "%d-%02d" % (ano, k)
        dias = dias_do_mes(mes)
        if ultimo <= dias[-1] or not all(any(i <= d <= f for i, f in faixas) for d in dias):
            return meses, mes
        meses.append(mes)
        ano, k = (ano + 1, 1) if k == 12 else (ano, k + 1)


def ler(prefixo, disp):
    """{(mes): n}, {(mes, celula): n}, {dia: n}, {mes: veio do NRT} de um satelite."""
    por_mes, por_cel, por_dia, nrt = Counter(), Counter(), Counter(), defaultdict(bool)
    fim_sp = disp.get(prefixo + "_SP", ["", ""])[1]
    vistos = set()
    for arq in sorted(glob.glob(os.path.join(DIR_2026, prefixo + "_*.csv"))):
        eh_nrt = "_NRT_" in os.path.basename(arq)
        with open(arq, newline="", encoding="utf-8", errors="replace") as f:
            for r in csv.DictReader(f):
                try:
                    lat, lon = float(r["latitude"]), float(r["longitude"])
                except (KeyError, ValueError):
                    continue
                if not (LON_MIN < lon < LON_MAX and LAT_MIN < lat < LAT_MAX):
                    continue
                if (r.get("confidence") or "").strip().lower() in ("l", "low"):
                    continue
                if "type" in r and (r["type"] or "").strip() not in ("", "0"):
                    continue
                if eh_nrt and r["acq_date"] <= fim_sp:
                    continue  # dia ja coberto pelo processamento padrao
                chave = (r["latitude"], r["longitude"], r["acq_date"], r["acq_time"])
                if chave in vistos:
                    continue
                vistos.add(chave)
                mes = r["acq_date"][:7]
                por_mes[mes] += 1
                por_cel[(mes, celula(lat, lon))] += 1
                por_dia[r["acq_date"]] += 1
                nrt[mes] |= eh_nrt
    return por_mes, por_cel, por_dia, nrt


def quantis_classe(v, normal, mes_num):
    c = "%02d" % mes_num
    med, p25, p75 = normal["mediana"][c], normal["p25"][c], normal["p75"][c]
    anom = round(1000 * (v - med) / med) / 10
    classe = "acima do normal" if v > p75 else ("abaixo do normal" if v < p25 else "normal")
    return anom, classe


def main():
    cal = json.load(open(os.path.join(DIR_SITE, "calendario_bahia.json"), encoding="utf-8"))
    cel = json.load(open(os.path.join(DIR_SITE, "celulas_bahia.json"), encoding="utf-8"))
    razao = cal["metodo"]["razao_snpp_noaa20_por_mes"]

    disp = ler_disponibilidade()
    meses, incompleto = meses_completos(disp)
    if not meses:
        sys.exit("nenhum mes completo em disponibilidade.json: nada foi gravado")
    print("%s ainda nao fecha pela cobertura do NOAA-20: fica fora" % incompleto)

    # base sempre ate 2025-12 (deixa o script idempotente)
    n_base = sum(1 for m in cal["meses"] if m["mes"] < "2026-01")
    cal["meses"] = cal["meses"][:n_base]
    cel["meses"] = cel["meses"][:n_base]
    for c in cel["celulas"]:
        c["f"] = c["f"][:n_base]

    snpp, snpp_cel, snpp_dia, snpp_nrt = ler("VIIRS_SNPP", disp)
    n20, n20_cel, n20_dia, n20_nrt = ler("VIIRS_NOAA20", disp)
    normal = cal["normal_por_mes"]

    novos = []
    for m in meses:
        k = int(m[5:7])
        dias = dias_do_mes(m)
        sem_snpp = sum(1 for d in dias if d > FIM_SNPP or (snpp_dia[d] == 0 and n20_dia[d] >= MIN_FOCOS_DIA_N20))
        usa_n20 = sem_snpp >= LIMITE_DIAS_SEM_DADO
        sem_n20 = [d for d in dias if n20_dia[d] == 0]
        if usa_n20 and sem_n20:
            print("aviso: %s usa o NOAA-20 e ele nao tem foco em %s: conferir se foi falha" % (m, ", ".join(sem_n20)))
        focos = round(n20[m] * razao[m[5:7]]) if usa_n20 else snpp[m]
        provisorio = n20_nrt[m] if usa_n20 else snpp_nrt[m]
        anom, classe = quantis_classe(focos, normal, k)
        novos.append({
            "mes": m, "ano": int(m[:4]), "mes_num": k, "focos": focos,
            "origem": "VIIRS NOAA-20 ajustado" if usa_n20 else "VIIRS",
            "qualidade": "provisorio" if provisorio else ("corrigido" if usa_n20 else "completo"),
            "modis_bruto": None, "viirs_real": snpp[m] if dias[0] <= FIM_SNPP else None, "modis_convertido": None,  # S-NPP medido, como de 2012 a 2025
            "dias_sem_dado_aqua": None, "dias_degradados_aqua": None, "dias_sem_dado_viirs": sem_snpp,
            "anomalia_pct": anom, "classe": classe, "faixa_inferior": None, "faixa_superior": None,
        })
        print("%s  S-NPP %6d  NOAA-20 %6d  razao %.3f  dias sem S-NPP %2d  -> %6d %s%s" % (
            m, snpp[m], n20[m], snpp[m] / n20[m] if n20[m] else 0, sem_snpp, focos,
            "NOAA-20 ajustado" if usa_n20 else "S-NPP", " (provisorio)" if provisorio else ""))

    cal["meses"] += novos
    todos = defaultdict(list)
    for s in cal["meses"]:
        todos[s["mes_num"]].append(s["focos"])
    for s in cal["meses"]:
        s["posicao_no_mes"] = 1 + sum(1 for x in todos[s["mes_num"]] if x > s["focos"])

    cal["totais_por_ano"] = [t for t in cal["totais_por_ano"] if t["ano"] < PRIMEIRO_ANO]
    for ano in sorted({s["ano"] for s in novos}):
        do_ano = [s for s in novos if s["ano"] == ano]
        pico = max(do_ano, key=lambda s: s["focos"])
        cal["totais_por_ano"].append({"ano": ano, "focos": sum(s["focos"] for s in do_ano), "meses": len(do_ano),
                                      "mes_pico": pico["mes"], "faixa_inferior": None, "faixa_superior": None})
    cal["top10_meses"] = [{"mes": s["mes"], "focos": s["focos"], "origem": s["origem"]}
                          for s in sorted(cal["meses"], key=lambda s: -s["focos"])[:10]]
    fim = cal["meses"][-1]["mes"]
    cal["periodo"]["fim"] = fim
    nome_fim = MESES_PT[int(fim[5:7]) - 1]
    if fim[:4] == "2026":
        trecho = "2026 vai de janeiro a %s" % nome_fim
    else:
        trecho = "De 2026 em diante a série vai até %s de %s" % (nome_fim, fim[:4])
    cal["periodo"]["observacao"] = ("%s, pela API do FIRMS (VIIRS). Meses do quase tempo real ficam como "
                                    "provisórios. O mês corrente aparece só no painel dos últimos dias." % trecho)
    cal["metodo"]["limitacoes"] = [x for x in cal["metodo"]["limitacoes"] if "fecha em dezembro de 2025" not in x and not x.startswith(("2026 vai", "De 2026 em diante"))]
    cal["metodo"]["limitacoes"].append(
        "%s. Os meses que vêm do quase tempo real do FIRMS são provisórios: não trazem o tipo do foco "
        "(podem incluir fontes industriais, cerca de 1%% no ano e de 2%% a 4%% de dezembro a junho) e mudam quando sair o processamento padrão." % trecho)

    # celulas: mesma regra mes a mes
    cel["meses"] += [s["mes"] for s in novos]
    for c in cel["celulas"]:
        for s in novos:
            if s["origem"] == "VIIRS NOAA-20 ajustado":
                c["f"].append(round(n20_cel[(s["mes"], c["id"])] * razao[s["mes"][5:7]]))
            else:
                c["f"].append(snpp_cel[(s["mes"], c["id"])])

    with open(os.path.join(DIR_SITE, "calendario_bahia.json"), "w", encoding="utf-8") as f:
        json.dump(cal, f, ensure_ascii=False, indent=1)
    with open(os.path.join(DIR_SITE, "celulas_bahia.json"), "w", encoding="utf-8") as f:
        json.dump(cel, f, ensure_ascii=False, separators=(",", ":"))

    arq_csv = os.path.join(DIR_SITE, "calendario_bahia.csv")
    with open(arq_csv, newline="", encoding="utf-8") as f:
        linhas = list(csv.reader(f))
    cab = linhas[0]
    linhas = [cab] + [l for l in linhas[1:] if l[0] < "2026-01"]
    pos = {s["mes"]: s["posicao_no_mes"] for s in cal["meses"]}
    i_pos = cab.index("posicao_no_mes")
    for l in linhas[1:]:
        l[i_pos] = str(pos[l[0]])
    for s in novos:
        linhas.append(["" if s.get(c) is None else str(s.get(c)) for c in cab])
    with open(arq_csv, "w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows(linhas)

    for nome in ("calendario_bahia.json", "celulas_bahia.json", "calendario_bahia.csv"):
        shutil.copy(os.path.join(DIR_SITE, nome), os.path.join(DIR_PUB, nome))
    print("serie ate", fim, "| desde 2026-01:", sum(s["focos"] for s in novos), "focos")


if __name__ == "__main__":
    main()
