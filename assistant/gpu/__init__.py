"""The model service: which graphics card each model runs on, for the whole app.

    protocol.py   the rules: what fits, where it goes, what leaves (decides only)
    placement.py  the person's choices, this computer now, and one call's place
    keeper.py     the same rules between calls (a game starts, a card is freed)
    cards.py      the devices this computer has
    guard.py      what the driver says of them: the screen, games, who holds what
    server.py     the ONE model server on this computer: what any such program must do
    ollama.py     Ollama, as that server
    routes.py     GET/PUT /gpu, for Settings ▸ GPU

One server holds every model; the service says which card each goes on, or that
it is split. Only `ollama.py` knows the server is Ollama.

Nothing here assumes a particular computer (Gil: "not every person who uses this
app has the same specs as me"): cards are counted at run time and remembered by
their UUID, because the numbering changes when one drops off the bus.
"""
