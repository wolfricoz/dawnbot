"""Magic schools: the standard ones every server has, the ones players propose (staff review them), and the school
path, where a character takes whole schools (up to SCHOOL_LIMIT) and knows every approved active spell in them instead
of picking spells one by one."""
import logging

import discord
from discord import app_commands
from discord.app_commands import Choice
from discord.ext import commands

from classes.combat import Abilities as AbilityRules
from classes.characters.ForumPost import ForumPost
from classes.combat.AbilityFlow import AbilityFlow
from classes.combat.AutoComplete import AutoComplete
from database.transactions.AbilityTransactions import APPROVED, AbilityTransactions, PENDING
from database.transactions.CharacterTransactions import APPROVED as CHARACTER_APPROVED, CharacterTransactions
from views.combat.Pickers import reply

STAT_CHOICES = [Choice(name=stat.capitalize(), value=stat) for stat in AbilityRules.CASTING_STATS]


@app_commands.guild_only()
class School(commands.GroupCog, name="School", group_name="school") :
	"""Magic schools that spells belong to."""

	def __init__(self, bot: commands.Bot) :
		self.bot = bot

	# ============================================================
	async def _schools(self, interaction: discord.Interaction, current: str) -> list[Choice[str]] :
		return [Choice(name=school.name[:100], value=school.name[:100])
		        for school in AbilityFlow.schools(interaction.guild_id, approved_only=False)
		        if (school.state == APPROVED or school.creator_uid == interaction.user.id)
		        and current.lower() in school.name.lower()][:25]

	# ============================================================
	@app_commands.command(name="create", description="Proposes a new magic school; staff review it")
	@app_commands.choices(casting_stat=STAT_CHOICES)
	async def create(self, interaction: discord.Interaction, name: app_commands.Range[str, 1, 50],
	                 casting_stat: Choice[str], description: app_commands.Range[str, 1, 1000]) :
		"""
		Proposes a magic school. Spells of a school use its casting stat (Intelligence or Charisma) for their rolls.
		Staff review it before spells can use it. Every server also has the standard schools (see /school list).
		"""
		problem = AbilityFlow.creation_problem(interaction.guild_id, interaction.user.guild_permissions.manage_messages)
		if problem :
			return await reply(interaction, problem)
		AbilityFlow.ensure_schools(interaction.guild_id)
		await interaction.response.defer(ephemeral=True)
		school = AbilityTransactions().add_school(interaction.guild_id, name.strip(), casting_stat=casting_stat.value,
		                                          description=description.strip(), creator_uid=interaction.user.id,
		                                          state=PENDING)
		if school is None :
			return await reply(interaction, f"There already is a school called {name}.")
		logging.info(f"{interaction.user.name} proposed magic school {school.id} in {interaction.guild.name}")
		if not await AbilityFlow.post_review(self.bot, school) :
			return await reply(interaction, "Saved, but I could not reach the review channel; please let staff know.")
		await reply(interaction, f"**{school.name}** was sent to staff for review.")

	# ============================================================
	@app_commands.command(name="edit", description="Changes a magic school you proposed")
	@app_commands.choices(casting_stat=STAT_CHOICES)
	@app_commands.autocomplete(name=_schools)
	async def edit(self, interaction: discord.Interaction, name: str, new_name: app_commands.Range[str, 1, 50] = None,
	               casting_stat: Choice[str] = None, description: app_commands.Range[str, 1, 1000] = None) :
		"""
		Changes a magic school you proposed (staff can change any, including the standard ones). A member's change
		sends the school back to staff for review. Changing the casting stat changes it for every spell of the
		school too.
		"""
		staff = interaction.user.guild_permissions.manage_messages
		school = AbilityTransactions().find_school(interaction.guild_id, name)
		if school is None :
			return await reply(interaction, f"There is no school called {name}.")
		if not staff and school.creator_uid != interaction.user.id :
			return await reply(interaction, "You can only change schools you proposed.")
		updates = {}
		if new_name and new_name.strip() != school.name :
			other = AbilityTransactions().find_school(interaction.guild_id, new_name.strip())
			if other is not None and other.id != school.id :
				return await reply(interaction, f"There already is a school called {new_name}.")
			updates["name"] = new_name.strip()
		if casting_stat and casting_stat.value != school.casting_stat :
			updates["casting_stat"] = casting_stat.value
		if description :
			updates["description"] = description.strip()
		if not updates :
			return await reply(interaction, "Nothing to change: fill in at least one option.")
		await interaction.response.defer(ephemeral=True)
		if not staff :
			updates["state"] = PENDING
		updated = AbilityTransactions().update_school(school.id, **updates)
		if "casting_stat" in updates :
			for ability in AbilityTransactions().get_all(interaction.guild_id) :
				if ability.school_id == school.id :
					AbilityTransactions().update(ability.id, stat=updates["casting_stat"])
		logging.info(f"{interaction.user.name} edited magic school {school.id} in {interaction.guild.name}: "
		             f"{', '.join(updates)}")
		if updated.state == PENDING :
			if not await AbilityFlow.post_review(self.bot, updated) :
				return await reply(interaction, "Saved, but I could not reach the review channel; please let staff "
				                                "know.")
			return await reply(interaction, f"**{updated.name}** was changed and sent back to staff for review; its "
			                                f"spells can't be learned until it is approved again.")
		await reply(interaction, f"Updated **{updated.name}**.")

	# ============================================================
	@app_commands.command(name="list", description="Lists the magic schools")
	async def list_schools(self, interaction: discord.Interaction) :
		"""
		Lists the server's magic schools and their casting stats.
		"""
		lines = [f"**{school.name}** ({school.casting_stat.capitalize()})"
		         + (" · standard" if school.standard else "") + (f": {school.description[:120]}" if school.description
		                                                          else "")
		         for school in AbilityFlow.schools(interaction.guild_id)]
		await interaction.response.send_message(embed=discord.Embed(title="Magic schools",
		                                                            description="\n".join(lines)[:4000] or "None.",
		                                                            color=discord.Color.dark_purple()),
		                                        ephemeral=True)

	# ============================================================
	@app_commands.command(name="view", description="Shows a magic school")
	@app_commands.autocomplete(name=_schools)
	async def view(self, interaction: discord.Interaction, name: str) :
		"""
		Shows a magic school and the approved spells that belong to it.
		"""
		school = AbilityTransactions().find_school(interaction.guild_id, name)
		if school is None :
			return await reply(interaction, f"There is no school called {name}.")
		embed = AbilityFlow.school_embed(school)
		spells = [ability.name for ability in AbilityTransactions().get_all(interaction.guild_id, [APPROVED])
		          if ability.school_id == school.id]
		if spells :
			embed.add_field(name="Spells", value=", ".join(spells)[:1024], inline=False)
		await interaction.response.send_message(embed=embed, ephemeral=True)


	# == the school path ==

	# ============================================================
	async def _taken(self, interaction: discord.Interaction, current: str) -> list[Choice[str]] :
		name = interaction.namespace.character
		character = CharacterTransactions().get(interaction.user.id, interaction.guild_id, name) if name else None
		if character is None :
			return []
		return [Choice(name=school.name[:100], value=school.name[:100])
		        for link, school in AbilityTransactions().character_schools(character.id)
		        if not link.event and current.lower() in school.name.lower()][:25]

	# ============================================================
	@app_commands.command(name="take", description="Has one of your characters cast from a whole school")
	@app_commands.autocomplete(character=AutoComplete().approved_character, school=_schools)
	async def take(self, interaction: discord.Interaction, character: str, school: str) :
		"""
		Puts your character on the school path: it knows every approved active spell of the school, including spells
		approved later, instead of picking spells one by one. A character can take up to SCHOOL_LIMIT schools (1 by
		default) and can't learn single spells or abilities on top (a GM can still grant them as events), so one that
		learned any must forget them first.
		"""
		record = CharacterTransactions().get(interaction.user.id, interaction.guild_id, character)
		if record is None or record.state != CHARACTER_APPROVED :
			return await reply(interaction, f"You have no approved character called {character}.")
		found = AbilityTransactions().find_school(interaction.guild_id, school)
		if found is None :
			return await reply(interaction, f"There is no school called {school}.")
		problem = AbilityFlow.school_problem(record, found)
		if problem :
			return await reply(interaction, problem)
		AbilityTransactions().take_school(record.id, found.id)
		logging.info(f"{interaction.user.name}'s character {record.id} took school {found.id}")
		count = len(AbilityTransactions().school_spells([found.id]))
		await reply(interaction, f"{record.name} now casts from **{found.name}** and knows its {count} approved "
		                         f"spell{'s' if count != 1 else ''}.")
		await ForumPost.sync(self.bot, record)

	# ============================================================
	@app_commands.command(name="leave", description="Has one of your characters stop casting from a school")
	@app_commands.autocomplete(character=AutoComplete().character, school=_taken)
	async def leave(self, interaction: discord.Interaction, character: str, school: str) :
		"""
		Takes your character off a school it took, with all of that school's spells. Once it has no schools left it
		can learn spells or abilities one by one again. Schools granted by an event can only be taken away by a GM
		(/gm school take).
		"""
		record = CharacterTransactions().get(interaction.user.id, interaction.guild_id, character)
		if record is None :
			return await reply(interaction, f"You have no character called {character}.")
		link = next(((link, item) for link, item in AbilityTransactions().character_schools(record.id)
		             if item.name.lower() == school.lower()), None)
		if link is None :
			return await reply(interaction, f"{record.name} doesn't cast from {school}.")
		if link[0].event :
			return await reply(interaction, f"{link[1].name} was granted by an event; a GM can take it away with "
			                                f"/gm school take.")
		AbilityTransactions().leave_school(record.id, link[1].id)
		await reply(interaction, f"{record.name} no longer casts from **{link[1].name}**.")
		if record.state == CHARACTER_APPROVED :
			await ForumPost.sync(self.bot, record)


async def setup(bot) :
	await bot.add_cog(School(bot))
