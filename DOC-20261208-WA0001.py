"""Confere a coleta antes de publicar. Se algo estiver errado, termina com erro
e o GitHub Actions não publica: o site no ar continua com a última versão boa.

Uso: python3 conferir_coleta.py [endereço do resumo_coleta.json publicado]
"""
import json, sys, urllib.request

problemas = []

def checar(condicao, mensagem):
    if not condicao:
        problemas.append(mensagem)

try:
    novo = json.load(open("site/resumo_coleta.json", encoding="utf-8"))
except Exception as erro:
    sys.exit(f"BLOQUEADO: não encontrei o resumo da coleta ({erro}).")

# 1. A coleta tem o mínimo esperado para uma Câmara com 15 vereadores
checar(13 <= novo["vereadores"] <= 17, f'número de vereadores fora do esperado: {novo["vereadores"]} (esperado 13 a 17)')
checar(novo["sessoes"] > 0, "nenhuma sessão encontrada")
checar(novo["propostas"] > 0, "nenhuma proposta encontrada")
checar(novo["tamanho_pagina"] > 20000, f'página pequena demais: {novo["tamanho_pagina"]} caracteres')

# 2. Ninguém pode ficar sem presença quando já houve várias sessões
if novo["sessoes"] >= 5:
    zerados = [n for n, q in novo["presencas_por_vereador"].items() if q == 0]
    checar(len(zerados) <= 2, f"vereadores com presença zero: {', '.join(zerados)}")

# 3. Comparação com a última versão publicada: os totais só podem crescer
anterior = None
if len(sys.argv) > 1:
    try:
        with urllib.request.urlopen(sys.argv[1], timeout=30) as r:
            anterior = json.load(r)
    except Exception as erro:
        print(f"Aviso: não li a versão publicada ({erro}). Se for a primeira publicação, isso é normal.")

if anterior and anterior.get("legislatura") == novo.get("legislatura"):
    for campo in ("sessoes", "propostas", "votos_registrados"):
        antes, agora = anterior.get(campo, 0), novo.get(campo, 0)
        checar(agora >= antes * 0.98, f"{campo} caiu de {antes} para {agora}")
    for nome, antes in anterior.get("presencas_por_vereador", {}).items():
        agora = novo["presencas_por_vereador"].get(nome)
        if agora is not None:
            checar(agora >= antes, f"presença de {nome} caiu de {antes} para {agora}")

print(json.dumps({k: v for k, v in novo.items() if k != "presencas_por_vereador"}, ensure_ascii=False, indent=1))
if problemas:
    print("\nBLOQUEADO. O site no ar não foi alterado. Motivos:")
    for p in problemas:
        print(" -", p)
    sys.exit(1)
print("\nColeta aprovada. Pode publicar.")
