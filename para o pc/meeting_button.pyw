"""Botão de reunião da piranha: fica flutuando no desktop, sempre por cima.

- Clique: liga/desliga o modo reunião. Em reunião, a piranha não escuta nem fala;
  os lembretes desse tempo ela anuncia quando a reunião acabar.
- Enquanto estiver em reunião, o botão avisa o Pi a cada 20 s. Se o PC dormir ou
  o app fechar, o Pi encerra a reunião sozinho depois de uns 2 minutos.
- Botão direito: "Sair". Arraste para mudar de lugar (a posição fica salva).

Rode com: pythonw meeting_button.pyw   (só usa a biblioteca padrão do Python)
"""
import json, math, threading, time, urllib.request
import tkinter as tk
from pathlib import Path

PIRANHA = "http://10.0.0.77:8090"   # IP do Pi (o mesmo da garrafinha)
POS_FILE = Path(__file__).with_name("meeting_button_pos.json")
HEARTBEAT = 20                       # segundos entre avisos ao Pi durante a reunião

W, H = 96, 112
KEY = "#ff00ff"                      # cor que o Windows deixa transparente
FREE = "#66bb6a"                     # verde: livre
BUSY = "#ef5350"                     # vermelho: em reunião
OFFLINE = "#b0b0b0"


class MeetingButton:
    def __init__(self):
        self.root = tk.Tk()
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self.root.attributes("-transparentcolor", KEY)
        self.root.configure(bg=KEY)
        x, y = self._load_pos()
        self.root.geometry(f"{W}x{H}+{x}+{y}")
        self.c = tk.Canvas(self.root, width=W, height=H, bg=KEY, highlightthickness=0)
        self.c.pack()

        self.in_meeting = False
        self.online = False
        self.pulse = 0.0

        self.menu = tk.Menu(self.root, tearoff=0)
        self.menu.add_command(label="Sair", command=self._quit)
        self.c.bind("<ButtonPress-1>", self._press)
        self.c.bind("<B1-Motion>", self._drag)
        self.c.bind("<ButtonRelease-1>", self._release)
        self.c.bind("<Button-3>", lambda e: self.menu.tk_popup(e.x_root, e.y_root))

        threading.Thread(target=self._loop, daemon=True).start()
        self._tick()

    # ---------- posição ----------
    def _load_pos(self):
        try:
            p = json.loads(POS_FILE.read_text())
            return p["x"], p["y"]
        except Exception:
            return self.root.winfo_screenwidth() - W - 160, 80

    def _save_pos(self):
        POS_FILE.write_text(json.dumps({"x": self.root.winfo_x(), "y": self.root.winfo_y()}))

    # ---------- clique e arrastar ----------
    def _press(self, e):
        self.start = (e.x_root, e.y_root, self.root.winfo_x(), self.root.winfo_y())
        self.dragged = False

    def _drag(self, e):
        sx, sy, wx, wy = self.start
        dx, dy = e.x_root - sx, e.y_root - sy
        if abs(dx) + abs(dy) > 4:
            self.dragged = True
            self.root.geometry(f"+{wx + dx}+{wy + dy}")

    def _release(self, e):
        if self.dragged:
            self._save_pos()
        else:
            self.in_meeting = not self.in_meeting
            threading.Thread(target=self._send, daemon=True).start()

    def _quit(self):
        if self.in_meeting:                 # saindo no meio da reunião: avisa que acabou
            self.in_meeting = False
            self._send()
        self.root.destroy()

    # ---------- rede ----------
    def _send(self):
        try:
            req = urllib.request.Request(PIRANHA + "/meeting", method="POST",
                                         data=json.dumps({"on": self.in_meeting}).encode(),
                                         headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=3) as r:
                self.online = True
                return json.loads(r.read())
        except Exception:
            self.online = False

    def _loop(self):
        """Durante a reunião, renova o aviso; fora dela, só confere se o Pi está no ar."""
        while True:
            if self.in_meeting:
                self._send()
            else:
                try:
                    with urllib.request.urlopen(PIRANHA + "/meeting", timeout=3) as r:
                        self.online = True
                        if json.loads(r.read()).get("meeting"):   # Pi ainda acha que é reunião
                            self._send()                           # avisa que acabou
                except Exception:
                    self.online = False
            time.sleep(HEARTBEAT)

    # ---------- desenho ----------
    def _tick(self):
        self.pulse += 0.12
        self._draw()
        self.root.after(50, self._tick)

    def _draw(self):
        c = self.c
        c.delete("all")
        color = OFFLINE if not self.online else (BUSY if self.in_meeting else FREE)
        cx, cy, r = W // 2, 44, 36
        if self.in_meeting and self.online:          # anel pulsando enquanto está em reunião
            g = 3 + 2 * math.sin(self.pulse)
            c.create_oval(cx - r - g, cy - r - g, cx + r + g, cy + r + g, outline=BUSY, width=2)
        c.create_oval(cx - r, cy - r, cx + r, cy + r, fill=color, outline="white", width=3)

        if self.in_meeting:
            # boca fechada com "zíper" (piranha calada)
            c.create_line(cx - 18, cy + 4, cx + 18, cy + 4, fill="white", width=4, capstyle="round")
            for i in range(-15, 18, 6):
                c.create_line(cx + i, cy, cx + i, cy + 8, fill="white", width=2)
            c.create_oval(cx - 16, cy - 16, cx - 8, cy - 8, fill="white", outline="")   # olhinhos
            c.create_oval(cx + 8, cy - 16, cx + 16, cy - 8, fill="white", outline="")
        else:
            # boca aberta sorrindo (piranha livre)
            c.create_arc(cx - 18, cy - 10, cx + 18, cy + 18, start=200, extent=140,
                         style="chord", fill="white", outline="")
            c.create_oval(cx - 16, cy - 16, cx - 8, cy - 8, fill="white", outline="")
            c.create_oval(cx + 8, cy - 16, cx + 16, cy - 8, fill="white", outline="")

        text = "piranha offline" if not self.online else ("em reunião" if self.in_meeting else "livre")
        c.create_rectangle(6, 88, W - 6, 108, fill="white", outline=color, width=2)
        c.create_text(W // 2, 98, text=text, fill="#333333", font=("Segoe UI", 8, "bold"))

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    MeetingButton().run()
