"""现场给手机拍摄的单数字卡，直接在桌面显示。"""
import tkinter as tk

DIGITS = "7385149260"


class DigitCard:
    def __init__(self, window):
        self.window = window
        self.index = 0
        window.title("数字卡片    ·    单击或空格换一张    ·    左箭头返回    ·    Esc 关闭")
        window.configure(bg="#f5f4ed")
        self.label = tk.Label(window, text=DIGITS[0], bg="#f5f4ed", fg="#111814",
                              font=("Arial", -240, "bold"), borderwidth=0, padx=0, pady=0)
        self.label.pack(fill="both", expand=True)
        self.label.bind("<Configure>", self.resize)
        for key in ("<Button-1>", "<space>", "<Right>", "<Return>"):
            window.bind(key, lambda event: self.step(1))
        window.bind("<Left>", lambda event: self.step(-1))
        window.bind("<Escape>", lambda event: window.destroy())

    def resize(self, event):
        size = max(10, int(min(event.width * 1.13, event.height * 0.85)))
        self.label.configure(font=("Arial", -size, "bold"))

    def step(self, step):
        self.index = (self.index + step) % len(DIGITS)
        self.label.configure(text=DIGITS[self.index])


def show(parent=None):
    window = tk.Tk() if parent is None else tk.Toplevel(parent)
    card = DigitCard(window)
    window.state("zoomed")
    window.lift()
    window.focus_set()
    if parent is None:
        window.mainloop()
    return card


if __name__ == "__main__":
    show()
