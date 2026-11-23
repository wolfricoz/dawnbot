import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord

from classes.kernel.ConfigData import ConfigData
from classes.proxy.Editing import EditPost, Editing
from classes.proxy.Proxy import Proxy
from database.transactions.ProxyTransactions import ProxyTransactions
from listeners.ProxyListener import ProxyListener
from resources.configs.ConfigMapping import ConfigMapping
from test_modules.base import DatabaseTestCase, GUILD_ID, USER_ID
from test_modules.test_proxy import CHANNEL_ID, FakeChannel, FakeWebhook, fake_message

OTHER_USER = 4242
POST_ID = 1001


def closed_dms() :
	return AsyncMock(side_effect=discord.Forbidden(MagicMock(status=403), "Cannot send messages to this user"))


class TestControls(DatabaseTestCase) :
	"""A member's first post as a character gets them the controls for character posts, once per server."""

	def setUp(self) :
		super().setUp()
		self.add_server()
		self.add_character("Aria", prefix="Aria:")
		self.add_character("Bram", prefix="Bram:")
		ConfigData().add_to_list(GUILD_ID, ConfigMapping.XP_CHANNELS, CHANNEL_ID)
		patcher = patch("classes.proxy.Proxy.WebhookManager.get", new=AsyncMock(return_value=FakeWebhook()))
		patcher.start()
		self.addCleanup(patcher.stop)
		self.bot = SimpleNamespace(get_guild=lambda guild_id : None)

	def post(self, message) :
		return asyncio.run(Proxy.handle(self.bot, message))

	def test_claim_tip_is_true_once_per_server(self) :
		proxies = ProxyTransactions()
		self.assertTrue(proxies.claim_tip(USER_ID, GUILD_ID))
		self.assertFalse(proxies.claim_tip(USER_ID, GUILD_ID))
		self.assertTrue(proxies.claim_tip(USER_ID, GUILD_ID + 1))
		self.assertTrue(proxies.claim_tip(OTHER_USER, GUILD_ID))

	def test_only_the_first_post_sends_the_controls(self) :
		first = fake_message("Aria: " + "x" * 400, FakeChannel())
		self.post(first)
		first.author.send.assert_awaited_once()
		text = first.author.send.await_args.args[0]
		self.assertIn("**Aria**", text)
		for emoji in ("✏️", "❌", "❓") :
			self.assertIn(emoji, text)

		# Not again, also not for another character.
		for content in ("Aria: " + "y" * 400, "Bram: " + "z" * 400) :
			later = fake_message(content, FakeChannel())
			self.post(later)
			later.author.send.assert_not_awaited()

	def test_closed_dms_send_the_controls_in_the_channel_briefly(self) :
		channel = FakeChannel()
		channel.send = AsyncMock()
		message = fake_message("Aria: " + "x" * 400, channel)
		message.author.send = closed_dms()
		self.post(message)
		channel.send.assert_awaited_once()
		self.assertTrue(channel.send.await_args.args[0].startswith(f"<@{USER_ID}>"))
		self.assertEqual(channel.send.await_args.kwargs["delete_after"], 120)

	def test_a_short_post_sends_no_controls(self) :
		message = fake_message("Aria: *nods*", FakeChannel())
		self.post(message)
		# The one DM is the "too short" notice; the controls wait for a real post.
		message.author.send.assert_awaited_once()
		self.assertTrue(ProxyTransactions().claim_tip(USER_ID, GUILD_ID))


class EditTestCase(DatabaseTestCase) :

	def setUp(self) :
		super().setUp()
		self.add_server()
		self.character = self.add_character("Aria", prefix="Aria:")
		ProxyTransactions().log([POST_ID], self.character.id, USER_ID, GUILD_ID, CHANNEL_ID, 400, True, 80, 50)


class TestEditForm(EditTestCase) :

	def form(self, message_id=POST_ID, user_id=USER_ID, webhook=None) :
		message = SimpleNamespace(id=message_id, content="hello there", channel=SimpleNamespace(), webhook_id=9)
		with patch("classes.proxy.Editing.WebhookManager.find", new=AsyncMock(return_value=webhook)) :
			return asyncio.run(Editing.form(None, message, user_id, GUILD_ID))

	def test_only_character_posts_can_be_edited(self) :
		self.assertEqual(self.form(message_id=7), "That is not a message posted as a character.")
		ProxyTransactions().mark_deleted([POST_ID])
		self.assertEqual(self.form(), "That is not a message posted as a character.")

	def test_only_the_writer_can_edit(self) :
		self.assertEqual(self.form(user_id=OTHER_USER), "Only the person who wrote it can edit it.")

	def test_a_missing_webhook(self) :
		self.assertEqual(self.form(webhook=None), "I can no longer edit that message.")

	def test_the_writer_gets_the_form(self) :
		async def build() :
			# A modal needs a running event loop to be made.
			message = SimpleNamespace(id=POST_ID, content="hello there", channel=SimpleNamespace(), webhook_id=9)
			with patch("classes.proxy.Editing.WebhookManager.find", new=AsyncMock(return_value=object())) :
				return await Editing.form(None, message, USER_ID, GUILD_ID)

		form = asyncio.run(build())
		self.assertIsInstance(form, EditPost)
		self.assertEqual(form.text.default, "hello there")


class FakeMember :
	def __init__(self, id) :
		self.id = id
		self.bot = False
		self.mention = f"<@{id}>"
		self.send = AsyncMock()


class TestEditReaction(EditTestCase) :
	"""Reacting with ✏️ to your own character post sends you a button that opens the edit form."""

	def setUp(self) :
		super().setUp()
		self.channel = SimpleNamespace(id=CHANNEL_ID, guild=SimpleNamespace(id=GUILD_ID), send=AsyncMock(),
		                               permissions_for=lambda member : SimpleNamespace(manage_messages=False))
		self.partial = SimpleNamespace(remove_reaction=AsyncMock(), delete=AsyncMock())
		self.channel.get_partial_message = lambda message_id : self.partial
		guild = SimpleNamespace(get_channel_or_thread=lambda channel_id : self.channel)
		self.listener = ProxyListener(SimpleNamespace(get_guild=lambda guild_id : guild))

	def react(self, emoji, member) :
		payload = SimpleNamespace(guild_id=GUILD_ID, channel_id=CHANNEL_ID, message_id=POST_ID, member=member,
		                          emoji=emoji)
		with patch("listeners.ProxyListener.Editing.offer", new=AsyncMock()) as offer :
			asyncio.run(self.listener.on_raw_reaction_add(payload))
		return offer

	def test_the_writer_is_offered_an_edit(self) :
		member = FakeMember(USER_ID)
		# With and without the emoji variation selector, as clients differ.
		for emoji in ("✏️", "✏") :
			offer = self.react(emoji, member)
			offer.assert_awaited_once_with(self.listener.bot, member, self.channel, POST_ID)
		self.assertEqual(self.partial.remove_reaction.await_count, 2)

	def test_others_are_not_offered_an_edit(self) :
		offer = self.react("✏️", FakeMember(OTHER_USER))
		offer.assert_not_awaited()
		self.partial.remove_reaction.assert_awaited_once()

	def test_the_offer_goes_to_dms(self) :
		member = FakeMember(USER_ID)
		asyncio.run(self.offer(member))
		member.send.assert_awaited_once()
		self.assertIn(f"/{GUILD_ID}/{CHANNEL_ID}/{POST_ID}", member.send.await_args.args[0])
		self.channel.send.assert_not_awaited()

	def test_closed_dms_put_the_offer_in_the_channel(self) :
		member = FakeMember(USER_ID)
		member.send = closed_dms()
		asyncio.run(self.offer(member))
		self.channel.send.assert_awaited_once()
		self.assertEqual(self.channel.send.await_args.kwargs["delete_after"], 600)

	async def offer(self, member) :
		# The button view needs a running event loop to be made.
		await Editing.offer(None, member, self.channel, POST_ID)
