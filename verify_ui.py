import sys
import types
import tkinter as tk

p = types.ModuleType('PIL')
i = types.ModuleType('PIL.Image')
i.LANCZOS = 'LANCZOS'
p.Image = i
sys.modules['PIL'] = p
sys.modules['PIL.Image'] = i

sys.path.insert(0, r'E:\Mark-XXXIX-main\Mark-XXXIX-main')
import ui

root = tk.Tk()
root.withdraw()
ui.ctk.CTkFrame(root, fg_color='#000000')
print('fallback widget created')
root.destroy()
