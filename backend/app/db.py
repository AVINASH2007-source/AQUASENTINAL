from app.core.config import Settings


def open_database(settings: Settings):
    if settings.mode == "demo":
        from app.persistence.demo import DemoDatabase

        return DemoDatabase(settings.demo_file)
    from app.persistence.database import Database

    return Database()
