import os

_twisted = os.environ.get('TWISTED_REACTOR') or os.environ.get('TWISTED_REACTOR_CLASS')
if _twisted and 'asyncioreactor' in _twisted:
    try:
        # attempt to install asyncio reactor
        from twisted.internet import asyncioreactor
        asyncioreactor.install()
    except Exception:
        try:
            # fallback import path
            import twisted.internet.asyncioreactor as asyncioreactor
            asyncioreactor.install()
        except Exception:
            # ignore failures; Scrapy will report mismatch if still incompatible
            pass

