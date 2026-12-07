"""Garrafinha de água da piranha: fica flutuando no desktop, sempre por cima.

- Começa cheia (710 ml). Cada clique = "tomei uns goles": o nível desce um pouco
  e a piranha confirma.
- Quanto cada gole tira vem do Pi: ele faz a média de goles das últimas garrafas,
  então a animação se ajusta sozinha com o tempo.
- Botão direito: "Acabei a garrafa" (esvazia e entra uma garrafa nova) ou "Sair".
- Arraste para mudar de lugar (a posição fica salva).

Rode com: pythonw water_button.pyw   (só usa a biblioteca padrão do Python)
"""
import json, math, random, threading, time, urllib.request
import tkinter as tk
from pathlib import Path

PIRANHA = "http://10.0.0.77:8090"   # IP do Pi (reserve esse IP no roteador)
POS_FILE = Path(__file__).with_name("water_button_pos.json")

W, H = 110, 200
KEY = "#ff00ff"                 # cor que o Windows deixa transparente
GLASS = "#7fb8e6"
GLASS_LOW = "#ff7f6e"           # contorno fica coral quando está quase vazia
CAP = "#4caf50"
WATER = "#4fc3f7"
WATER_TOP = "#b3e5fc"
OFFLINE = "#b0b0b0"

# formato da garrafa
NECK_L, NECK_R, NECK_TOP, NECK_BOT = 44, 66, 22, 36
BODY_L, BODY_R, BODY_TOP, BODY_BOT = 24, 86, 58, 160
FULL_Y = BODY_TOP + 4           # nível da água com a garrafa cheia
MIN_LEVEL = 0.05                # passou do chute de goles? fica um restinho até "acabei"


class WaterBottle:
    def __init__(self):
        self.root = tk.Tk()
        self.root.overrideredirect(True)                 # sem barra de título
        self.root.attributes("-topmost", True)           # sempre por cima
        self.root.attributes("-transparentcolor", KEY)
        self.root.configure(bg=KEY)
        x, y = self._load_pos()
        self.root.geometry(f"{W}x{H}+{x}+{y}")

        self.c = tk.Canvas(self.root, width=W, height=H, bg=KEY, highlightthickness=0)
        self.c.pack()

        self.level = 1.0          # o que está desenhado (0 vazia, 1 cheia)
        self.override = None      # (nível, até quando): usado na animação de "acabei a garrafa"
        self.phase = 0.0          # ondinha
        self.wobble = 0.0         # balanço extra da água depois de um gole
        self.bubbles = []
        self.online = False
        self.status = {"sips_this_bottle": 0, "est_sips_per_bottle": 8, "bottle_ml": 710,
                       "sips_today": 0, "bottles_today": 0}

        self.menu = tk.Menu(self.root, tearoff=0)
        self.menu.add_command(label="Acabei a garrafa", command=self._bottle)
        self.menu.add_command(label="Média por garrafa…", command=self._show_average)
        self.menu.add_separator()
        self.menu.add_command(label="Sair", command=self.root.destroy)

        self.c.bind("<ButtonPress-1>", self._press)
        self.c.bind("<B1-Motion>", self._drag)
        self.c.bind("<ButtonRelease-1>", self._release)
        self.c.bind("<Button-3>", lambda e: self.menu.tk_popup(e.x_root, e.y_root))

        threading.Thread(target=self._poll, daemon=True).start()
        self._tick()

    # ---------- posição ----------
    def _load_pos(self):
        try:
            p = json.loads(POS_FILE.read_text())
            return p["x"], p["y"]
        except Exception:
            return self.root.winfo_screenwidth() - W - 40, 80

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
            self._sip()

    # ---------- ações ----------
    def _sip(self):
        self.status = {**self.status, "sips_this_bottle": self.status["sips_this_bottle"] + 1,
                       "sips_today": self.status["sips_today"] + 1}   # desce já, sem esperar a rede
        self.wobble = 6.0
        for _ in range(6):   # bolhinhas de ar entrando, como numa garrafa de verdade
            self.bubbles.append([random.uniform(36, 74), BODY_BOT - 6, random.uniform(2, 4), random.uniform(1.5, 3)])
        self._post("/sip")

    def _bottle(self):
        self.override = (0.0, time.monotonic() + 1.3)   # esvazia, depois entra a garrafa nova
        self.wobble = 8.0
        self._post("/bottle")

    def _show_average(self):
        s = self.status
        sips = s.get("est_sips_per_bottle")
        rem = s.get("est_reminders_per_bottle")
        n = s.get("bottles_measured", 0)
        if not n:
            msg = f"Ainda sem garrafas medidas.\nUsando o chute de {sips:g} goles por garrafa."
        else:
            msg = f"Média das últimas {n} garrafas:\n{sips:g} goles"
            if rem is not None:
                msg += f" e {rem:g} lembretes"
            msg += f"\n≈ {round(s['bottle_ml'] / sips)} ml por gole"
        top = tk.Toplevel(self.root)
        top.attributes("-topmost", True)
        top.title("Garrafinha")
        tk.Label(top, text=msg, padx=16, pady=12, font=("Segoe UI", 10), justify="left").pack()
        tk.Button(top, text="OK", command=top.destroy, width=8).pack(pady=(0, 10))

    # ---------- rede ----------
    def _request(self, path, method="GET"):
        req = urllib.request.Request(PIRANHA + path, method=method, data=b"" if method == "POST" else None)
        with urllib.request.urlopen(req, timeout=3) as r:
            return json.loads(r.read())

    def _post(self, path):
        def go():
            try:
                self.status, self.online = self._request(path, "POST"), True
            except Exception:
                self.online = False
        threading.Thread(target=go, daemon=True).start()

    def _poll(self):
        while True:
            try:
                self.status, self.online = self._request("/status"), True
            except Exception:
                self.online = False
            time.sleep(20)

    # ---------- desenho ----------
    def _target(self):
        if self.override:
            lvl, until = self.override
            if time.monotonic() < until:
                return lvl
            self.override = None
        s = self.status
        sips = s.get("sips_this_bottle", 0)
        if sips == 0:
            return 1.0
        return max(MIN_LEVEL, 1 - sips / max(1, s.get("est_sips_per_bottle", 8)))

    def _tick(self):
        self.level += (self._target() - self.level) * 0.07
        self.phase += 0.15
        self.wobble *= 0.95
        self._draw()
        self.root.after(33, self._tick)                     # ~30 quadros por segundo

    def _draw(self):
        c = self.c
        c.delete("all")
        on = self.online
        water = WATER if on else OFFLINE

        # água dentro do corpo da garrafa, com a superfície ondulando
        surface = BODY_BOT - (BODY_BOT - FULL_Y) * self.level
        l, r = BODY_L + 4, BODY_R - 4
        if self.level > 0.01:
            steps = 12
            amp = 1.5 + self.wobble
            top = []
            for i in range(steps + 1):
                x = l + (r - l) * i / steps
                tilt = math.sin(self.phase * 0.5) * self.wobble * (i / steps - 0.5)   # balança de lado
                top += [x, surface + math.sin(self.phase + i * 0.9) * amp * 0.4 + tilt]
            bottom = [r, BODY_BOT - 8, r - 4, BODY_BOT - 4, l + 4, BODY_BOT - 4, l, BODY_BOT - 8]
            c.create_polygon(top + bottom, fill=water, outline="")
            c.create_line(top, fill=WATER_TOP if on else "#d8d8d8", width=2, smooth=True)

        # bolhinhas subindo até a superfície
        alive = []
        for b in self.bubbles:
            b[1] -= b[3]
            if b[1] > surface + 3:
                c.create_oval(b[0] - b[2], b[1] - b[2], b[0] + b[2], b[1] + b[2], outline="white", width=1.5)
                alive.append(b)
        self.bubbles = alive

        # contorno da garrafa
        outline = GLASS_LOW if (on and self.level < 0.2) else GLASS
        c.create_line(NECK_L, NECK_TOP, NECK_L, NECK_BOT, BODY_L, BODY_TOP,
                      BODY_L, BODY_BOT - 8, BODY_L + 4, BODY_BOT, BODY_R - 4, BODY_BOT, BODY_R, BODY_BOT - 8,
                      BODY_R, BODY_TOP, NECK_R, NECK_BOT, NECK_R, NECK_TOP,
                      fill=outline, width=4, joinstyle="round", capstyle="round")
        c.create_line(BODY_L + 9, BODY_TOP + 10, BODY_L + 9, BODY_BOT - 18, fill="white", width=3, capstyle="round")   # brilho
        c.create_rectangle(NECK_L - 3, NECK_TOP - 12, NECK_R + 3, NECK_TOP, fill=CAP if on else OFFLINE, outline="")    # tampa

        # etiqueta
        s = self.status
        if on:
            left_ml = round(s.get("bottle_ml", 710) * self._target())
            text = f"≈{left_ml} ml · {s.get('sips_this_bottle', 0)} goles"
        else:
            text = "piranha offline"
        c.create_rectangle(4, 170, W - 4, 192, fill="white", outline=outline, width=2)
        c.create_text(W // 2, 181, text=text, fill="#2e5d3a", font=("Segoe UI", 8, "bold"))

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    WaterBottle().run()
