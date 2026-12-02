# Photo Finder — decision record (T9 part h, TASKS 74)

**The ask.** A tab where the user types a request ("the beach last summer with
Dana") or browses, and gets the best K of their own photos, each with the
reason it matched. People are tagged once through a short "Who is this?" card
stack and then recognised. Built from a playground description plus a few new
whitelisted blocks and one declared, permission-gated capability (the photo
library), so it also extends the playground.

Gil accepted every recommended default below on 2026-12-02 ("Sure consent is
fine"). A default is a setting (`photos:` in `config.yaml`), not a constant,
unless the row says otherwise.

## The defaults

| Question | Default | Why |
|---|---|---|
| (a) Sources | the iPhone photo library through the system permission, offering **limited access** and asking for nothing more; on the Mac and PC **only folders the user picks** | the OS permission is the consent a phone user already understands; a desktop has no such gate, so the chosen folder IS the gate. A Mac Photos library or a PC pictures folder is reachable as a chosen folder; direct Photos-library integration is a later option |
| Before consent | **nothing is read**, not even a file name | `assistant/photos/consent.py` is the only door to a source, and the indexer asks it before every file |
| (b) Where the face model runs | the **PC's GPU** by default, the **Mac as fallback**, **never any cloud** | the PC has the GPU; a phone sends thumbnails, never originals, to its own paired machine. On the PC only GPU 0 is used (GPU 1 stays idle in away mode); no power setting is ever changed |
| GPU sharing | every face or image-model batch runs inside `model_protocol.hold()` at **background** priority | one model gate on the machine; indexing never delays a voice command |
| (c) Ask-the-user intensity | short "Who is this?" sessions, **10 cards** by default and changeable; **most informative clusters first** (largest unlabelled, then most uncertain); a visible progress count; **no streaks, no reminders, no nagging** | a chore stops being done; the labelling game (`features/teach/`) is the pattern |
| (d) Auto-tag threshold | **conservative**: the default is read off the evaluation as the lowest similarity at which the false-tag rate on held-out labels is **under 2%**, and the app never auto-tags below it; plus **at least 5 labelled examples** of a person before they are auto-tagged at all | a wrong name on a photo is worse than no name; below the threshold a face is "unknown" and may be asked about |
| (e) Free-text ranking with an image-text embedding model | **on, local, optional**: when the model is installed it adds a similarity score for the free-text part; without it ranking uses metadata only | it helps "sunset" or "birthday cake", which no metadata holds; optional because it is a large download |
| (f) K | **20**, configurable | one screen of thumbnails |
| Data | per user under `~/.assistant_tools/users/<uid>/` (`photos.db` and `photos_thumbs/`), files **0600** and folders 0700, never in the repo, **never sent anywhere** | the same rule as every personal store; override `MACALENDAR_PHOTOS` |
| Controls from day one | **delete the whole index**, **forget a person** (their tags, examples and model entry), **remove a source**, **pause indexing** | the user must be able to take it back without asking anyone |
| Biometric data | face data only from **the user's own library**, only for **people they chose to name**; never shared with another user (Q65 sharing never includes photo data) | face embeddings are biometric data in most jurisdictions |
| Originals | never copied; the index holds metadata, a small thumbnail and embeddings | the source stays the source; a full-size photo opens from it on demand |
| Metadata | **never invented**: a missing date or place is stored, shown and queryable as unknown; the date records which source it came from (EXIF original, OS creation, file time) | a guessed date silently answers the wrong question |
| Places | an **offline** gazetteer (GeoNames cities, below), fetched once by the installer; no online reverse geocoding | the app never touches the internet at run time |
| Searches in History | each typed search is a **"Photo search"** entry in History: the full text as typed, how many photos it found, the time and the device. It is a row in the user's own calendar file, so it syncs between their own devices like the rest of History and goes nowhere else; a search re-run from an edited filter is not logged again (Gil, 2026-12-02: "Can show but doesn't get uploaded to GitHub or anything") | the user can see what they asked; tests use invented searches only |
| Untrusted text | file names, EXIF comments and captions are data: never an instruction to a model, never rendered as markup, never part of a SQL string | the request itself is untrusted too; the model only fills a fixed filter schema and code compiles it to parameterised SQL |

## Licences checked (2026-12-02)

| Candidate | Licence | Verdict |
|---|---|---|
| OpenCV Zoo **YuNet** face detector (ONNX, `face_detection_yunet_2023mar.onnx`) | MIT ("All files in this directory are licensed under MIT License") | **chosen** detector |
| OpenCV Zoo **SFace** face recogniser (ONNX, `face_recognition_sface_2021dec.onnx`, MobileFaceNet) | Apache 2.0 ("All files in this directory are licensed under Apache 2.0 License") | **chosen** embedder |
| InsightFace pretrained packs (buffalo_l, ArcFace) | code MIT, but the models are "available for non-commercial research purposes only" | **rejected**: non-commercial weights |
| GeoNames `cities1000` + `admin1CodesASCII` | Creative Commons Attribution 4.0 | **chosen** gazetteer; attribution shown in the tab's privacy panel |
| OpenAI CLIP (image-text) | code MIT; the weights' terms to be read before the installer fetches them | optional; not fetched until verified |
| Pillow (image parsing) | MIT-CMU (HPND) | **chosen**; current release, decompression-bomb limit on |

Both chosen ONNX models run on `onnxruntime`, which the project already
installs; weights are fetched once by the installer, never at run time
(`tests/unit/test_offline.py`).

## Not going to the App Store

The app is not going to TestFlight or the App Store. If it ever did, the
phone's Photos usage string, a privacy manifest and App Review's data-use
answers would have to describe exactly the table above (local only, no
tracking, face data kept on the user's own machines).

## Built in this order

1. this record;
2. consent, sources and privacy controls (API and settings), before any code
   reads a file;
3. the per-user metadata index (incremental, checkpointed, defensive parsing);
4. query: a request becomes a validated filter object, code compiles it to
   parameterised SQL, top K with the reason;
5. people: detect, embed, cluster, a light classifier over the named set, the
   card stack's server side, evaluation recorded locally;
6. the tab: the blocks `prompt_input`, `image_grid`, `card_stack`,
   `permission_gate` and the declared photo capability, on both apps.

**What was built for the tab first (2026-12-03).** Gil's ask was to find a
person by a picture of them, in chosen folders, with a period: so the first
tab is `face_search` (a picture chosen on the device, folders and a period,
the top 10 as thumbnails; `face_search.py`, POST /photos/search/face) and
`photo_sources` (the folders, Add folder on the computer that has it, Remove,
Read new photos, Find faces). The typed request (`prompt_input`), the "Who is
this?" stack (`card_stack`) and the phone's own library (`permission_gate`)
follow. **Google Drive** is a folder like any other: synced to the PC by a
sync tool (rclone, or Google's own client where it runs), so the assistant
itself never goes online; the sync tool's sign-in is done once, by the user,
at the PC.
