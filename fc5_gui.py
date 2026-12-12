"""Windows-friendly desktop interface for the same engine as the CLI."""
import queue
import threading
import tkinter as tk
from tkinter import filedialog, ttk, messagebox

from fc5_engine import plan, execute


def main():
    root = tk.Tk()
    root.title("Far Cry 5 Save Converter")
    root.geometry("830x590")
    root.minsize(650, 520)
    view = ttk.Frame(root, padding=20)
    view.pack(fill="both", expand=True)
    view.columnconfigure(1, weight=1)
    view.rowconfigure(8, weight=1)

    ttk.Label(view, text="Far Cry 5 Save Converter",
              font=("Segoe UI", 20, "bold")).grid(row=0, columnspan=4, sticky="w")
    ttk.Label(view, text="Preview a local export. Original saves are never overwritten."
              ).grid(row=1, columnspan=4, sticky="w", pady=(4, 14))
    mode = tk.StringVar(value="Ubisoft Connect → CODEX")
    source, reference, profile, output = (tk.StringVar() for _ in range(4))
    status = tk.StringVar(value="Choose the original save file or folder to begin.")
    fields = []
    controls = []
    current = None
    busy = False

    ttk.Label(view, text="Direction").grid(row=2, column=0, sticky="w")
    direction = ttk.Combobox(view, state="readonly", textvariable=mode,
                             values=("Ubisoft Connect → CODEX", "CODEX → Ubisoft Connect"))
    direction.grid(row=2, column=1, sticky="ew", pady=4)

    def field(row, label, value, kinds):
        ttk.Label(view, text=label).grid(row=row, column=0, sticky="w", padx=(0, 12))
        entry = ttk.Entry(view, textvariable=value)
        entry.grid(row=row, column=1, sticky="ew", pady=4)
        fields.append(entry)
        for i, kind in enumerate(kinds):
            callback = filedialog.askopenfilename if kind == "File" else filedialog.askdirectory

            def pick(dialog=callback, variable=value):
                chosen = dialog(parent=root)
                if chosen:
                    variable.set(chosen)

            btn = ttk.Button(view, text=kind, command=pick)
            btn.grid(row=row, column=i + 2, padx=(5, 0), sticky="ew")
            controls.append(btn)
        return entry

    field(3, "Source", source, ("File", "Folder"))
    field(4, "Reference save", reference, ("File",))
    profile_entry = field(5, "Profile ID (optional)", profile, ())
    field(6, "Export folder (optional)", output, ("Folder",))
    helper = ttk.Label(view, text="Leave Export folder blank for a new FC5 Converted folder.")
    helper.grid(row=7, columnspan=4, sticky="w", pady=(2, 6))
    table = ttk.Treeview(view, columns=("slot", "file", "result"), show="headings", height=7)
    for key, label, width in (("slot", "Slot", 45), ("file", "Source → output", 224),
                              ("result", "Status or warning", 420)):
        table.heading(key, text=label)
        table.column(key, width=width, stretch=(key != "slot"))
    table.grid(row=8, columnspan=3, sticky="nsew", pady=5)
    scroll = ttk.Scrollbar(view, orient="vertical", command=table.yview)
    scroll.grid(row=8, column=3, sticky="ns")
    table.configure(yscrollcommand=scroll.set)
    def details(_=None):
        selected = table.selection()
        if selected:
            messagebox.showinfo("Conversion details", "\n".join(
                str(v) for v in table.item(selected[0], "values")), parent=root)
    table.bind("<Double-1>", details)
    table.bind("<Return>", details)

    ttk.Label(view, textvariable=status, wraplength=620).grid(
        row=10, columnspan=4, sticky="w", pady=(8, 0))
    bar = ttk.Frame(view)
    bar.grid(row=9, columnspan=4, sticky="w")

    def invalidate(*_):
        nonlocal current
        current = None
        convert.configure(state="disabled")
        table.delete(*table.get_children())
        profile_entry.configure(state="normal" if mode.get().startswith("Ubisoft") else "disabled")
        status.set("Ready to preview. Nothing has been written.")

    def go(work, done):
        nonlocal busy
        busy = True
        for widget in [direction, preview, convert, *fields, *controls]:
            widget.configure(state="disabled")
        result = queue.Queue()

        def worker():
            try:
                result.put((True, work()))
            except Exception as exc:
                result.put((False, str(exc)))

        def receive():
            nonlocal busy
            try:
                ok, value = result.get_nowait()
            except queue.Empty:
                root.after(80, receive)
                return
            busy = False
            for widget in [preview, *fields, *controls]:
                widget.configure(state="normal")
            direction.configure(state="readonly")
            if not mode.get().startswith("Ubisoft"):
                profile_entry.configure(state="disabled")
            if ok:
                done(value)
            else:
                status.set(value)
                messagebox.showerror("Could not continue", value, parent=root)

        threading.Thread(target=worker, daemon=True).start()
        root.after(80, receive)

    def preview_now():
        nonlocal current
        current = None
        values = ("u2c" if mode.get().startswith("Ubisoft") else "c2u",
                  source.get().strip(), output.get().strip() or None,
                  reference.get().strip() or None,
                  (profile.get().strip() or None) if mode.get().startswith("Ubisoft") else None)
        if not values[1]:
            status.set("Choose an existing source save file or folder.")
            return
        table.delete(*table.get_children())
        status.set("Reading and validating save files…")

        def finished(review):
            nonlocal current
            current = review
            for job in review.jobs:
                table.insert("", "end", values=(job.slot, f"{job.source.name} → {job.target.name}", job.note))
            for message in review.problems:
                table.insert("", "end", values=("—", "Skipped", message))
            convert.configure(state="normal" if review.jobs else "disabled")
            status.set(f"{len(review.jobs)} ready, {len(review.problems)} skipped. Export: {review.output}")

        go(lambda: plan(*values), finished)

    def convert_now():
        nonlocal current
        review = current
        if not review:
            return
        if not messagebox.askokcancel("Export converted copies",
                f"Write {len(review.jobs)} new file(s) to:\n{review.output}\n\n"
                "Original files will not be overwritten.", parent=root):
            return
        current = None
        status.set("Writing and verifying staged files…")

        def finished(results):
            table.delete(*table.get_children())
            for item in results:
                table.insert("", "end", values=(item.job.slot, item.job.target.name, f"{item.status}: {item.detail}"))
            for problem in review.problems:
                table.insert("", "end", values=("—", "Skipped", problem))
            written = sum(item.status == "Written" for item in results)
            status.set(f"{written} written, {len(results) - written} failed, "
                       f"{len(review.problems)} skipped. In-game compatibility not verified. Export: {review.output}")

        go(lambda: execute(review), finished)

    preview = ttk.Button(bar, text="Preview", command=preview_now)
    preview.pack(side="left")
    convert = ttk.Button(bar, text="Convert to export folder", command=convert_now, state="disabled")
    convert.pack(side="left", padx=(8, 0))
    for variable in (mode, source, reference, profile, output):
        variable.trace_add("write", invalidate)
    root.protocol("WM_DELETE_WINDOW", lambda: root.destroy() if not busy else None)
    return root


if __name__ == "__main__":
    main().mainloop()
