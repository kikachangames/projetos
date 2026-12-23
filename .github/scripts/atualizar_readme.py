"""Gera os cards e atualiza as listas do README.md a partir de _data/projetos.yml.

O GitHub desenha bordas em toda tabela. Para ter 3 colunas sem bordas, cada
projeto vira uma imagem (capa + texto) em img/cards.
"""
import html
import io
import re
import unicodedata
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

RAIZ = Path(__file__).resolve().parents[2]
SITE = "https://kikachangames.github.io/projetos/"
CARDS = RAIZ / "img/cards"
FONTES = "/usr/share/fonts/truetype/dejavu/"
NEGRITO = ImageFont.truetype(FONTES + "DejaVuSans-Bold.ttf", 28)
NORMAL = ImageFont.truetype(FONTES + "DejaVuSans.ttf", 24)

LARGURA, ALTURA_CAPA, MARGEM = 480, 640, 18
LINHA_NOME, LINHA_TEXTO = 36, 34
FUNDO = "#1b1b1b"


def abrir_capa(url):
    # Imagens deste repositório são lidas direto do disco
    local = RAIZ / url.removeprefix(SITE)
    if not url.startswith("http") or (url.startswith(SITE) and local.is_file()):
        dados = local.read_bytes()
    else:
        with urllib.request.urlopen(url, timeout=60) as resposta:
            dados = resposta.read()
    capa = Image.open(io.BytesIO(dados)).convert("RGBA")
    fundo = Image.new("RGBA", capa.size, FUNDO)
    fundo.alpha_composite(capa)
    fundo = fundo.convert("RGB")
    # Capa inteira, sem cortes; o espaço que sobra recebe a própria capa desfocada
    tamanho = (LARGURA, ALTURA_CAPA)
    quadro = ImageOps.fit(fundo, tamanho).filter(ImageFilter.GaussianBlur(24))
    quadro = ImageEnhance.Brightness(quadro).enhance(0.6)
    inteira = ImageOps.contain(fundo, tamanho)
    quadro.paste(inteira, ((LARGURA - inteira.width) // 2, (ALTURA_CAPA - inteira.height) // 2))
    return quadro


def quebrar(texto):
    linhas = [""]
    for palavra in texto.split():
        tentativa = f"{linhas[-1]} {palavra}".strip()
        if linhas[-1] and NEGRITO.getlength(tentativa) > LARGURA - 2 * MARGEM:
            linhas.append(palavra)
        else:
            linhas[-1] = tentativa
    return linhas


def desenhar(projeto, capa, detalhes, linhas_nome):
    altura = ALTURA_CAPA + 2 * MARGEM + linhas_nome * LINHA_NOME + len(detalhes) * LINHA_TEXTO
    card = Image.new("RGBA", (LARGURA, altura), FUNDO)
    card.paste(capa, (0, 0))
    lapis = ImageDraw.Draw(card)
    y = ALTURA_CAPA + MARGEM
    for linha in quebrar(str(projeto["nome"])):
        lapis.text((LARGURA / 2, y), linha, font=NEGRITO, fill="white", anchor="ma")
        y += LINHA_NOME
    for linha in detalhes:
        lapis.text((LARGURA / 2, y), linha, font=NORMAL, fill="#d0d0d0", anchor="ma")
        y += LINHA_TEXTO
    mascara = Image.new("L", card.size, 0)
    ImageDraw.Draw(mascara).rounded_rectangle((0, 0, LARGURA - 1, altura - 1), 16, fill=255)
    card.putalpha(mascara)
    saida = io.BytesIO()
    card.save(saida, "WEBP", quality=85)
    return saida.getvalue()


def nome_arquivo(nome):
    sem_acento = unicodedata.normalize("NFKD", nome).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", sem_acento.lower()).strip("-") + ".webp"


def grade(projetos, mostrar_progresso, arquivos):
    # Todos os cards da seção ficam com a mesma altura
    linhas_nome = max((len(quebrar(str(p["nome"]))) for p in projetos), default=1)
    with ThreadPoolExecutor(8) as executor:
        capas = list(executor.map(lambda p: abrir_capa(str(p["imagem"])), projetos))
    itens = []
    for p, capa in zip(projetos, capas):
        detalhes = [f'Lançamento: {p["lancamento"]}']
        if mostrar_progresso:
            detalhes.insert(0, f'Progresso: {str(p["status"]).replace(".", ",")}%')
        arquivo = nome_arquivo(str(p["nome"]))
        if arquivo in arquivos:
            raise SystemExit(f"Dois projetos geram o mesmo arquivo: {arquivo}")
        arquivos[arquivo] = desenhar(p, capa, detalhes, linhas_nome)
        link = html.escape(str(p["link"]))
        alt = html.escape(" | ".join([str(p["nome"]), *detalhes]))
        itens.append(f'  <a href="{link}"><img src="img/cards/{arquivo}" width="32%" alt="{alt}"></a>')
    return "\n".join(['<p align="center">', *itens, "</p>"])


def substituir(texto, marcador, conteudo):
    inicio, fim = f"<!-- {marcador}:INICIO -->", f"<!-- {marcador}:FIM -->"
    if texto.count(inicio) != 1 or texto.count(fim) != 1:
        raise SystemExit(f"README.md precisa ter um único par de marcadores {marcador}")
    antes, resto = texto.split(inicio)
    if fim not in resto:
        raise SystemExit(f"Marcadores {marcador} fora de ordem no README.md")
    depois = resto.split(fim)[1]
    return f"{antes}{inicio}\n\n{conteudo}\n\n{fim}{depois}"


dados = yaml.safe_load((RAIZ / "_data/projetos.yml").read_text(encoding="utf-8"))
# Mesma ordem do site: sort por status (como texto) e depois reverse
andamento = sorted(dados.get("em_andamento") or [], key=lambda p: str(p["status"]))[::-1]
concluidas = dados.get("concluidas") or []

readme = RAIZ / "README.md"
texto = readme.read_text(encoding="utf-8")
arquivos = {}
texto = substituir(texto, "EM_ANDAMENTO", grade(andamento, True, arquivos))
texto = substituir(texto, "CONCLUIDAS", grade(concluidas, False, arquivos))

# Só grava depois que tudo deu certo
CARDS.mkdir(parents=True, exist_ok=True)
for antigo in CARDS.glob("*.webp"):
    if antigo.name not in arquivos:
        antigo.unlink()
for nome, conteudo in arquivos.items():
    (CARDS / nome).write_bytes(conteudo)
readme.write_text(texto, encoding="utf-8")
