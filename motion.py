import threading
from adafruit_servokit import ServoKit
import config

kit = ServoKit(channels=16)
lock = threading.Lock()      # rastreamento e fala mandam comandos ao mesmo tempo


class Joint:
    def __init__(self, cfg):
        self.cfg = cfg
        self.servo = kit.servo[cfg["channel"]]
        self.servo.set_pulse_width_range(*cfg["pulse"])
        self.pos = self.target = cfg["rest"]
        self._write()

    def _write(self):
        """Manda a posição para o servo. reverse=True espelha o ângulo (servo montado ao contrário)."""
        angle = 180 - self.pos if self.cfg.get("reverse") else self.pos
        with lock:
            self.servo.angle = angle

    def aim(self, angle):
        """Escolhe para onde ir, limitado à faixa segura."""
        self.target = max(self.cfg["min"], min(self.cfg["max"], angle))

    def step(self, max_speed=config.MAX_SPEED):
        """Anda um pouco em direção ao alvo. Chame a cada quadro."""
        delta = max(-max_speed, min(max_speed, self.target - self.pos))
        self.pos += delta
        self._write()

    def rest(self):
        self.aim(self.cfg["rest"])


pan, tilt, jaw = Joint(config.PAN), Joint(config.TILT), Joint(config.JAW)