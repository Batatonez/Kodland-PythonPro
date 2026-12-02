# Desafio da Pronúncia (M4L4)

Jogo de pronúncia com reconhecimento de fala: aparece uma frase, você fala a tradução no microfone, o jogo transcreve, traduz e compara. 3 erros e o jogo acaba.

| Arquivo | O que é |
| --- | --- |
| `jogo_pronuncia.py` | Versão no terminal (palavras, emojis e ASCII) |
| `jogo_pronuncia_gui.py` | Versão com janela (tkinter + Pillow): frases do dia a dia, dois modos (Português → Inglês e Inglês → Português), três níveis, combo, dica, vidas e recorde |

## Como rodar

```
pip install -r requirements.txt
python jogo_pronuncia_gui.py
```

Versão do terminal: `python jogo_pronuncia.py`. Precisa de microfone e internet (reconhecimento e tradução do Google).
