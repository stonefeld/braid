class BraidError(Exception):
    def __init__(self, message, stderr=""):
        super().__init__(message)
        self.stderr = stderr
