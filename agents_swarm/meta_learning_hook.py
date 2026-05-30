import subprocess
import os
import time
import threading

class MetaLearningMonitor(threading.Thread):
    def __init__(self, interval=3600):
        super().__init__(daemon=True, name="MetaLearningMonitor")
        self.interval = interval

    def run(self):
        while True:
            time.sleep(self.interval)
            subprocess.run(["python", os.path.join(os.path.dirname(__file__), "meta_learner.py")])

def start_meta_learning():
    monitor = MetaLearningMonitor()
    monitor.start()
