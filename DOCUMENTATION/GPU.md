# Models on the graphics cards: one protocol

Settled with Gil on 2026-12-21. One place decides for the whole app
(`assistant/gpu/protocol.py`): commands, Ask, Translate, Jude, Suggest,
embeddings, and other computers borrowing this one's model. No caller picks a
card, a context size or how long a model stays loaded.

## What happens

1. **Language models never run on the processor.** Every layer is asked for on
   the GPU, so a load that does not fit fails instead of spilling over, and one
   that landed partly outside is let go. When the driver says the cards need a
   restart (one that stops answering can take the others with it), or a model
   lands wholly outside, nothing more is sent for a while: calls wait or refuse,
   and say to restart the computer.
2. **A model fits** when its file, its context memory and its working room all
   go in graphics memory with every card's reserve still free. The reserve is
   1 GB on each card, 1.5 GB more on the card with the screen, 2 GB more on one
   with a game (`guard.Limits`).
3. **Context memory is counted before loading**, from the model's own
   description, at the one size that model has in the whole app: `ollama.num_ctx`
   for the command model, `gpu.contexts` for others, else 8192. Ollama takes it
   all at load, so it does not grow with a chat. What a load really took, card by
   card, is remembered: it says what letting that model go gives back. A split is
   remembered apart: it takes more than the same model on one card.
4. **Where**, first that works: where it is already loaded; one card (without a
   game, then without the command model, then without the screen, then the
   roomiest); split over all the cards, each with room for its own part; the same
   after letting go of loaded models, least recently used first and the command
   model last; an integrated GPU or Apple chip, on a computer
   with no graphics card. It is decided again when a call's turn comes, if it had
   to wait, and after anything is let go.
5. **What stays loaded:** the command model always, except on a device whose
   commands go to a hub: there it loads only when a command needs it. Put back on its own, it lets no
   other model go. Any other loads at its first
   call and leaves `gpu.keep_loaded` (10 minutes) after its last.
6. **A game** makes a split model leave when the reserve on that card is gone,
   within a few seconds (`keeper.py`). A model on a card with no game stays. The
   command model on the game's card moves to another card with room.
7. **No room anywhere:** the request waits, with the reason.

   | Asked by | What it does |
   |---|---|
   | a command the rules can read | runs as always: it needs no model |
   | a command that needs the model | saved, and run when there is room |
   | Ask | the question waits and answers itself |
   | Translate | the job goes back in the queue, at no cost to its attempts |
   | Jude, Suggest and other buttons | refused with the reason; try again |

A computer lending its model (a model helper) is tried before anything waits.

## Context never outgrows a card

The memory for a model's whole context is taken when it loads, so a long chat
cannot fill a card later. What can be too long is the text. The model server
drops that without a word, so each caller keeps inside the context itself:

| Who | How |
|---|---|
| Commands | one command and a few past examples: never close |
| Ask | folds older turns into notes, then shortens the longest rows, and says so |
| Jude, first answer (its own program) | at most 30 passages and a shortened chat |
| Jude, follow-up | 12 passages and 6 turns; the oldest turns go first, then the last passages |
| Translate, Suggest | a few passages, or about thirty example lines, a call |

## What you see

- **Ask:** under each answer, what it is doing: loading the model, making room
  and what leaves, folding older messages, leaving out what does not fit,
  waiting for a card and why. Above the conversation, everything waiting.
- **A command:** the reply says why it could not run and that it was saved.
- **Translate:** the job's note says what it waits for.
- **Settings ▸ GPU:** each card's memory, heat, power, reserve and any game;
  each model's size, where it would run now and why, with a split's part on each
  card.

## What you control

- **Settings ▸ GPU ▸ Automatic**, or **I choose per model**: a card, or a split
  over all of them, for each model. One it could not fit on is greyed out. A
  choice that does not fit at the moment falls back to automatic and says so.
- **Use**, per card: off means nothing is put on it, not even part of a split,
  and what is on it leaves within a few seconds.
- **Remove**, on anything waiting: in Ask (questions and saved commands), or by
  deleting a Translate job.
- **Ask's settings:** the model, or automatic (the largest with room).
- **config.yaml ▸ gpu:** `contexts`, `keep_loaded`, `server`.

The app's own small parts (Whisper, photos) are not language models: they go
to the screen's card, else the processor, unless you choose (`APP_JOBS`).

## One model server per computer

One ollama holds every model on every card. The app starts it only when the
computer has none (a service, a Terminal's or Ollama's own app is used as it is)
and never a second. Each call says where its model belongs:

- **One card:** `main_gpu`, with every layer asked for, so a load with no room
  fails instead of spilling over.
- **A split:** every layer and no card. The server must run with
  `OLLAMA_SCHED_SPREAD=1`, or a model small enough for one card goes on one card.
  The app starts it that way; a service of your own needs that line and
  `CUDA_DEVICE_ORDER=PCI_BUS_ID`.

A card is part of the load, so a call naming another card reloads the model.

**Another program instead of Ollama:** write a `ModelServer`
(`assistant/gpu/server.py`: start it, list its models, put one on a card, free it,
send a call), add it to `SERVERS`, and name it in config.yaml ▸ `gpu.server`. The
rules on this page, the queue and Settings do not change.

## What it cannot do

It cannot stop a card from dropping off the bus. When one goes, what fits on the
others goes on there and the rest waits; the lost card is used again after a
restart. A call another program makes through `/v1/` carries no options, so it
is placed but keeps Ollama's own context size (Jude's own use `/api/`).

## Measured

Once, on two 16 GB cards, 2026-12-21: 8B load 3 s, 96 tokens/s. 27B split, load
10-13 s, about 40 tokens/s, 19.0 GB. Both stay loaded together. First Ask
question 13 s, the next ones 1.4 and 2.1 s.

Splitting gives room, not speed: the cards take turns, each running its own
layers.

Code: `protocol` (rules) · `placement` (reads the computer, carries it out) ·
`keeper` (between calls) · `server` (the one model server) · `ollama` (how
Ollama does it) · `cards`, `guard` (readings) · `model_hosts/router.py` and
`integrations/ollama_gate.py` (the two doors, both through `placement.in_turn`). Tests: `test_gpu_protocol`,
`test_gpu_placement`, `test_gpu_scenarios` (this page as events on a pretend
computer, and random ones), `test_gpu_lanes`, `test_gpu_panel_qt`, `test_ask`.
