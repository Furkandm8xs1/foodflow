"""Turns the JSON answers of the services into console text.

Owner: Ediz Sivrikaya

Only layout lives here (same look as the Iteration 2 ConsoleFormatter).
Money values arrive from the services as 2-decimal strings such as "29.00",
so nothing is calculated here - every total comes from the service.
"""

from __future__ import annotations

from typing import Any


def money(value: str) -> str:
    return f"{value:>9} TL"


def restaurant_list(restaurants: list[dict[str, Any]]) -> str:
    if not restaurants:
        return "  No restaurants found."
    lines = []
    for r in restaurants:
        if r["open"]:
            state = "OPEN"
        else:
            state = "CLOSED"
        lines.append(
            f"  {r['id']:<4} {r['name']:<22} {r['cuisine']:<11} {r['district']:<11} "
            f"min {money(r['minimumBasket'])}  {state}"
        )
    return "\n".join(lines)


def menu(data: dict[str, Any]) -> str:
    if data["open"]:
        state = "OPEN"
    else:
        state = "CLOSED"
    lines = [
        f"  {data['restaurantName']} ({data['district']})  "
        f"minimum basket {data['minimumBasket']} TL  {state}"
    ]
    # Group the items by category, keeping the order of the menu.
    categories: list[str] = []
    for item in data["items"]:
        if item["category"] not in categories:
            categories.append(item["category"])
    for category in categories:
        lines.append(f"  {category}")
        for item in data["items"]:
            if item["category"] == category:
                line = f"    {item['id']:<8} {item['name']:<24} {money(item['price'])}"
                if not item["available"]:
                    line += "  (unavailable)"
                lines.append(line)
    return "\n".join(lines)


def cart(data: dict[str, Any]) -> str:
    if not data["lines"]:
        return "  Your cart is empty."
    lines = [f"  Cart from {data['restaurantName']}"]
    for line in data["lines"]:
        text = f"    {line['itemId']:<8} {line['quantity']:>2} x {line['itemName']:<20} {money(line['lineTotal'])}"
        if not line.get("available", True):
            text += "  (unavailable)"
        lines.append(text)
    lines.append(f"  Subtotal:                           {money(data['subtotal'])}")
    lines.append(f"  Delivery fee:                       {money(data['deliveryFee'])}")
    lines.append(f"  Total:                              {money(data['total'])}")
    return "\n".join(lines)


def receipt(order: dict[str, Any]) -> str:
    lines = [
        "  ---------------- RECEIPT ----------------",
        f"  Order #{order['id']}  status: {order['status']}",
        f"  Restaurant: {order['restaurantName']}",
        f"  Customer:   {order['customerEmail']}",
        f"  Deliver to: {order['customerDistrict']}, {order['deliveryStreet']}",
    ]
    if order.get("prepMinutes") is not None:
        lines.append(f"  Prep time:  {order['prepMinutes']} min")
    if order.get("assignedCourierId"):
        lines.append(f"  Courier:    {order['assignedCourierId']}")
    if order.get("rejectionReason"):
        lines.append(f"  Rejected:   {order['rejectionReason']}")
    for line in order["lines"]:
        lines.append(
            f"    {line['quantity']:>2} x {line['itemName']:<20} {money(line['unitPrice'])} {money(line['lineTotal'])}"
        )
    lines.append(f"  Subtotal:                           {money(order['subtotal'])}")
    lines.append(f"  Delivery fee:                       {money(order['deliveryFee'])}")
    lines.append(f"  Total:                              {money(order['total'])}")
    lines.append("  Payment: cash on delivery")
    lines.append("  -----------------------------------------")
    return "\n".join(lines)


def order_list(orders: list[dict[str, Any]]) -> str:
    if not orders:
        return "  No orders yet."
    lines = []
    for order in orders:
        text = f"  #{order['id']:<5} {order['restaurantName']:<22} {order['status']:<10} {money(order['total'])}"
        if order.get("assignedCourierId"):
            text += f" [courier: {order['assignedCourierId']}]"
        lines.append(text)
    return "\n".join(lines)


def courier_list(couriers: list[dict[str, Any]]) -> str:
    if not couriers:
        return "  No couriers."
    lines = []
    for c in couriers:
        if not c["online"]:
            state = "OFFLINE"
        elif c.get("activeOrderId") is not None:
            state = f"BUSY (order #{c['activeOrderId']})"
        else:
            state = "AVAILABLE"
        lines.append(f"  {c['id']:<4} {c['name']:<18} {c['currentDistrict']:<12} {state}")
    return "\n".join(lines)
