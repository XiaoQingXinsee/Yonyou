"""retry_utils 模块测试"""

import pytest
import time
from unittest.mock import Mock

from retry_utils import (
    retry_on_failure,
    retry_on_failure_with_result,
    CircuitBreaker,
    CircuitBreakerOpenError,
    RateLimiter,
)


class TestRetryOnFailure:
    """重试装饰器测试"""

    def test_success_first_try(self):
        @retry_on_failure(max_attempts=3)
        def succeed():
            return "ok"
        assert succeed() == "ok"

    def test_retry_on_failure(self):
        attempts = [0]

        @retry_on_failure(max_attempts=3, delay=0.01, exceptions=(ConnectionError,))
        def flaky():
            attempts[0] += 1
            if attempts[0] < 3:
                raise ConnectionError("try again")
            return "success"

        assert flaky() == "success"
        assert attempts[0] == 3

    def test_max_attempts_exceeded(self):
        @retry_on_failure(max_attempts=2, delay=0.01)
        def always_fail():
            raise ConnectionError("failed")

        with pytest.raises(ConnectionError):
            always_fail()


class TestRetryOnFailureWithResult:
    """基于结果的重试测试"""

    def test_retry_on_specific_result(self):
        @retry_on_failure_with_result(
            max_attempts=3,
            delay=0.01,
            retry_on_result=lambda x: x == "retry"
        )
        def check_result():
            if not hasattr(check_result, 'count'):
                check_result.count = 0
            check_result.count += 1
            if check_result.count < 2:
                return "retry"
            return "done"

        assert check_result() == "done"


class TestCircuitBreaker:
    """熔断器测试"""

    def test_initial_state_closed(self):
        cb = CircuitBreaker(failure_threshold=3)
        assert cb.state == CircuitBreaker.CLOSED
        assert cb.is_available()

    def test_opens_after_threshold(self):
        cb = CircuitBreaker(failure_threshold=2, recovery_timeout=0.1, expected_exceptions=(ConnectionError,))
        mock = Mock(side_effect=ConnectionError("failed"))

        # 第一次调用失败
        with pytest.raises(ConnectionError):
            cb.call(mock)

        # 第二次调用失败，触发熔断
        with pytest.raises(ConnectionError):
            cb.call(mock)

        assert cb.state == CircuitBreaker.OPEN
        assert not cb.is_available()

    def test_half_open_after_recovery_timeout(self):
        cb = CircuitBreaker(failure_threshold=1, recovery_timeout=0.05, expected_exceptions=(ConnectionError,))
        mock = Mock(side_effect=ConnectionError("failed"))

        with pytest.raises(ConnectionError):
            cb.call(mock)

        assert cb.state == CircuitBreaker.OPEN
        time.sleep(0.1)
        assert cb.state == CircuitBreaker.HALF_OPEN

    def test_closes_on_success(self):
        cb = CircuitBreaker(failure_threshold=1)
        cb._state = CircuitBreaker.HALF_OPEN
        cb.record_success()
        assert cb.state == CircuitBreaker.CLOSED


class TestRateLimiter:
    """限流器测试"""

    def test_initial_tokens_equal_capacity(self):
        limiter = RateLimiter(rate=10.0, capacity=5.0)
        assert limiter.capacity == 5.0
        assert limiter._tokens == 5.0

    def test_acquire_success(self):
        limiter = RateLimiter(rate=10.0, capacity=10.0)
        assert limiter.acquire(tokens=1.0, blocking=False)

    def test_acquire_blocking(self):
        limiter = RateLimiter(rate=100.0, capacity=1.0)
        limiter.acquire()  # 消耗 1 个
        assert not limiter.acquire(tokens=1.0, blocking=False)

    def test_context_manager(self):
        limiter = RateLimiter(rate=10.0, capacity=10.0)
        with limiter:
            pass  # 不抛异常即成功
