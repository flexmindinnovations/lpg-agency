"""The tap-to-choose menu for registered customers (ADR-088).

Buttons follow fixed steps with no model call, so they cost no AI tokens and
work without an AI key. Typed questions still go to the assistant.

WhatsApp shows up to three buttons, or a list behind one button, never both.
So a longer set of choices shows its first two as buttons and the rest behind
"More options" (`_fit`), whose id names the step to rebuild them from.

A button's id carries the whole step (`qty:<cylinder>:2`), so nothing needs
remembering between taps. The one exception is a complaint's description,
which is typed: the conversation's `awaiting` field holds the category.

Every action runs through the same tools the assistant uses
(`execute_customer_tool`), so the rules (own orders only, cylinder cap,
stock, quote then confirm) are the same however the customer asks.

To add an option: a row in `MENU`, its label in `texts.py`, a branch in
`_step`. WhatsApp allows ten rows.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import TYPE_CHECKING, Any

from lpg.application.whatsapp.ports import Choice
from lpg.application.whatsapp.texts import (
    CHOOSE_LANGUAGE,
    LANGUAGES,
    status_text,
    text,
)
from lpg.application.whatsapp.tools import (
    MAX_QUANTITY_PER_ORDER,
    business_date,
    execute_customer_tool,
)
from lpg.domain.complaint.value_objects import ComplaintCategory

if TYPE_CHECKING:
    from lpg.application.whatsapp.tools import CustomerToolContext

#: The main menu, in the order shown: (button id, label key).
MENU: tuple[tuple[str, str], ...] = (
    ("book", "book"),
    ("track", "track"),
    ("cancel_order", "cancel_order"),
    ("pay", "pay"),
    ("complaint", "complaint"),
    ("leak", "leak"),
    ("staff", "staff"),
    ("language", "language"),
)

_COMPLAINTS: tuple[tuple[ComplaintCategory, str], ...] = (
    (ComplaintCategory.LATE_DELIVERY, "late"),
    (ComplaintCategory.DAMAGED_CYLINDER, "damaged"),
    (ComplaintCategory.SHORT_DELIVERY, "short"),
    (ComplaintCategory.BILLING_DISPUTE, "billing"),
    (ComplaintCategory.DRIVER_CONDUCT, "driver_conduct"),
    (ComplaintCategory.OTHER, "other"),
)

_GREETINGS = frozenset(
    {"hi", "hii", "hiii", "hello", "hey", "menu", "start", "namaste", "namaskar"}
    | {"नमस्ते", "नमस्कार", "मेनू", "हाय", "हेलो"}
)
_LANGUAGE_WORDS = frozenset({"language", "lang", "भाषा"})

_OPEN_STATUSES = frozenset(
    {"booked", "confirmed", "assigned", "ready_for_dispatch", "out_for_delivery"}
)
_DAYS = ("today", "tomorrow", "day_after")
#: WhatsApp's limit on list rows.
_MAX_ROWS = 10
#: WhatsApp's limits on reply buttons.
_MAX_BUTTONS = 3
_MAX_BUTTON_TITLE = 20
_MORE = "more:"


@dataclass(frozen=True, slots=True)
class MenuReply:
    body: str
    choices: tuple[Choice, ...] = ()
    #: Label of the button that opens a list of more than three choices.
    button_label: str = ""


@dataclass(frozen=True, slots=True)
class CustomerProfile:
    name: str
    active: bool


class CustomerMenu:
    def __init__(
        self, ctx: CustomerToolContext, *, profile: CustomerProfile, language: str | None
    ) -> None:
        self._ctx = ctx
        self._profile = profile
        self._language = language

    async def handle(
        self, *, message_text: str, reply_id: str | None, awaiting: str | None
    ) -> MenuReply | None:
        """The reply for a tap, a greeting or an awaited description; `None`
        hands the message to the assistant."""
        word = message_text.strip().strip("!.?।").lower()
        wants_menu = reply_id is None and word in _GREETINGS

        if reply_id is not None and reply_id.startswith("lang:"):
            chosen = reply_id.removeprefix("lang:")
            if chosen in LANGUAGES:
                await self._save(language=chosen)
                return self._fit(self._main_menu(), "menu")
        if self._language is None or (reply_id is None and word in _LANGUAGE_WORDS):
            await self._await(None)
            return self._language_choice()
        if reply_id is not None:
            if awaiting is not None:
                await self._await(None)
            if reply_id.startswith(_MORE):
                return await self._rest(reply_id.removeprefix(_MORE))
            return self._fit(await self._step(reply_id), reply_id)
        if wants_menu:
            await self._await(None)
            return self._fit(self._main_menu(), "menu")
        if awaiting is not None and awaiting.startswith("complaint:"):
            await self._await(None)
            return await self._raise(awaiting.removeprefix("complaint:"), message_text)
        return None

    # ------------------------------------------------------------- replies

    def _t(self, key: str, **values: object) -> str:
        return text(key, self._language, **values)

    def _with_menu(self, body: str, *extra: Choice) -> MenuReply:
        return MenuReply(body, (*extra, Choice("menu", self._t("menu"))), self._t("choose"))

    def _list(self, body: str, choices: list[Choice]) -> MenuReply:
        return MenuReply(body, tuple(choices[:_MAX_ROWS]), self._t("choose"))

    def _main_menu(self) -> MenuReply:
        return self._list(
            self._t("greeting", name=self._profile.name.split(" ")[0]),
            [Choice(option, self._t(label)) for option, label in MENU],
        )

    def _language_choice(self) -> MenuReply:
        return MenuReply(
            CHOOSE_LANGUAGE,
            tuple(Choice(f"lang:{code}", name) for code, name in LANGUAGES.items()),
            "Language",
        )

    def _failed(self, result: dict[str, object]) -> MenuReply:
        return self._with_menu(f"{self._t('failed')}\n{result['error']}")

    def _fit(self, reply: MenuReply, step: str) -> MenuReply:
        """Puts choices on buttons where WhatsApp's limits allow it."""
        if not reply.choices or any(len(c.title) > _MAX_BUTTON_TITLE for c in reply.choices):
            return reply
        shown = reply.choices
        if len(shown) > _MAX_BUTTONS:
            shown = shown[: _MAX_BUTTONS - 1]
        # A button has no second line, so prices and order details join the words.
        details = [f"{c.title}: {c.description}" for c in shown if c.description]
        body = "\n".join([reply.body, *([""] if details else []), *details])
        buttons = tuple(Choice(c.id, c.title) for c in shown)
        if len(reply.choices) > len(shown):
            buttons += (Choice(f"{_MORE}{step}", self._t("more")),)
        return MenuReply(body, buttons, reply.button_label)

    async def _rest(self, step: str) -> MenuReply:
        """The choices that did not fit on buttons, as a list. Only steps that
        read can have more than three, so running one again changes nothing."""
        reply = await self._step(step)
        if len(reply.choices) <= _MAX_BUTTONS:
            return self._fit(reply, step)
        return MenuReply(reply.body, reply.choices[_MAX_BUTTONS - 1 :], self._t("choose"))

    # --------------------------------------------------------------- state

    async def _save(self, *, language: str) -> None:
        self._language = language
        async with self._ctx.scope_factory() as scope:
            await scope.conversations.set_language(self._ctx.customer_phone, language)
            await scope.conversations.set_awaiting(self._ctx.customer_phone, None)
            await scope.unit_of_work.commit()

    async def _await(self, awaiting: str | None) -> None:
        async with self._ctx.scope_factory() as scope:
            await scope.conversations.set_awaiting(self._ctx.customer_phone, awaiting)
            await scope.unit_of_work.commit()

    async def _tool(self, name: str, **arguments: Any) -> Any:
        return await execute_customer_tool(self._ctx, name, arguments)

    # --------------------------------------------------------------- steps

    async def _step(self, reply_id: str) -> MenuReply:
        action, _, rest = reply_id.partition(":")
        args = rest.split(":") if rest else []
        match action, args:
            case "book", []:
                return await self._cylinders()
            case "cyl", [cylinder]:
                return self._quantities(cylinder)
            case "qty", [cylinder, quantity]:
                return self._days(cylinder, quantity)
            case "day", [cylinder, quantity, day]:
                return await self._addresses(cylinder, quantity, day)
            case "addr", [cylinder, quantity, day, address]:
                return await self._summary(cylinder, quantity, day, address)
            case "confirm", [quoted]:
                return await self._place(quoted)
            case "drop", []:
                await self._drop_quote()
                return self._with_menu(self._t("not_booked"))
            case "track", []:
                return await self._orders("track", open_only=False)
            case "track", [number]:
                return await self._status(number)
            case "cancel_order", []:
                return await self._orders("cancel_order", open_only=True)
            case "cancel_order", [number]:
                return MenuReply(
                    self._t("confirm_cancel", number=number),
                    (
                        Choice(f"cancel_yes:{number}", self._t("yes_cancel")),
                        Choice("menu", self._t("menu")),
                    ),
                )
            case "cancel_yes", [number]:
                return await self._cancel(number)
            case "pay", []:
                return await self._orders("pay", open_only=True)
            case "pay", [number]:
                return await self._pay(number)
            case "complaint", []:
                return self._list(
                    self._t("which_problem"),
                    [Choice(f"complaint:{c.value}", self._t(label)) for c, label in _COMPLAINTS],
                )
            case "complaint", [category]:
                await self._await(f"complaint:{category}")
                return MenuReply(self._t("describe"))
            case "leak", []:
                return await self._leak()
            case "staff", []:
                return await self._staff()
            case "language", []:
                return self._language_choice()
            case _:
                # The main menu button, and any button this version no longer has.
                return self._main_menu()

    async def _cylinders(self) -> MenuReply:
        if not self._profile.active:
            return self._with_menu(self._t("inactive"))
        result = await self._tool("list_cylinder_options")
        if "error" in result:
            return self._failed(result)
        options = result["cylinder_options"]
        if not options:
            return self._with_menu(self._t("no_cylinders"))
        return self._list(
            self._t("which_cylinder"),
            [Choice(f"cyl:{o['cylinder_type_id']}", o["name"], f"₹{o['price']}") for o in options],
        )

    def _quantities(self, cylinder: str) -> MenuReply:
        return self._list(
            self._t("how_many"),
            [Choice(f"qty:{cylinder}:{n}", str(n)) for n in range(1, MAX_QUANTITY_PER_ORDER + 1)],
        )

    def _days(self, cylinder: str, quantity: str) -> MenuReply:
        return MenuReply(
            self._t("which_day"),
            tuple(
                Choice(f"day:{cylinder}:{quantity}:{offset}", self._t(key))
                for offset, key in enumerate(_DAYS)
            ),
            self._t("choose"),
        )

    async def _addresses(self, cylinder: str, quantity: str, day: str) -> MenuReply:
        account = await self._tool("get_my_account")
        if "error" in account:
            return self._failed(account)
        addresses = account["delivery_addresses"]
        if not addresses:
            return self._with_menu(self._t("no_address"))
        primary = next((a for a in addresses if a["is_primary"]), None)
        if primary is not None or len(addresses) == 1:
            return await self._summary(
                cylinder, quantity, day, (primary or addresses[0])["address_id"]
            )
        return self._list(
            self._t("which_address"),
            [
                Choice(
                    f"addr:{cylinder}:{quantity}:{day}:{a['address_id']}",
                    a["address"],
                    a["address"],
                )
                for a in addresses
            ],
        )

    async def _summary(self, cylinder: str, quantity: str, day: str, address: str) -> MenuReply:
        if not (quantity.isdigit() and day.isdigit()):
            return self._main_menu()
        requested = business_date(self._ctx.turn_started_at) + timedelta(days=int(day))
        result = await self._tool(
            "prepare_order",
            cylinder_type_id=cylinder,
            quantity=int(quantity),
            address_id=address,
            preferred_date=requested.isoformat(),
        )
        if "error" in result:
            return self._failed(result)
        quote = result["quote"]
        async with self._ctx.scope_factory() as scope:
            pending = await scope.conversations.lock_pending_quote(self._ctx.customer_phone)
        if pending is None:
            return self._main_menu()
        return MenuReply(
            self._t(
                "summary",
                quantity=quote["quantity"],
                cylinder=quote["cylinder"],
                total=quote["estimated_total"] or "-",
                address=quote["delivery_address"],
                date=_day_month_year(quote["delivery_date"]),
            ),
            (
                # The id names this quote, so an old button cannot book a newer one.
                Choice(f"confirm:{_stamp(pending.quoted_at.timestamp())}", self._t("confirm")),
                Choice("book", self._t("change")),
                Choice("drop", self._t("cancel")),
            ),
        )

    async def _place(self, quoted: str) -> MenuReply:
        async with self._ctx.scope_factory() as scope:
            pending = await scope.conversations.lock_pending_quote(self._ctx.customer_phone)
        if pending is None or _stamp(pending.quoted_at.timestamp()) != quoted:
            return self._with_menu(self._t("stale_summary"), Choice("book", self._t("book")))
        result = await self._tool("place_order")
        if "error" in result:
            return self._failed(result)
        number = result["order_number"]
        return self._with_menu(
            self._t("booked", number=number), Choice(f"track:{number}", self._t("track"))
        )

    async def _drop_quote(self) -> None:
        async with self._ctx.scope_factory() as scope:
            await scope.conversations.set_pending_quote(self._ctx.customer_phone, None)
            await scope.unit_of_work.commit()

    async def _orders(self, action: str, *, open_only: bool) -> MenuReply:
        result = await self._tool("list_my_orders", limit=_MAX_ROWS)
        if "error" in result:
            return self._failed(result)
        orders = [
            o
            for o in result["orders"]
            if o["order_number"] and (not open_only or o["status"] in _OPEN_STATUSES)
        ]
        if not orders:
            return self._with_menu(self._t("no_open_orders" if open_only else "no_orders"))
        return self._list(
            self._t("which_order"),
            [
                Choice(
                    f"{action}:{o['order_number']}",
                    o["order_number"],
                    f"{status_text(o['status'], self._language)} · "
                    f"{_day_month_year(o['requested_date'])}",
                )
                for o in orders
            ],
        )

    async def _status(self, number: str) -> MenuReply:
        result = await self._tool("track_order", order_number=number)
        if "error" in result:
            return self._failed(result)
        body = self._t(
            "order_status",
            number=number,
            status=status_text(result["status"], self._language),
            date=_day_month_year(result["requested_date"]),
        )
        delivery = result.get("delivery")
        if delivery and delivery.get("driver_name"):
            body += "\n" + self._t("driver", driver=delivery["driver_name"])
        return self._with_menu(body)

    async def _cancel(self, number: str) -> MenuReply:
        result = await self._tool("cancel_order", order_number=number)
        if "error" in result:
            return self._failed(result)
        key = "cancel_pending" if result.get("pending_approval") else "cancelled"
        return self._with_menu(self._t(key, number=number))

    async def _pay(self, number: str) -> MenuReply:
        result = await self._tool("get_payment_link", order_number=number)
        if "error" in result:
            return self._failed(result)
        if not result["available"]:
            return self._with_menu(self._t("pay_unavailable"))
        return self._with_menu(
            self._t("pay_link", amount=result["amount"], number=number, url=result["payment_url"])
        )

    async def _raise(self, category: str, description: str) -> MenuReply:
        result = await self._tool("raise_complaint", category=category, description=description)
        if "error" in result:
            return self._failed(result)
        return self._with_menu(self._t("complaint_raised"))

    async def _leak(self) -> MenuReply:
        result = await self._tool(
            "raise_complaint",
            category=ComplaintCategory.GAS_LEAK_SAFETY.value,
            description="Customer reported a gas leak from the WhatsApp menu.",
        )
        # The advice goes out even when the complaint could not be saved.
        key = "leak_advice_only" if "error" in result else "leak_advice"
        return self._with_menu(self._t(key))

    async def _staff(self) -> MenuReply:
        async with self._ctx.scope_factory() as scope:
            await scope.conversations.hand_to_staff(self._ctx.customer_phone)
            await scope.unit_of_work.commit()
        return MenuReply(self._t("staff_coming"))


def _stamp(seconds: float) -> str:
    return str(int(seconds * 1000))


def _day_month_year(iso_date: str) -> str:
    return f"{date.fromisoformat(iso_date):%d-%m-%Y}"


def readable(reply: MenuReply) -> str:
    """The message as staff see it in the inbox: the words and the choices."""
    return "\n".join([reply.body, *(f"▫️ {choice.title}" for choice in reply.choices)])


__all__ = ["MENU", "CustomerMenu", "CustomerProfile", "MenuReply", "readable"]
