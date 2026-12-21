# Models on the graphics cards: one protocol

Settled with Gil on 2026-12-21. One place decides for the whole app
(`assistant/gpu/protocol.py`): commands, Ask, Translate, Jude, Suggest,
embeddings, and other computers borrowing this one's model. No caller picks a
card, a context size or how long a model stays loaded.

## What happens

1. **Language models never run on the processor.** Every layer is asked for on
   the GPU, so a load that does not fit fails instead of spilling over, and one
   that landed partly outside is let go.
2. **A model fits** when its file, its context memory and its working room all
   go in graphics memory with every card's reserve still free. The reserve is
   1 GB on each card, 1.5 GB more on the card with the screen, 2 GB more on one
   with a game (`guard.Limits`).
3. **Context memory is counted before loading**, from the model's own
   description, at the one size that model has in the whole app: `ollama.num_ctx`
   for the command model, `gpu.contexts` for others, else 8192. Ollama takes it
   all at load, so it does not grow with a chat. What a load really took, card by
   card, is remembered: it says what letting that model go gives back.
4. **Where**, first that works: where it is already loaded; one card (without a
   game, then without the command model, then without the screen, then the
   roomiest); split over all the cards, each with room for its own part; the same
   after letting go of loaded models, least recently used first and the command
   model last; an integrated GPU or Apple chip. It is decided again when a call's
   turn comes, if it had to wait, and after anything is let go. A split has a
   server of its own that spreads a model (`servers.SPLIT`): an ordinary ollama
   puts one whole on a card wherever it fits, whatever that card was to keep. A
   card whose server does not start is passed over for the next one.
5. **What stays loaded:** the command model always. Any other loads at its first
   call and leaves `gpu.keep_loaded` (10 minutes) after its last.
6. **A game** makes a split model leave when the reserve on that card is gone,
   within a few seconds (`keeper.py`). A model on a card with no game stays. The
   command model on the game's card moves to another card with room. Found in the
   ordinary ollama (after an update), it is moved to a card's own server, where it
   is known which card it is on.
7. **No room anywhere:** the request waits, with the reason.

   | Asked by | What it does |
   |---|---|
   | a command the rules can read | runs as always: it needs no model |
   | a command that needs the model | saved, and run when there is room |
   | Ask | the question waits and answers itself |
   | Translate | the job goes back in the queue, at no cost to its attempts |
   | Jude, Suggest and other buttons | refused with the reason; try again |

A computer lending its model (a model helper) is tried before anything waits.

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
- **config.yaml ▸ gpu:** `contexts`, `keep_loaded`.

The app's own small parts (Whisper, photos, NMT) are not language models: they go
to the screen's card, else the processor, unless you choose (`APP_JOBS`).

## What it cannot do

It cannot stop a card from dropping off the bus. When one goes, what fits on the
others goes on there and the rest waits; the lost card is used again after a
restart. Jude's ordinary-ollama calls through `/v1/` carry no options, so they
are placed but keep Ollama's own context size.

## Measured

Once, on two 16 GB cards, 2026-12-21: 8B load 3 s, 96 tokens/s. 27B split, load
10-13 s, about 40 tokens/s, 19.0 GB. Both stay loaded together. First Ask
question 13 s, the next ones 1.4 and 2.1 s.

Splitting gives room, not speed: the cards take turns, each running its own
layers.

Code: `protocol` (rules) · `placement` (reads the computer, carries it out) ·
`keeper` (between calls) · `servers` (one ollama per card) · `cards`, `guard`
(readings) · `model_hosts/router.py` (the one door). Tests: `test_gpu_protocol`,
`test_gpu_placement`, `test_gpu_scenarios` (this page as events on a pretend
computer, and random ones), `test_gpu_lanes`, `test_gpu_panel_qt`, `test_ask`.
