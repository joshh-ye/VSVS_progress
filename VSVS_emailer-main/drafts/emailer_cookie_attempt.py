#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Email Wizard using Selenium with cookie persistence.
Saves browser cookies so you only need to login once.

@author: Michael Herschbach
"""

import os
import json
import pickle
import time
import tkinter as tk
from tkinter import ttk, messagebox
from pynput.keyboard import Key, Controller

keyboard = Controller()

# Cookie storage file
COOKIE_FILE = os.path.join(os.path.dirname(__file__), ".outlook_cookies.pkl")
OUTLOOK_URL = "https://outlook.office.com/mail/"


def save_cookies(driver):
    """Save browser cookies to file"""
    try:
        cookies = driver.get_cookies()
        with open(COOKIE_FILE, 'wb') as f:
            pickle.dump(cookies, f)
        print("  ✓ Cookies saved for future sessions")
        return True
    except Exception as e:
        print(f"  ⚠ Could not save cookies: {e}")
        return False


def load_cookies(driver):
    """Load saved cookies into browser"""
    if not os.path.exists(COOKIE_FILE):
        return False

    try:
        with open(COOKIE_FILE, 'rb') as f:
            cookies = pickle.load(f)

        # Must be on the domain first
        driver.get(OUTLOOK_URL)
        time.sleep(2)

        for cookie in cookies:
            try:
                # Remove problematic fields
                cookie.pop('sameSite', None)
                cookie.pop('expiry', None)
                driver.add_cookie(cookie)
            except:
                pass

        # Refresh to apply cookies
        driver.refresh()
        time.sleep(3)
        return True
    except Exception as e:
        print(f"  ⚠ Could not load cookies: {e}")
        return False


def clear_cookies():
    """Delete saved cookies"""
    if os.path.exists(COOKIE_FILE):
        os.remove(COOKIE_FILE)
        return True
    return False


def is_logged_in(driver):
    """Check if we're logged into Outlook"""
    try:
        current_url = driver.current_url
        # If we're on the mail page (not login), we're logged in
        return "outlook.office.com/mail" in current_url or "outlook.live.com/mail" in current_url
    except:
        return False


def send_email(driver, recipient, subject, message, cc_var, mac):
    try:
        time.sleep(2)

        # Compose new email
        keyboard.press('n')
        keyboard.release('n')
        time.sleep(3)

        # Enter each email followed by a comma
        for email in recipient:
            keyboard.type(email)
            time.sleep(1)
            keyboard.press(',')
            keyboard.release(',')
            time.sleep(1)

        if cc_var.get():
            keyboard.press(Key.tab)
            keyboard.release(Key.tab)
            time.sleep(1)
            keyboard.press(Key.tab)
            keyboard.release(Key.tab)
            time.sleep(1)

        # Subject line
        keyboard.press(Key.tab)
        keyboard.release(Key.tab)
        time.sleep(1)
        keyboard.type(subject)
        time.sleep(1)

        # Message
        keyboard.press(Key.tab)
        keyboard.release(Key.tab)
        time.sleep(1)
        keyboard.type(message)
        time.sleep(10)

        tk.messagebox.showinfo("Confirmation", "Click OK when email has been sent.")
        time.sleep(1)

    except Exception as e:
        print(f"Error: {e}")


def email_wizard(root, driver, df):
    """Email wizard GUI with cookie persistence"""

    def check_login_status():
        """Check if already logged in via cookies"""
        if driver and is_logged_in(driver):
            status_label.config(text="✓ Logged into Outlook", foreground="green")
            send_btn.config(state="normal")
            save_cookies(driver)  # Update cookies
        else:
            status_label.config(text="Not logged in", foreground="red")
            send_btn.config(state="normal")  # Allow anyway, will prompt

    def do_logout():
        """Clear saved cookies"""
        clear_cookies()
        status_label.config(text="Cookies cleared", foreground="orange")
        print("Cleared saved cookies")

    def submit_email():
        group_list = entry_email.get().split(",")

        if all_teams.get():
            print("Emailing all teams")
            values_list = df['Group Number'].tolist()
            filtered_list = [x for x in values_list if x != 0]
            group_list = [int(x) for x in filtered_list]

        for group in group_list:
            get_emails = df.loc[df['Group Number'] == int(group), 'Email']
            teacher_email = df.loc[df['Group Number'] == int(group), 'Teacher Email'].values
            if not get_emails.empty:
                email_list = get_emails.values[0]

                # Add teacher email if box checked
                if include_teacher.get():
                    email_list.append(teacher_email[0])

                subject = entry_subject.get()
                message = text_message.get("1.0", tk.END).strip()

                # Setup variables for keywords
                team_number = group

                # Set up matrix (team leader, names, emails)
                first_names = df.loc[df['Group Number'] == int(group), 'First Name'].values
                last_names = df.loc[df['Group Number'] == int(group), 'Last Name'].values
                emails = df.loc[df['Group Number'] == int(group), 'Email'].values
                phones = df.loc[df['Group Number'] == int(group), 'Phone Number'].values

                matrix = "Team Leader: "
                for j in range(len(first_names[0])):
                    matrix += (first_names[0][j] + " " + last_names[0][j] +
                               ", " + phones[0][j] + ", " + emails[0][j] + "\n")

                # Set up teacher block
                grade_level = df.loc[df['Group Number'] == int(group), 'Grade Level'].values
                teacher = df.loc[df['Group Number'] == int(group), 'Teacher'].values
                teacher_email = df.loc[df['Group Number'] == int(group), 'Teacher Email'].values
                school = df.loc[df['Group Number'] == int(group), 'School'].values
                day = df.loc[df['Group Number'] == int(group), 'Day'].values
                start_time = df.loc[df['Group Number'] == int(group), 'Start Time'].values
                end_time = df.loc[df['Group Number'] == int(group), 'End Time'].values

                teacher_block = (
                    "Grade Level: " + str(int(grade_level[0])) +
                    "\nTeacher: " + teacher[0] + "\nEmail: " + teacher_email[0] +
                    "\nSchool: " + school[0] + "\nDay: " + day[0] +
                    "\nTime: " + start_time[0] + " - " + end_time[0]
                )

                # Subject can ONLY handle team #
                subject = subject.format(team_number=team_number)
                message = message.format(team_number=team_number, matrix=matrix, tblock=teacher_block)

                if email_list and subject and message:
                    driver.switch_to.window(driver.window_handles[-1])
                    send_email(driver, email_list, subject, message, cc_var, mac)
                else:
                    messagebox.showwarning("Warning", "All fields must be filled out!")
            else:
                print(f"No emails found for group {group}")
                return

        # Save cookies after successful session
        save_cookies(driver)

    # Create new window
    new_window = tk.Toplevel(root)
    new_window.title("Email Wizard")
    new_window.geometry("550x750")
    new_window.configure(bg='#F5F7FA')

    # Main container
    container = ttk.Frame(new_window, padding="20")
    container.pack(fill=tk.BOTH, expand=True)

    # Title
    ttk.Label(container, text="Email Wizard",
              font=('Helvetica Neue', 20, 'bold')).pack(pady=(0, 5))
    ttk.Label(container, text="Cookies saved for future sessions",
              font=('Helvetica Neue', 11), foreground='#7F8C8D').pack()

    # Status frame
    status_frame = ttk.LabelFrame(container, text="Session Status", padding="10")
    status_frame.pack(fill=tk.X, pady=15)

    status_label = ttk.Label(status_frame, text="Checking...", font=('Helvetica Neue', 11))
    status_label.pack(side=tk.LEFT, padx=5)

    logout_btn = ttk.Button(status_frame, text="Clear Cookies", command=do_logout, width=12)
    logout_btn.pack(side=tk.RIGHT, padx=5)

    # Form
    tk.Label(container, text="Group Number(s):", bg='#F5F7FA',
             font=('Helvetica Neue', 12)).pack(anchor='w')
    entry_email = ttk.Entry(container, width=50, font=('Helvetica Neue', 12))
    entry_email.pack(fill=tk.X, pady=(0, 10))

    tk.Label(container, text="Subject:", bg='#F5F7FA',
             font=('Helvetica Neue', 12)).pack(anchor='w')
    entry_subject = ttk.Entry(container, width=50, font=('Helvetica Neue', 12))
    entry_subject.pack(fill=tk.X, pady=(0, 10))

    tk.Label(container, text="Message:", bg='#F5F7FA',
             font=('Helvetica Neue', 12)).pack(anchor='w')
    text_message = tk.Text(container, width=50, height=12,
                           font=('Helvetica Neue', 11),
                           bg='white', relief='flat', borderwidth=1)
    text_message.pack(fill=tk.BOTH, expand=True, pady=(0, 10))

    send_btn = ttk.Button(container, text="Send Email", command=submit_email, width=15)
    send_btn.pack(pady=10)

    tk.Label(container, text="WARNING: Do not touch keyboard/mouse while email is being written",
             bg='#F5F7FA', fg='red', font=('Helvetica Neue', 10)).pack()

    # Options section
    options_frame = ttk.LabelFrame(container, text="Options", padding="10")
    options_frame.pack(fill=tk.X, pady=10)

    include_teacher = tk.BooleanVar(value=True)
    ttk.Checkbutton(options_frame, text="Include teacher",
                    variable=include_teacher).pack(anchor='w')

    all_teams = tk.BooleanVar(value=False)
    ttk.Checkbutton(options_frame, text="Email ALL teams (overrides Group # submission)",
                    variable=all_teams).pack(anchor='w')

    cc_var = tk.BooleanVar(value=True)
    ttk.Checkbutton(options_frame, text="CC/BCC skip (see documentation)",
                    variable=cc_var).pack(anchor='w')

    mac = tk.BooleanVar(value=False)
    ttk.Checkbutton(options_frame, text="Check if using MacOS",
                    variable=mac).pack(anchor='w')

    # Check status after window loads
    new_window.after(500, check_login_status)
