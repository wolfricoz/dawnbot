"""Editing a message posted as a character. The edit form opens from the Apps > Edit as character menu, or from the
button the bot sends when the writer reacts to their post with ✏️ (a reaction can't open a form by itself)."""
import logging

import discord

from classes.proxy.Compose import Compose, MESSAGE_LIMIT
from classes.proxy.WebhookManager import WebhookManager
from database.transactions.CharacterTransactions import CharacterTransactions
from database.transactions.ProxyTransactions import ProxyTransactions

# How long the Edit button from a ✏️ reaction works.
BUTTON_TIMEOUT = 600


class EditPost(discord.ui.Modal, title="Edit message") :
	"""The new text of a message posted as a character; its reply line, if any, is kept."""

	def __init__(self, message: discord.Message, webhook: discord.Webhook, first_message_id: int,
	             language_text: str | None = None, character=None) :
		super().__init__()
		self.message = message
		self.webhook = webhook
		self.first_message_id = first_message_id
		# A post in a language is edited as written (with its {Language} markers) and scrambled again.
		self.character = character if language_text is not None else None
		self.reply, self.old_text = Compose.strip_reply_line(message.content)
		if language_text is not None :
			self.old_text = language_text
		limit = MESSAGE_LIMIT - (len(self.reply) + 1 if self.reply else 0)
		self.text = discord.ui.TextInput(label="Message", style=discord.TextStyle.paragraph, default=self.old_text,
		                                 max_length=limit, required=True)
		self.add_item(self.text)

	async def on_submit(self, interaction: discord.Interaction) :
		new_text = self.text.value
		posted = new_text
		if self.character is not None :
			from classes.language.LanguageFlow import LanguageFlow

			posted, segments, problem = LanguageFlow.prepare(self.character, new_text)
			if problem :
				return await interaction.response.send_message(problem, ephemeral=True)
			LanguageFlow.save(self.first_message_id, self.character, segments or [])
		content = f"{self.reply}\n{posted}" if self.reply else posted
		thread = self.message.channel if isinstance(self.message.channel, discord.Thread) else discord.utils.MISSING
		try :
			await self.webhook.edit_message(self.message.id, content=content, thread=thread,
			                                allowed_mentions=Compose.kept_mentions(self.message))
		except discord.HTTPException as e :
			logging.warning(f"Editing proxied message {self.message.id} failed: {e}")
			return await interaction.response.send_message("I could not edit that message.", ephemeral=True)
		ProxyTransactions().adjust_length(self.first_message_id, len(new_text) - len(self.old_text))
		await interaction.response.send_message("Edited.", ephemeral=True)


class Editing :

	# ============================================================
	@staticmethod
	async def form(bot: discord.Client, message: discord.Message, user_id: int, guild_id: int) -> EditPost | str :
		"""The edit form for a message posted as a character, or why the user can't edit it."""
		entry = ProxyTransactions().get(message.id)
		if entry is None or entry.deleted :
			return "That is not a message posted as a character."
		if entry.uid != user_id :
			return "Only the person who wrote it can edit it."
		try :
			webhook = await WebhookManager().find(bot, message.channel, message.webhook_id)
		except discord.HTTPException :
			webhook = None
		if webhook is None :
			return "I can no longer edit that message."
		from classes.language.LanguageFlow import LanguageFlow

		language_text = LanguageFlow.edit_text(message.id, guild_id)
		character = None
		if language_text is not None :
			if len(ProxyTransactions().get_post(message.id)) > 1 :
				return "A long post in a language can't be edited; delete it and post it again."
			character = CharacterTransactions().get_by_id(entry.character_id)
			if character is None :
				language_text = None
		return EditPost(message, webhook, entry.first_message_id, language_text, character)

	# ============================================================
	@staticmethod
	async def open(bot: discord.Client, interaction: discord.Interaction, message: discord.Message,
	               guild_id: int) -> None :
		"""Opens the edit form for the user, or tells them why they can't edit the message."""
		form = await Editing.form(bot, message, interaction.user.id, guild_id)
		if isinstance(form, str) :
			return await interaction.response.send_message(form, ephemeral=True)
		await interaction.response.send_modal(form)

	# ============================================================
	@staticmethod
	async def offer(bot: discord.Client, member: discord.Member, channel, message_id: int) -> None :
		"""Answers a ✏️ reaction: sends the writer a button that opens the edit form. In their DMs when they can be
		reached there, otherwise in the channel for a short while."""
		view = EditButton(bot, channel, message_id, channel.guild.id)
		link = f"https://discord.com/channels/{channel.guild.id}/{channel.id}/{message_id}"
		try :
			await member.send(f"Press the button to edit {link}.", view=view)
			return
		except discord.HTTPException :
			pass
		try :
			await channel.send(f"{member.mention}, press the button to edit your post.", view=view,
			                   delete_after=BUTTON_TIMEOUT, allowed_mentions=discord.AllowedMentions(users=[member]))
		except discord.HTTPException as e :
			logging.warning(f"Could not offer {member.id} an edit of proxied message {message_id}: {e}")


class EditButton(discord.ui.View) :
	"""The Edit button sent after a ✏️ reaction on a message posted as a character."""

	def __init__(self, bot: discord.Client, channel, message_id: int, guild_id: int) :
		super().__init__(timeout=BUTTON_TIMEOUT)
		self.bot = bot
		self.channel = channel
		self.message_id = message_id
		self.guild_id = guild_id

	@discord.ui.button(label="Edit", style=discord.ButtonStyle.primary, emoji="✏️")
	async def edit(self, interaction: discord.Interaction, button: discord.ui.Button) :
		try :
			message = await self.channel.fetch_message(self.message_id)
		except discord.HTTPException :
			return await interaction.response.send_message("That message is gone.", ephemeral=True)
		await Editing.open(self.bot, interaction, message, self.guild_id)
