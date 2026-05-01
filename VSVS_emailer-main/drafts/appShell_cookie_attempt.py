#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Created on Thu Mar 20 16:42:29 2025

@author: Michael Herschbach
"""

import tkinter as tk
from tkinter import ttk, scrolledtext, filedialog, messagebox
import sys
import os
import time
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from webdriver_manager.chrome import ChromeDriverManager

# Import custom functions
from importer import sortImporter, mainImporter
from label import reportGen
from emailer import email_wizard

# Global variable to hold the dataframe
df = None

def print_separator():
    """Print a visual separator in the console"""
    print("\n" + "─" * 40 + "\n")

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
    print_separator()
    print("📂 Beginning sorter import...")
    file_path = filedialog.askopenfilename(title="Select Sorter CSV file", filetypes=[("CSV files", "*.csv")])
    if file_path:
        print(f"Selected: '{os.path.basename(file_path)}'")
        df = sortImporter(file_path)
        print("✓ Done with sorter import!")
        print("  → Created MAIN_SHEET.csv")
    else:
        print("✗ Cancelled")

# Main import
def button2_action():
    global df
    print_separator()
    print("📂 Beginning MAIN import...")
    file_path = filedialog.askopenfilename(title="Select MAIN CSV file", filetypes=[("CSV files", "*.csv")])
    if file_path:
        print(f"Selected: '{os.path.basename(file_path)}'")
        df = mainImporter(file_path)
        print("✓ Done!")
    else:
        print("✗ Cancelled")

# Quick import: Sorter → MAIN in one step
def quick_import_action():
    global df
    print_separator()
    print("⚡ Quick Import: Sorter → MAIN")
    print("Step 1: Select Sorter CSV file...")
    file_path = filedialog.askopenfilename(title="Select Sorter CSV file", filetypes=[("CSV files", "*.csv")])
    if file_path:
        print(f"Selected: '{os.path.basename(file_path)}'")
        print("Processing sorter data...")
        sortImporter(file_path)
        print("✓ Created MAIN_SHEET.csv")
        print("\nStep 2: Importing MAIN_SHEET.csv...")
        main_path = os.path.join(os.path.dirname(file_path), "MAIN_SHEET.csv")
        if not os.path.exists(main_path):
            main_path = "MAIN_SHEET.csv"
        df = mainImporter(main_path)
        print("✓ Quick Import complete!")
        print("  Ready to Generate Reports")
    else:
        print("✗ Cancelled")

# Generate reports
def button3_action():
    global df
    print_separator()
    if df is not None:
        print("📄 Generating reports...")
        reportGen(df)
        print("✓ Done! Reports saved to:")
        print("  📁 output/labels/")
        print("  📁 output/checkouts/")
        print("  📁 output/tables/")
    else:
        print("⚠ No data loaded. Import first!")

# Chrome profile directory for persistent login
CHROME_PROFILE_DIR = os.path.join(os.path.dirname(__file__), ".chrome_profile")

# Start email Wizard
def button4_action():
    global df
    print_separator()
    if df is not None:
        print("📧 Starting Email Wizard...")

        # Check if we have a saved profile
        has_profile = os.path.exists(CHROME_PROFILE_DIR)
        if has_profile:
            print("  Found saved browser profile - should auto-login")
        else:
            print("  First time setup - you'll need to login once")

        try:
            # Use a persistent Chrome profile
            options = webdriver.ChromeOptions()
            options.add_argument(f"--user-data-dir={CHROME_PROFILE_DIR}")
            options.add_argument("--profile-directory=Default")

            driver = webdriver.Chrome(
                service=Service(ChromeDriverManager().install()),
                options=options
            )

            # Go to Outlook
            driver.get("https://outlook.office.com/mail/")
            print("  Opening Outlook...")
            time.sleep(5)

            # Check if already logged in
            current_url = driver.current_url
            if "outlook.office" in current_url and "login" not in current_url.lower():
                print("  ✓ Already logged in!")
            else:
                print("  Please login in the browser window...")

            # Prompt user - bring to front
            root.lift()
            root.focus_force()
            messagebox.showinfo("Ready?",
                'Make sure you can see your Outlook inbox.\n\nClick OK to continue.\n\n(Your login will be saved for next time)')

            email_wizard(root, driver, df)

        except Exception as e:
            print(f"✗ Error: {e}")
            import traceback
            traceback.print_exc()
    else:
        print("⚠ Import data before sending emails!")

# Create main window
root = tk.Tk()
root.title("VSVS Machine")
root.geometry("750x550")
root.configure(bg='#F5F7FA')

# Try to set app icon using VSVS logo
try:
    from PIL import Image, ImageTk

    # Load VSVS logo
    logo_path = os.path.join(os.path.dirname(__file__), "VSVS-logo.png")
    if os.path.exists(logo_path):
        logo_img = Image.open(logo_path)
        # Resize for icon (keep aspect ratio)
        logo_img.thumbnail((64, 64), Image.Resampling.LANCZOS)
        photo = ImageTk.PhotoImage(logo_img)
        root.iconphoto(True, photo)
except (ImportError, Exception):
    pass  # PIL not available or logo not found, skip icon

# Configure modern style
style = ttk.Style()
style.theme_use('clam')  # More modern look

# Custom button style - larger font, more padding for rounded appearance
style.configure('Modern.TButton',
    font=('Helvetica Neue', 14, 'bold'),
    padding=(20, 14),
    background='#4A90A4',
    foreground='white',
    borderwidth=0,
    focuscolor='none'
)
style.map('Modern.TButton',
    background=[('active', '#3A7A94'), ('pressed', '#2A6A84')],
    foreground=[('active', 'white')],
    relief=[('pressed', 'flat'), ('!pressed', 'flat')]
)

# Custom frame style for rounded containers
style.configure('Card.TFrame',
    background='#F5F7FA',
    relief='flat'
)

# Custom label style - larger fonts
style.configure('Title.TLabel',
    font=('Helvetica Neue', 28, 'bold'),
    foreground='#2C3E50',
    padding=(0, 15)
)

style.configure('Subtitle.TLabel',
    font=('Helvetica Neue', 13),
    foreground='#7F8C8D'
)

style.configure('Console.TLabel',
    font=('Helvetica Neue', 14),
    foreground='#34495E'
)

# Main container with padding
main_container = ttk.Frame(root, padding="15")
main_container.pack(fill=tk.BOTH, expand=True)

# Title
title_label = ttk.Label(main_container, text="VSVS Machine", style='Title.TLabel')
title_label.pack()

# Subtitle
subtitle = ttk.Label(main_container, text="Volunteer Management System",
                     style='Subtitle.TLabel')
subtitle.pack()

# Content frame
content_frame = ttk.Frame(main_container)
content_frame.pack(fill=tk.BOTH, expand=True, pady=15)

# Frame for buttons on the left
button_frame = ttk.Frame(content_frame, padding="10")
button_frame.pack(side=tk.LEFT, fill=tk.Y)

# Buttons with modern styling
buttons = [
    ("Import from Sorter", button1_action),
    ("Import from MAIN", button2_action),
    ("⚡ Quick Import", quick_import_action),
    ("Generate Reports", button3_action),
    ("Email Wizard", button4_action)
]

for text, command in buttons:
    btn = ttk.Button(button_frame, text=text, command=command,
                     style='Modern.TButton', width=20)
    btn.pack(pady=8)

# Frame for console output
console_frame = ttk.Frame(content_frame, padding="10")
console_frame.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True)

# Header label for the console
console_label = ttk.Label(console_frame, text="Console Output", style='Console.TLabel')
console_label.pack(anchor='w')

# Scrolled text widget for console output with modern font
console_output = scrolledtext.ScrolledText(
    console_frame,
    width=42,
    height=16,
    font=('SF Mono', 13) if sys.platform == 'darwin' else ('Consolas', 13),
    bg='#1E1E1E',
    fg='#D4D4D4',
    insertbackground='white',
    relief='flat',
    padx=12,
    pady=12,
    borderwidth=0,
    highlightthickness=0
)
console_output.pack(fill=tk.BOTH, expand=True)

# Redirect print statements to console output
sys.stdout = ConsoleRedirector(console_output)

# Welcome message
print("Welcome to VSVS Machine!")
print("─" * 40)
print("\nWorkflow:")
print("1. Import data (Sorter or MAIN)")
print("2. Generate Reports")
print("3. Email Wizard (optional)")
print("\nOutput → output/ folder")

root.mainloop()
