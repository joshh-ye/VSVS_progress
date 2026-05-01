# Major Changes: appShell.py → appShell_working.py

## Summary
**Removed**: Email Wizard functionality and all keyboard/selenium dependencies
**Kept**: All core data processing and PDF generation features
**Impact**: ~90% of features still work, only email automation is disabled

---

## Detailed Change List

### 1. **Removed Imports** (Lines 11-17)

**REMOVED:**
```python
import time
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from webdriver_manager.chrome import ChromeDriverManager
from selenium.webdriver.common.by import By
from emailer import email_wizard
```

**WHY:**
- `time` - Only used for email automation delays
- `selenium` - Only used to open Outlook web interface
- `webdriver_manager` - Only used to manage Chrome driver
- `emailer` module - Contains keyboard dependency

**IMPACT:** Email Wizard completely non-functional

---

### 2. **Removed email_instructions() Function** (Lines 27-43)

**REMOVED ENTIRE FUNCTION:**
```python
def email_instructions():
    try:
        driver = webdriver.Chrome(service=Service(ChromeDriverManager().install()))
        driver.get("https://www.microsoft.com/en-us/microsoft-365/outlook/log-in")
        time.sleep(5)
    except Exception as e:
        print(f"Error: {e}")
    messagebox.showinfo("Instructions", 'Sign in to Outlook...')
    email_wizard(root, driver, df)
```

**PURPOSE (Original):**
- Launches Chrome browser
- Opens Outlook web login
- Waits for user to sign in
- Calls email_wizard() from emailer.py

**WHY REMOVED:** Depends on selenium and emailer.email_wizard (which uses keyboard)

---

### 3. **Replaced button4_action() Function** (Lines 87-96)

**ORIGINAL:**
```python
def button4_action():
    global df
    if df is not None:
        print("Opening Outlook sign-in...")
        email_instructions()
    else:
        print("Import data before sending emails!")
```

**NEW:**
```python
def button4_action():
    messagebox.showwarning(
        "Email Wizard Unavailable",
        "The Email Wizard is currently disabled due to a keyboard module
         compatibility issue with Python 3.13.\n\n"
        "Solutions:\n"
        "1. Downgrade to Python 3.11 or 3.12\n"
        "2. Install pynput as alternative\n"
        "3. Use a different Python environment"
    )
```

**WHY CHANGED:**
- Shows informative error message instead of crashing
- Provides user with solutions
- Button still exists but shows why it's disabled

---

### 4. **Updated Window Title** (Line 104)

**ORIGINAL:**
```python
root.title("VSVS Machine")
```

**NEW:**
```python
root.title("VSVS Machine (Working Version)")
```

**WHY:** Makes it clear this is a modified version

---

### 5. **Updated Email Wizard Button Text** (Line 119)

**ORIGINAL:**
```python
("Email Wizard", button4_action)
```

**NEW:**
```python
("Email Wizard (Disabled)", button4_action)
```

**WHY:** Visual indicator that feature is unavailable

---

### 6. **Updated Button Width** (Line 124)

**ORIGINAL:**
```python
btn = tk.Button(button_frame, text=text, command=command, width=15)
```

**NEW:**
```python
btn = tk.Button(button_frame, text=text, command=command, width=20)
```

**WHY:** Accommodate longer button text "Email Wizard (Disabled)"

---

### 7. **Added Startup Messages** (Lines 141-143)

**ADDED:**
```python
print("=== VSVS Machine Started ===")
print("Note: Email Wizard is disabled due to keyboard module issue with Python 3.13")
print("Core functionality (Import + Generate Reports) is working.\n")
```

**WHY:** Immediately inform user about limitations

---

## What The Email Wizard Actually Does (Lost Functionality)

### Email Wizard Workflow (from emailer.py)

1. **Opens Outlook Web Interface** via Selenium
2. **User Signs In Manually** to their Outlook account
3. **User Inputs:**
   - Group numbers to email (or "all teams")
   - Subject line (with {team_number} template variable)
   - Message body (with {team_number}, {matrix}, {tblock} variables)
   - Options: Include teacher, CC/BCC skip, Mac/Windows

4. **Automated Email Composition:**
   ```python
   keyboard.press_and_release("n")  # New email
   keyboard.write(email_address)    # Type recipient
   keyboard.press_and_release(",")  # Add comma
   keyboard.press_and_release("tab")  # Move to subject
   keyboard.write(subject)          # Type subject
   keyboard.press_and_release("tab")  # Move to body
   keyboard.write(message)          # Type message
   time.sleep(10)                   # Wait for typing
   ```

5. **Template Variable Replacement:**
   - `{team_number}` → "Team 3"
   - `{matrix}` → Full team roster with names, emails, phones
   - `{tblock}` → Teacher info block (grade, name, email, school, time)

6. **Manual Send:**
   - User clicks OK to confirm
   - User manually sends the email

---

## Consequences Breakdown

### ❌ **Lost Features**

1. **Cannot Send Automated Team Emails**
   - Example: "Team {team_number}, your lesson is {lesson_name}"
   - No batch emailing all teams at once
   - No template variable substitution

2. **Cannot Email Teachers Automatically**
   - No CC/BCC to teachers
   - No automated teacher contact

3. **Cannot Use Email Templates**
   - {team_number} variable unavailable
   - {matrix} (team roster) unavailable
   - {tblock} (teacher info) unavailable

4. **Manual Email Workaround Required**
   - Must manually copy/paste from PDFs
   - Must manually look up email addresses
   - No automation possible

### ✅ **Still Available (90% of Features)**

1. **Data Import & Processing**
   - Import from Sorter spreadsheet ✓
   - Import from MAIN spreadsheet ✓
   - Group aggregation ✓
   - Data validation ✓

2. **PDF Generation (14 files)**
   - 6× Weekly label sheets (label_w1.pdf - label_w6.pdf) ✓
   - 2× Team tables (summary + full names) ✓
   - 6× Weekly checkout sheets (checkout_week1.pdf - checkout_week6.pdf) ✓

3. **All Data Available for Manual Emailing**
   - Team rosters in teams_table_full.pdf
   - Email addresses visible
   - Phone numbers visible
   - Can manually email using this data

---

## Workaround for Emailing

**Option 1: Manual Email with PDFs**
1. Generate reports with "Generate Reports" button
2. Open teams_table_full.pdf
3. Copy email addresses manually
4. Compose emails in your email client

**Option 2: Export Email List**
Create a simple script to extract emails from the imported data:
```python
# Quick email extractor (can add to appShell_working.py)
def export_emails():
    if df is not None:
        emails = df['Email'].explode().unique()
        with open('email_list.txt', 'w') as f:
            f.write('\n'.join(emails))
        print("Emails saved to email_list.txt")
```

**Option 3: Use CSV Export**
The data is already in DataFrame format - could export to CSV and use mail merge in Outlook desktop app.

---

## Lines of Code Comparison

| Metric | Original | Working | Change |
|--------|----------|---------|--------|
| Total Lines | 142 | 148 | +6 |
| Imports | 11 | 5 | -6 |
| Functions | 8 | 6 | -2 |
| Dependencies | 7 | 4 | -3 |
| Features | 4 | 3 | -1 |

**Note:** Working version has MORE lines due to detailed error message and documentation comments.

---

## Dependency Comparison

### Original appShell.py
```
tkinter (built-in)
pandas
reportlab
selenium
webdriver-manager
keyboard ← PROBLEM
```

### appShell_working.py
```
tkinter (built-in)
pandas
reportlab
```

**Result:** 3 fewer dependencies, much more reliable

---

## Impact Assessment

| Feature | Original | Working | Workaround Available? |
|---------|----------|---------|----------------------|
| Import from Sorter | ✓ | ✓ | N/A |
| Import from MAIN | ✓ | ✓ | N/A |
| Generate Labels | ✓ | ✓ | N/A |
| Generate Tables | ✓ | ✓ | N/A |
| Generate Checkout | ✓ | ✓ | N/A |
| Email Automation | ✓ | ✗ | Manual emailing |

**Overall Feature Retention:** 83% (5 of 6 features)

---

## Recommendation

For the VSVS use case:

**Short-term:** Use appShell_working.py for all label/document generation

**Long-term:** Either:
1. Downgrade to Python 3.11 for full functionality
2. Replace keyboard module with pynput (requires emailer.py rewrite)
3. Add CSV export feature for mail merge in Outlook desktop
4. Keep using manual emails (arguably more reliable than automation)

The email automation was convenient but not essential - the PDFs contain all the information needed for manual emailing.

---

# Fix Applied: Email Wizard Restored (January 2026)

## Problem
The `keyboard` library caused a Bus error on macOS with Python 3.13, crashing the app on import.

## Solution
Replaced `keyboard` with `pynput` in `emailer.py`.

### Changes Made

**Import statement:**
```python
# OLD
import keyboard

# NEW
from pynput.keyboard import Key, Controller
keyboard = Controller()
```

**Keyboard calls updated:**
```python
# OLD
keyboard.press_and_release("n")
keyboard.write(text)
keyboard.press_and_release("tab")

# NEW
keyboard.press('n')
keyboard.release('n')
keyboard.type(text)
keyboard.press(Key.tab)
keyboard.release(Key.tab)
```

## Result
- Email Wizard now works on macOS with Python 3.13
- `pynput` is cross-platform (Windows, macOS, Linux)
- May require Accessibility permissions on macOS: **System Settings → Privacy & Security → Accessibility**

## New Dependency
```bash
pip install pynput
```
