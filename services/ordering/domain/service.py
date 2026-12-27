"""Application/domain coordinator for the Ordering microservice (Port 8002).

GRASP Controller & Low Coupling; SOLID SRP & DIP:
  - Receives every Ordering system operation from the thin FastAPI router via OrderingUseCases.
  - Delegates entity invariants to Customer, Cart, Order, and DeliveryFeeCalculator.
  - Depends solely on domain-owned Protocols (repositories, CatalogGateway, DeliveryGateway, Clock).
  - Enforces validate-first -> remote HTTP call -> local SQLite commit so a downstream 503
    never crashes the service and never leaves half-saved state in ordering.db.
"""

from __future__ import annotations

from decimal import Decimal

from services.ordering.domain.errors import ConflictError, NotFoundError, ValidationError
from services.ordering.domain.fee import DeliveryFeeCalculator
from services.ordering.domain.models import (
    Cart,
    CartItemEntry,
    CartLineView,
    CartSummary,
    Customer,
    Order,
    OrderLine,
    OrderStatus,
    quantize_money,
)
from services.ordering.domain.ports import (
    CartRepository,
    CatalogGateway,
    Clock,
    CustomerRepository,
    DeliveryGateway,
    DistrictRepository,
    OrderRepository,
)


class OrderingService:
    """Implements all Ordering use cases (F1, F5-F7, F9-F11, F14-F16, BR-1..BR-14, BR-17)."""

    def __init__(
        self,
        *,
        customers: CustomerRepository,
        carts: CartRepository,
        orders: OrderRepository,
        districts: DistrictRepository,
        catalog_gateway: CatalogGateway,
        delivery_gateway: DeliveryGateway,
        clock: Clock,
        fee_calculator: DeliveryFeeCalculator | None = None,
    ) -> None:
        self._customers = customers
        self._carts = carts
        self._orders = orders
        self._districts = districts
        self._catalog = catalog_gateway
        self._delivery = delivery_gateway
        self._clock = clock
        self._fee_calculator = fee_calculator or DeliveryFeeCalculator(districts)

    # ------------------------------------------------------------------ Customers (F1)

    def register_customer(self, name: str, email: str, district: str, street: str) -> Customer:
        """Register a new customer in a known delivery district with a unique e-mail (BR-4, BR-8)."""
        canonical_district = self._districts.canonical_name(district)
        if canonical_district is None:
            raise ValidationError(
                f"We do not deliver to '{district}'.",
                code="UNKNOWN_DISTRICT",
            )
        customer = Customer.create(
            name=name,
            email=email,
            district=canonical_district,
            street=street,
        )
        if self._customers.exists_by_email(customer.email):
            raise ConflictError(
                f"A customer with e-mail '{customer.email}' already exists.",
                code="DUPLICATE_EMAIL",
            )
        return self._customers.create(customer)

    def login_customer(self, email: str) -> Customer:
        """Look up a registered customer by e-mail (case-insensitive, F1)."""
        if not email or not email.strip():
            raise ValidationError("E-mail must not be empty.", code="BLANK_FIELD")
        customer = self._customers.find_by_email(email.strip().lower())
        if customer is None:
            raise NotFoundError(
                f"No customer with e-mail '{email.strip()}'. Register first.",
                code="CUSTOMER_NOT_FOUND",
            )
        return customer

    # ------------------------------------------------------------------ Cart (F5, F6)

    def add_cart_item(self, customer_id: int, item_id: str, quantity: int) -> CartSummary:
        """Add an available item from an open restaurant to the customer's cart (BR-1..3, BR-10, BR-17)."""
        customer = self._require_customer(customer_id)
        CartItemEntry.require_valid_quantity(quantity)

        # Remote Catalog check before any local cart write (no half-save on 503).
        snapshot = self._catalog.get_item_with_restaurant(item_id)
        if not snapshot.restaurant_open:
            raise ConflictError(
                f"{snapshot.restaurant_name} is currently closed and cannot accept cart items.",
                code="RESTAURANT_CLOSED",
            )
        if not snapshot.available:
            raise ConflictError(
                f"'{snapshot.item_name}' is currently unavailable and cannot be added to the cart.",
                code="ITEM_UNAVAILABLE",
            )

        cart = self._carts.find_by_customer_id(customer_id) or Cart(customer_id=customer_id)
        cart.add_item(
            restaurant_id=snapshot.restaurant_id,
            restaurant_name=snapshot.restaurant_name,
            restaurant_district=snapshot.restaurant_district,
            item_id=snapshot.item_id,
            quantity=quantity,
        )
        self._carts.save(cart)
        return self._build_cart_summary(customer, cart)

    def get_cart(self, customer_id: int) -> CartSummary:
        """Return the customer's current cart with live Catalog prices and BR-12 fee (F6, BR-17)."""
        customer = self._require_customer(customer_id)
        cart = self._carts.find_by_customer_id(customer_id)
        return self._build_cart_summary(customer, cart)

    def update_cart_item(self, customer_id: int, item_id: str, quantity: int) -> CartSummary:
        """Change the quantity of an existing cart line (F6, BR-1)."""
        customer = self._require_customer(customer_id)
        cart = self._carts.find_by_customer_id(customer_id)
        if cart is None or cart.is_empty:
            raise NotFoundError(f"Item '{item_id}' is not in your cart.", code="CART_ITEM_NOT_FOUND")
        cart.change_quantity(item_id, quantity)
        self._carts.save(cart)
        return self._build_cart_summary(customer, cart)

    def remove_cart_item(self, customer_id: int, item_id: str) -> CartSummary:
        """Remove one item from the customer's cart (F6, BR-2)."""
        customer = self._require_customer(customer_id)
        cart = self._carts.find_by_customer_id(customer_id)
        if cart is None or cart.is_empty:
            raise NotFoundError(f"Item '{item_id}' is not in your cart.", code="CART_ITEM_NOT_FOUND")
        cart.remove_item(item_id)
        if cart.is_empty:
            self._carts.clear(customer_id)
            return CartSummary.empty(customer_id)
        self._carts.save(cart)
        return self._build_cart_summary(customer, cart)

    def clear_cart(self, customer_id: int) -> CartSummary:
        """Remove all items from the customer's cart (F6)."""
        self._require_customer(customer_id)
        self._carts.clear(customer_id)
        return CartSummary.empty(customer_id)

    # ------------------------------------------------------------------ Place & Query Orders (F7, F9, F16)

    def place_order(self, customer_id: int) -> Order:
        """Validate live menu/openness/minimum basket via Catalog and atomically place the order."""
        customer = self._require_customer(customer_id)
        cart = self._carts.find_by_customer_id(customer_id)
        if cart is None or cart.is_empty or cart.restaurant_id is None:
            raise ConflictError("Your cart is empty. Add items before ordering.", code="EMPTY_CART")

        # Validate against live Catalog BEFORE allocating an order ID or writing ordering.db.
        live_menu = self._catalog.get_restaurant_menu(cart.restaurant_id)
        if not live_menu.restaurant_open:
            raise ConflictError(
                f"{live_menu.restaurant_name} is currently closed and cannot accept orders.",
                code="RESTAURANT_CLOSED",
            )

        menu_by_id = {item.item_id.upper(): item for item in live_menu.items}
        order_lines: list[OrderLine] = []
        for entry in cart.items:
            live_item = menu_by_id.get(entry.item_id.upper())
            if live_item is None or not live_item.available:
                label = live_item.name if live_item is not None else entry.item_id
                raise ConflictError(
                    f"'{label}' in your cart is currently unavailable. Remove it before placing the order.",
                    code="ITEM_UNAVAILABLE",
                )
            # BR-7 & BR-17: freeze item name and price snapshot at placement time.
            order_lines.append(
                OrderLine.snapshot_of(
                    item_id=live_item.item_id,
                    item_name=live_item.name,
                    unit_price=live_item.price,
                    quantity=entry.quantity,
                )
            )

        subtotal = quantize_money(sum((line.line_total for line in order_lines), Decimal("0.00")))
        if subtotal < live_menu.minimum_basket:
            raise ValidationError(
                f"Cart subtotal ({subtotal:.2f} TL) is below the minimum basket "
                f"({live_menu.minimum_basket:.2f} TL) of {live_menu.restaurant_name}.",
                code="BELOW_MINIMUM_BASKET",
            )

        delivery_fee = self._fee_calculator.calculate_fee(
            live_menu.restaurant_district,
            customer.address.district,
        )
        order_id = self._orders.next_order_id()
        order = Order.place(
            order_id=order_id,
            customer=customer,
            restaurant_id=live_menu.restaurant_id,
            restaurant_name=live_menu.restaurant_name,
            restaurant_district=live_menu.restaurant_district,
            lines=order_lines,
            delivery_fee=delivery_fee,
        )
        # BR-7 & BR-18: save order + lines and clear cart in one SQLite transaction.
        self._orders.save_order_and_clear_cart(order, customer_id)
        return order

    def list_customer_orders(self, customer_id: int) -> list[Order]:
        """List all orders placed by the given customer (F7, F16)."""
        self._require_customer(customer_id)
        return self._orders.find_by_customer_id(customer_id)

    def get_order(self, order_id: int) -> Order:
        """Fetch a single order by its ID (F16)."""
        return self._require_order(order_id)

    def list_restaurant_orders(
        self,
        restaurant_id: str,
        status: OrderStatus | None = None,
    ) -> list[Order]:
        """List orders for a restaurant, optionally filtered by status (F9, F16)."""
        if not restaurant_id or not restaurant_id.strip():
            raise ValidationError("Restaurant ID must not be empty.", code="BLANK_FIELD")
        return self._orders.find_by_restaurant_id(restaurant_id.strip().upper(), status=status)

    # ------------------------------------------------------------------ Order Lifecycle (F10, F11, F14)

    def cancel_order(
        self,
        order_id: int,
        *,
        customer_id: int | None = None,
        customer_email: str | None = None,
    ) -> Order:
        """Cancel a PLACED order for its owning customer (F11, BR-13, BR-14)."""
        order = self._require_order(order_id)
        order.cancel(customer_id=customer_id, customer_email=customer_email)
        self._orders.save(order)
        return order

    def accept_order(
        self,
        order_id: int,
        prep_minutes: int,
        restaurant_id: str | None = None,
    ) -> Order:
        """Accept a PLACED order, request Delivery assignment, and commit ONLY on success (BR-13..15)."""
        order = self._require_order(order_id)

        # Step 1: validate local rules in memory BEFORE touching Delivery or ordering.db.
        order.validate_accept(prep_minutes, restaurant_id=restaurant_id)

        # Step 2: call Delivery (8003). If Delivery is down (503), ordering.db stays PLACED (Demo Step 6).
        assignment = self._delivery.request_assignment(
            order.id,
            order.restaurant_district,
            order.delivery_address.district,
        )

        # Step 3: apply transition and commit to ordering.db only after Delivery confirmed.
        order.accept(
            prep_minutes=prep_minutes,
            assigned_courier_id=assignment.courier_id,
            restaurant_id=restaurant_id,
        )
        self._orders.save(order)
        return order

    def reject_order(
        self,
        order_id: int,
        reason: str,
        restaurant_id: str | None = None,
    ) -> Order:
        """Reject a PLACED order with a mandatory non-blank reason (F10, BR-13, BR-14)."""
        order = self._require_order(order_id)
        order.reject(reason, restaurant_id=restaurant_id)
        self._orders.save(order)
        return order

    def mark_ready(self, order_id: int, restaurant_id: str | None = None) -> Order:
        """Mark an ACCEPTED order as READY for courier pickup (F10, BR-14)."""
        order = self._require_order(order_id)
        order.mark_ready(restaurant_id=restaurant_id)
        self._orders.save(order)
        return order

    def mark_picked_up(self, order_id: int, courier_id: str) -> Order:
        """Mark a READY order as PICKED_UP when called by Delivery (F14, BR-14, BR-16)."""
        order = self._require_order(order_id)
        order.mark_picked_up(courier_id)
        self._orders.save(order)
        return order

    def mark_delivered(self, order_id: int, courier_id: str) -> Order:
        """Mark a PICKED_UP order as DELIVERED when called by Delivery (F14, BR-14, BR-16)."""
        order = self._require_order(order_id)
        order.mark_delivered(courier_id)
        self._orders.save(order)
        return order

    def assign_courier(self, order_id: int, courier_id: str) -> Order:
        """Assign a courier to a waiting ACCEPTED/READY order on Delivery FIFO dispatch (BR-15)."""
        order = self._require_order(order_id)
        order.assign_courier(courier_id)
        self._orders.save(order)
        return order

    # ------------------------------------------------------------------ Helpers

    def _require_customer(self, customer_id: int) -> Customer:
        customer = self._customers.find_by_id(customer_id)
        if customer is None:
            raise NotFoundError(f"Customer #{customer_id} not found.", code="CUSTOMER_NOT_FOUND")
        return customer

    def _require_order(self, order_id: int) -> Order:
        order = self._orders.find_by_id(order_id)
        if order is None:
            raise NotFoundError(f"Order #{order_id} not found.", code="ORDER_NOT_FOUND")
        return order

    def _build_cart_summary(self, customer: Customer, cart: Cart | None) -> CartSummary:
        if cart is None or cart.is_empty or cart.restaurant_id is None:
            return CartSummary.empty(customer.id or 0)

        live_menu = self._catalog.get_restaurant_menu(cart.restaurant_id)
        menu_by_id = {item.item_id.upper(): item for item in live_menu.items}

        lines: list[CartLineView] = []
        subtotal = Decimal("0.00")
        for entry in cart.items:
            live_item = menu_by_id.get(entry.item_id.upper())
            if live_item is None:
                lines.append(
                    CartLineView(
                        item_id=entry.item_id,
                        item_name=entry.item_id,
                        unit_price=Decimal("0.00"),
                        quantity=entry.quantity,
                        line_total=Decimal("0.00"),
                        available=False,
                    )
                )
                continue
            unit_price = quantize_money(live_item.price)
            line_total = quantize_money(unit_price * entry.quantity)
            subtotal = quantize_money(subtotal + line_total)
            lines.append(
                CartLineView(
                    item_id=live_item.item_id,
                    item_name=live_item.name,
                    unit_price=unit_price,
                    quantity=entry.quantity,
                    line_total=line_total,
                    available=live_item.available,
                )
            )

        delivery_fee = self._fee_calculator.calculate_fee(
            live_menu.restaurant_district,
            customer.address.district,
        )
        total = quantize_money(subtotal + delivery_fee)
        return CartSummary(
            customer_id=customer.id or 0,
            restaurant_id=live_menu.restaurant_id,
            restaurant_name=live_menu.restaurant_name,
            restaurant_district=live_menu.restaurant_district,
            minimum_basket=live_menu.minimum_basket,
            lines=lines,
            subtotal=subtotal,
            delivery_fee=delivery_fee,
            total=total,
        )
