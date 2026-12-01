import importlib.util
for mod in ['google.genai', 'sounddevice']:
    print(mod, 'OK' if importlib.util.find_spec(mod) else 'MISS')
