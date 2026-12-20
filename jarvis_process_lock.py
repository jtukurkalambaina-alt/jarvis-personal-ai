from pathlib import Path
import msvcrt

BASE_DIR = Path(__file__).resolve().parent
LOCK_FILE = BASE_DIR / "jarvis_process.lock"


class JarvisProcessLock:
    def __init__(self):
        self.file = None
        self.acquired = False

    def acquire(self):
        if self.acquired:
            return True, "Process lock already acquired."

        try:
            self.file = open(LOCK_FILE, "a+b")

            self.file.seek(0)
            if self.file.read(1) == b"":
                self.file.seek(0)
                self.file.write(b"0")
                self.file.flush()

            self.file.seek(0)

            try:
                msvcrt.locking(
                    self.file.fileno(),
                    msvcrt.LK_NBLCK,
                    1
                )
            except OSError:
                self.file.close()
                self.file = None
                return False, "Another JARVIS instance is already running."

            self.acquired = True
            return True, "JARVIS process lock acquired."

        except OSError as error:
            if self.file is not None:
                self.file.close()
                self.file = None

            return False, f"Could not acquire process lock: {error}"

    def release(self):
        if not self.acquired or self.file is None:
            return False, "No process lock is held."

        try:
            self.file.seek(0)

            msvcrt.locking(
                self.file.fileno(),
                msvcrt.LK_UNLCK,
                1
            )

            self.file.close()
            self.file = None
            self.acquired = False

            return True, "JARVIS process lock released."

        except OSError as error:
            return False, f"Could not release process lock: {error}"
