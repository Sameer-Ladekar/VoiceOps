"""The store's rules, one function for each tool the AI agent can use.

Every function runs in one transaction: all of its changes are saved, or none of them.
"""
from datetime import datetime, timedelta, timezone

from voiceops.db import pool
from voiceops.settings import settings


class StoreError(Exception):
    """A request the store cannot accept. The message is safe to show to the customer."""

    def __init__(self, message, status_code=409):
        super().__init__(message)
        self.status_code = status_code


def rupees(paise):
    return paise / 100


# ---------- Finding the order ----------

def find_order(conn, customer_id, customer_match, values, order_id):
    """Return the order only if it belongs to the logged-in customer and every detail is right, and lock it.

    FOR UPDATE makes a second request for the same order wait here until the first one is done.
    The error is the same whichever detail is wrong. Otherwise a stranger could use it to find
    out which usernames, emails or order numbers exist.
    """
    order = conn.execute(
        f"""
        SELECT orders.*
        FROM orders JOIN customers ON customers.id = orders.customer_id
        WHERE orders.id = %s AND customers.id = %s AND {customer_match}
        FOR UPDATE OF orders
        """,
        (order_id, customer_id, *values),
    ).fetchone()
    if order is None:
        raise StoreError("I can't find an order with these details.", status_code=404)
    return order


def find_purchase(conn, customer_id, username, email, order_id):
    match = "lower(customers.username) = lower(%s) AND lower(customers.email) = lower(%s)"
    return find_order(conn, customer_id, match, (username, email), order_id)


def find_account_order(conn, customer_id, customer_name, account_id, order_id):
    match = "lower(customers.full_name) = lower(%s) AND lower(customers.account_id) = lower(%s)"
    return find_order(conn, customer_id, match, (customer_name, account_id), order_id)


# ---------- Returns and refunds ----------

def find_refund(conn, order_id):
    return conn.execute("SELECT * FROM refunds WHERE order_id = %s", (order_id,)).fetchone()


def show_refund(refund):
    return {"order_id": refund["order_id"], "refund_rupees": rupees(refund["amount_paise"]), "status": refund["status"]}


def start_return(customer_id, username, email, order_id):
    """Start a return and create its refund. Asking again gives the same refund, never a second one."""
    with pool.connection() as conn:
        order = find_purchase(conn, customer_id, username, email, order_id)
        refund = find_refund(conn, order_id)
        if refund:
            return show_refund(refund)

        if order["status"] != "delivered":
            raise StoreError("This order has not been delivered yet, so it can't be returned.")
        if datetime.now(timezone.utc) - order["delivered_at"] > timedelta(days=settings.return_days):
            raise StoreError(f"Returns are only possible within {settings.return_days} days of delivery.")

        refund = conn.execute(
            "INSERT INTO refunds (order_id, amount_paise) VALUES (%s, %s) RETURNING *",
            (order_id, order["amount_paise"]),
        ).fetchone()
        conn.execute("UPDATE orders SET status = 'returned' WHERE id = %s", (order_id,))
        # Saved in the same transaction, so there is never a refund without a job to pay it
        conn.execute("INSERT INTO jobs (refund_id) VALUES (%s)", (refund["id"],))
        return show_refund(refund)


def check_refund_status(customer_id, username, email, order_id):
    with pool.connection() as conn:
        find_purchase(conn, customer_id, username, email, order_id)
        refund = find_refund(conn, order_id)
    if refund is None:
        raise StoreError("There is no refund for this order.", status_code=404)
    return show_refund(refund)


# ---------- Cases for the store's staff ----------

def open_case(conn, order_id, kind):
    """Open a case, or return the one that is already there."""
    conn.execute("INSERT INTO cases (order_id, kind) VALUES (%s, %s) ON CONFLICT DO NOTHING", (order_id, kind))
    case = conn.execute("SELECT * FROM cases WHERE order_id = %s AND kind = %s", (order_id, kind)).fetchone()
    return {"order_id": order_id, "case_id": case["id"], "kind": kind, "status": case["status"]}


def list_cases():
    """Return the open cases, oldest first, for the store's staff."""
    with pool.connection() as conn:
        return conn.execute(
            "SELECT id AS case_id, order_id, kind, status, created_at FROM cases WHERE status = 'open' ORDER BY id LIMIT 100"
        ).fetchall()


def close_case(case_id):
    with pool.connection() as conn:
        case = conn.execute(
            "UPDATE cases SET status = 'closed' WHERE id = %s RETURNING id AS case_id, order_id, kind, status", (case_id,)
        ).fetchone()
    if case is None:
        raise StoreError("There is no case with this number.", status_code=404)
    return case


def find_missing_package(customer_id, username, email, order_id):
    with pool.connection() as conn:
        order = find_purchase(conn, customer_id, username, email, order_id)
        if order["status"] == "placed":
            raise StoreError("This order has not been sent yet.")
        if order["status"] == "returned":
            raise StoreError("This order was already returned.")
        return open_case(conn, order_id, "missing_package")


def dispute_charge(customer_id, username, email, order_id):
    with pool.connection() as conn:
        find_purchase(conn, customer_id, username, email, order_id)
        return open_case(conn, order_id, "disputed_charge")


def request_price_match(customer_id, customer_name, account_id, order_id):
    with pool.connection() as conn:
        order = find_account_order(conn, customer_id, customer_name, account_id, order_id)
        if order["status"] == "returned":
            raise StoreError("This order was already returned.")
        return open_case(conn, order_id, "price_match")


# ---------- Subscriptions ----------

def find_subscription(conn, customer_id, customer_name, account_id, order_id):
    find_account_order(conn, customer_id, customer_name, account_id, order_id)
    subscription = conn.execute("SELECT * FROM subscriptions WHERE order_id = %s", (order_id,)).fetchone()
    if subscription is None:
        raise StoreError("This order is not a subscription.")
    return subscription


def show_subscription(subscription):
    return {
        "order_id": subscription["order_id"],
        "amount_due_rupees": rupees(subscription["amount_due_paise"]),
        "due_date": subscription["due_date"].isoformat(),
    }


def check_subscription_bill(customer_id, customer_name, account_id, order_id):
    with pool.connection() as conn:
        return show_subscription(find_subscription(conn, customer_id, customer_name, account_id, order_id))


def pay_subscription_bill(customer_id, customer_name, account_id, order_id):
    """Mark the bill as paid. This is a practice store, so no real money moves."""
    with pool.connection() as conn:
        find_subscription(conn, customer_id, customer_name, account_id, order_id)
        return show_subscription(conn.execute(
            "UPDATE subscriptions SET amount_due_paise = 0 WHERE order_id = %s RETURNING *", (order_id,)).fetchone())


def extend_subscription(customer_id, customer_name, account_id, order_id):
    """Give more time to pay, once for each bill."""
    with pool.connection() as conn:
        subscription = find_subscription(conn, customer_id, customer_name, account_id, order_id)
        if subscription["amount_due_paise"] == 0:
            raise StoreError("This bill is already paid.")
        if subscription["extended"]:
            raise StoreError("This bill was already extended once.")
        return show_subscription(conn.execute(
            "UPDATE subscriptions SET due_date = due_date + %s, extended = TRUE WHERE order_id = %s RETURNING *",
            (settings.extension_days, order_id)).fetchone())
