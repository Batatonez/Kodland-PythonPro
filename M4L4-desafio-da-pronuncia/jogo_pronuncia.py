"""
🎤 DESAFIO DA PRONÚNCIA 🎤
Você vê uma palavra em português, fala em INGLÊS no microfone,
o jogo transcreve (speech-to-text), traduz de volta para o português e compara.
3 erros = fim de jogo.
"""
import json
import os
import random
import time
import unicodedata
import urllib.parse
import urllib.request

import numpy as np
import sounddevice as sd
import speech_recognition as sr

words_by_level = {
    "fácil": ["gato", "cachorro", "maçã", "leite", "sol"],
    "médio": ["casa", "escola", "amigo", "janela", "amarelo"],
    "difícil": ["tecnologia", "universidade", "informação", "pronúncia", "imaginação"],
}
ENGLISH = {
    "gato": "cat", "cachorro": "dog", "maçã": "apple", "leite": "milk", "sol": "sun",
    "casa": "house", "escola": "school", "amigo": "friend", "janela": "window", "amarelo": "yellow",
    "tecnologia": "technology", "universidade": "university", "informação": "information",
    "pronúncia": "pronunciation", "imaginação": "imagination",
}
POINTS = {"fácil": 10, "médio": 20, "difícil": 30}
MAX_ERRORS = 3
RECORD_SECONDS = 3
SAMPLE_RATE = 16000
RECORD_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "recorde.json")

BANNER = r"""
  ____                                  _
 |  _ \ _ __ ___  _ __  _   _ _ __   ___(_) __ _
 | |_) | '__/ _ \| '_ \| | | | '_ \ / __| |/ _` |
 |  __/| | | (_) | | | | |_| | | | | (__| | (_| |
 |_|   |_|  \___/|_| |_|\__,_|_| |_|\___|_|\__,_|
          🎤  D E S A F I O   D A   P R O N Ú N C I A  🎤
"""

GAME_OVER = r"""
   ____                         ___
  / ___| __ _ _ __ ___   ___   / _ \__   _____ _ __
 | |  _ / _` | '_ ` _ \ / _ \ | | | \ \ / / _ \ '__|
 | |_| | (_| | | | | | |  __/ | |_| |\ V /  __/ |
  \____|\__,_|_| |_| |_|\___|  \___/  \_/ \___|_|
"""


# ---------- utilidades ----------
def normalize(text):
    """minúsculas + sem acentos + sem espaços nas pontas, pra comparar com justiça."""
    text = text.lower().strip()
    return "".join(c for c in unicodedata.normalize("NFD", text) if unicodedata.category(c) != "Mn")


def translate(text, src, dest):
    url = (
        "https://translate.googleapis.com/translate_a/single?client=gtx&dt=t"
        f"&sl={src}&tl={dest}&q={urllib.parse.quote(text)}"
    )
    data = json.loads(urllib.request.urlopen(url, timeout=8).read())
    return "".join(part[0] for part in data[0] if part[0])


def load_record():
    try:
        with open(RECORD_FILE, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {"nome": "-", "pontos": 0}


def save_record(name, points):
    with open(RECORD_FILE, "w", encoding="utf-8") as f:
        json.dump({"nome": name, "pontos": points}, f, ensure_ascii=False)


def hearts(errors):
    return "❤️ " * (MAX_ERRORS - errors) + "🖤 " * errors


# ---------- áudio ----------
def record_and_transcribe(recognizer):
    """Grava RECORD_SECONDS do microfone e devolve o texto reconhecido em inglês (ou None)."""
    for i in (3, 2, 1):
        print(f"   ⏳ {i}...", end="\r")
        time.sleep(0.6)
    print("   🔴 FALE AGORA!            ")
    audio = sd.rec(int(RECORD_SECONDS * SAMPLE_RATE), samplerate=SAMPLE_RATE, channels=1, dtype="int16")
    sd.wait()
    print("   ⚙️  Processando...")
    audio_data = sr.AudioData(audio.tobytes(), SAMPLE_RATE, 2)
    try:
        recognized = recognizer.recognize_google(audio_data, language="en-US")
        return recognized.lower()
    except sr.UnknownValueError:
        return None


# ---------- jogo ----------
def choose_level():
    print("\n📚 Escolha o nível:")
    print("   1) 🟢 fácil    (+10 pts)")
    print("   2) 🟡 médio    (+20 pts)")
    print("   3) 🔴 difícil  (+30 pts)")
    options = {"1": "fácil", "2": "médio", "3": "difícil"}
    while True:
        choice = input("👉 Digite 1, 2 ou 3: ").strip()
        if choice in options:
            return options[choice]
        print("   ❌ Opção inválida, tenta de novo.")


def play():
    print(BANNER)
    record = load_record()
    print(f"🏆 Recorde atual: {record['pontos']} pts ({record['nome']})\n")
    print("📖 COMO JOGAR:")
    print("   • Aparece uma palavra em PORTUGUÊS.")
    print("   • Você fala a tradução em INGLÊS no microfone.")
    print("   • 🔥 Acertos seguidos dão bônus de combo!")
    print("   • 💡 Digite 'd' antes de falar para ganhar uma dica (custa 5 pts).")
    print(f"   • 💀 {MAX_ERRORS} erros e acabou!\n")

    name = input("😀 Qual é o seu nome? ").strip() or "Jogador"
    level = choose_level()
    recognizer = sr.Recognizer()

    score, errors, streak, hits = 0, 0, 0, 0
    remaining = words_by_level[level][:]
    random.shuffle(remaining)

    while errors < MAX_ERRORS:
        if not remaining:  # acabou a lista: embaralha de novo
            remaining = words_by_level[level][:]
            random.shuffle(remaining)
        word = remaining.pop()

        print("\n" + "═" * 50)
        print(f"  {hearts(errors)}   ⭐ {score} pts   🔥 combo x{streak}")
        print("═" * 50)
        print(f"\n  🇧🇷 Palavra:  >>> {word.upper()} <<<")

        action = input("\n  [Enter] para gravar  |  [d] dica: ").strip().lower()
        if action == "d":
            english = ENGLISH[word]
            print(f"  💡 Dica: começa com '{english[0].upper()}' e tem {len(english)} letras.")
            score = max(0, score - 5)
            input("  [Enter] para gravar: ")

        try:
            recognized = record_and_transcribe(recognizer)
        except sr.RequestError as e:
            print(f"  🌐 Erro de conexão com o reconhecimento: {e}")
            continue
        except Exception as e:  # microfone com problema
            print(f"  🎙️  Problema no microfone ({e}). Digite em inglês:")
            recognized = input("  ⌨️  ").strip().lower() or None

        if recognized is None:
            print("  🤔 Não entendi nada... conta como erro!")
            errors += 1
            streak = 0
            continue

        translated = translate(recognized, "en", "pt").lower()
        print(f"  🗣️  Você disse:  '{recognized}'")
        print(f"  🔁 Tradução:    '{translated}'")

        if normalize(translated) == normalize(word) or normalize(recognized) == ENGLISH[word]:
            streak += 1
            hits += 1
            bonus = 5 * (streak - 1)
            gained = POINTS[level] + bonus
            score += gained
            msg = f"  ✅ ACERTOU! +{POINTS[level]}"
            if bonus:
                msg += f"  🔥 combo +{bonus}"
            print(msg)
        else:
            errors += 1
            streak = 0
            print(f"  ❌ Errou! O certo era: '{ENGLISH[word]}'")

    # ---------- fim de jogo ----------
    print(GAME_OVER)
    print(f"  👤 {name}  |  📊 nível {level}")
    print(f"  ✅ Acertos: {hits}   ⭐ Pontuação final: {score}")
    if score >= 100:
        print("  🥇 Lenda da pronúncia!")
    elif score >= 50:
        print("  🥈 Mandou bem!")
    else:
        print("  🥉 Continue treinando, você chega lá!")

    if score > record["pontos"]:
        save_record(name, score)
        print("  🎉🏆 NOVO RECORDE! 🏆🎉")


if __name__ == "__main__":
    while True:
        play()
        if input("\n🔄 Jogar de novo? (s/n): ").strip().lower() != "s":
            print("👋 Valeu por jogar!")
            break
