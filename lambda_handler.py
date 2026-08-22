"""
Lambda entry point. Mangum translates API Gateway's event/context shape
into a normal ASGI request against api.py's FastAPI app, and translates
the response back into what API Gateway expects -- this file exists only
because Lambda needs it; api.py itself has no idea Lambda is involved.
"""

from mangum import Mangum

from api import app

handler = Mangum(app)
