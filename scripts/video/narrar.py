"""Gera a narração do vídeo explicativo (uma faixa por fala) com a voz Piper pt-BR."""
import json, subprocess, sys, wave
from pathlib import Path
from piper import PiperVoice, SynthesisConfig

modelo, saida = sys.argv[1], Path(sys.argv[2])
saida.mkdir(parents=True, exist_ok=True)
voz = PiperVoice.load(modelo)
cfg = SynthesisConfig(length_scale=1.06)
for s in json.load(open("docs/video/roteiro.json", encoding="utf-8")):
    wav = saida / f"{s['id']}.wav"
    with wave.open(str(wav), "wb") as w:
        voz.synthesize_wav(s["texto"], w, syn_config=cfg)
    m4a = saida / f"{s['id']}.m4a"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(wav), "-c:a", "aac", "-b:a", "96k", str(m4a)], check=True)
    wav.unlink()
    print(s["id"], flush=True)
