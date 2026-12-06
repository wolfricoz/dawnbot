"""The server's character roster: every character with a post in the character channel and the member who plays it.

Characters are listed by name, so someone who sees a character in a scene can look up who writes it. Players who have
left the server are marked, with their user id, since Discord cannot show their name any more.
"""
from collections.abc import Callable

from database.database import Characters
from database.transactions.CharacterTransactions import APPROVED, CharacterTransactions, DEAD, RETIRED

# The characters that have a post in the character channel.
LISTED = [APPROVED, RETIRED, DEAD]


class Roster :
	"""Lists a server's characters with the member who plays each one."""

	# ============================================================
	@staticmethod
	def characters(guild_id: int, user_id: int | None = None) -> list[Characters] :
		"""The listed characters on the server (or of one member), by name without case."""
		characters = [character for character in CharacterTransactions().get_in_guild(guild_id, user_id)
		              if character.state in LISTED]
		return sorted(characters, key=lambda character : character.name.lower())

	# ============================================================
	@staticmethod
	def line(character: Characters, present: bool) -> str :
		"""One character, e.g. "**Ayla** | @player | level 3", with "retired" or "player left" where that applies."""
		parts = [f"**{character.name}**", f"<@{character.uid}>", f"level {character.level}"]
		if character.state != APPROVED :
			parts.append(character.state)
		if not present :
			parts.append(f"player left the server (id {character.uid})")
		return " | ".join(parts)

	# ============================================================
	@staticmethod
	def lines(characters: list[Characters], is_member: Callable[[int], bool], left_only: bool = False) -> list[str] :
		"""A line per character; left_only keeps only the characters whose player is no longer on the server."""
		lines = []
		for character in characters :
			present = is_member(character.uid)
			if left_only and present :
				continue
			lines.append(Roster.line(character, present))
		return lines
