from .base import Provider, ProviderUnavailable


class UnavailableProvider(Provider):
    """Used while no provider is set up on the server. Shows as "Coming soon"; never sends anything anywhere."""

    name = "unavailable"

    def __init__(self, why: str = "needs an API key"):
        self.why = why

    def ready(self):
        return False, self.why

    def answer(self, **kwargs):
        raise ProviderUnavailable("The assistant is coming soon.")
