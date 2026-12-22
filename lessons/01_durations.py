"""Lesson 1: a whole model in one file. How long does each Kreyòl sound last?

Run it from the repository folder, no packages needed:

    python3 lessons/01_durations.py

The durations are PRETEND data made by this script, because we have no recordings
yet. The steps are the same ones the real voice model goes through:
data -> parameters -> guess -> loss -> small correction -> repeat -> generate.
Change LEARNING_RATE, ROUNDS or TAKES and see what happens.
"""

import math
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from kreyol.g2p import load_lexicon, word_to_phones  # noqa: E402
from kreyol.phones import NASAL_VOWELS, PHONES, VOWELS  # noqa: E402

LEARNING_RATE = 0.002  # size of each correction
ROUNDS = 20            # how often the model sees all the data
TAKES = 5              # how often our pretend speaker says each word
SPREAD = 0.2           # how much the pretend speaker varies

random.seed(1)


# 1. DATA: (sound, duration) pairs. The model must discover the hidden rule below.
def hidden_ms(phone: str) -> float:
    if phone in NASAL_VOWELS:
        return 140
    if phone in VOWELS:
        return 110
    return 100 if phone in "fvszʃʒ" else 70


lexicon = load_lexicon()
lines = (ROOT / "lexicon" / "words_draft.tsv").read_text(encoding="utf-8").splitlines()
words = [line.split("\t")[0] for line in lines if line and not line.startswith("#")]
data = []
for word in [*words, *lexicon]:
    for phone in word_to_phones(word, lexicon):
        for _ in range(TAKES):
            # We work with log(duration): durations are never negative.
            data.append((phone, random.gauss(math.log(hidden_ms(phone)), SPREAD)))

# 2. PARAMETERS: the numbers that training adjusts. Every sound starts at 50 ms.
mean = {phone: math.log(50) for phone in PHONES}  # one per sound
log_spread = 0.0                                  # one shared: how unsure the model is


# 3. LOSS: how surprised is the model by the real duration? This is
# -log(probability) under a bell curve (constant left out). Lower is better.
def loss(phone: str, real: float) -> float:
    error = real - mean[phone]
    return log_spread + error**2 / (2 * math.exp(log_spread) ** 2)


def average_loss() -> float:
    return sum(loss(phone, real) for phone, real in data) / len(data)


def speak(word: str) -> str:
    """4. GENERATE: draw a duration from each sound's bell curve."""
    return "  ".join(f"{p} {math.exp(random.gauss(mean[p], math.exp(log_spread))):.0f}ms"
                     for p in word_to_phones(word, lexicon))


print(f"{len(data)} examples, {len(mean) + 1} parameters")
print(f"round  0  loss {average_loss():6.3f}   chat = {speak('chat')}")

# 5. TRAINING: look at one example, move each parameter a little so that the loss
# gets smaller. The two formulas are the slopes (derivatives) of the loss.
for round_number in range(1, ROUNDS + 1):
    random.shuffle(data)
    for phone, real in data:
        variance = math.exp(log_spread) ** 2
        error = real - mean[phone]
        mean_slope = -error / variance
        spread_slope = 1 - error**2 / variance
        mean[phone] -= LEARNING_RATE * mean_slope
        log_spread -= LEARNING_RATE * spread_slope
    if round_number in (1, 2, 5, 10, ROUNDS):
        print(f"round {round_number:2}  loss {average_loss():6.3f}   chat = {speak('chat')}")

# 6. CHECK: did it find the hidden rule?
print("\nsound  examples  learned  hidden rule")
for phone in ("a", "ã", "ʃ", "t", "ũ"):
    count = sum(p == phone for p, _ in data)
    print(f"{phone:5}  {count:8}  {math.exp(mean[phone]):4.0f} ms  {hidden_ms(phone):4.0f} ms")
print(f"spread learned {math.exp(log_spread):.2f}, hidden {SPREAD}")
