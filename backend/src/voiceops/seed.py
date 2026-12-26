"""Fill the database with a few made-up customers and orders.

Run: uv run python -m voiceops.seed
Add --reset to delete everything first and start again.
"""
import sys

from voiceops.auth import hash_password
from voiceops.db import create_tables, drop_tables, pool

PASSWORD = "practice-store"     # the same for every made-up customer

CUSTOMERS = [
    ("ACC100", "asha01", "asha@example.com", "Asha Rao"),
    ("ACC200", "ravi22", "ravi@example.com", "Ravi Menon"),
    ("ACC300", "meera7", "meera@example.com", "Meera Shah"),
    ("ACC900", "staff1", "staff@example.com", "Store Staff"),
]
# order id, username, item, price in paise, status, days since delivery (None = not delivered)
ORDERS = [
    ("1001", "asha01", "Blue running shoes", 249900, "delivered", 5),
    ("1002", "asha01", "Cotton shirt", 89900, "shipped", None),
    ("1003", "ravi22", "Leather jacket", 599900, "delivered", 45),
    ("1004", "meera7", "Backpack", 149900, "delivered", 2),
    ("1005", "meera7", "Coffee club, monthly", 49900, "delivered", 3),
]
# order id, amount due in paise, days until the bill is due
SUBSCRIPTIONS = [("1005", 49900, 4)]


def seed(conn, password_hash):
    for customer in CUSTOMERS:
        conn.execute(
            """
            INSERT INTO customers (account_id, username, email, full_name, password_hash, is_staff)
            VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING
            """,
            (*customer, password_hash, customer[1] == "staff1"),
        )
    for order_id, username, item, amount, status, days in ORDERS:
        conn.execute(
            """
            INSERT INTO orders (id, customer_id, item, amount_paise, status, delivered_at)
            SELECT %s, id, %s, %s, %s, now() - make_interval(days => %s) FROM customers WHERE username = %s
            ON CONFLICT DO NOTHING
            """,
            (order_id, item, amount, status, days, username),
        )
    for order_id, amount, days in SUBSCRIPTIONS:
        conn.execute(
            "INSERT INTO subscriptions (order_id, amount_due_paise, due_date) VALUES (%s, %s, current_date + %s) ON CONFLICT DO NOTHING",
            (order_id, amount, days),
        )


if __name__ == "__main__":
    with pool:
        if "--reset" in sys.argv:
            drop_tables()
        create_tables()
        with pool.connection() as conn:
            seed(conn, hash_password(PASSWORD))
    print(f"Ready: {len(CUSTOMERS)} users and {len(ORDERS)} orders")
