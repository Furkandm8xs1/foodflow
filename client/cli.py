"""FoodFlow console client (Iteration 3).

Owner: Ediz Sivrikaya

Reads one command per line, sends it to the right service through FoodFlowApi
and prints the answer. It keeps only the session (who is logged in); every
business rule is checked by the service that owns it (Information Expert at
service level). The client never crashes: refusals and stopped services are
printed as "Sorry: ..." (same text as the D5 failure DSD) and the prompt comes back.

Run:  python -m client.cli      (services must be started with ./run.sh)
"""

from __future__ import annotations

from typing import Any

from client import formatter
from client.api_client import ApiError, FoodFlowApi, ServiceUnavailable

NONE = "none"
CUSTOMER = "customer"
OWNER = "owner"
COURIER = "courier"

BANNER = r"""
 _____                 _ _____ _
|  ___|__   ___   __| |  ___| | _____      __
| |_ / _ \ / _ \ / _` | |_  | |/ _ \ \ /\ / /
|  _| (_) | (_) | (_| |  _| | | (_) \ V  V /
|_|  \___/ \___/ \__,_|_|   |_|\___/ \_/\_/
"""

HELP_TEXT = """\
Commands for everyone:
  restaurants [--cuisine NAME] [--district NAME] | menu RESTAURANT_ID | couriers
  register --name NAME --email EMAIL --district DISTRICT --street STREET
  login customer EMAIL | login owner RESTAURANT_ID PIN | login courier COURIER_ID PIN
  logout | help | exit
Customer:
  add ITEM_ID QUANTITY | qty ITEM_ID QUANTITY | remove ITEM_ID | clear | cart
  order | orders | cancel ORDER_NUMBER
Restaurant owner:
  orders | accept ORDER_NUMBER PREP_MINUTES | reject ORDER_NUMBER --reason TEXT | ready ORDER_NUMBER
  additem --name NAME --category CAT --price PRICE | price ITEM_ID PRICE
  available ITEM_ID | unavailable ITEM_ID
Courier:
  online | offline | job | pickup ORDER_NUMBER | deliver ORDER_NUMBER"""


class InputError(Exception):
    """The user typed a command with wrong or missing arguments."""


def parse_options(words: list[str]) -> dict[str, str]:
    """Read '--key some words --other value' into {'key': 'some words', 'other': 'value'}."""
    options: dict[str, str] = {}
    key = ""
    for word in words:
        if word.startswith("--"):
            key = word[2:]
            options[key] = ""
        elif key == "":
            raise InputError(f"Unexpected word '{word}'. Options start with --.")
        elif options[key] == "":
            options[key] = word
        else:
            options[key] = options[key] + " " + word
    return options


def whole_number(text: str, label: str) -> int:
    try:
        return int(text)
    except ValueError:
        raise InputError(f"{label} must be a whole number, not '{text}'.")


class ConsoleClient:
    def __init__(self, api: FoodFlowApi) -> None:
        self.api = api
        self.running = True
        self.role = NONE
        self.customer_id = 0
        self.customer_email = ""
        self.restaurant_id = ""
        self.courier_id = ""

    def prompt(self) -> str:
        if self.role == CUSTOMER:
            return f"customer {self.customer_email} > "
        if self.role == OWNER:
            return f"owner {self.restaurant_id} > "
        if self.role == COURIER:
            return f"courier {self.courier_id} > "
        return "> "

    def run(self) -> None:
        print(BANNER)
        print("FoodFlow — type 'help' for commands.")
        while self.running:
            try:
                line = input(self.prompt())
            except EOFError:
                break
            output = self.handle(line)
            if output:
                print(output)

    def handle(self, line: str) -> str:
        """Run one command and return the text to print. Never raises."""
        words = line.split()
        if not words:
            return ""
        try:
            return self.dispatch(words[0].lower(), words[1:])
        except InputError as error:
            return f"Sorry: {error}"
        except ApiError as error:
            return f"Sorry: {error.detail}"
        except ServiceUnavailable as error:
            return f"Sorry: {error}"

    def dispatch(self, command: str, args: list[str]) -> str:
        if command == "help":
            return HELP_TEXT
        if command == "exit" or command == "quit":
            self.running = False
            return "Goodbye."
        if command == "restaurants":
            return self.restaurants(args)
        if command == "menu":
            self.need_args(args, 1, "menu RESTAURANT_ID")
            return formatter.menu(self.api.get_menu(args[0]))
        if command == "couriers":
            return formatter.courier_list(self.api.list_couriers())
        if command == "register":
            return self.register(args)
        if command == "login":
            return self.login(args)
        if command == "logout":
            self.role = NONE
            return "Logged out."
        if command == "orders":
            return self.orders()

        if command in ("add", "qty", "remove", "clear", "cart", "order", "cancel"):
            self.need_role(CUSTOMER)
            return self.customer_command(command, args)
        if command in ("accept", "reject", "ready", "additem", "price", "available", "unavailable"):
            self.need_role(OWNER)
            return self.owner_command(command, args)
        if command in ("online", "offline", "job", "pickup", "deliver"):
            self.need_role(COURIER)
            return self.courier_command(command, args)
        raise InputError(f"Unknown command '{command}'. Type 'help'.")

    # ------------------------------------------------------------ everyone

    def restaurants(self, args: list[str]) -> str:
        options = parse_options(args)
        restaurants = self.api.list_restaurants(options.get("cuisine"), options.get("district"))
        return formatter.restaurant_list(restaurants)

    def register(self, args: list[str]) -> str:
        options = parse_options(args)
        for key in ("name", "email", "district", "street"):
            if not options.get(key):
                raise InputError("Use: register --name NAME --email EMAIL --district DISTRICT --street STREET")
        customer = self.api.register_customer(
            options["name"], options["email"], options["district"], options["street"]
        )
        self.start_customer_session(customer)
        return f"Registered {customer['name']} <{customer['email']}>. You are logged in."

    def login(self, args: list[str]) -> str:
        usage = "Use: login customer EMAIL | login owner RESTAURANT_ID PIN | login courier COURIER_ID PIN"
        if not args:
            raise InputError(usage)
        kind = args[0].lower()
        if kind == CUSTOMER and len(args) == 2:
            customer = self.api.login_customer(args[1])
            self.start_customer_session(customer)
            return f"Logged in as customer {customer['name']}."
        if kind == OWNER and len(args) == 3:
            owner = self.api.login_owner(args[1], args[2])
            self.role = OWNER
            self.restaurant_id = owner["restaurantId"]
            return f"Logged in as owner of {owner['name']}."
        if kind == COURIER and len(args) == 3:
            courier = self.api.login_courier(args[1], args[2])
            self.role = COURIER
            self.courier_id = courier["id"]
            return f"Logged in as courier {courier['name']}."
        raise InputError(usage)

    def orders(self) -> str:
        if self.role == CUSTOMER:
            return formatter.order_list(self.api.customer_orders(self.customer_id))
        if self.role == OWNER:
            return formatter.order_list(self.api.restaurant_orders(self.restaurant_id))
        raise InputError("Please log in as a customer or restaurant owner first.")

    # ------------------------------------------------------------ customer

    def customer_command(self, command: str, args: list[str]) -> str:
        cid = self.customer_id
        if command == "add":
            self.need_args(args, 2, "add ITEM_ID QUANTITY")
            quantity = whole_number(args[1], "QUANTITY")
            return formatter.cart(self.api.add_to_cart(cid, args[0], quantity))
        if command == "qty":
            self.need_args(args, 2, "qty ITEM_ID QUANTITY")
            quantity = whole_number(args[1], "QUANTITY")
            return formatter.cart(self.api.change_quantity(cid, args[0], quantity))
        if command == "remove":
            self.need_args(args, 1, "remove ITEM_ID")
            return formatter.cart(self.api.remove_from_cart(cid, args[0]))
        if command == "clear":
            self.api.clear_cart(cid)
            return "Cart cleared."
        if command == "cart":
            return formatter.cart(self.api.get_cart(cid))
        if command == "order":
            return formatter.receipt(self.api.place_order(cid))
        # cancel
        self.need_args(args, 1, "cancel ORDER_NUMBER")
        order_id = whole_number(args[0], "ORDER_NUMBER")
        order = self.api.cancel_order(order_id, cid)
        return f"Order #{order['id']} is {order['status']}."

    # --------------------------------------------------------------- owner

    def owner_command(self, command: str, args: list[str]) -> str:
        rid = self.restaurant_id
        if command == "accept":
            self.need_args(args, 2, "accept ORDER_NUMBER PREP_MINUTES")
            order_id = whole_number(args[0], "ORDER_NUMBER")
            minutes = whole_number(args[1], "PREP_MINUTES")
            order = self.api.accept_order(order_id, rid, minutes)
            text = f"Order #{order['id']} accepted (ready in {order['prepMinutes']} min)."
            if order.get("assignedCourierId"):
                return text + f" Courier {order['assignedCourierId']} assigned."
            return text + " No courier is free; the order is waiting for one."
        if command == "reject":
            if not args:
                raise InputError("Use: reject ORDER_NUMBER --reason TEXT")
            order_id = whole_number(args[0], "ORDER_NUMBER")
            reason = parse_options(args[1:]).get("reason", "")
            order = self.api.reject_order(order_id, rid, reason)
            return f"Order #{order['id']} rejected."
        if command == "ready":
            self.need_args(args, 1, "ready ORDER_NUMBER")
            order = self.api.mark_ready(whole_number(args[0], "ORDER_NUMBER"), rid)
            return f"Order #{order['id']} is READY."
        if command == "additem":
            options = parse_options(args)
            for key in ("name", "category", "price"):
                if not options.get(key):
                    raise InputError("Use: additem --name NAME --category CAT --price PRICE")
            item = self.api.add_menu_item(rid, options["name"], options["category"], options["price"])
            return f"Added {item['id']} {item['name']} ({item['price']} TL)."
        if command == "price":
            self.need_args(args, 2, "price ITEM_ID PRICE")
            item = self.api.change_price(rid, args[0], args[1].replace(",", "."))
            return f"Updated price of {item['id']} to {item['price']} TL."
        # available / unavailable
        self.need_args(args, 1, f"{command} ITEM_ID")
        item = self.api.set_available(rid, args[0], command == "available")
        return f"Marked {item['id']} as {command}."

    # ------------------------------------------------------------- courier

    def courier_command(self, command: str, args: list[str]) -> str:
        courier = self.courier_id
        if command == "online":
            status = self.api.go_online(courier)
            if status.get("assignedOrderId"):
                return f"You are online. New job: order #{status['assignedOrderId']}."
            return "You are online."
        if command == "offline":
            self.api.go_offline(courier)
            return "You are offline."
        if command == "job":
            job = self.api.current_job(courier)
            if job.get("activeOrderId") is None:
                return "  You have no active delivery."
            return formatter.receipt(self.api.get_order(job["activeOrderId"]))
        self.need_args(args, 1, f"{command} ORDER_NUMBER")
        order_id = whole_number(args[0], "ORDER_NUMBER")
        if command == "pickup":
            self.api.pick_up(courier, order_id)
            return f"Order #{order_id} picked up."
        # deliver
        result = self.api.deliver(courier, order_id)
        text = f"Order #{order_id} delivered."
        if result.get("nextAssignedOrderId"):
            text += f" New job: order #{result['nextAssignedOrderId']}."
        return text

    # ------------------------------------------------------------- helpers

    def start_customer_session(self, customer: dict[str, Any]) -> None:
        self.role = CUSTOMER
        self.customer_id = customer["id"]
        self.customer_email = customer["email"]

    def need_role(self, role: str) -> None:
        if self.role == role:
            return
        if role == CUSTOMER:
            raise InputError("Please log in as a customer first (register or login customer EMAIL).")
        if role == OWNER:
            raise InputError("Please log in as a restaurant owner first: login owner RESTAURANT_ID PIN")
        raise InputError("Please log in as a courier first: login courier COURIER_ID PIN")

    def need_args(self, args: list[str], count: int, usage: str) -> None:
        if len(args) != count:
            raise InputError(f"Use: {usage}")


def main() -> None:
    ConsoleClient(FoodFlowApi.from_environment()).run()


if __name__ == "__main__":
    main()
