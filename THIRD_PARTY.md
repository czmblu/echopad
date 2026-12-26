# Third-party software and models

EchoPad and Echo's own code is under the MIT licence (see [LICENSE](LICENSE)). They use the projects below. Most are installed by `pip` or downloaded by the installer, not included in this repository.

## Included in this repository

| What | Where | Licence |
|---|---|---|
| **"Hey Echo" wake word model** | `full/echo-voice/models/hey_echo.onnx` | **CC BY-NC-SA 4.0**: free to use and share, **not for commercial use**. It was trained with openWakeWord's training data (ACAV100M features, AudioSet, MIT impulse responses) and synthetic speech from the LibriTTS-R based [piper-sample-generator](https://github.com/rhasspy/piper-sample-generator). openWakeWord publishes its own pre-trained models under the same terms for the same reason. |
| **narwal_client** (Narwal robot vacuum, local WebSocket) | `full/echo-voice/NarwalIntegration` | MIT, © sjmotew ([licence](full/echo-voice/NarwalIntegration/LICENSE)) |

## Installed or downloaded (full package)

| What | Used for | Licence |
|---|---|---|
| [faster-whisper](https://github.com/SYSTRAN/faster-whisper) and [CTranslate2](https://github.com/OpenNMT/CTranslate2) | speech recognition | MIT |
| Whisper models `distil-large-v3`, `small.en` (downloaded on first start) and, only if you choose it, `large-v3-turbo` | speech recognition | MIT |
| [openWakeWord](https://github.com/dscripka/openWakeWord) | wake word | Apache 2.0 (code); its pre-trained models, including the base feature models, are CC BY-NC-SA 4.0 |
| [Piper](https://github.com/OHF-Voice/piper1-gpl) (`piper-tts`) | voice | GPL-3.0 (installed separately by pip, not bundled) |
| Piper voice `en_GB-northern_english_male-medium` | voice | see its [model card](https://huggingface.co/rhasspy/piper-voices/tree/main/en/en_GB/northern_english_male/medium) |
| [ONNX Runtime](https://github.com/microsoft/onnxruntime) | running the models | MIT |
| Sentence model [all-MiniLM-L6-v2](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2) (quantized ONNX, about 23 MB, downloaded by Echo on first start and checked against its SHA-256) and [tokenizers](https://github.com/huggingface/tokenizers) | understanding what a sentence means, not just its keywords | Apache 2.0 |
| NumPy, SciPy, scikit-learn, requests, tqdm, websockets | | BSD / Apache 2.0 / MIT |
| NVIDIA cuBLAS and cuDNN (only with an NVIDIA GPU) | Whisper on the GPU | NVIDIA licence |

## Installed on Windows (both packages)

| What | Used for | Licence |
|---|---|---|
| [imageio-ffmpeg](https://github.com/imageio/imageio-ffmpeg) (installed by pip, not bundled) | recording previews and length, 30-second clips | BSD-2-Clause; the FFmpeg program inside it is GPL |
| [pywinrt](https://github.com/pywinrt/pywinrt), [qrcode](https://github.com/lincolnloop/python-qrcode), [websockets](https://github.com/python-websockets/websockets) | players and notifications, QR code, OBS control | MIT / BSD |

## Online services

Open-Meteo, LRCLIB, ipapi.co, ipwho.is, YouTube, ntfy, Cloudflare, Tailscale, GitHub, PyPI, Hugging Face, python.org and Microsoft: when each one is used and what it receives is in [Privacy](docs/privacy.md). **Settings → Privacy → Offline mode** turns off everything EchoPad and Echo ask the internet by themselves.

EchoPad and Echo are not affiliated with Amazon, NVIDIA, OpenAI, Google, Spotify, Valve, Narwal or OBS Project. All names are trademarks of their owners.
