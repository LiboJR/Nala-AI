import os
import sys

os.chdir(r"e:\NALA 2.1\Mark-XXXIX-main")
sys.path.insert(0, '.')
from speech_style import polish_for_speech

samples = [
    "I can help with that.",
    "I’ll handle that for you.",
    "Well, I think I am going to check that now for you.",
]
for sample in samples:
    print(polish_for_speech(sample))
