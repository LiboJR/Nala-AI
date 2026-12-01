from speech_style import polish_for_speech

assert polish_for_speech("I can handle that. Let me know if you need anything else.") == "I can handle that."
assert polish_for_speech("I’ve finished the update. Happy to help if you need anything else.") == "I’ve finished the update."
assert polish_for_speech("This is ready. Anything else I can help with?") == "This is ready."
print("speech_style_verified")
