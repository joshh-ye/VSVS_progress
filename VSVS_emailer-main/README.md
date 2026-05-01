# VSVS Machine

Database management Python application for Vanderbilt Student Volunteers for Science.

Automated generation of labels, documents, and emails for volunteer team coordination.

## Features

- **Import from Sorter** - Process raw volunteer assignment exports
- **Import from MAIN** - Load completed master spreadsheet
- **Quick Import** - One-click Sorter → MAIN workflow
- **Generate Reports** - Create PDFs for labels, checkouts, and team tables
- **Email Wizard** - Automated email composition via Outlook

## Quick Start

```bash
./run.sh
```

Running `run.sh` will automatically:
1. Create a Python virtual environment (`venv`) if it doesn't exist
2. Activate the virtual environment
3. Install all dependencies from `requirements.txt`
4. Launch the application

## Directory Structure

```
VSVSMachine/
├── appShell.py          # Main application GUI
├── importer.py          # CSV import functions
├── label.py             # PDF report generation
├── emailer.py           # Email wizard (Selenium + pynput)
├── run.sh               # Launch script
├── VSVS-logo.png        # App icon
├── DummyData.csv        # Sample test data
├── quick_check.csv      # Lesson additions lookup
├── output/              # Generated reports
│   ├── labels/          # Weekly label sheets
│   ├── checkouts/       # Weekly checkout sheets
│   └── tables/          # Team roster tables
├── docs/                # Documentation
│   ├── CHANGES.md       # Change log
│   ├── Guide_VT3.docx   # User guide
│   └── ...
└── drafts/              # Development drafts & experiments
```

## Workflow

1. Export volunteer data from Sorter system
2. **Import from Sorter** → Creates `MAIN_SHEET.csv`
3. Fill in teacher info, schools, lessons in spreadsheet
4. **Import from MAIN** → Load completed data
5. **Generate Reports** → PDFs saved to `output/` folder
6. **Email Wizard** → Send team assignment emails

---

## Session Improvements (January 2026)

### Completed

- [x] **Fixed keyboard library crash** - Replaced `keyboard` with `pynput` for macOS Python 3.13 compatibility
- [x] **Modernized UI** - Updated to ttk widgets with clam theme, larger fonts (14pt buttons, 28pt title)
- [x] **Added app icon** - Uses VSVS-logo.png as window icon
- [x] **Added Quick Import** - One-click Sorter → MAIN workflow
- [x] **Organized output files** - Reports now save to `output/labels/`, `output/checkouts/`, `output/tables/`
- [x] **Added visual separators** - Console output shows `────` between actions
- [x] **Created .gitignore** - Excludes generated files, cache, temp files
- [x] **Organized directory** - Moved docs to `docs/`, drafts to `drafts/`
- [x] **Fixed pandas deprecation** - Updated `fillna(method="ffill")` to `.ffill()`

### Future TODOs

- [ ] **Persistent Outlook login** - Implement cookie/session storage so users don't need to re-login each time
  - Draft attempts saved in `drafts/emailer_cookie_attempt.py`
  - Options: Browser profile persistence, OAuth with Microsoft Graph API (requires Azure access)
- [ ] **Progress indicators** - Add loading spinners for long operations
- [ ] **Error handling** - Better error messages for missing data/files
- [ ] **Batch email preview** - Show email preview before sending

---

## Dependencies

| Package           | Purpose                                |
| ----------------- | -------------------------------------- |
| pandas            | CSV/DataFrame processing               |
| reportlab         | PDF generation                         |
| selenium          | Browser automation for emails          |
| webdriver-manager | Chrome driver management               |
| pynput            | Keyboard automation (macOS compatible) |
| pillow            | Image processing for app icon          |

## Notes

- **macOS Accessibility**: Email Wizard requires Accessibility permissions for keyboard automation
  - System Settings → Privacy & Security → Accessibility → Add Terminal/Python
- **Chrome required**: Email Wizard uses Chrome via Selenium

## License

Internal tool for VSVS. Contact maintainers for usage.
