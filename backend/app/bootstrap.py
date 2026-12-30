"""Create the first administrator from a trusted local terminal."""
import getpass

from app.api.accounts import insert_account
from app.api.contracts import Registration
from app.core.config import Settings
from app.db import open_database


def main():
    config=Settings.load()
    body=Registration(name=input("Display name: "),email=input("Email: "),password=getpass.getpass("Password (12+ characters): "))
    db=open_database(config)
    try:
        db.ready()
        with db.transaction() as q:
            if q("SELECT id FROM accounts WHERE role='admin' LIMIT 1").fetchone():
                raise SystemExit("Administrator already exists. Use authenticated user management.")
            account=insert_account(q,body,"admin")
        print("Administrator created:",account["id"])
    finally:
        db.close()


if __name__=="__main__":
    main()
