"""
Fale - Desafio da Pronúncia (janela com tkinter + Pillow)

Aparece uma palavra e você fala a tradução no outro idioma, no microfone.
O jogo grava, transcreve, traduz de volta e compara. 3 erros e o jogo acaba.
Dois modos: Português -> Inglês e Inglês -> Português.
As palavras vêm do wordfreq e nunca se repetem.

Rodar:    python jogo_pronuncia_gui.py
Instalar: pip install wordfreq SpeechRecognition sounddevice numpy pillow

Organização do arquivo:
  1. Dados do jogo         níveis, modos, constantes
  2. Palavras e filtros    wordfreq, bloqueios, tradução, validação, recorde
  3. Áudio                 gravar e reconhecer a fala
  4. Desenho               cores, fontes e formas suaves com Pillow
  5. Componentes           Botao, Cartao e Gravador (microfone + barras)
  6. Telas                 a janela (App): início, jogo e fim
"""
import ctypes
import difflib
import json
import math
import os
import queue
import random
import re
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
import unicodedata
import urllib.parse
import urllib.request
from collections import deque

import numpy as np
import sounddevice as sd
import speech_recognition as sr
from PIL import Image, ImageDraw, ImageTk
from wordfreq import top_n_list

# =============================================================================
# 1. Dados do jogo
# =============================================================================
NIVEIS = {
    # pontos por acerto, faixa de frequência no wordfreq (quanto menor, mais comum),
    # tamanho da palavra e uma descrição curta para a tela inicial
    "fácil": {"pontos": 10, "faixa": (0, 2500), "tamanho": (3, 5), "descricao": "frases curtas"},
    "médio": {"pontos": 20, "faixa": (2500, 9000), "tamanho": (4, 8), "descricao": "frases do dia a dia"},
    "difícil": {"pontos": 30, "faixa": (9000, 30000), "tamanho": (7, 14), "descricao": "frases longas"},
}

# Frases do dia a dia (português, inglês). Frase em vez de palavra solta:
# palavra solta tem sinônimos, frase tem um sentido só (dica do professor).
FRASES = {
    "fácil": [
        ("bom dia", "good morning"),
        ("boa noite", "good night"),
        ("muito obrigado", "thank you very much"),
        ("eu estou com fome", "I'm hungry"),
        ("eu estou cansado", "I'm tired"),
        ("como você está", "how are you"),
        ("até amanhã", "see you tomorrow"),
        ("eu te amo", "I love you"),
        ("qual é o seu nome", "what's your name"),
        ("eu gosto de café", "I like coffee"),
    ],
    "médio": [
        ("onde fica o banheiro", "where is the bathroom"),
        ("que horas são", "what time is it"),
        ("eu não entendo", "I don't understand"),
        ("você pode me ajudar", "can you help me"),
        ("eu moro no Brasil", "I live in Brazil"),
        ("quanto custa isso", "how much is this"),
        ("eu estou atrasado", "I'm late"),
        ("vamos para casa", "let's go home"),
        ("eu preciso de água", "I need water"),
        ("está muito quente hoje", "it's very hot today"),
    ],
    "difícil": [
        ("eu vou para a escola amanhã", "I'm going to school tomorrow"),
        ("você pode falar mais devagar", "can you speak more slowly"),
        ("eu gosto de jogar videogame", "I like to play video games"),
        ("minha mãe está fazendo o jantar", "my mother is making dinner"),
        ("eu esqueci meu celular em casa", "I forgot my phone at home"),
        ("nós vamos ao cinema no sábado", "we're going to the movies on Saturday"),
        ("eu aprendo inglês todos os dias", "I learn English every day"),
        ("qual é a sua comida favorita", "what's your favorite food"),
        ("eu acordo cedo para estudar", "I wake up early to study"),
        ("o ônibus está muito cheio", "the bus is very full"),
    ],
}
SEMELHANCA_MINIMA = 0.8  # 0 a 1: quanto a frase falada precisa parecer com a certa
MODOS = {
    # rótulo, idioma em que o jogador fala e código usado pelo reconhecimento de voz
    "pt-en": {"rotulo": "Português → Inglês", "fala": "inglês", "codigo": "en-US"},
    "en-pt": {"rotulo": "Inglês → Português", "fala": "português", "codigo": "pt-BR"},
}
MAX_ERROS = 3
SEGUNDOS_GRAVACAO = 5  # frases precisam de mais tempo que palavras
TAXA_AMOSTRAGEM = 16000
CUSTO_DICA = 5
ARQUIVO_RECORDE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "recorde.json")

# =============================================================================
# 2. Palavras e filtros
# =============================================================================
# Palavras funcionais que não servem como desafio
STOPWORDS = set("""
the and for are but not you all any can had her was one our out day get has him his how man new now old see two way
who boy did its let put say she too use that with have this will your from they know want been good much some time
very when come here just like long make many more only over such take than them well were what where which while
would about after again also because before being below between both could does doing down during each few further
into most other same should their there these those through under until above against once then
yes off own nor why myself yourself himself herself itself ourselves themselves whom whose
""".split())

# Palavrões: palavras exatas (curtas demais para bloquear por pedaço: "ass" bloquearia "class")
PALAVROES_EXATOS = set("""
dick pussy ass but butt asshole cum tit tits boob boobs cock bitch slut whore damn hell crap piss sex sexy porn penis
vagina nude naked kill rape drug drugs gay nigga nigger fag
""".split())
# Palavrões: raízes seguras, bloqueadas em qualquer parte da palavra (fucking, bullshit...)
RAIZES_PALAVROES = (
    "fuck", "shit", "bitch", "cunt", "nigg", "fag", "porn", "rape", "slut", "whore",
    "dick", "pussy", "cock", "dildo", "penis", "vagina", "asshole", "bastard",
)
PALAVROES_PT = set("porra caralho merda puta buceta pinto bunda cu foda fodase foder".split())

# Temas polêmicos ou sensíveis para um jogo de aula. Na dúvida, bloqueia.
PALAVRAS_SENSIVEIS = set("""
abortion abort pregnant pregnancy sexual gender transgender
god gods jesus christ christian christians christianity allah church bible islam muslim muslims jewish jew jews
satan devil hell heaven religion pope priest
trump biden nazi nazis hitler communist communism democrat republican election elections government president
politics political terrorist terrorism
murder gun guns weapon weapons bomb war wars shoot shot shooting dead death die dying suicide blood violence
attack terror
cocaine weed alcohol beer drunk cigarette cigarettes
cancer disease funeral
race races racial racist slave slaves black white
crime prison police abuse victim
""".split())
# Raízes sensíveis seguras: não aparecem dentro de palavras inocentes
RAIZES_SENSIVEIS = (
    "abort", "suicid", "terror", "nazi", "racis", "murder", "genocid", "massacre", "homicid", "cocain",
    "heroin", "alcohol", "pregnan", "sexu", "religio", "politic", "islam", "muslim", "violen", "weapon", "govern",
)
PALAVRAS_SENSIVEIS_PT = set("""
aborto deus deuses igreja biblia jesus satanas diabo demonio religiao papa padre
morte morto morrer matar assassinato arma armas guerra bomba tiro sangue violencia ataque suicidio terror terrorista
droga drogas cocaina maconha alcool cerveja bebado cigarro
cancer doenca funeral
raca racista escravo escrava preto branco
crime prisao preso policia abuso vitima
sexo sexual genero gravida gravidez
nazista presidente governo politica eleicao comunista
""".split())


def normalizar(texto):
    """minúsculas e sem acentos, para comparar com justiça."""
    texto = texto.lower().strip()
    return "".join(c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn")


def formas(palavra):
    """A palavra e o singular dela (guns -> gun), para a lista exata pegar plurais."""
    sem_s = palavra[:-1] if palavra.endswith("s") else palavra
    sem_es = palavra[:-2] if palavra.endswith("es") else palavra
    return {palavra, sem_s, sem_es}


def bloqueada_en(palavra):
    """True se a palavra inglesa é palavrão ou tema sensível."""
    p = palavra.lower()
    if formas(p) & (PALAVROES_EXATOS | PALAVRAS_SENSIVEIS):
        return True
    return any(raiz in p for raiz in RAIZES_PALAVROES + RAIZES_SENSIVEIS)


def bloqueada_pt(palavra):
    """True se a palavra portuguesa é palavrão ou tema sensível."""
    return bool(formas(normalizar(palavra)) & (PALAVROES_PT | PALAVRAS_SENSIVEIS_PT))


def bloqueada(palavra):
    return bloqueada_en(palavra) or bloqueada_pt(palavra)


def censurar(texto, esta_bloqueada):
    """Troca por *** cada palavra bloqueada do texto."""
    return re.sub(r"\w+", lambda m: "***" if esta_bloqueada(m.group()) else m.group(), texto)


def traduzir(texto, origem, destino):
    """Tradução pelo endpoint público do Google (a lib googletrans está quebrada)."""
    url = (
        "https://translate.googleapis.com/translate_a/single?client=gtx&dt=t"
        f"&sl={origem}&tl={destino}&q={urllib.parse.quote(texto)}"
    )
    dados = json.loads(urllib.request.urlopen(url, timeout=8).read())
    return "".join(parte[0] for parte in dados[0] if parte[0])


def traducoes_aceitas(palavra, origem, destino):
    """Todas as traduções que o Google conhece para a palavra (principal + sinônimos do dicionário)."""
    url = (
        "https://translate.googleapis.com/translate_a/single?client=gtx&dt=t&dt=bd"
        f"&sl={origem}&tl={destino}&q={urllib.parse.quote(palavra)}"
    )
    try:
        dados = json.loads(urllib.request.urlopen(url, timeout=8).read())
    except Exception:
        return set()
    aceitas = {normalizar(parte[0]) for parte in dados[0] if parte[0]}
    if len(dados) > 1 and isinstance(dados[1], list):
        for classe in dados[1]:  # cada classe gramatical: [nome, [traduções], ...]
            if isinstance(classe, list) and len(classe) > 1 and isinstance(classe[1], list):
                aceitas |= {normalizar(t) for t in classe[1] if isinstance(t, str)}
    return aceitas


ARTIGOS = {"a", "an", "the", "o", "os", "as", "um", "uma", "uns", "umas", "to"}


def sem_artigo(texto):
    """'the cat' -> 'cat', 'o gato' -> 'gato', 'to run' -> 'run'."""
    partes = normalizar(texto).split()
    while len(partes) > 1 and partes[0] in ARTIGOS:
        partes.pop(0)
    return " ".join(partes)


def montar_lista(nivel):
    """Palavras candidatas do nível: alfabéticas, ASCII, no tamanho certo, sem bloqueadas."""
    config = NIVEIS[nivel]
    inicio, fim = config["faixa"]
    minimo, maximo = config["tamanho"]
    palavras = [
        p for p in top_n_list("en", fim)[inicio:]
        if p.isascii() and p.isalpha() and minimo <= len(p) <= maximo
        and p not in STOPWORDS and not bloqueada_en(p)
    ]
    random.shuffle(palavras)
    return palavras


LISTAS = {nivel: random.sample(FRASES[nivel], len(FRASES[nivel])) for nivel in NIVEIS}
USADAS = set()  # palavras já sorteadas: vale entre partidas e entre modos
TRAVA_LISTAS = threading.Lock()


def validar_palavra(en):
    """Devolve a tradução em português se a palavra é boa para o jogo, senão None."""
    pt = traduzir(en, "en", "pt").lower().strip()
    if not pt.isalpha() or normalizar(pt) == en or bloqueada_pt(pt):
        return None  # mais de uma palavra, igual ao inglês (fácil demais) ou bloqueada
    if traduzir(pt, "pt", "en").lower().strip() != en:
        return None  # ambígua: a volta não dá a mesma palavra, seria injusto
    return pt


def limpar(texto):
    """minúsculas, sem acento, sem pontuação e sem espaços repetidos."""
    return " ".join(re.sub(r"[^\w\s]", "", normalizar(texto)).split())


def parecidas(a, b):
    """True se as frases são quase iguais (tolera um errinho do reconhecimento)."""
    return difflib.SequenceMatcher(None, limpar(a), limpar(b)).ratio() >= SEMELHANCA_MINIMA


def buscar_palavra(nivel):
    """Sorteia a próxima frase do nível e devolve (pt, en). Só repete depois de usar todas."""
    with TRAVA_LISTAS:
        if not LISTAS[nivel]:
            LISTAS[nivel] = random.sample(FRASES[nivel], len(FRASES[nivel]))
        return LISTAS[nivel].pop()


def buscar_palavra_antiga(nivel):
    """(não usada) versão com palavras soltas do wordfreq."""
    falhas = 0
    while True:
        with TRAVA_LISTAS:
            en = LISTAS[nivel].pop()
            if en in USADAS:
                continue
            USADAS.add(en)
        try:
            pt = validar_palavra(en)
        except Exception:
            falhas += 1
            if falhas >= 3:  # provavelmente sem internet
                raise
            continue
        falhas = 0
        if pt:
            return pt, en


def ler_recorde():
    try:
        with open(ARQUIVO_RECORDE, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {"nome": "-", "pontos": 0}


def salvar_recorde(nome, pontos):
    with open(ARQUIVO_RECORDE, "w", encoding="utf-8") as f:
        json.dump({"nome": nome, "pontos": pontos}, f, ensure_ascii=False)


# =============================================================================
# 3. Áudio
# =============================================================================
RECONHECEDOR = sr.Recognizer()


def gravar_audio(ao_receber_nivel):
    """Grava do microfone. Chama ao_receber_nivel(0 a 1) a cada pedaço, para as barras de volume."""
    pedacos = []

    def ao_receber(dados, quadros, tempo, status):
        pedacos.append(dados.copy())
        volume = float(np.sqrt(np.mean(dados.astype("float32") ** 2)))
        ao_receber_nivel(min(1.0, (volume / 2500) ** 0.6))  # curva suave: voz baixa também aparece

    with sd.InputStream(samplerate=TAXA_AMOSTRAGEM, channels=1, dtype="int16", blocksize=1024, callback=ao_receber):
        time.sleep(SEGUNDOS_GRAVACAO)
    return sr.AudioData(np.concatenate(pedacos).tobytes(), TAXA_AMOSTRAGEM, 2)


def reconhecer(audio, codigo_idioma):
    """Texto falado em minúsculas, ou None se não deu para entender."""
    try:
        return RECONHECEDOR.recognize_google(audio, language=codigo_idioma).lower()
    except sr.UnknownValueError:
        return None


# =============================================================================
# 4. Desenho: uma rampa neutra escura e um único acento
# =============================================================================
BG = "#111112"
CARD = "#18181a"
RAISED = "#222224"
HOVER = "#2c2c2f"
SELECTED = "#323236"
LINE = "#2a2a2e"
FAINT = "#3a3a3e"
TEXT = "#ededed"
TEXT_2 = "#a1a1a6"
MUTED = "#85858b"
ACCENT = "#ec7a52"
ACCENT_HOVER = "#f28d68"
ON_ACCENT = "#151515"
RED = "#e5484d"
GREEN = "#4cc38a"

# As fontes são escolhidas quando a janela abre (cada versão do Windows tem as suas)
FONTE_TITULO = FONTE_TEXTO = FONTE_MONO = FONTE_ICONES = "TkDefaultFont"
ICONE_MICROFONE = ""
SUPERAMOSTRAGEM = 4  # desenha 4x maior e reduz: as bordas ficam suaves
NUM_BARRAS = 60

_formas_prontas = {}


def escolher_fontes():
    global FONTE_TITULO, FONTE_TEXTO, FONTE_MONO, FONTE_ICONES
    existentes = set(tkfont.families())
    primeira = lambda *nomes: next((n for n in nomes if n in existentes), nomes[-1])
    FONTE_TITULO = primeira("Segoe UI Variable Display", "Segoe UI")
    FONTE_TEXTO = primeira("Segoe UI Variable Text", "Segoe UI")
    FONTE_MONO = primeira("Cascadia Mono", "Consolas")
    FONTE_ICONES = primeira("Segoe Fluent Icons", "Segoe MDL2 Assets")


def rgb(cor, alfa=255):
    cor = cor.lstrip("#")
    return tuple(int(cor[i:i + 2], 16) for i in (0, 2, 4)) + (alfa,)


def misturar(cor_a, cor_b, t):
    """Cor intermediária entre duas cores (t de 0 a 1)."""
    a, b = rgb(cor_a), rgb(cor_b)
    return "#%02x%02x%02x" % tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))


def forma(chave, largura, altura, desenhar):
    """Desenha a forma com Pillow em tamanho 4x, reduz, e guarda para reaproveitar."""
    if chave not in _formas_prontas:
        imagem = Image.new("RGBA", (largura * SUPERAMOSTRAGEM, altura * SUPERAMOSTRAGEM), (0, 0, 0, 0))
        desenhar(ImageDraw.Draw(imagem), SUPERAMOSTRAGEM)
        _formas_prontas[chave] = ImageTk.PhotoImage(imagem.resize((largura, altura), Image.LANCZOS))
    return _formas_prontas[chave]


def retangulo(largura, altura, raio, cor, borda=None):
    def desenhar(d, s):
        d.rounded_rectangle((0, 0, largura * s - 1, altura * s - 1), raio * s, fill=rgb(cor),
                            outline=rgb(borda) if borda else None, width=s if borda else 0)
    return forma(("ret", largura, altura, raio, cor, borda), largura, altura, desenhar)


def circulo(diametro, cor, alfa=255):
    def desenhar(d, s):
        d.ellipse((0, 0, diametro * s - 1, diametro * s - 1), fill=rgb(cor, alfa))
    return forma(("circ", diametro, cor, alfa), diametro, diametro, desenhar)


def circulo_girando(diametro, angulo):
    """Círculo com um arco de acento que gira: o indicador de 'processando'."""
    def desenhar(d, s):
        caixa = (2 * s, 2 * s, diametro * s - 2 * s, diametro * s - 2 * s)
        d.ellipse((0, 0, diametro * s - 1, diametro * s - 1), fill=rgb(RAISED))
        d.arc(caixa, 0, 360, fill=rgb(FAINT), width=3 * s)
        d.arc(caixa, angulo, angulo + 90, fill=rgb(ACCENT), width=3 * s)
    return forma(("giro", diametro, angulo), diametro, diametro, desenhar)


# =============================================================================
# 5. Componentes
# =============================================================================
class Botao(tk.Canvas):
    """Botão de cantos suaves. primario = cor de acento; selecionar() põe borda de acento."""

    def __init__(self, pai, texto, ao_clicar, largura, altura=44, primario=False, tamanho=11, negrito=False):
        super().__init__(pai, width=largura, height=altura, bg=pai["bg"], highlightthickness=0)
        self.largura, self.altura, self.ao_clicar, self.primario = largura, altura, ao_clicar, primario
        self.ativo, self.sobre, self.selecionado = True, False, False
        self.fundo = self.create_image(0, 0, anchor="nw")
        self.texto = self.create_text(largura / 2, altura / 2, text=texto,
                                      font=(FONTE_TEXTO, tamanho, "bold" if negrito else "normal"))
        self.bind("<Enter>", lambda e: self._mouse(True))
        self.bind("<Leave>", lambda e: self._mouse(False))
        self.bind("<ButtonRelease-1>", self._soltar)
        self.pintar()

    def _mouse(self, sobre):
        self.sobre = sobre
        self.pintar()

    def _soltar(self, evento):
        dentro = 0 <= evento.x < self.largura and 0 <= evento.y < self.altura
        if self.ativo and dentro:
            self.ao_clicar()

    def habilitar(self, sim):
        self.ativo = sim
        self.pintar()

    def selecionar(self, sim):
        self.selecionado = sim
        self.pintar()

    def pintar(self):
        if not self.ativo:
            cor, borda, letra = CARD, LINE, FAINT
        elif self.primario:
            cor, borda, letra = (ACCENT_HOVER if self.sobre else ACCENT), None, ON_ACCENT
        else:
            cor = SELECTED if self.selecionado else (HOVER if self.sobre else RAISED)
            borda = ACCENT if self.selecionado else LINE
            letra = TEXT
        self.itemconfig(self.fundo, image=retangulo(self.largura, self.altura, 10, cor, borda))
        self.itemconfig(self.texto, fill=letra)
        self.config(cursor="hand2" if self.ativo else "")


class Cartao(tk.Canvas):
    """Cartão de cantos suaves. Ponha o conteúdo em self.corpo: a altura acompanha sozinha."""

    MARGEM = 6  # o corpo fica um pouco para dentro, para não vazar pelos cantos arredondados

    def __init__(self, pai, raio=16, cor=CARD):
        super().__init__(pai, bg=pai["bg"], highlightthickness=0, height=20)
        self.raio, self.cor, self.borda = raio, cor, LINE
        self.fundo = self.create_image(0, 0, anchor="nw")
        self.corpo = tk.Frame(self, bg=cor)
        self.janela = self.create_window(self.MARGEM, self.MARGEM, anchor="nw", window=self.corpo)
        self.bind("<Configure>", self._mudou_largura)
        self.corpo.bind("<Configure>", self._mudou_altura)

    def _mudou_largura(self, evento):
        self.itemconfig(self.janela, width=max(1, evento.width - 2 * self.MARGEM))
        self.pintar()

    def _mudou_altura(self, evento):
        self.config(height=evento.height + 2 * self.MARGEM)
        self.pintar()

    def pintar(self):
        largura, altura = self.winfo_width(), self.winfo_height()
        if largura > 20 and altura > 20:
            self.itemconfig(self.fundo, image=retangulo(largura, altura, self.raio, self.cor, self.borda))

    def definir_borda(self, cor):
        self.borda = cor
        self.pintar()


class Gravador(tk.Canvas):
    """Microfone circular, barras de volume ao vivo e a linha de estado embaixo.

    estado: parado, contagem (3-2-1), gravando ou ocupado (círculo girando).
    """

    ALTURA, DIAMETRO, CENTRO_Y, STATUS_Y = 224, 88, 84, 184

    def __init__(self, pai, ao_clicar):
        super().__init__(pai, height=self.ALTURA, bg=pai["bg"], highlightthickness=0)
        self.estado, self.numero, self.largura = "parado", 0, 600
        self.sobre, self.halo, self.angulo = False, 0.0, 0
        self.pulsar, self.cor_status = False, MUTED
        self.fonte_calma = tkfont.Font(family=FONTE_TITULO, size=15)
        self.fonte_forte = tkfont.Font(family=FONTE_TITULO, size=17, weight="bold")

        self.fundo = self.create_image(0, 0, anchor="nw")
        self.halo_fora = self.create_image(0, 0, state="hidden")
        self.halo_dentro = self.create_image(0, 0, state="hidden")
        self.botao = self.create_image(0, 0, tags="microfone")
        self.icone = self.create_text(0, 0, text=ICONE_MICROFONE, font=(FONTE_ICONES, 22), fill=ON_ACCENT, tags="microfone")
        self.numero_txt = self.create_text(0, 0, font=(FONTE_TITULO, 30, "bold"), fill=ON_ACCENT, tags="microfone", state="hidden")
        self.ponto_halo = self.create_image(0, 0, state="hidden")
        self.ponto = self.create_image(0, 0)
        self.status = self.create_text(0, 0, anchor="w", font=self.fonte_calma)

        self.tag_bind("microfone", "<Enter>", lambda e: self._mouse(True))
        self.tag_bind("microfone", "<Leave>", lambda e: self._mouse(False))
        self.tag_bind("microfone", "<ButtonRelease-1>", lambda e: ao_clicar())
        self.bind("<Configure>", self._mudou_tamanho)
        self.definir_status("", MUTED)

    def _mouse(self, sobre):
        self.sobre = sobre
        self.config(cursor="hand2" if sobre and self.estado == "parado" else "")

    def _mudou_tamanho(self, evento):
        self.largura = evento.width
        self.itemconfig(self.fundo, image=retangulo(self.largura, self.ALTURA, 16, CARD, LINE))
        for item in (self.halo_fora, self.halo_dentro, self.botao, self.icone, self.numero_txt):
            self.coords(item, self.largura / 2, self.CENTRO_Y)
        self._centralizar_status()

    def definir_status(self, mensagem, cor, pulsar=False):
        """Mensagem curta com um ponto da mesma cor. pulsar = o ponto pulsa (usado em 'Fale agora')."""
        forte = cor not in (MUTED, TEXT_2)
        self.itemconfig(self.status, text=mensagem, fill=cor, font=self.fonte_forte if forte else self.fonte_calma)
        self.itemconfig(self.ponto, image=circulo(8, cor), state="normal" if mensagem else "hidden")
        self.cor_status, self.pulsar = cor, pulsar
        if not pulsar:
            self.itemconfig(self.ponto_halo, state="hidden")
        self._centralizar_status()

    def _centralizar_status(self):
        largura_texto = self.fonte_forte.measure(self.itemcget(self.status, "text"))
        x = self.largura / 2 - (20 + largura_texto) / 2
        for item in (self.ponto, self.ponto_halo):
            self.coords(item, x + 6, self.STATUS_Y)
        self.coords(self.status, x + 20, self.STATUS_Y)

    def desenhar(self, niveis, volume_agora):
        """Um quadro da animação (chamado ~30 vezes por segundo)."""
        gravando = self.estado == "gravando"
        self._desenhar_halo(gravando, volume_agora)
        self._desenhar_botao()
        self._desenhar_barras(niveis, gravando)
        if self.pulsar:  # ponto que pulsa uma vez por segundo
            t = (math.sin(time.monotonic() * 2 * math.pi) + 1) / 2
            self.itemconfig(self.ponto, image=circulo(8 + round(4 * t), self.cor_status))
            self.itemconfig(self.ponto_halo, state="normal", image=circulo(20, self.cor_status, round(20 + 50 * t)))

    def _desenhar_halo(self, gravando, volume_agora):
        # o halo cresce com a voz, suavizado para não tremer
        self.halo += ((volume_agora if gravando else 0.0) - self.halo) * 0.35
        if gravando:
            self.itemconfig(self.halo_dentro, state="normal",
                            image=circulo(self.DIAMETRO + 2 * round(self.halo * 16), ACCENT, 56))
            self.itemconfig(self.halo_fora, state="normal",
                            image=circulo(self.DIAMETRO + 2 * round(self.halo * 34) + 8, ACCENT, 22))
        else:
            self.itemconfig(self.halo_dentro, state="hidden")
            self.itemconfig(self.halo_fora, state="hidden")

    def _desenhar_botao(self):
        if self.estado == "ocupado":
            self.angulo = (self.angulo + 15) % 360
            self.itemconfig(self.botao, image=circulo_girando(self.DIAMETRO, self.angulo))
        else:
            cor = ACCENT_HOVER if self.sobre and self.estado == "parado" else ACCENT
            self.itemconfig(self.botao, image=circulo(self.DIAMETRO, cor))
        self.itemconfig(self.icone, state="normal" if self.estado in ("parado", "gravando") else "hidden")
        self.itemconfig(self.numero_txt, state="normal" if self.estado == "contagem" else "hidden",
                        text=str(self.numero))

    def _desenhar_barras(self, niveis, gravando):
        # a barra mais recente fica perto do botão; as antigas vão se afastando
        self.delete("barras")
        inicio, passo, largura_barra, altura_max = 84, 6, 3, 52
        quantas = max(0, int((self.largura / 2 - 28 - inicio) / passo))
        recentes = list(niveis)[-quantas:][::-1] if quantas else []
        meio = self.largura / 2
        for k in range(quantas):
            volume = recentes[k] if (gravando and k < len(recentes)) else 0
            altura = max(3, volume * altura_max)
            cor = FAINT
            if volume:
                cor = misturar(FAINT, ACCENT, min(1.0, volume * 1.5) * (1 - 0.65 * k / max(1, quantas)))
            dx = inicio + k * passo
            for x in (meio + dx, meio - dx - largura_barra):
                self.create_rectangle(x, self.CENTRO_Y - altura / 2, x + largura_barra, self.CENTRO_Y + altura / 2,
                                      fill=cor, outline="", tags="barras")


# =============================================================================
# 6. Telas
# =============================================================================
class App(tk.Tk):
    def __init__(self):
        super().__init__()
        escolher_fontes()
        self.title("Fale - Desafio da Pronúncia")
        self.configure(bg=BG)
        self.geometry("720x860")
        self.minsize(720, 860)
        self.escurecer_barra_de_titulo()
        self.eventos = queue.Queue()  # as threads só colocam avisos aqui; a janela é quem lê
        self.tela_atual = "inicio"
        self.frame = None
        self.partida = 0  # muda a cada partida: descarta avisos e animações da anterior
        self.jogador = ""
        self.modo = "pt-en"
        self.volume_mic = 0.0
        self.bind("<space>", self.ao_apertar_espaco)
        self.after(50, self.processar_eventos)
        self.tela_inicio()

    # --- infraestrutura ---
    def escurecer_barra_de_titulo(self):
        """Barra de título do Windows escura, da cor do fundo. Se falhar, só fica clara."""
        try:
            self.update_idletasks()
            janela = ctypes.windll.user32.GetParent(self.winfo_id())
            cor_bgr = int(BG[5:7] + BG[3:5] + BG[1:3], 16)  # o Windows usa BGR
            for atributo, valor in ((20, 1), (35, cor_bgr)):
                ctypes.windll.dwmapi.DwmSetWindowAttribute(janela, atributo, ctypes.byref(ctypes.c_int(valor)), 4)
        except Exception:
            pass

    def processar_eventos(self):
        """Threads não mexem na janela. Elas colocam um aviso na fila e esta função executa na thread certa."""
        while not self.eventos.empty():
            funcao, argumentos = self.eventos.get()
            funcao(*argumentos)
        self.after(50, self.processar_eventos)

    def enviar(self, funcao, *argumentos):
        self.eventos.put((funcao, argumentos))

    def transicao_cor(self, aplicar, de, para, ms=180, passos=6):
        """Muda uma cor aos poucos (começa rápido e desacelera)."""
        def passo(i):
            try:
                aplicar(misturar(de, para, 1 - (1 - i / passos) ** 2))
            except tk.TclError:
                return  # a tela já foi trocada
            if i < passos:
                self.after(ms // passos, passo, i + 1)
        passo(0)

    def nova_tela(self):
        if self.frame:
            self.frame.destroy()
        self.frame = tk.Frame(self, bg=BG)
        self.frame.pack(fill="both", expand=True, padx=32, pady=28)
        return self.frame

    def rotulo(self, pai, texto="", tamanho=11, cor=TEXT, negrito=False, mono=False, titulo=False, **extra):
        familia = FONTE_MONO if mono else (FONTE_TITULO if titulo else FONTE_TEXTO)
        return tk.Label(pai, text=texto, fg=cor, bg=pai["bg"], font=(familia, tamanho, "bold" if negrito else "normal"), **extra)

    # --- tela inicial ---
    def tela_inicio(self):
        self.tela_atual = "inicio"
        f = self.nova_tela()
        self.rotulo(f, "Fale", 44, ACCENT, negrito=True, titulo=True).pack(anchor="w")
        self.rotulo(f, "Desafio da pronúncia", 16, TEXT_2, titulo=True).pack(anchor="w")
        recorde = ler_recorde()
        texto = f"recorde  {recorde['pontos']} pts  ·  {recorde['nome']}" if recorde["pontos"] else "nenhum recorde ainda"
        self.rotulo(f, texto, 10, MUTED, mono=True).pack(anchor="w", pady=(8, 24))

        self._desenhar_regras(f)

        self.rotulo(f, "Seu nome", 10, TEXT_2).pack(anchor="w", pady=(20, 8))
        campo = Cartao(f, raio=10, cor=RAISED)
        campo.pack(anchor="w")
        self.campo_nome = tk.Entry(campo.corpo, width=26, font=(FONTE_TEXTO, 12), bg=RAISED, fg=TEXT,
                                   insertbackground=TEXT, relief="flat", highlightthickness=0)
        self.campo_nome.pack(padx=12, pady=6)
        self.campo_nome.insert(0, self.jogador)

        self.rotulo(f, "Modo", 10, TEXT_2).pack(anchor="w", pady=(20, 8))
        linha = tk.Frame(f, bg=BG)
        linha.pack(fill="x")
        self.botoes_modo = {}
        for i, (chave, modo) in enumerate(MODOS.items()):
            botao = Botao(linha, modo["rotulo"], lambda c=chave: self.escolher_modo(c), largura=318)
            botao.pack(side="left", padx=(0 if i == 0 else 20, 0))
            self.botoes_modo[chave] = botao
        self.escolher_modo(self.modo)

        self.rotulo(f, "Nível", 10, TEXT_2).pack(anchor="w", pady=(20, 8))
        linha = tk.Frame(f, bg=BG)
        linha.pack(fill="x")
        for i, (nivel, config) in enumerate(NIVEIS.items()):
            coluna = tk.Frame(linha, bg=BG)
            coluna.pack(side="left", padx=(0 if i == 0 else 16, 0))
            Botao(coluna, f"{nivel}   +{config['pontos']}", lambda n=nivel: self.iniciar_jogo(n),
                  largura=208, altura=48, primario=True, tamanho=12, negrito=True).pack()
            self.rotulo(coluna, config["descricao"], 9, MUTED).pack(anchor="w", pady=(6, 0))

    def _desenhar_regras(self, pai):
        cartao = Cartao(pai)
        cartao.pack(fill="x")
        self.rotulo(cartao.corpo, "Como jogar", 11, TEXT_2).pack(anchor="w", padx=20, pady=(16, 8))
        passos = [
            "Escolha o modo e o nível.",
            "Uma frase aparece. Diga a tradução dela no outro idioma.",
            f"Aperte Espaço ou o microfone e fale em até {SEGUNDOS_GRAVACAO} segundos.",
            f"Acertos seguidos dão combo. A dica custa {CUSTO_DICA} pontos.",
            f"Você tem {MAX_ERROS} vidas ♥ e cada erro tira uma.",
        ]
        for numero, passo in enumerate(passos, 1):
            linha = tk.Frame(cartao.corpo, bg=CARD)
            linha.pack(fill="x", padx=20, pady=3)
            self.rotulo(linha, str(numero), 11, ACCENT, mono=True, width=3, anchor="w").pack(side="left")
            self.rotulo(linha, passo, 11).pack(side="left")
        tk.Frame(cartao.corpo, bg=CARD, height=13).pack()

    def escolher_modo(self, chave):
        self.modo = chave
        for k, botao in self.botoes_modo.items():
            botao.selecionar(k == chave)

    # --- jogo ---
    def iniciar_jogo(self, nivel):
        self.jogador = self.campo_nome.get().strip() or "Jogador"
        self.nivel = nivel
        self.pontos = self.erros = self.sequencia = self.acertos = 0
        self.pontos_na_tela = 0
        self.ocupado = True  # True enquanto não dá para gravar
        self.proxima = None  # palavra já buscada, esperando a vez: (pt, en)
        self.buscando = self.esperando_palavra = False
        self.dica_usada = True
        self.partida += 1
        self.niveis_volume = deque([0.0] * NUM_BARRAS, maxlen=NUM_BARRAS)
        self.tela_atual = "jogo"
        self.palavra = None
        modo = MODOS[self.modo]

        f = self.nova_tela()
        topo = tk.Frame(f, bg=BG)
        topo.pack(fill="x")
        self.coracoes = [self.rotulo(topo, "♥", 22, RED) for _ in range(MAX_ERROS)]
        for coracao in self.coracoes:
            coracao.pack(side="left", padx=(0, 6))
        self.rotulo_pontos = self.rotulo(topo, "", 18, negrito=True, mono=True)
        self.rotulo_pontos.pack(side="right")
        self.rotulo_combo = self.rotulo(topo, "", 11, ACCENT, mono=True)
        self.rotulo_combo.pack(side="right", padx=(0, 16))
        resumo = f"{modo['rotulo'].lower()}  ·  nível {nivel}  ·  +{NIVEIS[nivel]['pontos']} por acerto"
        self.rotulo(f, resumo, 10, MUTED, mono=True).pack(anchor="w", pady=(8, 16))

        self.cartao_palavra = Cartao(f)
        self.cartao_palavra.pack(fill="x")
        corpo = self.cartao_palavra.corpo
        self.rotulo(corpo, f"Diga em {modo['fala']}", 11, TEXT_2).pack(pady=(24, 0))
        caixa = tk.Frame(corpo, bg=CARD, height=72)  # altura fixa: o cartão não pula quando o texto muda
        caixa.pack(fill="x", pady=(4, 0))
        caixa.pack_propagate(False)
        self.rotulo_palavra = self.rotulo(caixa, "", 42, negrito=True, titulo=True)
        self.rotulo_palavra.pack(expand=True)
        self.rotulo_dica = self.rotulo(corpo, " ", 11, ACCENT, mono=True)
        self.rotulo_dica.pack(pady=(0, 20))

        self.gravador = Gravador(f, self.ao_gravar)
        self.gravador.pack(fill="x", pady=(16, 0))
        self.rotulo_detalhe = self.rotulo(f, "", 11, TEXT_2, justify="center", height=2)
        self.rotulo_detalhe.pack(pady=(12, 0))
        self.botao_dica = Botao(f, f"Dica  −{CUSTO_DICA}", self.ao_pedir_dica, largura=140)
        self.botao_dica.pack(pady=(8, 0))

        self.atualizar_placar()
        self.buscar_adiante()
        self.proxima_palavra()
        self.quadro(self.partida)

    def quadro(self, partida):
        """Anima o gravador ~30 vezes por segundo, enquanto esta partida está na tela."""
        if partida != self.partida:
            return
        if self.gravador.estado == "gravando":
            self.niveis_volume.append(self.volume_mic)
        try:
            self.gravador.desenhar(self.niveis_volume, self.volume_mic)
        except tk.TclError:
            return
        self.after(33, self.quadro, partida)

    def atualizar_placar(self):
        for i, coracao in enumerate(self.coracoes):
            if i < self.erros and coracao.cget("text") == "♥":  # coração recém-perdido apaga aos poucos
                coracao.config(text="♡")
                self.transicao_cor(lambda c, h=coracao: h.config(fg=c), RED, FAINT, 400)
        self.rotulo_combo.config(text=f"combo x{self.sequencia}" if self.sequencia > 1 else "")
        self.animar_pontos(self.pontos_na_tela)

    def animar_pontos(self, valor, passos=8):
        """O número sobe até o valor novo em vez de pular."""
        if valor == self.pontos or passos == 0:
            self.pontos_na_tela = self.pontos
        else:
            self.pontos_na_tela = valor + round((self.pontos - valor) / passos)
        try:
            self.rotulo_pontos.config(text=f"{self.pontos_na_tela} pts")
        except tk.TclError:
            return
        if self.pontos_na_tela != self.pontos:
            self.after(30, self.animar_pontos, self.pontos_na_tela, passos - 1)

    # --- busca de palavras: sempre uma à frente, para o jogador não esperar ---
    def buscar_adiante(self):
        if self.buscando or self.proxima:
            return
        self.buscando = True
        partida, nivel = self.partida, self.nivel

        def trabalho():  # roda em outra thread: usa a rede
            try:
                self.enviar(self.palavra_chegou, partida, buscar_palavra(nivel), None)
            except Exception as erro:
                self.enviar(self.palavra_chegou, partida, None, erro)

        threading.Thread(target=trabalho, daemon=True).start()

    def palavra_chegou(self, partida, palavra, erro):
        if partida != self.partida:
            return  # veio de uma partida anterior
        self.buscando = False
        if erro:
            self.rotulo_detalhe.config(text="Sem conexão. Confira a internet, vou tentar de novo.")
            self.after(3000, self.tentar_buscar_de_novo, partida)
            return
        self.proxima = palavra
        if self.esperando_palavra:  # o jogador já estava esperando
            self.proxima_palavra()

    def tentar_buscar_de_novo(self, partida):
        if partida == self.partida:
            self.buscar_adiante()

    def proxima_palavra(self):
        if not self.proxima:  # a busca ainda não terminou: mostra o estado de espera
            self.esperando_palavra = True
            self.rotulo_palavra.config(text="buscando palavra", font=(FONTE_TITULO, 20), fg=MUTED)
            self.gravador.estado = "ocupado"
            self.gravador.definir_status("Buscando palavra", TEXT_2)
            return
        self.esperando_palavra = False
        self.pt, self.en = self.proxima
        self.proxima = None
        self.buscar_adiante()  # já começa a buscar a seguinte
        if self.modo == "pt-en":
            self.palavra, self.resposta = self.pt, self.en
        else:
            self.palavra, self.resposta = self.en, self.pt
        self.dica_usada = False
        tamanho = 36 if len(self.palavra) <= 14 else 28 if len(self.palavra) <= 24 else 22
        self.rotulo_palavra.config(text=self.palavra, font=(FONTE_TITULO, tamanho, "bold"), wraplength=560)
        self.transicao_cor(lambda c: self.rotulo_palavra.config(fg=c), CARD, TEXT, 180)
        self.rotulo_dica.config(text=" ")
        self.rotulo_detalhe.config(text="")
        self.gravador.estado = "parado"
        self.gravador.definir_status("Aperte Espaço para gravar", MUTED)
        self.habilitar_botoes(True)
        self.atualizar_placar()

    def habilitar_botoes(self, sim):
        self.ocupado = not sim
        self.botao_dica.habilitar(sim and not self.dica_usada)

    def ao_pedir_dica(self):
        """Dica: primeira letra e quantidade de letras da resposta (no idioma que o jogador fala)."""
        if self.ocupado or self.dica_usada:
            return
        self.dica_usada = True
        self.pontos = max(0, self.pontos - CUSTO_DICA)
        r = self.resposta
        palavras = r.split()
        self.rotulo_dica.config(text=f"começa com “{palavras[0]}”    {len(palavras)} palavras")
        self.botao_dica.habilitar(False)
        self.atualizar_placar()

    # --- gravação ---
    def ao_apertar_espaco(self, _):
        if self.tela_atual == "jogo":
            self.ao_gravar()

    def ao_gravar(self):
        if self.ocupado or not self.palavra:
            return
        self.habilitar_botoes(False)
        self.rotulo_detalhe.config(text="")
        self.contagem(3)

    def contagem(self, n):
        """3, 2, 1 no microfone e depois começa a gravar."""
        g = self.gravador
        if n > 0:
            g.estado, g.numero = "contagem", n
            g.definir_status("Prepare-se", TEXT_2)
            self.after(700, self.contagem, n - 1)
        else:
            g.estado = "gravando"
            g.definir_status("Fale agora", ACCENT, pulsar=True)
            threading.Thread(target=self.gravar_e_reconhecer, daemon=True).start()

    def gravar_e_reconhecer(self):
        """Roda em outra thread, para a janela não travar enquanto grava e espera a internet."""
        try:
            audio = gravar_audio(self._guardar_volume)
            self.volume_mic = 0.0
            self.enviar(self.processando)
            codigo = MODOS[self.modo]["codigo"]
            falado = reconhecer(audio, codigo)
            # traduz o que foi falado de volta para o idioma da palavra mostrada
            origem = codigo[:2]
            destino = "pt" if origem == "en" else "en"
            traduzido = traduzir(falado, origem, destino).lower() if falado else None
            self.enviar(self.conferir, falado, traduzido)
        except Exception as erro:  # sem internet ou microfone com problema
            self.enviar(self.mostrar_erro, erro)

    def _guardar_volume(self, volume):
        self.volume_mic = volume

    def processando(self):
        self.gravador.estado = "ocupado"
        self.gravador.definir_status("Processando", TEXT_2)

    def mostrar_erro(self, erro):
        self.gravador.estado = "parado"
        self.gravador.definir_status("Algo deu errado", RED)
        self.rotulo_detalhe.config(text=f"{erro}\nConfira o microfone e a internet e tente de novo.")
        self.habilitar_botoes(True)

    # --- resultado ---
    def conferir(self, falado, traduzido):
        """falado: o que o jogador disse. traduzido: o falado traduzido para o idioma da palavra mostrada."""
        self.gravador.estado = "parado"
        pontos_nivel = NIVEIS[self.nivel]["pontos"]
        if falado is None:
            acertou = False
            self.rotulo_detalhe.config(text=f"Não entendi nada\nO certo era: {self.resposta}")
        else:
            # acerta se a tradução bate com a palavra mostrada OU se o jogador falou a resposta exata
            acertou = (
                parecidas(falado, self.resposta)  # falou a frase certa
                or parecidas(traduzido, self.palavra)  # ou a tradução do que falou bate com a frase mostrada
            )
            detalhe = f"você disse  “{censurar(falado, bloqueada)}”   ·   tradução  “{censurar(traduzido, bloqueada)}”"
            if not acertou:
                detalhe += f"\nO certo era: {self.resposta}"
            self.rotulo_detalhe.config(text=detalhe)

        if acertou:
            self.sequencia += 1
            self.acertos += 1
            bonus = 5 * (self.sequencia - 1)
            self.pontos += pontos_nivel + bonus
            mensagem = f"Acertou  +{pontos_nivel}" + (f"  ·  combo +{bonus}" if bonus else "")
            self.gravador.definir_status(mensagem, GREEN)
            cor = GREEN
        else:
            self.erros += 1
            self.sequencia = 0
            self.gravador.definir_status("Errou", RED)
            cor = RED

        # a borda do cartão acende na cor do resultado e volta ao normal
        self.transicao_cor(self.cartao_palavra.definir_borda, cor, LINE, 1200, passos=10)
        self.atualizar_placar()
        if self.erros >= MAX_ERROS:
            self.after(1800, self.tela_fim)
        else:
            self.after(1800, self.proxima_palavra)

    # --- fim de jogo ---
    def tela_fim(self):
        self.partida += 1  # descarta buscas e animações em andamento
        self.tela_atual = "fim"
        f = self.nova_tela()
        self.rotulo(f, "Fim de jogo", 36, negrito=True, titulo=True).pack(anchor="w")
        self.rotulo(f, "Acabaram as vidas", 16, TEXT_2, titulo=True).pack(anchor="w", pady=(0, 24))

        if self.pontos >= 100:
            posicao, frase, cor_medalha = "1", "Lenda da pronúncia", "#d9a93f"
        elif self.pontos >= 50:
            posicao, frase, cor_medalha = "2", "Mandou bem", "#b4b8bf"
        else:
            posicao, frase, cor_medalha = "3", "Continue treinando, você chega lá", "#b9784a"

        cartao = Cartao(f)
        cartao.pack(fill="x")
        c = cartao.corpo
        quem = f"{self.jogador}  ·  {MODOS[self.modo]['rotulo'].lower()}  ·  nível {self.nivel}"
        self.rotulo(c, quem, 11, TEXT_2).pack(anchor="w", padx=24, pady=(20, 0))
        self.rotulo(c, f"{self.pontos} pontos", 36, negrito=True, mono=True).pack(anchor="w", padx=24, pady=(4, 0))
        self.rotulo(c, f"{self.acertos} {'acerto' if self.acertos == 1 else 'acertos'}", 11, TEXT_2).pack(anchor="w", padx=24)
        linha = tk.Frame(c, bg=CARD)
        linha.pack(anchor="w", padx=24, pady=(16, 20))
        medalha = tk.Canvas(linha, width=36, height=36, bg=CARD, highlightthickness=0)
        medalha.create_image(0, 0, anchor="nw", image=circulo(36, cor_medalha))
        medalha.create_text(18, 18, text=posicao, fill=ON_ACCENT, font=(FONTE_TITULO, 14, "bold"))
        medalha.pack(side="left")
        self.rotulo(linha, frase, 13).pack(side="left", padx=(12, 0))

        if self.pontos > ler_recorde()["pontos"]:
            salvar_recorde(self.jogador, self.pontos)
            self.rotulo(f, "Novo recorde", 16, ACCENT, negrito=True, titulo=True).pack(anchor="w", pady=(20, 0))

        botoes = tk.Frame(f, bg=BG)
        botoes.pack(anchor="w", pady=28)
        Botao(botoes, "Jogar de novo", self.tela_inicio, largura=180, altura=48, primario=True, tamanho=12, negrito=True).pack(side="left")
        Botao(botoes, "Sair", self.destroy, largura=100, altura=48, tamanho=12).pack(side="left", padx=(12, 0))


if __name__ == "__main__":
    App().mainloop()
