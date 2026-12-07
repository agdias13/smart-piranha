import time
from adafruit_servokit import ServoKit

kit = ServoKit(channels=16)
servo = kit.servo[0]

for angle in (90, 0, 180, 90):
    print("going to", angle)
    servo.angle = angle
    time.sleep(1.5)