class Problem(Exception):
    def __init__(self, status: int, code: str):
        super().__init__(code)
        self.status = status
        self.code = code


class Retryable(Exception):
    def __init__(self, code: str, delay: int = 0):
        super().__init__(code)
        self.code = code
        self.delay = delay
