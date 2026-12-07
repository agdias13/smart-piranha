from adafruit_servokit import ServoKit

kit = ServoKit(channels=16)
servo = kit.servo[0]
servo.set_pulse_width_range(450, 2600)   # adjust these while calibrating

while True:
    servo.angle = float(input("angle 0-180: "))