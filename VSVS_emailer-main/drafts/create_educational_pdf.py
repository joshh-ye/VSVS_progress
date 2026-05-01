#!/usr/bin/env python3
"""
Educational PDF: Python Module Debugging & Bus Errors
"""

from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, PageBreak, Table, TableStyle, Preformatted
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT, TA_CENTER

# Create PDF
pdf = SimpleDocTemplate(
    "Python_Module_Debugging_Guide.pdf",
    pagesize=letter,
    rightMargin=0.75*inch,
    leftMargin=0.75*inch,
    topMargin=0.75*inch,
    bottomMargin=0.75*inch
)

# Styles
styles = getSampleStyleSheet()
title_style = ParagraphStyle(
    'CustomTitle',
    parent=styles['Heading1'],
    fontSize=24,
    textColor=colors.HexColor('#1a1a1a'),
    spaceAfter=30,
    alignment=TA_CENTER
)
heading1 = ParagraphStyle(
    'CustomHeading1',
    parent=styles['Heading1'],
    fontSize=16,
    textColor=colors.HexColor('#2c3e50'),
    spaceAfter=12,
    spaceBefore=12,
    borderPadding=5,
    backColor=colors.HexColor('#ecf0f1')
)
heading2 = ParagraphStyle(
    'CustomHeading2',
    parent=styles['Heading2'],
    fontSize=13,
    textColor=colors.HexColor('#34495e'),
    spaceAfter=8,
    spaceBefore=8
)
code_style = ParagraphStyle(
    'Code',
    parent=styles['Code'],
    fontSize=9,
    leftIndent=20,
    backColor=colors.HexColor('#f8f8f8'),
    borderColor=colors.HexColor('#dddddd'),
    borderWidth=1,
    borderPadding=8
)

story = []

# Title
story.append(Paragraph("Python Module Debugging Guide", title_style))
story.append(Paragraph("<i>Module Inspection, Compatibility & Bus Errors</i>", styles['Normal']))
story.append(Spacer(1, 0.3*inch))

# Section 1: Inspecting Python Modules
story.append(Paragraph("1. Inspecting Python Modules", heading1))
story.append(Spacer(1, 0.1*inch))

story.append(Paragraph("<b>1.1 Basic Module Information</b>", heading2))
story.append(Paragraph("Use <b>pip show</b> to get comprehensive module details:", styles['Normal']))
story.append(Spacer(1, 0.05*inch))

code1 = """<font name="Courier" size="9">
$ pip show keyboard

Name: keyboard
Version: 0.13.5
Summary: Hook and simulate keyboard events
Home-page: https://github.com/boppreh/keyboard
Author: BoppreH
License: MIT
Location: /path/to/site-packages
Requires: pyobjc
Required-by:
</font>"""
story.append(Preformatted(code1, code_style))
story.append(Spacer(1, 0.1*inch))

story.append(Paragraph("<b>Key Information:</b>", styles['Normal']))
data = [
    ['Field', 'Purpose', 'Example'],
    ['Version', 'Current installed version', '0.13.5'],
    ['Requires', 'Direct dependencies', 'pyobjc'],
    ['Required-by', 'Packages depending on this', '(none)'],
    ['Location', 'Installation directory', 'site-packages/'],
]
t = Table(data, colWidths=[1.5*inch, 2.5*inch, 2*inch])
t.setStyle(TableStyle([
    ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#34495e')),
    ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
    ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
    ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
    ('FONTSIZE', (0, 0), (-1, 0), 10),
    ('BOTTOMPADDING', (0, 0), (-1, 0), 8),
    ('GRID', (0, 0), (-1, -1), 1, colors.grey),
    ('FONTSIZE', (0, 1), (-1, -1), 9),
]))
story.append(t)
story.append(Spacer(1, 0.15*inch))

story.append(Paragraph("<b>1.2 Dependency Tree Inspection</b>", heading2))
story.append(Paragraph("Use <b>pipdeptree</b> to visualize complete dependency chains:", styles['Normal']))
story.append(Spacer(1, 0.05*inch))

code2 = """<font name="Courier" size="9">
$ pip install pipdeptree
$ pipdeptree -p keyboard

keyboard==0.13.5
└── pyobjc [required: Any, installed: 11.1]
    ├── pyobjc-core==11.1 [required: ==11.1, installed: 11.1]
    ├── pyobjc-framework-Cocoa==11.1 [required: ==11.1, installed: 11.1]
    └── ... (150+ framework packages)
</font>"""
story.append(Preformatted(code2, code_style))
story.append(Spacer(1, 0.1*inch))

story.append(Paragraph("<b>Why This Matters:</b> Deep dependency trees increase the risk of compatibility issues. The keyboard module requires pyobjc which has 150+ sub-packages, creating many potential failure points.", styles['Normal']))

story.append(PageBreak())

# Section 2: Detecting Outdated Modules
story.append(Paragraph("2. Detecting Outdated Modules", heading1))
story.append(Spacer(1, 0.1*inch))

story.append(Paragraph("<b>2.1 Check for Updates</b>", heading2))
code3 = """<font name="Courier" size="9">
# Check single package
$ pip list --outdated | grep keyboard
keyboard  0.13.5  0.13.5  wheel

# Check all outdated packages
$ pip list --outdated
Package      Version  Latest  Type
------------ -------- ------- -----
numpy        1.24.0   1.26.4  wheel
pandas       1.5.3    2.2.0   wheel
</font>"""
story.append(Preformatted(code3, code_style))
story.append(Spacer(1, 0.1*inch))

story.append(Paragraph("<b>2.2 Check Last Update Date</b>", heading2))
code4 = """<font name="Courier" size="9">
# Using pip-search-browser or PyPI API
$ pip show keyboard | grep -i home
Home-page: https://github.com/boppreh/keyboard

# Check repository for last commit
$ curl -s https://api.github.com/repos/boppreh/keyboard | \\
  grep -E '"pushed_at"'
"pushed_at": "2020-03-15T14:30:22Z"
</font>"""
story.append(Preformatted(code4, code_style))
story.append(Spacer(1, 0.1*inch))

story.append(Paragraph("<b>2.3 Red Flags for Outdated Packages</b>", heading2))
data2 = [
    ['Warning Sign', 'What It Means', 'Risk Level'],
    ['Last update > 2 years ago', 'Likely abandoned', 'High'],
    ['No Python 3.10+ support', 'Not maintained for modern Python', 'High'],
    ['Uses deprecated APIs', 'Will break in future versions', 'Medium'],
    ['GitHub issues unanswered', 'Maintainer inactive', 'Medium'],
    ['Requires ancient dependencies', 'Ecosystem mismatch', 'High'],
]
t2 = Table(data2, colWidths=[2*inch, 2.5*inch, 1.5*inch])
t2.setStyle(TableStyle([
    ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#e74c3c')),
    ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
    ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
    ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
    ('FONTSIZE', (0, 0), (-1, 0), 9),
    ('BOTTOMPADDING', (0, 0), (-1, 0), 8),
    ('GRID', (0, 0), (-1, -1), 1, colors.grey),
    ('FONTSIZE', (0, 1), (-1, -1), 8),
]))
story.append(t2)
story.append(Spacer(1, 0.15*inch))

story.append(Paragraph("<b>2.4 Python Version Compatibility Check</b>", heading2))
code5 = """<font name="Courier" size="9">
# Check Python version constraints
$ pip show keyboard | grep -i "Requires-Python"
Requires-Python:

# If empty, check setup.py or pyproject.toml on GitHub
# Look for: python_requires='>=3.6,<3.11'

# Test import with specific Python version
$ python3.13 -c "import keyboard; print('OK')"
Bus error: 10  ← FAILURE: Incompatible with Python 3.13
</font>"""
story.append(Preformatted(code5, code_style))

story.append(PageBreak())

# Section 3: Understanding Bus Errors
story.append(Paragraph("3. Understanding Bus Errors", heading1))
story.append(Spacer(1, 0.1*inch))

story.append(Paragraph("<b>3.1 What is a Bus Error?</b>", heading2))
story.append(Paragraph("A <b>bus error</b> (SIGBUS) is a hardware-level exception triggered when a program attempts invalid memory access. Unlike Python exceptions, bus errors cannot be caught with try/except.", styles['Normal']))
story.append(Spacer(1, 0.1*inch))

story.append(Paragraph("<b>Technical Definition:</b>", heading2))
data3 = [
    ['Aspect', 'Details'],
    ['Signal Type', 'SIGBUS (Signal 10 on macOS/BSD, 7 on Linux)'],
    ['Trigger Level', 'Hardware Memory Management Unit (MMU)'],
    ['Catchable?', 'No - happens before Python interpreter can intercept'],
    ['Common Causes', 'Misaligned memory access, unmapped memory, hardware faults'],
    ['Result', 'Immediate process termination with core dump'],
]
t3 = Table(data3, colWidths=[2*inch, 4*inch])
t3.setStyle(TableStyle([
    ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#2980b9')),
    ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
    ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
    ('VALIGN', (0, 0), (-1, -1), 'TOP'),
    ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
    ('FONTSIZE', (0, 0), (-1, -1), 9),
    ('BOTTOMPADDING', (0, 0), (-1, 0), 8),
    ('GRID', (0, 0), (-1, -1), 1, colors.grey),
]))
story.append(t3)
story.append(Spacer(1, 0.15*inch))

story.append(Paragraph("<b>3.2 Bus Error vs Segmentation Fault</b>", heading2))
data4 = [
    ['Error Type', 'Cause', 'Example'],
    ['Segmentation Fault', 'Access to non-existent memory', 'Dereferencing NULL pointer'],
    ['Bus Error', 'Misaligned memory access', 'Reading 8-byte value at odd address'],
    ['Bus Error', 'Hardware-specific violation', 'Accessing memory-mapped I/O incorrectly'],
]
t4 = Table(data4, colWidths=[2*inch, 2*inch, 2*inch])
t4.setStyle(TableStyle([
    ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#16a085')),
    ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
    ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
    ('VALIGN', (0, 0), (-1, -1), 'TOP'),
    ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
    ('FONTSIZE', (0, 0), (-1, -1), 8),
    ('BOTTOMPADDING', (0, 0), (-1, 0), 8),
    ('GRID', (0, 0), (-1, -1), 1, colors.grey),
]))
story.append(t4)
story.append(Spacer(1, 0.15*inch))

story.append(Paragraph("<b>3.3 Why keyboard Module Causes Bus Errors on Python 3.13</b>", heading2))
story.append(Paragraph("<b>Root Cause Analysis:</b>", styles['Normal']))
story.append(Spacer(1, 0.05*inch))

story.append(Paragraph("1. <b>Python 3.13 C API Changes:</b> Python 3.13 introduced significant changes to the C API, particularly around object structures and memory layout.", styles['Normal']))
story.append(Spacer(1, 0.05*inch))

story.append(Paragraph("2. <b>pyobjc Dependency:</b> The keyboard module uses pyobjc to interface with macOS frameworks. pyobjc uses low-level C code to bridge Python and Objective-C.", styles['Normal']))
story.append(Spacer(1, 0.05*inch))

story.append(Paragraph("3. <b>Memory Misalignment:</b> When pyobjc initializes, it expects Python objects to have a specific memory layout. Python 3.13's changes mean these assumptions are wrong, causing misaligned memory access.", styles['Normal']))
story.append(Spacer(1, 0.05*inch))

story.append(Paragraph("4. <b>Immediate Crash:</b> The CPU's MMU detects the misalignment and sends SIGBUS before Python can execute any bytecode.", styles['Normal']))
story.append(Spacer(1, 0.15*inch))

code6 = """<font name="Courier" size="8">
# Simplified technical flow:
1. Python interpreter starts
2. import keyboard executed
3. keyboard imports pyobjc
4. pyobjc C extension initializes
5. pyobjc attempts to read PyObject* at address 0x1234567
   Expected alignment: 8 bytes (addresses ending in 0 or 8)
   Actual address: 0x1234567 (ends in 7) ← MISALIGNED
6. CPU MMU raises SIGBUS
7. Process terminated before Python sees exception
</font>"""
story.append(Preformatted(code6, code_style))

story.append(PageBreak())

story.append(Paragraph("<b>3.4 Debugging Bus Errors</b>", heading2))
code7 = """<font name="Courier" size="9">
# Enable core dumps (macOS)
$ ulimit -c unlimited

# Run Python with crash diagnostics
$ python3 -X dev -c "import keyboard"
Bus error: 10

# Check system crash logs (macOS)
$ log show --predicate 'eventMessage contains "python"' \\
  --last 1m --info

# Use lldb debugger for C-level debugging
$ lldb python3
(lldb) run -c "import keyboard"
Process stopped: signal SIGBUS

(lldb) bt  # Backtrace
frame #0: 0x00007fff libpyobjc.dylib PyObjC_InitSuper
frame #1: 0x00007fff Python.framework init_pyobjc_core
</font>"""
story.append(Preformatted(code7, code_style))

story.append(PageBreak())

# Section 4: Best Practices & Future Improvements
story.append(Paragraph("4. Best Practices & Future Improvements", heading1))
story.append(Spacer(1, 0.1*inch))

story.append(Paragraph("<b>4.1 Dependency Management Strategy</b>", heading2))
data5 = [
    ['Practice', 'Benefit', 'Tool'],
    ['Pin exact versions', 'Reproducible builds', 'requirements.txt with =='],
    ['Regular dependency audits', 'Security & compatibility', 'pip-audit'],
    ['Minimal dependencies', 'Reduced failure surface', 'pipdeptree analysis'],
    ['Virtual environments', 'Isolation per project', 'venv, conda'],
    ['Lock files', 'Exact dependency tree', 'pip-tools, poetry'],
]
t5 = Table(data5, colWidths=[2*inch, 2*inch, 2*inch])
t5.setStyle(TableStyle([
    ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#27ae60')),
    ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
    ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
    ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
    ('FONTSIZE', (0, 0), (-1, -1), 8),
    ('BOTTOMPADDING', (0, 0), (-1, 0), 8),
    ('GRID', (0, 0), (-1, -1), 1, colors.grey),
]))
story.append(t5)
story.append(Spacer(1, 0.15*inch))

story.append(Paragraph("<b>4.2 Choosing Robust Alternatives</b>", heading2))
story.append(Paragraph("When replacing outdated packages like <b>keyboard</b>:", styles['Normal']))
story.append(Spacer(1, 0.05*inch))

data6 = [
    ['Criterion', 'Why It Matters', 'How to Check'],
    ['Active maintenance', 'Bugs get fixed', 'GitHub commits in last 3 months'],
    ['Python 3.11+ support', 'Future compatibility', 'setup.py python_requires'],
    ['Good test coverage', 'Reliability', 'CI badges, coverage reports'],
    ['Clear documentation', 'Ease of use', 'README, docs/ folder'],
    ['Large user base', 'Community support', 'GitHub stars, PyPI downloads'],
]
t6 = Table(data6, colWidths=[1.8*inch, 2*inch, 2.2*inch])
t6.setStyle(TableStyle([
    ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#8e44ad')),
    ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
    ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
    ('VALIGN', (0, 0), (-1, -1), 'TOP'),
    ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
    ('FONTSIZE', (0, 0), (-1, -1), 8),
    ('BOTTOMPADDING', (0, 0), (-1, 0), 8),
    ('GRID', (0, 0), (-1, -1), 1, colors.grey),
]))
story.append(t6)
story.append(Spacer(1, 0.15*inch))

story.append(Paragraph("<b>4.3 Recommended Alternatives to keyboard Module</b>", heading2))
data7 = [
    ['Package', 'Status', 'Python 3.13', 'Platform Support', 'Notes'],
    ['pynput', 'Active (2024)', '✓ Yes', 'Windows, macOS, Linux', 'Well-maintained, pure Python'],
    ['pyautogui', 'Active (2024)', '✓ Yes', 'Windows, macOS, Linux', 'Full GUI automation'],
    ['keyboard', 'Stale (2020)', '✗ No', 'Windows, macOS, Linux', 'Unmaintained'],
]
t7 = Table(data7, colWidths=[1.2*inch, 1.2*inch, 1*inch, 1.6*inch, 1*inch])
t7.setStyle(TableStyle([
    ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#2c3e50')),
    ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
    ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
    ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
    ('FONTSIZE', (0, 0), (-1, -1), 7),
    ('BOTTOMPADDING', (0, 0), (-1, 0), 8),
    ('GRID', (0, 0), (-1, -1), 1, colors.grey),
    ('BACKGROUND', (0, 3), (-1, 3), colors.HexColor('#ffebee')),
]))
story.append(t7)
story.append(Spacer(1, 0.15*inch))

story.append(Paragraph("<b>4.4 Migration Example: keyboard → pynput</b>", heading2))
code8 = """<font name="Courier" size="9">
# Old code (keyboard module)
import keyboard
keyboard.press_and_release('n')
keyboard.write('hello@example.com')
keyboard.press_and_release('tab')

# New code (pynput - Python 3.13 compatible)
from pynput.keyboard import Key, Controller
kb = Controller()

kb.press('n')
kb.release('n')
kb.type('hello@example.com')
kb.press(Key.tab)
kb.release(Key.tab)
</font>"""
story.append(Preformatted(code8, code_style))
story.append(Spacer(1, 0.15*inch))

story.append(Paragraph("<b>4.5 Testing Strategy for Dependencies</b>", heading2))
code9 = """<font name="Courier" size="9">
# Create test matrix for multiple Python versions
# .github/workflows/test.yml (GitHub Actions example)

name: Test
on: [push]
jobs:
  test:
    strategy:
      matrix:
        python-version: ['3.9', '3.10', '3.11', '3.12', '3.13']
    runs-on: macos-latest
    steps:
      - uses: actions/setup-python@v4
        with:
          python-version: ${{ matrix.python-version }}
      - run: pip install -r requirements.txt
      - run: python -m pytest tests/
</font>"""
story.append(Preformatted(code9, code_style))

story.append(PageBreak())

# Section 5: Quick Reference
story.append(Paragraph("5. Quick Reference Commands", heading1))
story.append(Spacer(1, 0.1*inch))

code10 = """<font name="Courier" size="8">
# INSPECT MODULE
pip show <package>                    # Basic info
pipdeptree -p <package>              # Dependency tree
pip list --outdated                  # Check for updates

# CHECK COMPATIBILITY
python3.13 -c "import <module>"      # Test import
pip install tox && tox               # Test multiple Python versions

# FIND ALTERNATIVES
pip search <keyword>                 # Search PyPI (deprecated)
# Use https://pypi.org search instead

# DEBUGGING
python3 -X dev <script.py>           # Enhanced error messages
python3 -v -c "import <module>"      # Verbose import tracking
ulimit -c unlimited && python3 ...   # Enable core dumps (macOS)

# DEPENDENCY MANAGEMENT
pip freeze > requirements.txt         # Export exact versions
pip install -r requirements.txt      # Install exact versions
pip-compile requirements.in          # Generate lock file (pip-tools)

# CHECK PACKAGE HEALTH
# Visit: https://github.com/<org>/<repo>
# Check: Last commit date, open issues, CI status

# ALTERNATIVES RESEARCH
# Libraries.io - dependency tracking
# Snyk Advisor - security & health metrics
# PyPI Stats - download statistics
</font>"""
story.append(Preformatted(code10, code_style))

story.append(Spacer(1, 0.2*inch))

# Footer
story.append(Paragraph("<i>Document generated for educational purposes. For the latest Python compatibility information, consult official documentation at python.org and PyPI.</i>", styles['Italic']))

# Build PDF
pdf.build(story)
print("✓ Educational PDF created: Python_Module_Debugging_Guide.pdf")
