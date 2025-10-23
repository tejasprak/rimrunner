web: gunicorn app:app --timeout 90
release: python -c "from app import app, db; app.app_context().push(); db.create_all()"
