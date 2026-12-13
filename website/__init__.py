"""
The Planet Postcards website.

Start it from the project folder with:

    flask --app website run --debug

Flask looks inside this package for a function called create_app() and
calls it to build the app. Building the app in a function (an "app
factory") means the tests can build their own copy pointing at a small
test database.
"""

from pathlib import Path

from flask import Flask, render_template

from . import db, views

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATABASE = PROJECT_ROOT / "data" / "planets.db"


def create_app(test_config=None):
    app = Flask(__name__)
    app.config["DATABASE"] = str(DEFAULT_DATABASE)
    if test_config:
        app.config.update(test_config)

    # Close the database connection at the end of every request.
    app.teardown_appcontext(db.close_db)

    # The pages themselves live in views.py.
    app.register_blueprint(views.pages)

    # Every template gets the data refresh info, so the footer can always
    # say where the numbers came from and how fresh they are.
    @app.context_processor
    def add_refresh_info():
        try:
            return {"refresh": db.get_refresh()}
        except db.NoDataError:
            return {"refresh": None}

    @app.errorhandler(404)
    def not_found(error):
        return render_template("404.html"), 404

    @app.errorhandler(db.NoDataError)
    def no_data(error):
        return render_template("no_data.html"), 503

    return app
