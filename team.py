"""WSGI entry for a private test environment behind HTTPS."""
from run import create_app

app = create_app(demo=False)
