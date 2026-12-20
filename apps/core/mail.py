"""The email backend every site uses: the real one, minus addresses that cannot exist.

Addresses at an `.invalid` domain (RFC 6761) can never receive mail. The test world's fake people live there
(docs/11, 2026-12-20), and so do deleted accounts (`deleted-<number>@invalid`). Sending to them would only bring
bounces back to the operators and hurt the domain's standing with other mail servers, so they are left out.
"""

from django.conf import settings
from django.core.mail import get_connection
from django.core.mail.backends.base import BaseEmailBackend


def undeliverable(address) -> bool:
    domain = str(address).rsplit("@", 1)[-1].strip().rstrip(">").lower()
    return domain == "invalid" or domain.endswith(".invalid")


class SkipInvalidAddresses(BaseEmailBackend):
    def __init__(self, fail_silently=False, **kwargs):
        super().__init__(fail_silently=fail_silently)
        self.inner = get_connection(settings.UNICORN_EMAIL_BACKEND, fail_silently=fail_silently, **kwargs)

    def open(self):
        return self.inner.open()

    def close(self):
        return self.inner.close()

    def send_messages(self, email_messages):
        keep = []
        for message in email_messages:
            message.to = [a for a in message.to if not undeliverable(a)]
            message.cc = [a for a in message.cc if not undeliverable(a)]
            message.bcc = [a for a in message.bcc if not undeliverable(a)]
            if message.to or message.cc or message.bcc:
                keep.append(message)
        return self.inner.send_messages(keep) if keep else 0
