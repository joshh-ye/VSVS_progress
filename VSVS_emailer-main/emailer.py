#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Created on Thu Mar 20 16:42:29 2025

@author: Michael Herschbach
"""

import time
import tkinter as tk
from tkinter import messagebox
from pynput.keyboard import Key, Controller
import pandas as pd

keyboard = Controller()

def send_email(driver, recipient, subject, message, cc_var, mac):
    try:
        # Focus browser window
        driver.switch_to.window(driver.current_window_handle)
        time.sleep(1)

        # Filter out None/empty emails
        valid_emails = [str(e) for e in recipient if e is not None and pd.notna(e) and str(e).strip()]

        # Compose new email
        print("  Composing new email...")
        keyboard.press('n')
        keyboard.release('n')
        time.sleep(3)

        # Enter each email followed by a comma
        print(f"  Adding {len(valid_emails)} recipients...")
        for i, email in enumerate(valid_emails):
            print(f"    [{i+1}] {email}")
            keyboard.type(email)
            time.sleep(0.5)
            keyboard.press(',')
            keyboard.release(',')
            time.sleep(0.5)

        # Navigate from To field to Subject field
        # Outlook layout: To -> CC -> Subject -> Body
        # Tab once to CC, tab again to Subject
        keyboard.press(Key.tab)
        keyboard.release(Key.tab)
        time.sleep(0.5)
        keyboard.press(Key.tab)
        keyboard.release(Key.tab)
        time.sleep(0.5)

        # Type subject
        print(f"  Writing subject: {subject[:30]}...")
        keyboard.type(str(subject))
        time.sleep(0.5)

        # Tab to Body
        keyboard.press(Key.tab)
        keyboard.release(Key.tab)
        time.sleep(0.5)

        # Type message
        print(f"  Writing message ({len(message)} chars)...")
        keyboard.type(str(message))
        time.sleep(2)

        print("  ✓ Email composed")
        tk.messagebox.showinfo("Confirmation", "Click OK when email has been sent.")
        time.sleep(1)

    except Exception as e:
        print(f"  ✗ Error in send_email: {e}")


def email_wizard(root, driver, df):

    def submit_email():
        group_list = entry_email.get().split(",")

        if all_teams.get():
            print("Emailing all teams")
            values_list = df['Group Number'].tolist()
            filtered_list = [x for x in values_list if x != 0]
            group_list = [int(x) for x in filtered_list]

        for group in group_list:
            get_emails = df.loc[df['Group Number'] == int(group), 'Email']
            teacher_email_val = df.loc[df['Group Number'] == int(group), 'Teacher Email'].values
            if not get_emails.empty:
                email_list = get_emails.values[0]

                # Debug: show what we got
                print(f"  Group {group} emails: {email_list}")

                # Ensure email_list is a list
                if not isinstance(email_list, list):
                    email_list = [email_list]
                else:
                    email_list = list(email_list)  # Make a copy to avoid modifying original

                # Add teacher email if box checked and valid
                if include_teacher.get() and len(teacher_email_val) > 0:
                    te = teacher_email_val[0]
                    if te is not None and pd.notna(te):
                        email_list.append(te)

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

                # Handle missing values gracefully
                grade_str = str(int(grade_level[0])) if pd.notna(grade_level[0]) else "N/A"
                teacher_str = teacher[0] if pd.notna(teacher[0]) else "N/A"
                teacher_email_str = teacher_email[0] if pd.notna(teacher_email[0]) else "N/A"
                school_str = school[0] if pd.notna(school[0]) else "N/A"
                day_str = day[0] if pd.notna(day[0]) else "N/A"
                start_str = start_time[0] if pd.notna(start_time[0]) else "N/A"
                end_str = end_time[0] if pd.notna(end_time[0]) else "N/A"

                teacher_block = (
                    "Grade Level: " + grade_str +
                    "\nTeacher: " + teacher_str + "\nEmail: " + teacher_email_str +
                    "\nSchool: " + school_str + "\nDay: " + day_str +
                    "\nTime: " + start_str + " - " + end_str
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


    # Create new window
    new_window = tk.Toplevel(root)
    new_window.title("Email Wizard")
    new_window.geometry("500x700")

    tk.Label(new_window, text="Group Number(s):").pack()
    entry_email = tk.Entry(new_window, width=50)
    entry_email.pack()

    tk.Label(new_window, text="Subject:").pack()
    entry_subject = tk.Entry(new_window, width=50)
    entry_subject.pack()

    tk.Label(new_window, text="Message:").pack()
    text_message = tk.Text(new_window, width=50, height=15)
    text_message.pack()

    tk.Button(new_window, text="Send Email", command=submit_email).pack()

    tk.Label(new_window, text="WARNING: Do not touch your keyboard or mouse while the email is being written").pack()

    # Options section
    tk.Label(new_window, text="Options:").pack(pady=(10, 0))

    # Teacher
    include_teacher = tk.BooleanVar(value=True)
    teach_checkbox = tk.Checkbutton(new_window, text="Include teacher", variable=include_teacher)
    teach_checkbox.pack()

    # Send email to ALL teams
    all_teams = tk.BooleanVar(value=False)
    all_checkbox = tk.Checkbutton(new_window, text="Email ALL teams (overrides Group # submission)", variable=all_teams)
    all_checkbox.pack()

    cc_var = tk.BooleanVar(value=True)
    cc_checkbox = tk.Checkbutton(new_window, text="CC/BCC skip (see documentation)", variable=cc_var)
    cc_checkbox.pack()

    # Mac
    mac = tk.BooleanVar(value=False)
    mac_checkbox = tk.Checkbutton(new_window, text="Check if using MacOS", variable=mac)
    mac_checkbox.pack()
