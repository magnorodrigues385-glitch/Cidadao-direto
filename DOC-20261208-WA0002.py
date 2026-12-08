"""Gera o site 'O que faz cada vereador de Monte Mor' com dados oficiais do SAPL.

Uso: python3 gerar_site.py   (só precisa de Python 3, sem instalar nada)
Saída: site/index.html e site/resumo_coleta.json; conferencia_presenca.csv na pasta atual.
"""
import json, html, sys, time, urllib.request, urllib.parse
from collections import Counter, defaultdict
from datetime import date

BASE = "https://sapl.montemor.sp.leg.br"
CACHE = {}

def get(path, **params):
    """Baixa todas as páginas de um endpoint da API do SAPL."""
    params.setdefault("page_size", 100)
    url = f"{BASE}{path}?{urllib.parse.urlencode(params)}"
    itens = []
    while url:
        if url in CACHE:
            data = CACHE[url]
        else:
            req = urllib.request.Request(url, headers={"Accept": "application/json",
                                                       "User-Agent": "cidadao-direto (dados abertos)"})
            for tentativa in range(4):
                try:
                    with urllib.request.urlopen(req, timeout=60) as r:
                        data = json.load(r)
                    break
                except Exception:
                    if tentativa == 3:
                        raise
                    time.sleep(10 * (tentativa + 1))
            CACHE[url] = data
            time.sleep(0.3)  # gentileza com o servidor da Câmara
        if isinstance(data, list):
            return data
        itens += data.get("results", [])
        pag = data.get("pagination") or {}
        url = data.get("next") or (pag.get("links") or {}).get("next")
    return itens

def api_link(path, **params):
    return f"{BASE}{path}?{urllib.parse.urlencode(params)}"

import unicodedata

def sem_acento(t):
    t = unicodedata.normalize("NFD", (t or "").lower())
    return "".join(c for c in t if unicodedata.category(c) != "Mn")

# Regra única, aplicada igual para todos. A ordem importa: vale o primeiro passo que bater.
import re
# Expressões procuradas no resumo oficial (sem acento, minúsculas)
HOMENAGEM = re.compile(r"titulo de cidada|cidada[oa] (honorari|emerit|montemorense)|\bdenomina\b|denominacao (de|da|do|a|o)\b"
                       r"|\bda (o )?nome\b|honra ao merito|medalha|comenda|homenag|aplauso|congratula|parabeniza"
                       r"|\bpesar\b|falecimento|institui o dia|institui a semana|institui o mes|calendario oficial|data comemorativa")
PROCEDIMENTO = re.compile(r"urgencia|\blicenca\b|adiamento|retirada|arquivamento|pedido de vista|dispensa de")

GRUPOS = [
    ("bairros", "Pedidos de melhoria nos bairros",
     "Pedidos para a Prefeitura fazer algo na cidade, como tapar buraco, trocar lâmpada ou limpar terreno."),
    ("perguntas", "Perguntas e cobranças",
     "Pedidos de informação ou de explicação feitos à Prefeitura ou a outros órgãos."),
    ("homenagens", "Homenagens",
     "Parabéns, votos de pesar, títulos de cidadão, nomes de ruas e prédios, e datas comemorativas."),
    ("leis", "Propostas de lei",
     "Propostas de novas leis ou de mudança em leis da cidade."),
    ("outros", "Outros",
     "Tudo o que não se encaixa nos grupos acima, como pedidos sobre o andamento dos trabalhos da Câmara, emendas e moções de apoio ou de protesto."),
]

def classificar(tipo, ementa):
    t, e = sem_acento(tipo), sem_acento(ementa)
    if HOMENAGEM.search(e):
        return "homenagens"
    if "indica" in t:
        return "bairros"
    if "requer" in t:
        return "outros" if PROCEDIMENTO.search(e) else "perguntas"
    if "projeto de lei" in t or "lei organica" in t:
        return "leis"
    return "outros"


# ---------- Busca por rua/bairro e cruzamento de pedidos repetidos ----------
TIPOS_PEDIDO = [
    ("Buraco, asfalto e calçada", re.compile(r"buraco|tapa|asfalt|pavimenta|recape|cascalh|calcada|guia|sarjeta")),
    ("Iluminação", re.compile(r"ilumina|lampada|luminaria|poste|\bluz\b")),
    ("Água, esgoto e enchentes", re.compile(r"esgoto|bueiro|boca de lobo|galeria|drenagem|enchente|alagamento|agua pluvial|vazamento")),
    ("Poda e remoção de árvores", re.compile(r"arvore|galho")),
    ("Limpeza, mato e entulho", re.compile(r"limpeza|rocada|rocagem|capina|mato|entulho|lixo|terreno baldio|cata.?bagulho")),
    ("Trânsito e sinalização", re.compile(r"lombada|redutor|sinaliza|faixa de pedestre|semaforo|placa|estacionamento|transito")),
    ("Ônibus e pontos", re.compile(r"onibus|ponto de parada|abrigo|transporte coletivo")),
]
LOGRADOURO = re.compile(
    r"\b(rua|r\.|avenida|av\.?|estrada|travessa|tv\.|alameda|praca|rodovia|viela)\s+"
    r"(.{2,60}?)(?=\s*(?:,|;|\(| - | – |\.\s|\.$|$)|\s(?:no|na|nos|nas|do bairro|bairro|jardim|jd\.?|vila|parque|residencial|entre|esquina|proximo|altura|defronte|em frente|ate|chacaras?|sitios?|conjunto|centro|de monte mor|localizad[ao])\b|\s*n[°º.]|\s*numero\b)")
GENERICO = {"municipal", "estadual", "vicinal", "rural", "principal", "de acesso"}
RUAS_PLURAL = re.compile(r"\bruas\s+(.{3,200}?)(?=,?\s(?:no|na|do bairro|bairro|jardim|jd\.?|vila|parque)\b|\.\s|\.$|$)")
ABREV = re.compile(r"\b(dr|dra|pref|ver|prof|profa|sr|sra|sta|sto|cel|eng|pe|gal|cap|dep|gov|pres|maj|ten|sgt|dom|d|jd|vl|pq)\.(?=\s)")
PREFIXO = {"r.": "rua", "av": "avenida", "av.": "avenida", "tv.": "travessa"}

def tipo_pedido(ementa_norm):
    for nome, rx in TIPOS_PEDIDO:
        if rx.search(ementa_norm):
            return nome
    return None

def logradouros(ementa):
    """Devolve [(chave_normalizada, nome_como_escrito)] das ruas citadas no resumo."""
    orig = unicodedata.normalize("NFC", ementa or "")
    norm = sem_acento(orig)
    # protege o ponto de abreviações (Dr., Pref., Ver.…) sem mudar o tamanho do texto
    norm = ABREV.sub(lambda mt: mt.group(1) + "¤", norm)
    achados = []
    for mt in LOGRADOURO.finditer(norm):
        pre = PREFIXO.get(mt.group(1), mt.group(1))
        nome = re.sub(r"\s+", " ", mt.group(2)).strip(" .")
        if len(nome) < 2 or nome in GENERICO:
            continue
        chave = f"{pre} {nome}".replace("¤", ".")
        exib = orig[mt.start():mt.end()].strip(" .") if len(orig) == len(norm) else chave
        achados.append((chave, exib))
    for mt in RUAS_PLURAL.finditer(norm):   # "nas ruas A, B e C"
        for parte in re.split(r",\s*|\s+e\s+", mt.group(1)):
            nome = parte.strip(" .").replace("¤", ".")
            if len(nome) >= 3 and nome not in GENERICO:
                achados.append((f"rua {nome}", "Rua " + nome.title()))
    return achados

def data_br(m):
    d = m.get("data_apresentacao") or ""
    return f"{d[8:10]}/{d[5:7]}/{d[:4]}" if len(d) >= 10 else str(m.get("ano", ""))

def montar_busca(todas):
    e = html.escape
    rotulos = {k: r for k, r, _ in GRUPOS}
    dados, cruz = [], defaultdict(lambda: defaultdict(list))
    nomes_rua = {}
    for mid, it in todas.items():
        m, tipo = it["m"], it["tipo"]
        ementa = m.get("ementa") or ""
        grupo = classificar(tipo, ementa)
        dados.append({"i": mid, "t": tipo, "n": m["numero"], "a": m["ano"],
                      "d": data_br(m), "o": m.get("data_apresentacao") or str(m["ano"]),
                      "e": ementa, "v": sorted(set(it["autores"])), "g": rotulos[grupo]})
        if grupo == "homenagens":
            continue  # dar nome a uma rua não é pedido para a rua
        tp = tipo_pedido(sem_acento(ementa))
        if not tp:
            continue
        for chave, exib in logradouros(ementa):
            nomes_rua.setdefault(chave, exib)
            if mid not in [x[0] for x in cruz[chave][tp]]:
                cruz[chave][tp].append((mid, m, it["autores"]))

    linhas = []
    repetidos = [(rua, tp, lst) for rua, tps in cruz.items() for tp, lst in tps.items() if len(lst) >= 2]
    repetidos.sort(key=lambda x: (-len(x[2]), x[0]))
    for rua, tp, lst in repetidos:
        lst.sort(key=lambda x: x[1].get("data_apresentacao") or str(x[1]["ano"]))
        lis = "".join(
            f'<li><a href="{BASE}/materia/{mid}">{e(data_br(m))}</a>: {e(", ".join(sorted(set(aut))))}'
            f'<br><span class="nota">{e(m.get("ementa") or "")}</span></li>' for mid, m, aut in lst)
        linhas.append(f'<details class="rep" data-busca="{e(sem_acento(rua))}"><summary><strong>{len(lst)} vezes</strong> '
                      f'{e(tp)} em {e(nomes_rua[rua])}</summary><ul>{lis}</ul></details>')
    rep_html = "".join(linhas) or '<p class="nota">Nenhum pedido repetido foi encontrado com esta regra.</p>'
    js = json.dumps(sorted(dados, key=lambda x: x["o"], reverse=True), ensure_ascii=False).replace("</", "<\\/")
    return js, rep_html, len(repetidos)

SCRIPT = r"""<script>
const DADOS = JSON.parse(document.getElementById('dados').textContent);
const BASE = document.body.dataset.base;
const sa = t => (t||'').toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g,'');
DADOS.forEach(d => d._s = sa(d.e));
const esc = t => String(t).replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const campo = document.getElementById('q'), saida = document.getElementById('res'), conta = document.getElementById('conta');
function buscar(){
  const q = sa(campo.value).trim();
  const palavras = q.split(/\s+/).filter(w => w.length > 1);
  document.querySelectorAll('.rep').forEach(r => r.hidden = palavras.length > 0 && !palavras.every(w => r.dataset.busca.includes(w)));
  if (!palavras.length){ saida.innerHTML=''; conta.textContent=''; return; }
  const achou = DADOS.filter(d => palavras.every(w => d._s.includes(w)));
  conta.textContent = achou.length === 1 ? '1 proposta encontrada.' : achou.length + ' propostas encontradas.';
  saida.innerHTML = achou.slice(0,300).map(d =>
    `<li><a href="${BASE}/materia/${d.i}">${esc(d.t)} nº ${esc(d.n)}/${d.a}</a>, ${esc(d.d)}<br>`+
    `<strong>Quem pediu:</strong> ${esc(d.v.join(', '))}<br>${esc(d.e)}<br><span class="nota">Grupo: ${esc(d.g)}</span></li>`).join('')
    + (achou.length > 300 ? '<li class="nota">Mostrando as 300 mais recentes. Digite mais palavras para filtrar.</li>' : '');
}
campo.addEventListener('input', buscar);
</script>"""

def get_opcional(path, **params):
    """Fontes que podem não existir nesta Câmara: devolve lista vazia e avisa."""
    try:
        return get(path, **params)
    except Exception as erro:
        print(f"   aviso: não consegui ler {path} ({erro})")
        return []

def eh_presenca(registro, materia, tipos):
    mid = registro.get("materia")
    if not mid:
        return False
    m = materia(mid)
    texto = sem_acento(f'{tipos.get(m.get("tipo"), "")} {m.get("ementa") or ""}')
    return "presenca na sessao" in texto

def conferir(conf, nome, lista, ordem_dia, nominal, justif, sessoes):
    """Compara, sessão por sessão, as três formas oficiais de registrar presença."""
    por_id = {s["id"]: s for s in sessoes}
    tem_nominal = bool(nominal)
    for sid, s in por_id.items():
        a, b, c = sid in lista, sid in ordem_dia, sid in nominal
        if a == b and (not tem_nominal or a == c):
            continue
        conf.append({"vereador": nome, "sessao": sid, "data": (s.get("data_inicio") or "")[:10],
                     "lista_sessao": "sim" if a else "não", "lista_ordem_do_dia": "sim" if b else "não",
                     "votacao_presenca": ("sim" if c else "não") if tem_nominal else "sem dado",
                     "falta_justificada": "sim" if sid in justif else "não",
                     "link": f"{BASE}/sessao/{sid}/resumo"})

def salvar_conferencia(conf):
    import csv
    with open("conferencia_presenca.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["vereador", "sessao", "data", "lista_sessao", "lista_ordem_do_dia",
                                          "votacao_presenca", "falta_justificada", "link"])
        w.writeheader()
        w.writerows(sorted(conf, key=lambda x: (x["data"], x["vereador"])))
    print(f"Conferência de presença: {len(conf)} divergências salvas em conferencia_presenca.csv")

def main():
    print("Baixando legislaturas…")
    legs = get("/api/parlamentares/legislatura/")
    leg = max(legs, key=lambda l: l["data_inicio"])
    ano_ini = int(leg["data_inicio"][:4])

    print("Baixando vereadores…")
    parls = [p for p in get("/api/parlamentares/parlamentar/") if p.get("ativo")]

    print("Baixando sessões…")
    sessoes = get("/api/sessao/sessaoplenaria/", legislatura=leg["id"])
    ids_sessao = {s["id"] for s in sessoes}

    print("Baixando tipos de proposta e autores…")
    tipos = {t["id"]: t["descricao"] for t in get("/api/materia/tipomaterialegislativa/")}
    autores = get("/api/base/autor/")

    print("Baixando votações…")
    registros = {r["id"]: r for r in get("/api/sessao/registrovotacao/")}
    print("Ligando cada votação à sua sessão…")
    ordens = {o["id"]: o.get("sessao_plenaria") for o in get_opcional("/api/sessao/ordemdia/")}
    expedientes = {x["id"]: x.get("sessao_plenaria") for x in get_opcional("/api/sessao/expedientemateria/")}
    def sessao_do_registro(r):
        return r.get("sessao_plenaria") or ordens.get(r.get("ordem")) or expedientes.get(r.get("expediente"))
    materias_cache = {}

    def materia(mid):
        if mid not in materias_cache:
            materias_cache[mid] = get(f"/api/materia/materialegislativa/{mid}/")
        return materias_cache[mid]

    blocos = []
    todas = {}
    conf = []
    presencas = {}
    n_votos = 0
    for p in sorted(parls, key=lambda x: x["nome_parlamentar"]):
        nome = p["nome_parlamentar"]
        print("  ", nome)

        pres = [x for x in get("/api/sessao/sessaoplenariapresenca/", parlamentar=p["id"])
                if x["sessao_plenaria"] in ids_sessao]

        autor = next((a for a in autores if a.get("object_id") == p["id"]
                      and nome.lower() in (a.get("nome") or "").lower()), None)
        props = []
        if autor:
            for au in get("/api/materia/autoria/", autor=autor["id"]):
                m = materia(au["materia"])
                if m["ano"] >= ano_ini:
                    props.append((tipos.get(m["tipo"], "Outro tipo"), m))
                    it = todas.setdefault(m["id"], {"tipo": tipos.get(m["tipo"], "Outro tipo"), "m": m, "autores": []})
                    it["autores"].append(p["nome_parlamentar"])

        todos_votos = [v for v in get("/api/sessao/votoparlamentar/", parlamentar=p["id"])
                       if v.get("votacao") in registros]
        # Em Monte Mor a presença também é lançada como uma "matéria" votada ("Presença na Sessão").
        votos = [v for v in todos_votos if not eh_presenca(registros[v["votacao"]], materia, tipos)]
        pres_nominal = {sessao_do_registro(registros[v["votacao"]])
                        for v in todos_votos if eh_presenca(registros[v["votacao"]], materia, tipos)
                        and sem_acento(v.get("voto")) == "sim"}
        pres_od = {x["sessao_plenaria"] for x in get_opcional("/api/sessao/presencaordemdia/", parlamentar=p["id"])
                   if x.get("sessao_plenaria") in ids_sessao}
        justif = {x["sessao_plenaria"] for x in get_opcional("/api/sessao/justificativaausencia/", parlamentar=p["id"])
                  if x.get("sessao_plenaria") in ids_sessao}
        presencas[p["nome_parlamentar"]] = len(pres)
        n_votos += len(votos)
        conferir(conf, p["nome_parlamentar"], {x["sessao_plenaria"] for x in pres}, pres_od, pres_nominal, justif, sessoes)

        blocos.append(render_vereador(p, pres, len(sessoes), leg, props, votos, registros, materia, autor))

    salvar_conferencia(conf)
    dados_js, rep_html, n_rep = montar_busca(todas)
    pagina = PAGINA.format(
        dados=dados_js, repeticoes=rep_html, n_rep=n_rep, script=SCRIPT,
        hoje=date.today().strftime("%d/%m/%Y"),
        leg=html.escape(str(leg.get("numero", ""))),
        n=len(parls),
        blocos="\n".join(blocos),
        base=BASE,
    )
    import os
    os.makedirs("site", exist_ok=True)
    with open("site/index.html", "w", encoding="utf-8") as f:
        f.write(pagina)
    resumo = {
        "data_coleta": date.today().isoformat(),
        "legislatura": leg.get("numero"),
        "vereadores": len(parls),
        "sessoes": len(sessoes),
        "propostas": len(todas),
        "presencas_por_vereador": presencas,
        "votos_registrados": n_votos,
        "divergencias_presenca": len(conf),
        "tamanho_pagina": len(pagina),
    }
    with open("site/resumo_coleta.json", "w", encoding="utf-8") as f:
        json.dump(resumo, f, ensure_ascii=False, indent=1)
    print("Pronto: site/index.html")
    print(json.dumps({k: v for k, v in resumo.items() if k != "presencas_por_vereador"}, ensure_ascii=False))

def num(valor, href):
    return f'<a class="num" href="{html.escape(href)}">{valor}</a>'

def render_vereador(p, pres, total_sessoes, leg, props, votos, registros, materia, autor):
    e = html.escape
    pid = p["id"]
    nome = e(p["nome_parlamentar"])
    partes = []

    partes.append(
        f'<h3>Presença nas sessões</h3><p>Presente em {num(len(pres), api_link("/api/sessao/sessaoplenariapresenca/", parlamentar=pid))} '
        f'das {num(total_sessoes, api_link("/api/sessao/sessaoplenaria/", legislatura=leg["id"]))} sessões desta legislatura.</p>'
        '<p class="nota">Quem assumiu o cargo depois do início da legislatura não estava no mandato em todas as sessões.</p>')

    fonte_aut = api_link("/api/materia/autoria/", autor=autor["id"]) if autor else f"{BASE}/parlamentar/{pid}"
    por_grupo = defaultdict(list)
    for tipo, m in props:
        por_grupo[classificar(tipo, m.get("ementa"))].append((tipo, m))
    linhas = []
    for chave, rotulo, texto in GRUPOS:
        itens_g = sorted(por_grupo.get(chave, []), key=lambda tm: (tm[1]["ano"], tm[1]["numero"]), reverse=True)
        if not itens_g:
            linhas.append(f'<p class="vazio"><strong>0</strong> {e(rotulo)}</p>')
            continue
        lis = "".join(
            f'<li><a href="{BASE}/materia/{m["id"]}">{e(tipo)} nº {e(str(m["numero"]))}/{m["ano"]}</a>'
            f'<br>{e(m.get("ementa") or "Sem resumo cadastrado.")}</li>'
            for tipo, m in itens_g)
        linhas.append(f'<details><summary><strong>{len(itens_g)}</strong> {e(rotulo)}</summary>'
                      f'<p class="nota">{e(texto)}</p><ul>{lis}</ul></details>')
    partes.append(f'<h3>Propostas apresentadas</h3><p>{num(len(props), fonte_aut)} propostas como autor ou coautor. '
                  'Toque em um grupo para ver cada proposta.</p>' + "".join(linhas))

    cont = Counter(v.get("voto", "?") for v in votos)
    fonte_v = api_link("/api/sessao/votoparlamentar/", parlamentar=pid)
    resumo = ", ".join(f'{num(n, fonte_v)} “{e(v)}”' for v, n in cont.most_common()) or "nenhum voto individual registrado"
    itens = []
    for v in votos[:200]:
        r = registros[v["votacao"]]
        mid = r.get("materia")
        if mid:
            m = materia(mid)
            itens.append(f'<li>{e(v.get("voto", "?"))}: <a href="{BASE}/materia/{mid}">{e(tipos_sigla(m))} {m["numero"]}/{m["ano"]}</a></li>')
    partes.append(
        f'<h3>Como votou</h3><p>Votos individuais registrados: {resumo}.</p>'
        '<p class="nota">A Câmara só registra o voto de cada vereador nas votações nominais. Nas votações simbólicas fica registrado apenas o resultado. “Não votou” aparece quando o vereador estava ausente e também quando presidia a sessão, porque o presidente normalmente não vota.</p>'
        + (f'<details><summary>Ver votos</summary><ul>{"".join(itens)}</ul></details>' if itens else ""))

    return (f'<section id="v{pid}"><h2><a href="{BASE}/parlamentar/{pid}">{nome}</a></h2>'
            + "".join(partes) + "</section>")

def tipos_sigla(m):
    return m.get("__str__", "").split(" ")[0] if m.get("__str__") else "Proposta"

PAGINA = """<!doctype html>
<html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>O que faz cada vereador de Monte Mor</title>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Atkinson+Hyperlegible:wght@400;700&display=swap">
<style>
:root{{--tinta:#1A2433;--suave:#5A6675;--link:#1F5FA8;--linha:#D8DEE6}}
*{{box-sizing:border-box}}
body{{margin:0;background:#fff;color:var(--tinta);font:18px/1.55 "Atkinson Hyperlegible",system-ui,sans-serif}}
main{{max-width:40rem;margin:0 auto;padding:1.25rem}}
h1{{font-size:1.75rem;line-height:1.2;margin:.5rem 0}}
h2{{font-size:1.4rem;margin:0 0 .5rem}} h2 a{{color:var(--tinta)}}
h3{{font-size:1.05rem;margin:1.25rem 0 .25rem}}
section{{border-top:3px solid var(--tinta);padding:1.25rem 0 1.5rem;margin-top:1.5rem}}
a{{color:var(--link)}}
a.num{{font-size:1.5rem;font-weight:700;text-decoration-thickness:2px;text-underline-offset:3px}}
.nota{{color:var(--suave);font-size:.92rem}}
details{{border-bottom:1px solid var(--linha);padding:.5rem 0}}
summary{{cursor:pointer;padding:.25rem 0}}
ul{{padding-left:1.1rem}} li{{margin:.4rem 0}}
a:focus-visible,summary:focus-visible{{outline:3px solid var(--link);outline-offset:2px}}
.vazio{{color:var(--suave);padding:.5rem 0;margin:0;border-bottom:1px solid var(--linha)}}
.regra{{border:1px solid var(--linha);padding:.5rem .9rem;margin:1rem 0}}
ol{{padding-left:1.3rem}}
nav a{{display:inline-block;margin:.2rem .6rem .2rem 0}}
input{{width:100%;font:inherit;padding:.7rem .8rem;border:2px solid var(--tinta);border-radius:4px;background:#fff;color:var(--tinta)}}
.aviso{{border-left:4px solid var(--link);padding:.4rem .9rem;margin:1rem 0;background:#F3F6FA}}
#res li{{border-bottom:1px solid var(--linha);padding-bottom:.6rem;list-style:none}} #res{{padding:0}}
</style></head><body data-base="{base}"><main>
<h1>O que faz cada vereador de Monte Mor</h1>
<p>Presença, propostas e votos de cada um dos {n} vereadores da legislatura {leg}. Todo número é um link: toque nele para ver o dado no sistema oficial da Câmara.</p>
<details class="regra"><summary>Como as propostas foram separadas em grupos</summary>
<p>A mesma regra vale para todos os vereadores. Cada proposta entra no primeiro grupo que se aplicar:</p>
<ol>
<li><strong>Homenagens</strong>: se o resumo oficial fala em título de cidadão, nome de rua ou prédio, aplauso, parabéns, pesar, medalha ou criação de data comemorativa.</li>
<li><strong>Pedidos de melhoria nos bairros</strong>: se a Câmara cadastrou como “Indicação”.</li>
<li><strong>Perguntas e cobranças</strong>: se foi cadastrada como “Requerimento”, exceto pedidos sobre o andamento dos trabalhos (urgência, licença, adiamento, retirada), que vão para Outros.</li>
<li><strong>Propostas de lei</strong>: se foi cadastrada como projeto de lei ou emenda à Lei Orgânica.</li>
<li><strong>Outros</strong>: todo o resto.</li>
</ol>
<p>O tipo oficial de cada proposta aparece ao lado do número, para você conferir.</p>
</details>
<p class="nota">Dados baixados em {hoje} do <a href="{base}/">SAPL da Câmara Municipal de Monte Mor</a> (licença Creative Commons BY 4.0). Este site não dá notas nem opiniões.</p>
<nav><a href="#busca">Buscar por rua ou bairro</a><a href="#repetidos">Pedidos repetidos</a><a href="#vereadores">Vereadores</a></nav>

<section id="busca"><h2>O que foi pedido para a sua rua ou bairro</h2>
<label for="q">Digite o nome da rua ou do bairro</label>
<input id="q" type="search" placeholder="Ex.: Jardim Paulista ou Rua Tiradentes" autocomplete="off">
<p id="conta" class="nota" aria-live="polite"></p>
<ul id="res"></ul>
<p class="nota">A busca procura as palavras no resumo oficial de cada proposta. Se o vereador escreveu o nome de outro jeito (abreviado ou com erro), a proposta pode não aparecer.</p>
</section>

<section id="repetidos"><h2>Pedidos que voltaram para a mesma rua</h2>
<p>{n_rep} casos em que o mesmo tipo de pedido foi feito duas vezes ou mais para a mesma rua.</p>
<div class="aviso"><strong>Atenção:</strong> um pedido repetido não prova que a Prefeitura ignorou o pedido anterior. O problema pode ter voltado, o serviço pode ter sido feito em outro trecho da rua, ou vereadores diferentes podem ter pedido a mesma coisa. Este site não tem dados sobre o que a Prefeitura fez.</div>
<details class="regra"><summary>Como os pedidos foram cruzados</summary>
<p>Pegamos o resumo oficial de cada proposta (menos as homenagens) e procuramos dois dados:</p>
<ol><li><strong>A rua:</strong> o nome que vem depois de “Rua”, “Avenida”, “Estrada”, “Travessa”, “Praça”, “Alameda”, “Rodovia” ou “Viela”.</li>
<li><strong>O tipo de pedido:</strong> buraco e asfalto, iluminação, limpeza e mato, poda de árvores, trânsito e sinalização, água e esgoto, ou ônibus, conforme as palavras do resumo.</li></ol>
<p>Quando a mesma rua e o mesmo tipo aparecem em duas propostas ou mais, elas entram na lista. Pedidos que não se encaixam em nenhum tipo não são cruzados. Limites: ruas com o mesmo nome em bairros diferentes são contadas juntas, e o mesmo nome escrito de formas diferentes (como “7 de Setembro” e “Sete de Setembro”) é contado separado.</p></details>
{repeticoes}
</section>

<div id="vereadores">
{blocos}
</div>
<script type="application/json" id="dados">{dados}</script>
{script}
</main></body></html>"""

if __name__ == "__main__":
    try:
        main()
    except Exception as erro:
        sys.exit(f"Erro ao baixar os dados: {erro}\nVerifique sua conexão ou se o endereço {BASE}/api/ está no ar.")
