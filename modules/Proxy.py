"""Posting as characters. Members post as a character by starting or ending a message with its prefix or
suffix, or with /character autoproxy. React to a post with ✏️ (or right-click it and choose Apps > Edit as character)
to edit it, react with ❌ to delete it, or react with ❓ to find out who wrote it. The first time a member posts as a
character, the bot DMs them these controls.
"""
import logging

import discord
from discord import app_commands
from discord.ext import commands

from classes.characters.Special import Special
from classes.progression.Progression import Progression
from classes.proxy.Editing import Editing
from database.transactions.CharacterTransactions import CharacterTransactions
from database.transactions.ProxyTransactions import ProxyTransactions


@app_commands.guild_only()
class Proxy(commands.GroupCog, name="Proxy", group_name="proxy") :
	def __init__(self, bot: commands.Bot) :
		self.bot = bot
		self.edit_menu = app_commands.ContextMenu(name="Edit as character", callback=self.edit_post)
		self.bot.tree.add_command(self.edit_menu)

	# ============================================================
	async def cog_unload(self) :
		self.bot.tree.remove_command(self.edit_menu.name, type=self.edit_menu.type)

	# ============================================================
	async def edit_post(self, interaction: discord.Interaction, message: discord.Message) :
		"""Edits a message you posted as one of your characters."""
		await Editing.open(self.bot, interaction, message, interaction.guild_id)

	# ============================================================
	@app_commands.command(name="recalculate")
	@app_commands.checks.has_permissions(manage_guild=True)
	async def recalculate(self, interaction: discord.Interaction, member: discord.Member = None) :
		"""
		Recalculates the XP of every character on the server (or one member's characters) from the posts the bot
		made for them, using the current XP settings. Deleted posts and posts outside the roleplay channels do not
		count. A character never loses a level, but its XP can go down. Currency is not changed.

		**Permissions:**
		- `Manage Server`
		"""
		await interaction.response.defer(ephemeral=True)
		characters = CharacterTransactions().get_in_guild(interaction.guild_id, member.id if member else None)
		changed = []
		for character in characters :
			lengths = ProxyTransactions().counted_lengths(character.id)
			xp = sum(Progression.xp_for_length(interaction.guild_id, length) for length in lengths)
			if xp == character.xp :
				continue
			updated, gained = Special.set_xp(character, xp)
			changed.append(f"**{character.name}** (<@{character.uid}>): {character.xp} → {updated.xp} XP"
			               + (f", now level {updated.level}" if gained else ""))
		logging.info(f"{interaction.user.name} recalculated character XP in {interaction.guild.name}")
		summary = f"Checked {len(characters)} characters; {len(changed)} changed."
		lines = "\n".join(changed[:30]) + (f"\n…and {len(changed) - 30} more" if len(changed) > 30 else "")
		await interaction.followup.send(f"{summary}\n{lines}".strip()[:2000],
		                                allowed_mentions=discord.AllowedMentions.none())


async def setup(bot) :
	await bot.add_cog(Proxy(bot))
