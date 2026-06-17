"""MailSource 추상 인터페이스. 모든 어댑터는 raw rfc822 바이트를 yield 한다."""
from abc import ABC, abstractmethod


class MailSource(ABC):
    name = "base"

    @abstractmethod
    def fetch(self):
        """raw rfc822 메일 바이트(bytes)를 순차적으로 yield."""
        raise NotImplementedError
