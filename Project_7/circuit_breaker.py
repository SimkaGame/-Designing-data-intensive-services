
import time

class CircuitBreaker:
    def __init__(self, fail_max=3, reset_timeout=5):
        self.fail_max = fail_max
        self.reset_timeout = reset_timeout
        self.failures = 0
        self.state = "CLOSED"
        self.opened_at = None

    def call(self, function):
        if self.state == "OPEN":
            if time.time() - self.opened_at >= self.reset_timeout:
                self.state = "HALF_OPEN"
                print("HALF_OPEN")
            else:
                print("OPEN: запрос заблокирован")
                return

        try:
            result = function()
            self.failures = 0
            self.state = "CLOSED"
            print("CLOSED")
            return result
        except Exception:
            self.failures += 1
            print("Ошибка:", self.failures)

            if self.failures >= self.fail_max:
                self.state = "OPEN"
                self.opened_at = time.time()
                print("OPEN")


def failing_service():
    raise Exception("Service unavailable")


breaker = CircuitBreaker()

for _ in range(4):
    breaker.call(failing_service)
