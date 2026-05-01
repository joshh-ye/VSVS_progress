#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
VSVS Machine - Working version without Email Wizard
The keyboard module is incompatible with Python 3.13.5
"""

import tkinter as tk
from tkinter import scrolledtext, filedialog
import sys
from tkinter import messagebox

# Import custom functions (emailer removed due to keyboard module issue)
from importer import sortImporter, mainImporter
from label import reportGen

# Global variable to hold the dataframe
df = None

# Print statements to show up in program console
class ConsoleRedirector:
    def __init__(self, widget):
        self.widget = widget

    def write(self, text):
        self.widget.insert(tk.END, text)
        self.widget.see(tk.END)

    def flush(self):
        pass

# Sorter input
def button1_action():
    global df
    print("Beginning sorter import...")
    file_path = filedialog.askopenfilename(title="Select a file")
    if file_path:
        print(f"Selected file: '{file_path}'")
    df = sortImporter(file_path)
    print("Done with sorter import!")

# Main import
def button2_action():
    global df
    print("Beginning MAIN import...")
    file_path = filedialog.askopenfilename(title="Select a file")
    if file_path:
        print(f"Selected file: '{file_path}'")
    df = mainImporter(file_path)
    print("Done!")

# Generate reports
def button3_action():
    global df
    if df is not None:
        print("Generating reports...")
        reportGen(df)
        print("Done! Check folder for reports.")
    else:
        print("No data to generate reports.")

# Email Wizard - disabled
def button4_action():
    messagebox.showwarning(
        "Email Wizard Unavailable",
        "The Email Wizard is currently disabled due to a keyboard module compatibility issue with Python 3.13.\n\n"
        "Solutions:\n"
        "1. Downgrade to Python 3.11 or 3.12\n"
        "2. Install pynput as alternative\n"
        "3. Use a different Python environment"
    )

# Create main window
root = tk.Tk()
root.title("VSVS Machine (Working Version)")
root.geometry("600x400")

# Title
title_label = tk.Label(root, text="VSVS Machine", font=("Arial", 16))
title_label.pack()

# Frame for buttons on the left
button_frame = tk.Frame(root)
button_frame.pack(side=tk.LEFT, padx=10, pady=10, fill=tk.Y)

# Buttons and link to functions
buttons = [
    ("Import from Sorter", button1_action),
    ("Import from MAIN", button2_action),
    ("Generate Reports", button3_action),
    ("Email Wizard (Disabled)", button4_action)
]
for text, command in buttons:
    btn = tk.Button(button_frame, text=text, command=command, width=20)
    btn.pack(pady=5)

# Frame for console output
console_frame = tk.Frame(root)
console_frame.pack(side=tk.RIGHT, padx=10, pady=10, fill=tk.BOTH, expand=True)

# Header label for the console
console_label = tk.Label(console_frame, text="Console", font=("Arial", 12))
console_label.pack()

# Scrolled text widget for console output
console_output = scrolledtext.ScrolledText(console_frame, width=50, height=20)
console_output.pack(fill=tk.BOTH, expand=True)

# Redirect print statements to console output
sys.stdout = ConsoleRedirector(console_output)

print("=== VSVS Machine Started ===")
print("Note: Email Wizard is disabled due to keyboard module issue with Python 3.13")
print("Core functionality (Import + Generate Reports) is working.\n")

root.mainloop()
