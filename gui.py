import os
import re
import signal
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

# sender.py and receiver.py are found next to this file, whatever the
# directory the GUI is started from
PROJECT_DIR = Path(__file__).resolve().parent


def interrupt_process(process):
    '''Asks a sender or receiver process to stop and clean up.

    On macOS and Linux this sends SIGINT, exactly like CTRL+C, so the process
    stops Tor and deletes its temporary data. Windows has no equivalent
    signal for a child process, so there the process is terminated.
    '''
    if process is None or process.poll() is not None:
        return

    if os.name == "posix":
        process.send_signal(signal.SIGINT)
    else:
        process.terminate()


class FileSharingGUI:
    '''Provides a simple graphical interface for sending and receiving files.'''

    def __init__(self, root):
        self.root = root
        self.root.title("Temporary File Sharing")
        self.root.geometry("750x550")

        self.sender_process = None
        self.receiver_process = None
        self.sharing_string = None

        notebook = ttk.Notebook(root)
        notebook.pack(fill="both", expand=True, padx=10, pady=10)

        self.send_frame = ttk.Frame(notebook, padding=15)
        self.receive_frame = ttk.Frame(notebook, padding=15)

        notebook.add(self.send_frame, text="Send")
        notebook.add(self.receive_frame, text="Receive")

        self.create_send_tab()
        self.create_receive_tab()

    def create_send_tab(self):
        '''Creates the sender interface.'''
        ttk.Label(
            self.send_frame,
            text="File:"
        ).grid(row=0, column=0, sticky="w", pady=5)

        self.file_var = tk.StringVar()

        ttk.Entry(
            self.send_frame,
            textvariable=self.file_var,
            width=60,
        ).grid(row=0, column=1, padx=5, pady=5)

        ttk.Button(
            self.send_frame,
            text="Browse",
            command=self.select_file,
        ).grid(row=0, column=2, pady=5)

        ttk.Label(
            self.send_frame,
            text="Expiration time (minutes):"
        ).grid(row=1, column=0, sticky="w", pady=5)

        self.timeout_var = tk.StringVar(value="10")

        ttk.Entry(
            self.send_frame,
            textvariable=self.timeout_var,
            width=10,
        ).grid(row=1, column=1, sticky="w", padx=5, pady=5)

        self.start_send_button = ttk.Button(
            self.send_frame,
            text="Start sharing",
            command=self.start_sender,
        )
        self.start_send_button.grid(row=2, column=1, sticky="w", pady=10)

        self.stop_send_button = ttk.Button(
            self.send_frame,
            text="Stop sharing",
            command=self.stop_sender,
            state="disabled",
        )
        self.stop_send_button.grid(row=2, column=1, padx=120, pady=10)

        ttk.Label(
            self.send_frame,
            text="Output:"
        ).grid(row=3, column=0, sticky="nw", pady=5)

        self.sender_output = tk.Text(
            self.send_frame,
            height=22,
            width=80,
            state="disabled",
        )
        self.sender_output.grid(
            row=3,
            column=1,
            columnspan=2,
            sticky="nsew",
            pady=5,
        )
        self.copy_button = ttk.Button(
            self.send_frame,
            text="Copy",
            command=self.copy_sharing_string,
            state="disabled",
        )
        self.copy_button.grid(
            row=4,
            column=1,
            sticky="w",
            pady=10,
        )
        self.send_frame.columnconfigure(1, weight=1)
        self.send_frame.rowconfigure(3, weight=1)

    def create_receive_tab(self):
        '''Creates the receiver interface.'''
        ttk.Label(
            self.receive_frame,
            text="Sharing string:"
        ).grid(row=0, column=0, sticky="w", pady=5)

        self.sharing_var = tk.StringVar()

        ttk.Entry(
            self.receive_frame,
            textvariable=self.sharing_var,
            width=60,
        ).grid(
            row=0,
            column=1,
            columnspan=2,
            sticky="ew",
            padx=5,
            pady=5,
        )

        ttk.Label(
            self.receive_frame,
            text="Destination:"
        ).grid(row=1, column=0, sticky="w", pady=5)

        self.destination_var = tk.StringVar(value="downloads")

        ttk.Entry(
            self.receive_frame,
            textvariable=self.destination_var,
            width=60,
        ).grid(row=1, column=1, padx=5, pady=5)

        ttk.Button(
            self.receive_frame,
            text="Browse",
            command=self.select_destination,
        ).grid(row=1, column=2, pady=5)

        self.download_button = ttk.Button(
            self.receive_frame,
            text="Download",
            command=self.start_receiver,
        )
        self.download_button.grid(row=2, column=1, sticky="w", pady=10)
        self.stop_receive_button = ttk.Button(
            self.receive_frame,
            text="Stop download",
            command=self.stop_receiver,
            state="disabled",
        )
        self.stop_receive_button.grid(
            row=2,
            column=1,
            padx=100,
            pady=10,
        )

        self.progress_var = tk.DoubleVar(value=0)

        self.progress_label = ttk.Label(
            self.receive_frame,
            text="Download: 0.0%",
        )
        self.progress_label.grid(
            row=3,
            column=0,
            sticky="w",
        )

        self.progress_bar = ttk.Progressbar(
            self.receive_frame,
            variable=self.progress_var,
            maximum=100,
        )
        self.progress_bar.grid(
            row=3,
            column=1,
            columnspan=2,
            sticky="ew",
            padx=5,
            pady=10,
        )

        ttk.Label(
            self.receive_frame,
            text="Output:"
        ).grid(row=4, column=0, sticky="nw", pady=5)

        self.receiver_output = tk.Text(
            self.receive_frame,
            height=20,
            width=80,
            state="disabled",
        )
        self.receiver_output.grid(
            row=4,
            column=1,
            columnspan=2,
            sticky="nsew",
            pady=5,
        )

        self.receive_frame.columnconfigure(1, weight=1)
        self.receive_frame.rowconfigure(4, weight=1)

    def select_file(self):
        '''Opens a dialog to select the file to share.'''
        file_path = filedialog.askopenfilename()

        if file_path:
            self.file_var.set(file_path)

    def select_destination(self):
        '''Opens a dialog to select the destination directory.'''
        directory = filedialog.askdirectory()

        if directory:
            self.destination_var.set(directory)

    def append_output(self, widget, text):
        '''Appends text to an output widget, replacing terminal-style progress lines.'''
        widget.configure(state="normal")

        if "\r" in text:
            parts = text.split("\r")

            for part in parts:
                if not part:
                    continue

                current_line_start = widget.index("end-1c linestart")
                widget.delete(current_line_start, "end-1c")
                widget.insert("end", part)
        else:
            widget.insert("end", text)

        widget.see("end")
        widget.configure(state="disabled")

    def update_progress(self, percentage):
        '''Updates the graphical download progress bar.'''
        self.progress_var.set(percentage)
        self.progress_label.configure(
            text=f"Download: {percentage:.1f}%"
        )

    def copy_sharing_string(self):
        '''Copies the Onion Service address and access token to the clipboard.'''
        if self.sharing_string:
            self.root.clipboard_clear()
            self.root.clipboard_append(self.sharing_string)
            self.root.update()

    def start_sender(self):
        '''Starts the sender in a background thread.'''
        file_path = self.file_var.get().strip()
        timeout = self.timeout_var.get().strip()

        if not file_path:
            messagebox.showerror(
                "Error",
                "Select a file to share."
            )
            return

        try:
            timeout_value = float(timeout)

            if timeout_value <= 0:
                raise ValueError

        except ValueError:
            messagebox.showerror(
                "Error",
                "Expiration time must be greater than zero."
            )
            return

        self.sender_output.configure(state="normal")
        self.sender_output.delete("1.0", "end")
        self.sender_output.configure(state="disabled")

        self.start_send_button.configure(state="disabled")
        self.sharing_string = None
        self.copy_button.configure(state="disabled")
        self.stop_send_button.configure(state="normal")

        thread = threading.Thread(
            target=self.run_sender,
            args=(file_path, timeout),
            daemon=True,
        )
        thread.start()

    def run_sender(self, file_path, timeout):
        '''Runs sender.py and displays its output.'''
        try:
            self.sender_process = subprocess.Popen(
                [
                    sys.executable,
                    "-u",
                    str(PROJECT_DIR / "sender.py"),
                    os.path.abspath(file_path),
                    timeout,
                ],
                cwd=PROJECT_DIR,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
            )

            for line in self.sender_process.stdout:
                if ".onion|" in line:
                    sharing_string = line.strip()

                    if "http://" in sharing_string:
                        sharing_string = sharing_string[
                            sharing_string.index("http://"):
                        ]

                    self.sharing_string = sharing_string

                    self.root.after(
                        0,
                        self.copy_button.configure,
                        {"state": "normal"},
                    )

                self.root.after(
                    0,
                    self.append_output,
                    self.sender_output,
                    line,
                )

            self.sender_process.wait()

        except Exception as error:
            self.root.after(
                0,
                self.append_output,
                self.sender_output,
                f"\nError: {error}\n",
            )

        finally:
            self.sender_process = None

            self.root.after(
                0,
                self.start_send_button.configure,
                {"state": "normal"},
            )

            self.root.after(
                0,
                self.stop_send_button.configure,
                {"state": "disabled"},
            )

    def stop_sender(self):
        '''Stops the active sender process as if CTRL+C had been pressed.'''
        interrupt_process(self.sender_process)

    def stop_receiver(self):
        '''Stops the active receiver process as if CTRL+C had been pressed.'''
        interrupt_process(self.receiver_process)

    def on_close(self):
        '''Stops any running transfer, so Tor is not left running, then exits.'''
        interrupt_process(self.sender_process)
        interrupt_process(self.receiver_process)
        self.root.destroy()

    def start_receiver(self):
        '''Starts the receiver in a background thread.'''
        sharing_string = self.sharing_var.get().strip()
        destination = self.destination_var.get().strip()

        if not sharing_string:
            messagebox.showerror(
                "Error",
                "Enter the sharing string."
            )
            return

        if not destination:
            messagebox.showerror(
                "Error",
                "Select a destination directory."
            )
            return

        self.receiver_output.configure(state="normal")
        self.receiver_output.delete("1.0", "end")
        self.receiver_output.configure(state="disabled")
        self.progress_var.set(0)
        self.progress_label.configure(text="Download: 0.0%")
        self.download_button.configure(state="disabled")
        self.stop_receive_button.configure(state="normal")

        thread = threading.Thread(
            target=self.run_receiver,
            args=(sharing_string, destination),
            daemon=True,
        )
        thread.start()

    def run_receiver(self, sharing_string, destination):
        '''Runs receiver.py and displays its output.'''
        try:
            self.receiver_process = subprocess.Popen(
                [
                    sys.executable,
                    "-u",
                    "-c",
                    (
                        "from receiver import main; "
                        "import sys; "
                        "main(sys.argv[1], sys.argv[2])"
                    ),
                    sharing_string,
                    os.path.abspath(destination),
                ],
                cwd=PROJECT_DIR,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
            )

            for line in self.receiver_process.stdout:
                progress_matches = re.findall(
                    r"Download:\s*\[[^\]]*\]\s*([0-9.]+)%",
                    line,
                )

                if progress_matches:
                    percentage = float(progress_matches[-1])

                    self.root.after(
                        0,
                        self.update_progress,
                        percentage,
                    )

                    continue

                self.root.after(
                    0,
                    self.append_output,
                    self.receiver_output,
                    line,
                )

            self.receiver_process.wait()

        except Exception as error:
            self.root.after(
                0,
                self.append_output,
                self.receiver_output,
                f"\nError: {error}\n",
            )

        finally:
            self.receiver_process = None
            self.root.after(
                0,
                self.stop_receive_button.configure,
                {"state": "disabled"},
            )

            self.root.after(
                0,
                self.download_button.configure,
                {"state": "normal"},
            )


if __name__ == "__main__":
    root = tk.Tk()
    app = FileSharingGUI(root)
    root.protocol("WM_DELETE_WINDOW", app.on_close)
    root.mainloop()