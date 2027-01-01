"""The WhatsApp tap-to-choose menu (ADR-088): language, buttons and the steps
behind them, against the assistant tests' in-memory fakes."""

from __future__ import annotations

from dataclasses import dataclass, field

import pytest

from lpg.application.whatsapp import texts
from lpg.application.whatsapp.menu import MENU
from lpg.application.whatsapp.ports import Choice, InboundWhatsAppMessage
from lpg.application.whatsapp.texts import LANGUAGES
from lpg.infrastructure.whatsapp.cloud_api import interactive_message
from lpg.infrastructure.whatsapp.webhook import parse_inbound_messages
from tests.unit.test_whatsapp_assistant import (
    PHONE,
    FakeSender,
    ScriptedGateway,
    World,
    _order_for,
    _use_case,
    world,  # noqa: F401 - fixture
)


@dataclass
class MenuSender(FakeSender):
    choices: list[tuple[Choice, ...]] = field(default_factory=list)

    def __post_init__(self) -> None:
        super().__init__()

    async def send_text(self, *, phone_number_id: str, to: str, body: str) -> str | None:
        self.choices.append(())
        return await super().send_text(phone_number_id=phone_number_id, to=to, body=body)

    async def send_choices(
        self,
        *,
        phone_number_id: str,
        to: str,
        body: str,
        choices: tuple[Choice, ...],
        button_label: str,  # noqa: ARG002
    ) -> str | None:
        sent = await super().send_text(phone_number_id=phone_number_id, to=to, body=body)
        self.choices.append(choices)
        return sent


class Chat:
    """One customer tapping through the menu; any model call is recorded."""

    def __init__(self, world: World) -> None:  # noqa: F811
        self.sender = MenuSender()
        self.gateway = ScriptedGateway(answer="from the assistant")
        self.use_case = _use_case(world, self.gateway, self.sender)
        self._n = 0

    async def say(self, typed: str, reply_id: str | None = None) -> str:
        self._n += 1
        await self.use_case.execute(
            InboundWhatsAppMessage("1111", f"wamid.m{self._n}", PHONE, "Asha", typed, reply_id)
        )
        return self.sender.sent[-1][1]

    async def tap(self, reply_id: str) -> str:
        return await self.say(reply_id, reply_id)

    @property
    def ids(self) -> list[str]:
        return [choice.id for choice in self.sender.choices[-1]]


async def test_language_is_asked_once_and_remembered(world: World) -> None:  # noqa: F811
    world.conversations.language = None
    chat = Chat(world)

    first = await chat.say("I want a cylinder")
    assert "1906" in first
    assert chat.ids == ["lang:en", "lang:hi", "lang:mr"]

    assert "नमस्ते Asha" in await chat.tap("lang:hi")
    assert chat.ids == ["book", "track", "more:menu"]
    await chat.tap("more:menu")
    assert chat.ids == [option for option, _ in MENU][2:]
    assert "नमस्ते" in await chat.say("Hi!")
    assert await chat.say("when will it come?") == "from the assistant"
    assert "हिन्दी (hi)" in chat.gateway.seen_system_prompt


async def test_the_language_can_be_changed(world: World) -> None:  # noqa: F811
    chat = Chat(world)
    await chat.tap("language")
    assert chat.ids == ["lang:en", "lang:hi", "lang:mr"]
    assert "नमस्कार" in await chat.tap("lang:mr")
    assert world.conversations.language == "mr"


async def test_a_refill_is_booked_by_tapping(world: World) -> None:  # noqa: F811
    chat = Chat(world)
    await chat.say("menu")
    await chat.tap("book")
    await chat.tap(f"cyl:{world.cylinder.id}")
    assert chat.ids[2] == f"more:cyl:{world.cylinder.id}"
    two = chat.ids[1]
    await chat.tap(chat.ids[2])
    assert [i.rsplit(":", 1)[1] for i in chat.ids] == ["3", "4", "5"]
    await chat.tap(two)
    assert len(chat.ids) == 3
    summary = await chat.tap(chat.ids[0])

    assert "2 x 14.2 kg Domestic" in summary
    assert "₹1806.00" in summary
    assert world.orders.orders == []
    assert "booked" in await chat.tap(chat.ids[0])
    [order] = world.orders.orders
    assert order.booking_source == "whatsapp"
    assert chat.gateway.results == []


async def test_button_choices_keep_their_details_in_the_message(world: World) -> None:  # noqa: F811
    chat = Chat(world)
    body = await chat.tap("book")
    assert "14.2 kg Domestic: ₹903.00" in body
    assert chat.ids == [f"cyl:{world.cylinder.id}"]


async def test_an_old_confirm_button_books_nothing(world: World) -> None:  # noqa: F811
    chat = Chat(world)
    await chat.tap(f"day:{world.cylinder.id}:1:0")
    old_confirm = chat.ids[0]
    await chat.tap("drop")

    assert "out of date" in await chat.tap(old_confirm)
    assert world.orders.orders == []


async def test_only_own_orders_are_listed_and_tracked(world: World) -> None:  # noqa: F811
    world.orders.orders = [
        _order_for(world.customer, "ORD-1"),
        _order_for(world.other_customer, "ORD-2"),
    ]
    chat = Chat(world)

    await chat.tap("track")
    assert chat.ids == ["track:ORD-1"]
    assert "Booked" in await chat.tap("track:ORD-1")
    assert "could not be done" in await chat.tap("track:ORD-2")


def _awaiting(world: World) -> str | None:  # noqa: F811
    return world.conversations.awaiting


async def test_a_complaint_takes_the_next_typed_message(world: World) -> None:  # noqa: F811
    chat = Chat(world)
    await chat.tap("complaint")
    await chat.tap("complaint:LateDelivery")
    assert _awaiting(world) == "complaint:LateDelivery"

    # "Hi" abandons it rather than being filed as the description.
    await chat.say("hi")
    assert _awaiting(world) is None
    assert await chat.say("thanks") == "from the assistant"


async def test_talking_to_staff_pauses_the_assistant(world: World) -> None:  # noqa: F811
    chat = Chat(world)
    await chat.tap("staff")
    assert PHONE in world.conversations.paused
    before = len(chat.sender.sent)
    await chat.use_case.execute(
        InboundWhatsAppMessage("1111", "wamid.after", PHONE, "Asha", "hello")
    )
    assert len(chat.sender.sent) == before


async def test_the_menu_works_with_the_ai_budget_spent(world: World) -> None:  # noqa: F811
    world.runs.used_today = 10**9
    chat = Chat(world)
    await chat.say("hi")
    assert chat.ids[0] == "book"


@pytest.mark.parametrize("key", list(texts._TEXTS))
def test_every_sentence_is_written_in_every_language(key: str) -> None:
    row = texts._TEXTS[key]
    assert len(row) == len(LANGUAGES)
    assert all(row)


def test_labels_fit_whatsapps_limits() -> None:
    for language in LANGUAGES:
        assert len(texts.text("more", language)) <= 20
        for _option, label in MENU:
            assert len(texts.text(label, language)) <= 24
        for key in ("confirm", "change", "cancel", "today", "tomorrow", "day_after", "menu"):
            assert len(texts.text(key, language)) <= 20, (key, language)
        for key in ("yes_cancel", "choose", "book", "track"):
            assert len(texts.text(key, language)) <= 20, (key, language)
    assert len(MENU) <= 10


def test_three_short_choices_are_buttons_and_more_are_a_list() -> None:
    buttons = interactive_message("Pick", (Choice("a", "A"), Choice("b", "B")), "Open")
    assert buttons["interactive"]["type"] == "button"

    many = tuple(Choice(str(n), f"Row {n}" * 8, "d" * 100) for n in range(12))
    listed = interactive_message("Pick", many, "Open")["interactive"]
    rows = listed["action"]["sections"][0]["rows"]
    assert (listed["type"], len(rows)) == ("list", 10)
    assert (len(rows[0]["title"]), len(rows[0]["description"])) == (24, 72)


def test_a_tapped_button_carries_its_id() -> None:
    payload = {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "changes": [
                    {
                        "field": "messages",
                        "value": {
                            "metadata": {"phone_number_id": "1111"},
                            "messages": [
                                {
                                    "id": "wamid.1",
                                    "from": "919876543210",
                                    "type": "interactive",
                                    "interactive": {
                                        "list_reply": {"id": "book", "title": "Book a refill"}
                                    },
                                }
                            ],
                        },
                    }
                ]
            }
        ],
    }
    [message] = parse_inbound_messages(payload)
    assert (message.text, message.reply_id) == ("Book a refill", "book")
