from __future__ import annotations

from loan_scoring_frontend import create_app
from loan_scoring_frontend import settings


app = create_app()


if __name__ == "__main__":
    app.run(host=settings.HOST, port=settings.PORT, debug=settings.DEBUG)
