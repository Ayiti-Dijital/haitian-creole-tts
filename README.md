# Haitian Creole TTS – by Ayiti Dijital

Open Kreyòl (Haitian Creole) text-to-speech, built from scratch: our own alphabet and sound rules, a small VITS model
trained only on consented recordings, and a small offline runtime. The models are named after Haitian birds: the
first is **Wanga Nègès**, later ones Pipirit and Jako.

**Plan for v0.1 (January 2027):** a first preview, fine-tuned from an existing open voice. The voice trained from
scratch follows as v1.0.

**Status:** the studio and the training program work. No recordings and no Kreyòl voice yet.

## Roadmap

1. **Language foundation** (now) – alphabet, sound rules, numbers, first word list, checked by a native speaker
2. **Recording script** – sentences that cover every Kreyòl sound, from our own texts only
3. **Recordings** – one consented voice; the audio stays private and never goes into this repository
4. **Training** – a small VITS model, trained from scratch
5. **Listening tests** – native speakers rate the voice, a Kreyòl speech recognizer checks the words
6. **First release: Wanga Nègès v0.1** – the code here, the model on Hugging Face

## What is here

| Path | What |
|---|---|
| `kreyol/phones.py` | the phone set and the symbol IDs the model will see |
| `kreyol/g2p.py` | spelling → phones, our own rules plus an exception list |
| `kreyol/normalize.py`, `kreyol/numbers.py` | numbers, money, percent and symbols → words |
| `kreyol/ALPHABET.md` | the alphabet, the rules and open questions – for a native speaker to check |
| `lexicon/exceptions.tsv` | words the rules read wrong (our own entries only, never copied from a dictionary) |
| `lexicon/*_draft.tsv` | generated review lists (words from our own texts, numbers) |
| `lexicon/sounds.json` | the 32 sounds and 11 rules of the studio page "Sons", with example words |
| `tools/build_review_sheets.py` | rebuilds the review lists |
| `script/pilot.tsv` | the sentences to record; the first 10 contain every sound |
| `studio/`, `voice/studio.py` | the recording studio: an Angular app and its server, only on your computer |
| `voice/prepare.py` | checks the recordings, makes spectrograms and a report you can open |
| `voice/dashboard.py` | live training dashboard in the browser |
| `lessons/` | small programs that explain how the model learns; start with `python3 lessons/01_durations.py` |

Recordings (`data/`) and training runs (`runs/`) never go into git.

## Training

The voice learns on top of an open French voice. The program downloads it once (849 MB).

```bash
python3 -m voice.train --minutes 60            # or press "Start training" in the studio
python3 -m voice.speak "Bonjou, kijan ou ye?"  # writes speech.wav; --base uses the French starting voice
python3 -m voice.export                        # one file for websites and phones
```

Run `./start.sh` once before: it installs what is needed. It needs at least 10 good recordings to start and several hundred for a good voice. It saves when you stop it, and
continues from there the next time.

| File | What |
|---|---|
| `voice/model.py` | the voice with its five parts, and the judge |
| `voice/data.py` | sounds as numbers, recordings in batches |
| `voice/train.py` | the learning step, repeated thousands of times |
| `voice/base.py` | downloads the starting voice |
| `voice/speak.py`, `voice/export.py` | speaking, and the finished file |
| `huggingface/` | drafts of the pages on Hugging Face |

## Check

No packages needed, Python 3.12 or newer:

```bash
python3.12 -m unittest discover -s tests
```

## Recording studio

Five screens: Home (progress and training curve), Sons (in French: check the 32 sounds and the rules word by word, record them and add similar words), Sentences, Record (one sentence at a time, with its text and
sounds) and Listen (mark the words the AI says wrong). Everything stays on your computer.
The app needs Node `^22.22.3`, `^24.15.0` or `>=26` and pnpm.

```bash
./start.sh     # prepares Python and Angular, then opens http://localhost:8000
```

The first start downloads about 1 GB. Ctrl+C stops the studio. For the other commands on this page, run
`source .venv/bin/activate` once in each new terminal.

Texts are saved in `script/pilot.tsv`, pronunciations in `lexicon/exceptions.tsv` (commit both) and recordings in
`data/raw/` (never in git). What you say about the sounds stays in `data/studio.json` and `data/sounds/`; "Copier mes
réponses" copies it as text. Trials appear when the training saves `runs/<run>/samples/step_<step>_<clip>.wav`.
To work on the app itself, run `pnpm start` in `studio/` while `voice.studio` is running. `pnpm test` tests it.

## Recordings and dashboard

```bash
python3 -m voice.prepare            # reads data/raw/clip_0001.wav, ... and writes data/prepared/report.html
python3 -m voice.dashboard --demo   # http://localhost:8000 with pretend numbers
```

## Credits

Everyone who helps is named in [`CREDITS.md`](CREDITS.md), with the name they choose.

## License

- **Code:** Apache-2.0 (see `LICENSE`)
- **Voice v0.1:** planned as CC BY 4.0, the license of the starting voice
- **Recordings:** private, never published
