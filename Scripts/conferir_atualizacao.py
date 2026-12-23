#!/usr/bin/env python3
"""Compara a serie nova com a publicada e para com erro se a mudanca parecer defeito.

Uso: python3 -I Scripts/conferir_atualizacao.py <calendario_publicado.json> <calendario_novo.json>
"""
import json
import sys

MUDANCA_MAXIMA = 0.25   # mes provisorio que passa ao processamento padrao muda poucos por cento


def problemas(velho, novo):
    v, n = ({m["mes"]: m for m in c["meses"]} for c in (velho, novo))
    lista = ["mes sumiu: %s" % m for m in v if m not in n]
    for m in sorted(n):
        if n[m]["focos"] <= 0:
            lista.append("%s sem focos" % m)
        if m not in v or n[m]["focos"] == v[m]["focos"]:
            continue
        if m < "2026-01":
            lista.append("%s mudou, e antes de 2026 nada deveria mudar" % m)
        elif abs(n[m]["focos"] / v[m]["focos"] - 1) > MUDANCA_MAXIMA:
            lista.append("%s mudou demais: %d para %d" % (m, v[m]["focos"], n[m]["focos"]))
    return lista


if __name__ == "__main__":
    velho, novo = (json.load(open(a, encoding="utf-8")) for a in sys.argv[1:3])
    erros = problemas(velho, novo)
    if erros:
        sys.exit("atualizacao recusada:\n- " + "\n- ".join(erros))
    print("ok: serie ate", novo["periodo"]["fim"])
