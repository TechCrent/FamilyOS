# Running FamilyAI on your own model

FamilyAI talks to any server that speaks the OpenAI chat API. With a local model, no family data leaves your
machine and nothing is billed.

## 1. Start a model server

Pick one:

| Server | Start it | Address to use |
|---|---|---|
| [Ollama](https://ollama.com) | `ollama pull llama3.1:8b` then `ollama serve` | `http://localhost:11434/v1` |
| [llama.cpp](https://github.com/ggml-org/llama.cpp) | `llama-server -m model.gguf --port 8080` | `http://localhost:8080/v1` |
| [vLLM](https://docs.vllm.ai) | `vllm serve <model> --port 8000` (move the backend to another port) | `http://localhost:8000/v1` |

Choose a model that supports tool calling (for example Llama 3.1 8B, Qwen 3 or Mistral Small). Bigger models
follow the family's rules more reliably. If the server runs on another computer in the house, use its local
address, e.g. `http://192.168.1.20:11434/v1`.

## 2. Point the backend at it

In the backend's settings file (the one copied from `.env.example`):

```
ASSISTANT_PROVIDER=local
ASSISTANT_LOCAL_URL=http://localhost:11434/v1
ASSISTANT_MODEL=llama3.1:8b
```

Restart the backend. The console's AI page shows the provider as ready. If it says "needs a model name" or
"needs its address on the server", one of the lines above is missing.

## 3. Optional: cloud providers

A cloud provider can take some jobs while the rest stay local. Set its key on the server (for example
`ASSISTANT_KEY_MISTRAL`), then choose which jobs it may do on the console's AI page. A provider the console
hasn't marked as trusted with family data only gets jobs that carry no family data. Keys never reach the apps.

## 4. Optional: a cheaper model for easy steps

When FamilyAI works in another app on the phone it asks its model once for every screen. A smaller model of the same provider can
do the easy ones:

```
ASSISTANT_SCREEN_CHEAP=1
ASSISTANT_SCREEN_CHEAP_MODEL=<the smaller model's name>
```

The usual model takes over when a step fails, when the screen stops changing, or when there is a button that can't be undone,
such as Send or Pay. It works with every provider and stays off unless both lines are set. Try it with your own apps first.

The phone also remembers how it did a kind of task, and next time does those steps without asking a model at all. Only the names
of buttons are kept, on that phone, never what was typed. Signing out clears them.

## 5. Check how well your model answers

Models differ. A bank of 60 questions about a made-up family shows how yours does before the family relies on it:

```
python manage.py assistant_question_bank                                     # only the look-ups, no model used
python manage.py assistant_question_bank --live --provider local --model llama3.1:8b
```

The first should always say 60/60. The second asks your model and shows which answers were wrong. With a paid provider it
says roughly what the run will cost and asks before it starts; `--budget` sets a limit. The made-up family is never saved.

## Voice

Speech runs on the phone (sherpa-onnx): the wake word, speech to text, reading aloud and the check that the
voice is the owner's. No audio is sent to the server.
