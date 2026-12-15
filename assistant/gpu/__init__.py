"""Which graphics card each model runs on (Gil, 2026-12-15).

    cards.py      the cards this computer has, read live from nvidia-smi
    servers.py    one ollama per card — declared in config, or started here
    placement.py  the person's choices, and where a model's call goes now
    routes.py     GET/PUT /gpu — HTTP only, for Settings ▸ GPU

Ollama cannot pin one model to one card inside a single server, so a choice
per model needs a server per card: a model placed on a card is sent to that
card's ollama, and a model on "all cards" to the ordinary one, which sees every
card and may split a model too big for one.

Nothing here assumes a particular computer (Gil: "not every person who uses
this app has the same specs as me"): the cards are counted at run time, cards
are remembered by their UUID because the numbering changes when one drops off
the bus, ports and the ollama binary come from config or are found, and the
default mode is "ollama" — exactly what ran before this folder existed, so a
computer whose owner never opens the page runs unchanged.
"""
