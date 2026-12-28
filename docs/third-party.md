# Other people's work in FamilyOS

FamilyOS's own code is under the [Apache License 2.0](../LICENSE). Everything below keeps its own. This is a guide, not legal
advice: check the source before you publish builds.

## Libraries

Listed in `backend/requirements.txt` and each app's `package.json`. Nearly all are MIT, BSD, ISC or Apache-2.0. Worth knowing:
Psycopg and the image library behind Next.js (libvips) are LGPL, and `certifi` is MPL-2.0. For backups, the server's
image also holds GnuPG (GPL-3.0 or later) and PostgreSQL's own tools, run as separate programs.

## Voice (FamilyAI only)

None of this is in the repository. The build downloads the library; the phone downloads the models when they are first needed.

| What | Used for | Licence |
|---|---|---|
| [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) | Running the voice models | Apache-2.0 |
| [eSpeak NG](https://github.com/espeak-ng/espeak-ng), inside the sherpa-onnx library | Speech sounds | **GPL-3.0 or later** |
| [Kroko ASR](https://huggingface.co/Banafo/Kroko-ASR) (English) | Speech to text | CC-BY-SA, as its page says for the community models |
| [KittenTTS nano](https://huggingface.co/KittenML/kitten-tts-nano-0.8) | Reading aloud | Apache-2.0 |
| [CAM++ from 3D-Speaker](https://github.com/modelscope/3D-Speaker) | Recognising the person's voice | Apache-2.0 |
| zipformer GigaSpeech 3.3M, from sherpa-onnx's releases | The wake word | Apache-2.0 |

**If you give people a built FamilyAI app,** it contains eSpeak NG, so expect the GPL's terms to apply to that app: offer
its complete source code, including your own changes. Apache-2.0 code may be combined with GPL-3.0 code this way.

## Fonts

Fraunces, Source Sans 3 and Outfit: SIL Open Font License 1.1.

## Ideas

FamilyAI's memory follows the approach of [Mem0](https://github.com/mem0ai/mem0) (Apache-2.0).
