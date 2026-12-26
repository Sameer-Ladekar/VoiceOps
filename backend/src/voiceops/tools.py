"""The 8 tools the AI agent can use, and the check that runs before any of them.

The model only suggests a tool call. This file decides if it is allowed to run.
"""
import json
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

from voiceops import store

# Spaces around the text are removed, and an empty value is refused
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class PurchaseDetails(BaseModel):
    model_config = ConfigDict(extra="forbid")       # a detail the tool doesn't know is refused too
    username: Text = Field(description="Username on the store account")
    email: Text = Field(description="Email address on the store account")
    order_id: Text = Field(description="ID of the order")


class AccountDetails(BaseModel):
    model_config = ConfigDict(extra="forbid")
    customer_name: Text = Field(description="Full name of the customer")
    account_id: Text = Field(description="ID of the customer account")
    order_id: Text = Field(description="ID of the order")


# The descriptions are word for word the ones the model was trained on
TOOLS = {
    "start_return": (PurchaseDetails, store.start_return,
        "Start the return or refund of an item the customer bought."),
    "check_refund_status": (PurchaseDetails, store.check_refund_status,
        "Check or update a refund that was already requested."),
    "dispute_charge": (PurchaseDetails, store.dispute_charge,
        "Report a wrong charge for a purchase the customer did not make or already returned."),
    "find_missing_package": (PurchaseDetails, store.find_missing_package,
        "Trace a package that was sent but never arrived."),
    "extend_subscription": (AccountDetails, store.extend_subscription,
        "Give the customer more time to pay for a subscription."),
    "pay_subscription_bill": (AccountDetails, store.pay_subscription_bill,
        "Take a payment for a subscription bill."),
    "check_subscription_bill": (AccountDetails, store.check_subscription_bill,
        "Look up the due date or the amount due for a subscription."),
    "request_price_match": (AccountDetails, store.request_price_match,
        "Ask for a lower price because the item was cheaper elsewhere or on another day."),
}


def describe_tools():
    """Return the text for each tool that the model reads."""
    texts = []
    for name, (details_type, _, description) in TOOLS.items():
        fields = details_type.model_fields
        properties = {field: {"type": "string", "description": info.description} for field, info in fields.items()}
        parameters = {"type": "dict", "required": list(fields), "properties": properties}
        texts.append(json.dumps({"name": name, "description": description, "parameters": parameters}))
    return texts


def run_tool(customer_id, name, arguments):
    """Run a tool for the logged-in customer. Their id comes from the login, never from the model."""
    if name not in TOOLS:
        raise store.StoreError(f"There is no tool called {name}.", status_code=404)
    details_type, function, _ = TOOLS[name]
    try:
        details = details_type.model_validate(arguments)
    except ValidationError as error:
        wrong = sorted({str(e["loc"][0]) if e["loc"] else "arguments" for e in error.errors()})
        raise store.StoreError("Missing or wrong details: " + ", ".join(wrong), status_code=422)
    return function(customer_id, **details.model_dump())
