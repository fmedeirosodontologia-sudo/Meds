#!/usr/bin/env python3
"""Lista as conversas do direct do Instagram em que a última mensagem é da pessoa.

Lê a exportação que o próprio Instagram gera, em JSON, na pasta ou no .zip.
Só lê: não altera, não envia e não grava nada. O resultado sai na tela.

Uso:
  python3 direct_sem_resposta.py CAMINHO                       (sugere o nome da conta)
  python3 direct_sem_resposta.py CAMINHO --conta "Nome da escola"
  python3 direct_sem_resposta.py CAMINHO --conta "Nome" --desde 2026-10-01 --limite 20
  python3 direct_sem_resposta.py CAMINHO --conta "Nome" --json

A exportação tem conversas de pessoas: não copie para dentro do repositório, que é público.
"""
import argparse
import json
import re
import sys
import unicodedata
import zipfile
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path, PurePosixPath

try:
    from zoneinfo import ZoneInfo
    BRASILIA = ZoneInfo("America/Sao_Paulo")
except Exception:  # Windows sem a base de fusos: desde 2019 Brasília é sempre UTC-3
    BRASILIA = timezone(timedelta(hours=-3))

PASTAS = {"inbox": "inbox", "message_requests": "pedidos"}
ANEXOS = {"photos": "foto", "videos": "vídeo", "audio_files": "áudio", "gifs": "gif",
          "files": "arquivo", "sticker": "figurinha"}

# Reações e avisos aparecem na exportação como se fossem mensagens. O idioma segue o da conta.
REACAO = re.compile(
    r"(.{1,80} )?(liked (a|your) message|curtiu (uma|sua|a sua) mensagem"
    r"|(reacted|reagiu)( with| com)?( \S{1,15})? (to|à|a) (your |a |sua |uma )?(message|mensagem)( (with|com) \S{1,15})?)\W*",
    re.I)
AVISO = re.compile(
    r"(.{1,80} )?(started an? (audio|video|voice) (call|chat)|missed an? (audio |video |voice )?(call|chat)"
    r"|iniciou uma (chamada|ligação|conversa)( de (áudio|vídeo|voz))?"
    r"|perdeu uma (chamada|ligação|conversa)( de (áudio|vídeo|voz))?"
    r"|(changed|set) the (theme|chat theme|nickname|quick reaction|emoji)\b.{0,80}"
    r"|(mudou|alterou|definiu) o (tema|apelido|emoji)\b.{0,80})\W*"
    r"|(audio|video|voice) (call|chat) ended\W*"
    r"|(a )?(chamada|ligação|conversa) de (áudio|vídeo|voz) (foi )?(encerrada|terminou)\W*", re.I)


def arruma(texto):
    """Desfaz o acento quebrado (UTF-8 lido como latin1) e tira quebras e caracteres de controle."""
    if not isinstance(texto, str):
        return ""
    try:
        texto = texto.encode("latin-1").decode("utf-8")
    except UnicodeError:
        pass  # já estava certo
    limpo = "".join(" " if unicodedata.category(c) in ("Cc", "Zl", "Zp") else c for c in texto)
    return " ".join(limpo.split())


def chave(nome):
    """Nome sem acento, maiúscula ou espaço sobrando, só para comparar."""
    sem_acento = unicodedata.normalize("NFKD", nome)
    return " ".join("".join(c for c in sem_acento if not unicodedata.combining(c)).casefold().split())


def abre(caminho, avisos):
    """Devolve [(caminho interno, função que lê os bytes)] da pasta ou do .zip, sem extrair."""
    p = Path(caminho).expanduser()
    if p.is_dir():
        base = p.resolve()
        arquivos = [f for f in base.rglob("*") if f.is_file()]
        if any(f.suffix.lower() == ".zip" for f in arquivos):
            avisos.append(f"Há .zip dentro de {p}, e ele não foi lido. Passe o caminho do .zip direto.")
        return [(PurePosixPath(f.as_posix()), f.read_bytes) for f in arquivos]
    if not p.is_file():
        sys.exit(f"Não encontrei: {p}")
    try:
        z = zipfile.ZipFile(p)
    except (zipfile.BadZipFile, OSError) as e:
        sys.exit(f"Não consegui abrir {p} como .zip ({e}). Baixe a exportação de novo.")
    return [(PurePosixPath(n), lambda n=n: z.read(n)) for n in z.namelist() if not n.endswith("/")]


def carrega(caminhos, avisos):
    """Junta os message_N.json de cada conversa. A conversa é a pasta (inbox/fulano_123)."""
    conversas, html = {}, False
    for caminho in caminhos:
        for nome, le in abre(caminho, avisos):
            if len(nome.parts) < 3 or "__MACOSX" in nome.parts:
                continue
            html = html or bool(re.fullmatch(r"message_\d+\.html", nome.name))
            if not re.fullmatch(r"message_\d+\.json", nome.name):
                continue
            pasta, conversa = nome.parts[-3], nome.parts[-2]
            c = conversas.setdefault((pasta, conversa), {
                "pasta": PASTAS.get(pasta, pasta), "id": conversa, "titulo": "", "participantes": [],
                "grupo_de": [], "mensagens": [], "incompleta": False, "falta_recente": False})
            try:
                dados = json.loads(le().decode("utf-8-sig"))
                mensagens = dados["messages"]
                if not isinstance(mensagens, list):
                    raise TypeError("messages não é uma lista")
            except Exception as e:  # um arquivo ruim não pode parar a leitura dos outros
                c["incompleta"] = True
                recente = nome.stem == "message_1"  # a parte 1 é sempre a mais nova da conversa
                c["falta_recente"] = c["falta_recente"] or recente
                avisos.append(f"Arquivo ilegível, pulado: {'/'.join(nome.parts[-3:])} ({type(e).__name__})" +
                              (". É a parte mais recente da conversa: a escola pode já ter respondido." if recente else ""))
                continue
            c["titulo"] = c["titulo"] or arruma(dados.get("title"))
            participantes = dados.get("participants")
            nomes = [arruma(x.get("name")) for x in participantes if isinstance(x, dict)] \
                if isinstance(participantes, list) else []
            c["grupo_de"].append(nomes)
            c["participantes"] += [n for n in nomes if n and n not in c["participantes"]]
            ruins = 0
            for m in mensagens:
                try:
                    c["mensagens"].append(le_mensagem(m))
                except Exception:
                    ruins += 1
            if ruins:
                c["incompleta"] = True
                avisos.append(f"{ruins} mensagem(ns) sem data ou malformada(s) em {'/'.join(nome.parts[-3:])}")
    if not conversas:
        if html:
            sys.exit("Esta exportação está em HTML, e o programa só lê JSON.\n"
                     "Peça outra exportação no Instagram e, em Formato, escolha JSON no lugar de HTML.")
        sys.exit("Não achei conversas (messages/inbox/<conversa>/message_1.json). Confira se a exportação "
                 "incluiu Mensagens, se está em JSON e se o caminho é o da pasta ou do .zip baixado.")
    for c in conversas.values():
        c["mensagens"].sort(key=lambda m: m["quando"])
    return list(conversas.values())


def le_mensagem(m):
    quando = datetime.fromtimestamp(m["timestamp_ms"] / 1000, timezone.utc).astimezone(BRASILIA)
    texto = arruma(m.get("content"))
    partes = [f"[{rotulo}]" for campo, rotulo in ANEXOS.items() if m.get(campo)]
    if isinstance(m.get("share"), dict):
        partes.append(" ".join(["[compartilhou]", arruma(m["share"].get("link"))]).strip())
    if m.get("is_unsent") is True:
        tipo, texto, partes = "aviso", "", ["[mensagem apagada]"]
    elif not partes and REACAO.fullmatch(texto):
        tipo = "reação"
    elif "call_duration" in m or m.get("type") == "Call":
        tipo = "ligação atendida" if m.get("call_duration") else "ligação perdida"
        partes = partes or ([] if texto else ["[ligação]"])
    elif m.get("type") in ("Subscribe", "Unsubscribe") or \
            (not partes and AVISO.fullmatch(texto)):
        tipo = "aviso"
        partes = partes or ([] if texto else ["[aviso do sistema]"])
    elif texto or partes:
        tipo = "mensagem"
    else:
        tipo, partes = "vazia", ["[sem conteúdo na exportação, abrir no aplicativo]"]
    return {"quando": quando, "de": arruma(m.get("sender_name")), "tipo": tipo,
            "texto": " ".join(partes + [texto]).strip()}


def analisa(conversas, conta, avisos):
    """Separa as conversas em que a última mensagem de verdade é da outra pessoa."""
    eu = chave(conta)
    achadas, n = [], Counter()
    for c in conversas:
        msgs = c["mensagens"]
        outros = [x for x in c["participantes"] if chave(x) != eu]
        if any(len({chave(x) for x in nomes if x} - {eu}) > 1 for nomes in c["grupo_de"]):
            n["grupos"] += 1
            avisos.append(f"Grupo ignorado: {c['titulo'] or c['id']}")
            continue
        # Mensagem vazia conta quando é da pessoa e não conta como resposta da escola:
        # na dúvida a conversa aparece na lista, em vez de sumir. Ligação perdida segue a mesma regra,
        # e ligação atendida vale como resposta, não importa quem ligou.
        reais = [m for m in msgs if m["tipo"] in ("mensagem", "ligação atendida") or
                 (m["tipo"] in ("vazia", "ligação perdida") and chave(m["de"]) != eu)]
        respondeu = [m for m in reais if chave(m["de"]) == eu or m["tipo"] == "ligação atendida"]
        if not reais:
            n["sem_mensagem"] += 1
            avisos.append(f"Só reação, aviso ou arquivo ilegível, vale olhar no aplicativo: "
                          f"{c['pasta']}/{c['id']}")
            continue
        if respondeu and respondeu[-1] is reais[-1]:
            n["respondidas"] += 1
            if c["incompleta"]:
                avisos.append(f"Parece respondida, mas falta uma parte, vale olhar no aplicativo: "
                              f"{c['pasta']}/{c['id']}")
            continue
        n["sem_resposta"] += 1
        da_escola = respondeu
        ultima = reais[-1]["quando"]
        achadas.append({
            "nome": outros[0] if outros else reais[-1]["de"] or c["titulo"] or "(sem nome na exportação)",
            "conversa": c["id"], "pasta": c["pasta"], "ultima": ultima,
            "sem_resposta": len(reais) - (reais.index(da_escola[-1]) + 1 if da_escola else 0),
            "ultima_resposta": da_escola[-1]["quando"] if da_escola else None,
            "incompleta": c["incompleta"], "falta_recente": c["falta_recente"], "mensagens": msgs})
    achadas.sort(key=lambda a: a["ultima"], reverse=True)
    return achadas, n


def ha_quanto(quando, agora):
    horas = int((agora - quando).total_seconds() // 3600)
    return f"há {horas} hora(s)" if horas < 48 else f"há {horas // 24} dias"


def dia_iso(texto):
    try:
        return datetime.strptime(texto, "%Y-%m-%d").date()
    except ValueError:
        raise argparse.ArgumentTypeError("use AAAA-MM-DD, por exemplo 2026-10-01")


def inteiro(texto):
    if not texto.isdigit():
        raise argparse.ArgumentTypeError("use um número inteiro, zero ou maior")
    return int(texto)


def main():
    for saida in (sys.stdout, sys.stderr):
        if hasattr(saida, "reconfigure"):
            saida.reconfigure(encoding="utf-8", errors="replace")
    a = argparse.ArgumentParser(description="Conversas do direct do Instagram sem resposta da escola. Só lê.")
    a.add_argument("caminho", nargs="+", help="pasta ou .zip da exportação (se vier em partes, passe todas)")
    a.add_argument("--conta", help="nome da conta da escola, como aparece na exportação")
    a.add_argument("--desde", type=dia_iso, metavar="AAAA-MM-DD", help="só última mensagem a partir deste dia")
    a.add_argument("--limite", type=inteiro, metavar="N", help="mostra no máximo N conversas, as mais recentes")
    a.add_argument("--mensagens", type=inteiro, default=6, metavar="N",
                   help="quantas mensagens mostrar de cada conversa (padrão 6, 0 mostra todas)")
    a.add_argument("--json", action="store_true", help="saída em JSON")
    op = a.parse_args()

    avisos = []
    conversas = carrega(op.caminho, avisos)
    contagem = Counter(n for c in conversas for n in c["participantes"])
    conta = op.conta and arruma(op.conta)
    existe = conta and chave(conta) in {chave(x) for c in conversas for x in
                                       c["participantes"] + [m["de"] for m in c["mensagens"]]}
    if not existe:
        for aviso in avisos:
            print("AVISO:", aviso, file=sys.stderr)
        inicio = f'A conta "{conta}" não aparece nesta exportação.' if conta else "Falta dizer qual é a conta da escola."
        if not contagem:
            sys.exit(inicio + " Também não consegui ler nenhum participante.")
        (nome, vezes), *resto = contagem.most_common(2)
        empate = " Houve empate, confira antes." if resto and resto[0][1] == vezes else ""
        sys.exit(f'{inicio}\nQuem aparece em mais conversas ({vezes} de {len(conversas)}) é "{nome}".{empate}\n'
                 f'Se for a escola, rode de novo com: --conta "{nome}"')

    achadas, n = analisa(conversas, conta, avisos)
    total = len(achadas)
    if op.desde:
        achadas = [x for x in achadas if x["ultima"].date() >= op.desde]
    no_periodo = len(achadas)
    if op.limite is not None:
        achadas = achadas[:op.limite]
    agora = datetime.now(BRASILIA)
    ilegiveis = sum(c["incompleta"] and not c["mensagens"] for c in conversas)
    resumo = {"conversas_na_exportacao": len(conversas), "ilegiveis": ilegiveis, "sem_resposta": total, "no_periodo": no_periodo,
              "mostradas": len(achadas), "respondidas": n["respondidas"], "grupos_ignorados": n["grupos"],
              "sem_mensagem_de_verdade": n["sem_mensagem"]}

    if op.json:
        for x in achadas:
            x["dias"] = max(0, (agora - x["ultima"]).days)
            x["mensagens"] = [{**m, "quando": m["quando"].isoformat(timespec="minutes")}
                              for m in x["mensagens"][-op.mensagens:]]
            x["escola_ja_respondeu"] = x["ultima_resposta"] is not None
            for campo in ("ultima", "ultima_resposta"):
                x[campo] = x[campo] and x[campo].isoformat(timespec="minutes")
        print(json.dumps({"resumo": resumo, "conversas": achadas, "avisos": avisos}, ensure_ascii=False, indent=2))
        return

    for i, x in enumerate(achadas, 1):
        print(f"{i}. {x['nome']}  (conversa: {x['conversa']})")
        print(f"   Última mensagem: {x['ultima']:%d/%m/%Y %H:%M}, {ha_quanto(x['ultima'], agora)}"
              f" | pasta: {x['pasta']} | sem resposta: {x['sem_resposta']} mensagem(ns)")
        print("   Escola já respondeu antes: " +
              (f"sim, a última vez em {x['ultima_resposta']:%d/%m/%Y %H:%M}" if x["ultima_resposta"] else "não, nunca"))
        if x["incompleta"]:
            print("   ATENÇÃO: " + ("a parte mais recente" if x["falta_recente"] else "uma parte") +
                  " desta conversa não pôde ser lida, confira no aplicativo.")
        for m in x["mensagens"][-op.mensagens:]:
            marca = "" if m["tipo"] in ("mensagem", "vazia") else f" ({m['tipo']})"
            quem = "ESCOLA" if chave(m["de"]) == chave(conta) else "PESSOA"
            print(f"     {m['quando']:%d/%m/%Y %H:%M} {quem}{marca}: {m['texto']}")
        print()
    print(f"Conversas na exportação: {len(conversas)} | ilegíveis: {ilegiveis} | sem resposta: {total} | já respondidas: {n['respondidas']}"
          f" | grupos ignorados: {n['grupos']} | sem mensagem de verdade: {n['sem_mensagem']}")
    if len(achadas) < total:
        print(f"Mostradas aqui: {len(achadas)} de {total}, pelos filtros --desde e --limite.")
    print("Horário de Brasília. A exportação é um retrato do dia em que foi gerada: antes de enviar, confira no"
          " aplicativo se alguém já respondeu.")
    sys.stdout.flush()
    for aviso in avisos:
        print("AVISO:", aviso, file=sys.stderr)


if __name__ == "__main__":
    main()
